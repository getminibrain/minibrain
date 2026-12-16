from itertools import chain

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import sees_rows
from minibrain.auth.accounts import access_groups_of
from minibrain.auth.identity import current_person
from minibrain.auth.key_access import current_key
from minibrain.auth.roles import Role
from minibrain.registry.models import IndexDocument, IndexFormerGroups, Model, User
from minibrain.retrieval.search import EVERYTHING, Access

ROWS_HIDDEN = (
    "You cannot read every document in the index of {name}, so you cannot see the rows it was scored on. An admin "
    "gives you its access groups under Accounts."
)


def held_groups(session: Session) -> frozenset[str]:
    person = current_person()
    user = session.get(User, person.id) if person is not None else None
    return frozenset(access_groups_of(user)) if user is not None else frozenset()


def person_access(session: Session) -> Access:
    person = current_person()
    if person is not None and person.role == Role.ADMIN:
        return EVERYTHING
    return Access(groups=held_groups(session))


def reads_every_document(session: Session, access: Access, model_id: int) -> bool:
    if access.everything:
        return True
    groups = session.scalars(select(IndexDocument.access_groups).where(IndexDocument.model_id == model_id))
    former = session.scalars(select(IndexFormerGroups.access_groups).where(IndexFormerGroups.model_id == model_id))
    return all(access.allows(found or []) for found in chain(groups, former))


def require_every_document(session: Session, model: Model) -> None:
    if current_key() is None and not reads_every_document(session, person_access(session), model.id):
        raise HTTPException(status_code=403, detail=ROWS_HIDDEN.format(name=model.name))


def unreadable_models(session: Session) -> set[int]:
    access = person_access(session)
    if current_key() is not None or access.everything:
        return set()
    rows = session.execute(select(IndexDocument.model_id, IndexDocument.access_groups))
    former = session.execute(select(IndexFormerGroups.model_id, IndexFormerGroups.access_groups))
    return {model_id for model_id, groups in chain(rows, former) if not access.allows(groups or [])}


def reads_kept(session: Session, model_id: int | None) -> bool:
    if not sees_rows():
        return False
    if model_id is None or current_key() is not None:
        return True
    return reads_every_document(session, person_access(session), model_id)
