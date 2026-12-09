from dataclasses import dataclass
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from minibrain.api.access import builder
from minibrain.api.deps import SessionDep
from minibrain.api.document_access import held_groups
from minibrain.api.schemas import KeyCreate, KeyCreated, KeyDocuments, KeyExpiry, KeyInfo, KeyScopeUpdate, ModelRef
from minibrain.api.views import key_info
from minibrain.auth.identity import current_account, current_actor, current_role
from minibrain.auth.key_groups import documents_of
from minibrain.auth.roles import LABELS, Role, allows
from minibrain.registry.models import ApiKey, AuditEvent, BaseModel, Model, UpstreamRoute, now
from minibrain.registry.service import (
    ConflictError,
    NotFoundError,
    create_key,
    get_model,
    key_expiry_limit,
    no_model,
    set_scopes,
)
from minibrain.upstream.store import route_named

router = APIRouter(prefix="/api/keys")

BUILDER_WIDE_DAYS = 90
BUILDER_WIDE = (
    f"A {LABELS[Role.BUILDER]}'s key for all models or for agents expires within {BUILDER_WIDE_DAYS} days; "
    "an Admin's key can last longer"
)
EVERY_DOCUMENT_NEEDS_ADMIN = "Only admins give a key every document."
NOT_IN_GROUPS = (
    "You can give a key only access groups you are in; you are not in {groups}. An admin adds you under Accounts."
)
OWNER_TURNED_OFF = "its creator's account was turned off"


@dataclass(frozen=True)
class Scope:
    models: list[Model]
    model_ids: list[str]
    routes: list[UpstreamRoute]


def resolve(session: Session, refs: list[ModelRef]) -> Scope:
    models: dict[int, Model] = {}
    model_ids: list[str] = []
    routes: dict[int, UpstreamRoute] = {}
    for ref in refs:
        if ref.kind == "custom":
            model = get_model(session, ref.key)
            models[model.id] = model
        elif ref.kind == "route":
            route = route_named(session, ref.key)
            if route is None:
                raise NotFoundError(f"no upstream route called {ref.key}")
            routes[route.id] = route
        elif session.get(BaseModel, ref.key) is None:
            raise no_model(session, ref.key)
        else:
            model_ids.append(ref.key)
    return Scope(list(models.values()), model_ids, list(routes.values()))


def name_clash(session: Session, name: str, chosen: Scope, all_models: bool = False) -> str | None:
    wanted = name.strip().casefold()
    models, model_ids = chosen.models, chosen.model_ids
    routes = {route.id: route.name for route in chosen.routes}
    custom = {model.id: model.name for model in models}
    for key in session.scalars(select(ApiKey)):
        if key.name.strip().casefold() != wanted:
            continue
        if key.all_models:
            return "every model"
        if all_models:
            return first_model(session, key)
        for scope in key.scopes:
            if scope.model_id is not None and scope.model_id in custom:
                return custom[scope.model_id]
            if scope.base_model_id is not None and scope.base_model_id in model_ids:
                base = session.get(BaseModel, scope.base_model_id)
                return base.name if base is not None else scope.base_model_id
            if scope.upstream_route_id is not None and scope.upstream_route_id in routes:
                return routes[scope.upstream_route_id]
    return None


def first_model(session: Session, key: ApiKey) -> str:
    found = key_info(session, key).models
    return found[0].name if found else "no model"


def is_admin() -> bool:
    return allows(current_role(), Role.ADMIN)


def short_lived(expires_at: datetime | None) -> bool:
    return expires_at is not None and expires_at <= now() + timedelta(days=BUILDER_WIDE_DAYS)


def require_short_for_builders(wide: bool, expires_at: datetime | None) -> None:
    if wide and not is_admin() and not short_lived(expires_at):
        raise HTTPException(status_code=403, detail=BUILDER_WIDE)


def visible_keys() -> Select[ApiKey]:
    query = select(ApiKey).order_by(ApiKey.id.desc())
    return query if is_admin() else query.where(ApiKey.created_by_id == current_account())


def get_key(session: Session, key_id: int) -> ApiKey:
    key = session.get(ApiKey, key_id)
    if key is None or not (is_admin() or key.created_by_id == current_account()):
        raise NotFoundError(f"key {key_id} not found")
    return key


def audit(session: Session, action: str, key: ApiKey, **extra: str) -> None:
    models = [model.key for model in key_info(session, key).models]
    detail = {"name": key.name, "scope": "all" if key.all_models else "models", "models": models}
    if key.role is not None:
        detail["role"] = key.role
    if key.all_documents or key.access_groups:
        detail["documents"] = "all" if key.all_documents else ", ".join(key.access_groups or [])
    detail |= extra
    session.add(AuditEvent(actor=current_actor(), action=action, target=key.prefix, detail=detail))


def revoke_keys_of(session: Session, user_id: int) -> int:
    found = list(session.scalars(select(ApiKey).where(ApiKey.created_by_id == user_id)))
    for key in found:
        audit(session, "key.revoke", key, reason=OWNER_TURNED_OFF)
        session.delete(key)
    return len(found)


def expiry_days(session: Session, wanted: int | None) -> int | None:
    limit = key_expiry_limit(session)
    if wanted is not None and limit and wanted > limit:
        raise HTTPException(status_code=422, detail=f"Keys on this install expire within {limit} days.")
    return wanted


@router.get("", dependencies=[Depends(builder)], summary="List API keys")
def list_keys(session: SessionDep) -> list[KeyInfo]:
    return [key_info(session, key) for key in session.scalars(visible_keys())]


@router.get(
    "/expiry",
    dependencies=[Depends(builder)],
    summary="Read the longest an API key may last",
    description="From the API key expiry policy; null when keys never have to expire.",
)
def key_expiry(session: SessionDep) -> KeyExpiry:
    return KeyExpiry(max_days=key_expiry_limit(session) or None)


@router.post("", status_code=201, dependencies=[Depends(builder)], summary="Create an API key")
def add_key(body: KeyCreate, session: SessionDep) -> KeyCreated:
    days = expiry_days(session, body.expires_in_days)
    lasts = days or key_expiry_limit(session)
    require_short_for_builders(
        body.all_models or body.role is not None, now() + timedelta(days=lasts) if lasts else None
    )
    groups = checked_groups(session, body.all_documents, body.access_groups)
    scope = resolve(session, body.models)
    taken = name_clash(session, body.name, scope, body.all_models)
    if taken is not None:
        raise ConflictError(f"A key called {body.name} already calls {taken}.")
    key, secret = create_key(
        session,
        body.name,
        scope.models,
        scope.model_ids,
        all_models=body.all_models,
        days=days,
        routes=scope.routes,
    )
    key.role = body.role
    key.all_documents = body.all_documents
    key.access_groups = groups or None
    key.created_by = current_actor()
    key.created_by_id = current_account()
    audit(session, "key.create", key)
    session.commit()
    return KeyCreated(secret=secret, **key_info(session, key).model_dump())


@router.put("/{key_id}/models", dependencies=[Depends(builder)], summary="Change the models a key covers")
def update_models(key_id: int, body: KeyScopeUpdate, session: SessionDep) -> KeyInfo:
    key = get_key(session, key_id)
    require_short_for_builders(body.all_models or key.all_models, key.expires_at)
    scope = resolve(session, body.models)
    set_scopes(session, key, scope.models, scope.model_ids, all_models=body.all_models, routes=scope.routes)
    audit(session, "key.update", key)
    session.commit()
    return key_info(session, key)


def checked_groups(session: Session, everything: bool, groups: list[str]) -> list[str]:
    if everything and not is_admin():
        raise HTTPException(status_code=403, detail=EVERY_DOCUMENT_NEEDS_ADMIN)
    wanted = sorted({group.strip() for group in groups if group.strip()})
    if not is_admin():
        missing = [group for group in wanted if group not in held_groups(session)]
        if missing:
            raise HTTPException(status_code=403, detail=NOT_IN_GROUPS.format(groups=", ".join(missing)))
    return wanted


def set_documents(session: Session, key: ApiKey, everything: bool, groups: list[str]) -> None:
    wanted = checked_groups(session, everything, groups)
    key.all_documents = everything
    key.access_groups = wanted or None


@router.put(
    "/{key_id}/documents",
    dependencies=[Depends(builder)],
    summary="Change the documents a key may read",
    description="The access groups a key's calls read in a model's index, besides documents with no access group; "
    "all_documents reads every document.",
)
def update_documents(key_id: int, body: KeyDocuments, session: SessionDep) -> KeyInfo:
    key = get_key(session, key_id)
    if key.all_documents and not body.all_documents and not is_admin():
        raise HTTPException(status_code=403, detail="Only admins change a key that reads every document.")
    before = documents_of(key)
    set_documents(session, key, body.all_documents, body.access_groups)
    detail = {"name": key.name, "before": before, "after": documents_of(key)}
    session.add(AuditEvent(actor=current_actor(), action="key.documents", target=key.prefix, detail=detail))
    session.commit()
    return key_info(session, key)


@router.delete("/{key_id}", status_code=204, dependencies=[Depends(builder)], summary="Revoke an API key")
def revoke(key_id: int, session: SessionDep) -> None:
    key = get_key(session, key_id)
    audit(session, "key.revoke", key)
    session.delete(key)
    session.commit()
