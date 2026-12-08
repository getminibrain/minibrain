from sqlalchemy.orm import Session

from minibrain.auth.accounts import access_groups_of
from minibrain.auth.identity import current_person
from minibrain.auth.roles import Role
from minibrain.registry.models import User
from minibrain.retrieval.search import EVERYTHING, Access


def held_groups(session: Session) -> frozenset[str]:
    person = current_person()
    user = session.get(User, person.id) if person is not None else None
    return frozenset(access_groups_of(user)) if user is not None else frozenset()


def person_access(session: Session) -> Access:
    person = current_person()
    if person is not None and person.role == Role.ADMIN:
        return EVERYTHING
    return Access(groups=held_groups(session))
