from datetime import datetime
from typing import cast

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from minibrain.api.access import admin, builder
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.schemas import INSIDE_NETWORK, Provider, SourceAdded
from minibrain.api.sources import ADDED_RESPONSES, added_source
from minibrain.auth.identity import current_actor
from minibrain.policy import load as load_policy
from minibrain.providers.chat import PROVIDER_LABELS
from minibrain.providers.terms import terms_warning
from minibrain.references.store import refusal
from minibrain.registry.models import KeyScope, UpstreamRoute
from minibrain.upstream.calls import CallRange, add_route_calls, count_calls
from minibrain.upstream.store import (
    calls_of,
    create_route,
    delete_route,
    get_route,
    list_routes,
    route_problem,
    update_route,
)

router = APIRouter(prefix="/api")


class UpstreamRouteBody(BaseModel):
    name: str = Field(description="The model name apps send, such as support-gpt. Shares the API names of models.")
    reference_model_id: int = Field(description="The reference model the calls go to.")
    request_bodies: bool | None = Field(
        default=None,
        description="Keep each call's last user message and answer. Unset on create follows the install's default.",
    )


class UpstreamRouteInfo(BaseModel):
    id: int
    name: str
    reference_model_id: int | None
    reference: str | None
    provider: Provider | None
    provider_label: str | None
    provider_model: str | None
    base_url: str | None
    inside_network: bool = Field(description=INSIDE_NETWORK)
    request_bodies: bool = Field(description="Whether calls keep their input and answer, the lock applied.")
    request_bodies_chosen: bool = Field(description="The route's own switch, before an admin's lock.")
    request_bodies_locked: bool
    problem: str | None = Field(description="Why calls would be refused now, if they would.")
    terms_warning: str | None = Field(
        default=None,
        description="Set when the provider's terms forbid training other models on its outputs, as distillation does.",
    )
    calls: int
    keys: int = Field(description="API keys that name this route; keys for all models reach it too.")
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class UpstreamRoutes(BaseModel):
    allowed: bool = Field(description="Whether the reference models policy is on.")
    refusal: str | None
    request_bodies_default: bool = Field(description="The install's default for keeping request inputs and answers.")
    request_bodies_locked: bool = Field(description="Whether an admin locked that default for every model and route.")
    routes: list[UpstreamRouteInfo]


class RouteCallCounts(BaseModel):
    calls: int = Field(description="Answered calls in the range.")
    kept: int = Field(description="Of those, calls that kept their input and answer.")
    first: datetime | None
    last: datetime | None


class RouteCallsSource(BaseModel):
    route_id: int
    since: datetime | None = Field(default=None, description="The first call to include; unset for the first one.")
    until: datetime | None = Field(default=None, description="Calls before this moment; unset for now.")
    name: str | None = Field(default=None, max_length=120)
    keep_answers: bool = Field(
        default=True,
        description="False copies only the inputs and leaves the output column empty, so the provider's answers "
        "are never stored; a labelling run with a reference model of your choice answers them again.",
    )


def keys_of(session: Session, route: UpstreamRoute) -> int:
    query = select(func.count(KeyScope.id)).where(KeyScope.upstream_route_id == route.id)
    return int(session.scalar(query) or 0)


def route_info(session: Session, route: UpstreamRoute) -> UpstreamRouteInfo:
    policy = load_policy(session)
    reference = route.reference_model
    provider = cast(Provider, reference.provider) if reference is not None else None
    return UpstreamRouteInfo(
        id=route.id,
        name=route.name,
        reference_model_id=route.reference_model_id,
        reference=reference.name if reference is not None else None,
        provider=provider,
        provider_label=PROVIDER_LABELS.get(provider) if provider is not None else None,
        provider_model=reference.model if reference is not None else None,
        base_url=reference.base_url if reference is not None else None,
        inside_network=reference.inside_network if reference is not None else False,
        request_bodies=policy.keeps_bodies(route.request_bodies),
        request_bodies_chosen=route.request_bodies,
        request_bodies_locked=bool(policy["request_bodies_locked"]),
        problem=route_problem(session, route),
        terms_warning=terms_warning(reference.provider, reference.model) if reference is not None else None,
        calls=calls_of(session, route),
        keys=keys_of(session, route),
        created_by=route.created_by,
        created_at=route.created_at,
        updated_at=route.updated_at,
    )


@router.get("/upstream-routes", dependencies=[Depends(builder)], summary="List upstream routes")
def read_routes(session: SessionDep) -> UpstreamRoutes:
    found = refusal(session)
    policy = load_policy(session)
    routes = [route_info(session, route) for route in list_routes(session)]
    return UpstreamRoutes(
        allowed=found is None,
        refusal=found,
        request_bodies_default=bool(policy["request_bodies"]),
        request_bodies_locked=bool(policy["request_bodies_locked"]),
        routes=routes,
    )


@router.post("/upstream-routes", status_code=201, dependencies=[Depends(admin)], summary="Add an upstream route")
def add_route(body: UpstreamRouteBody, session: SessionDep) -> UpstreamRouteInfo:
    route = create_route(session, body.name, body.reference_model_id, body.request_bodies, current_actor())
    session.commit()
    return route_info(session, route)


@router.put("/upstream-routes/{route_id}", dependencies=[Depends(admin)], summary="Change an upstream route")
def change_route(route_id: int, body: UpstreamRouteBody, session: SessionDep) -> UpstreamRouteInfo:
    route = get_route(session, route_id)
    kept = route.request_bodies if body.request_bodies is None else body.request_bodies
    update_route(session, route, body.name, body.reference_model_id, kept, current_actor())
    session.commit()
    return route_info(session, route)


@router.delete(
    "/upstream-routes/{route_id}", status_code=204, dependencies=[Depends(admin)], summary="Delete an upstream route"
)
def remove_route(route_id: int, session: SessionDep) -> None:
    delete_route(session, get_route(session, route_id), current_actor())
    session.commit()


@router.get(
    "/upstream-routes/{route_id}/calls",
    dependencies=[Depends(builder)],
    summary="Count an upstream route's logged calls",
    description="How many answered calls fall in the range, and how many kept their input and answer.",
)
def route_calls(
    route_id: int, session: SessionDep, since: datetime | None = None, until: datetime | None = None
) -> RouteCallCounts:
    found = count_calls(session, get_route(session, route_id), CallRange(since, until).checked())
    return RouteCallCounts(calls=found.calls, kept=found.kept, first=found.first, last=found.last)


@router.post(
    "/sources/upstream-route",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Add an upstream route's calls as a source",
    description=(
        "Copies the kept inputs and answers of the route's calls in the range into a JSON Lines source with "
        "input, output, at and response_id columns. With keep_answers false, output is left empty for a labelling "
        "run to fill."
    ),
)
def add_calls_source(
    body: RouteCallsSource, response: Response, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceAdded:
    span = CallRange(body.since, body.until)
    added = add_route_calls(session, store, body.route_id, span, body.name, body.keep_answers)
    return added_source(session, settings, store, added, response)
