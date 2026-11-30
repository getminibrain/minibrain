from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from minibrain.policy import load as load_policy
from minibrain.providers.chat import PROVIDER_LABELS
from minibrain.references.store import ReferenceProblem, blocked, get_reference, require_allowed
from minibrain.registry.models import AuditEvent, KeyScope, ReferenceModel, RequestLog, UpstreamRoute, now
from minibrain.registry.service import NotFoundError, require_address

OWNER_PREFIX = "route:"
NO_REFERENCE = "{name} has no reference model; an admin picks one under Settings, Reference models"


def owner_of(route_id: int) -> str:
    return f"{OWNER_PREFIX}{route_id}"


def target_of(route: UpstreamRoute) -> str:
    return f"upstream_route:{route.id}"


def list_routes(session: Session) -> list[UpstreamRoute]:
    return list(session.scalars(select(UpstreamRoute).order_by(UpstreamRoute.name)))


def get_route(session: Session, route_id: int) -> UpstreamRoute:
    found = session.get(UpstreamRoute, route_id)
    if found is None:
        raise NotFoundError(f"no upstream route {route_id}")
    return found


def route_named(session: Session, name: str) -> UpstreamRoute | None:
    return session.scalar(select(UpstreamRoute).where(UpstreamRoute.name == name))


def routes_to(session: Session, reference: ReferenceModel) -> list[UpstreamRoute]:
    query = select(UpstreamRoute).where(UpstreamRoute.reference_model_id == reference.id)
    return list(session.scalars(query.order_by(UpstreamRoute.name)))


def chosen_reference(session: Session, reference_id: int) -> ReferenceModel:
    try:
        reference = get_reference(session, reference_id)
    except NotFoundError as error:
        raise ReferenceProblem("pick a reference model to forward to") from error
    require_allowed(session, reference.base_url)
    return reference


def clean_name(session: Session, name: str, keep: UpstreamRoute | None = None) -> str:
    wanted = (name or "").strip()
    if keep is not None and wanted == keep.name:
        return wanted
    return require_address(session, wanted)


def described(route: UpstreamRoute) -> dict[str, Any]:
    reference = route.reference_model
    return {
        "name": route.name,
        "reference": reference.name if reference is not None else None,
        "provider": reference.provider if reference is not None else None,
        "provider_model": reference.model if reference is not None else None,
        "address": reference.base_url if reference is not None else None,
        "request_bodies": route.request_bodies,
    }


def audit(session: Session, actor: str, action: str, route: UpstreamRoute, **detail: Any) -> None:
    session.add(AuditEvent(actor=actor, action=action, target=target_of(route), detail=described(route) | detail))


def create_route(
    session: Session, name: str, reference_id: int, request_bodies: bool | None, actor: str
) -> UpstreamRoute:
    reference = chosen_reference(session, reference_id)
    kept = bool(load_policy(session)["request_bodies"]) if request_bodies is None else request_bodies
    route = UpstreamRoute(
        name=clean_name(session, name), reference_model=reference, request_bodies=kept, created_by=actor
    )
    session.add(route)
    session.flush()
    audit(session, actor, "upstream_route.create", route)
    return route


def update_route(
    session: Session, route: UpstreamRoute, name: str, reference_id: int, request_bodies: bool, actor: str
) -> UpstreamRoute:
    before = described(route)
    route.name = clean_name(session, name, route)
    if route.reference_model_id != reference_id:
        route.reference_model = chosen_reference(session, reference_id)
    route.request_bodies = request_bodies
    route.updated_at = now()
    session.flush()
    after = described(route)
    changed = sorted(field for field in after if before[field] != after[field])
    audit(session, actor, "upstream_route.update", route, changed=changed, before=before)
    return route


def delete_route(session: Session, route: UpstreamRoute, actor: str) -> None:
    keys = session.scalar(select(func.count(KeyScope.id)).where(KeyScope.upstream_route_id == route.id))
    audit(session, actor, "upstream_route.delete", route, keys=int(keys or 0))
    session.delete(route)


def calls_of(session: Session, route: UpstreamRoute) -> int:
    query = select(func.count(RequestLog.id)).where(RequestLog.upstream_route_id == route.id)
    return int(session.scalar(query) or 0)


def route_problem(session: Session, route: UpstreamRoute) -> str | None:
    reference = route.reference_model
    if reference is None:
        return NO_REFERENCE.format(name=route.name)
    return blocked(session, reference.base_url)


def route_label(route: UpstreamRoute) -> str:
    reference = route.reference_model
    if reference is None:
        return f"Upstream route {route.name}"
    provider = PROVIDER_LABELS.get(reference.provider, reference.provider)
    return f"Upstream route {route.name} to {reference.name} ({provider})"


def route_destinations(session: Session) -> list[tuple[UpstreamRoute, bool]]:
    return [
        (route, route_problem(session, route) is None)
        for route in list_routes(session)
        if route.reference_model is not None
    ]
