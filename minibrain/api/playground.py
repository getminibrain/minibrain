from dataclasses import replace
from functools import partial
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import builder, viewer
from minibrain.api.deps import SessionDep, SettingsDep, standings
from minibrain.api.key_reach import model_reach, not_covered
from minibrain.api.safety import guards
from minibrain.api.schemas import GuardInfo
from minibrain.auth.identity import current_actor, current_person
from minibrain.auth.key_access import current_key
from minibrain.auth.roles import Role
from minibrain.base_models import BaseModelSpec
from minibrain.gateway.capacity import Answer, Generations
from minibrain.gateway.chat import (
    ChatPlan,
    answer,
    chat_events,
    checked_base,
    plan,
    response_body,
    response_id,
    route_contract,
    safety_of,
    served_model,
    sse,
    with_grounding,
)
from minibrain.gateway.config import GatewayConfig, Route, base_route_for, being_undeployed
from minibrain.gateway.grounding import ground, key_access
from minibrain.gateway.safety import Verdict
from minibrain.gateway.schema import CHAT_RESPONSES, ChatCompletionRequest
from minibrain.ml.completion import Completion
from minibrain.models.registry import base_config, base_publisher, require_usable, spec_for
from minibrain.models.safety import install_safety
from minibrain.models.trials import IDLE_MINUTES, Standing, Standings, State, WaitingFor
from minibrain.models.usage import touch
from minibrain.policy import load as load_policy
from minibrain.registry.models import AuditEvent, BaseModelStatus, CatalogModel, Model, PlaygroundPreset, User, now
from minibrain.registry.models import BaseModel as BaseRow
from minibrain.registry.playground_sessions import not_kept
from minibrain.registry.service import ConflictError, NotFoundError, no_model
from minibrain.retrieval.embedders import is_embedder
from minibrain.retrieval.search import EVERYTHING, Access
from minibrain.serve.backend import AdapterRef
from minibrain.serve.dialects import detect_guard, reasoning_choices
from minibrain.settings import Settings
from minibrain.tasks.contracts import JSON, Contract

router = APIRouter(prefix="/api/playground")

ContractKind = Literal["text", "labels", "json"]
CHAT_HELP = (
    "The Playground's chat: the same body, answer and stream as POST /v1/chat/completions, with the signed-in "
    "person instead of an API key. It also reaches installed bases that are not deployed. A model with an index "
    "searches the documents the person's groups may see, every document for an admin. Calls are not request "
    "logs; a safety block is audited with the person as actor."
)


STANDING_HELP = (
    "Where the model's engine stands: ready, loading (starting or fetching weights), waiting (for a free GPU or a "
    "machine), loads (starts in pool with the first message) or unavailable (reason says why)."
)


class TargetStanding(BaseModel):
    state: State = Field(description=STANDING_HELP)
    pool: str | None = Field(description="The pool it runs, loads or waits in.")
    reason: str | None = Field(description="Why it waits or cannot load.")
    waiting_for: WaitingFor | None
    fetching: bool = Field(description="Its engine is fetching weights.")
    kept: bool = Field(description="A live model keeps its engine running; otherwise it unloads once idle.")
    size_bytes: int | None = Field(description="Its weights, for a model that loads with the first message.")
    idle_minutes: int = Field(description="How long an engine nobody keeps runs without requests.")


class PlaygroundTarget(BaseModel):
    name: str = Field(description="What to send as model.")
    kind: Literal["custom", "base"]
    key: str = Field(description="The custom model's slug or the base model's key.")
    model_name: str
    publisher: str | None = Field(description="Who published the base, for its logo; none for custom models.")
    version: int | None
    live: bool = Field(description="The name follows the live version.")
    deployed: bool
    base: str
    contract: ContractKind
    labels: list[str]
    tools: str | None = Field(description="The tool-call format, when the base has one.")
    reasoning: str | None = Field(description="toggle, toggle-open, effort or always, when the base reasons.")
    reasoning_choices: list[str]
    context_tokens: int | None
    safety: str | None = Field(description="The safety model that always checks this target.")
    safety_answers: bool
    chats_saved: bool = Field(description="Chats with it are saved to the person's Recent list.")
    chats_note: str | None = Field(description="Why chats with it are not saved, in one line.")
    standing: TargetStanding


class PlaygroundModels(BaseModel):
    targets: list[PlaygroundTarget]
    guards: list[GuardInfo]


class SavedPresetBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    settings: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False


class SavedPresetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    settings: dict[str, Any] | None = None
    is_default: bool | None = None


class SavedPresetInfo(BaseModel):
    id: int
    name: str
    settings: dict[str, Any]
    is_default: bool


class BaseFacts(BaseModel):
    name: str
    spec: dict[str, Any]
    context: int | None
    publisher: str | None = None


def contract_kind(contract: Contract | None) -> tuple[ContractKind, list[str]]:
    if contract is None or contract.kind != JSON:
        return "text", []
    labels = contract.labels
    return ("labels", list(labels)) if labels is not None else ("json", [])


def context_of(session: Session, settings: Settings, base: BaseRow) -> int | None:
    catalogue = session.get(CatalogModel, base.catalog_id) if base.catalog_id else None
    if catalogue is not None and catalogue.context_tokens:
        return catalogue.context_tokens
    value = (base_config(settings, base) or {}).get("max_position_embeddings")
    return value if isinstance(value, int) else None


def standing_of(found: Standing) -> TargetStanding:
    return TargetStanding(
        state=found.state,
        pool=found.pool,
        reason=found.reason,
        waiting_for=found.waiting_for,
        fetching=found.fetching,
        kept=found.kept,
        size_bytes=found.size_bytes,
        idle_minutes=IDLE_MINUTES,
    )


def target(
    name: str,
    kind: Literal["custom", "base"],
    key: str,
    model_name: str,
    facts: BaseFacts,
    route: Route,
    chats_note: str | None,
    standing: Standing,
) -> PlaygroundTarget:
    spec = BaseModelSpec.from_dict(facts.spec)
    contract, labels = contract_kind(route_contract(route))
    safety = route.safety or {}
    return PlaygroundTarget(
        name=name,
        kind=kind,
        key=key,
        model_name=model_name,
        publisher=facts.publisher if kind == "base" else None,
        version=route.version,
        live=kind == "custom" and "@" not in name,
        deployed="@" not in name,
        base=route.base_model,
        contract=contract,
        labels=labels,
        tools=spec.tools,
        reasoning=spec.reasoning,
        reasoning_choices=list(reasoning_choices(spec.reasoning)),
        context_tokens=facts.context,
        safety=safety.get("model"),
        safety_answers=bool(safety.get("answers")),
        chats_saved=chats_note is None,
        chats_note=chats_note,
        standing=standing_of(standing),
    )


def playground_models(
    session: Session, settings: Settings, config: GatewayConfig, standings: Standings
) -> PlaygroundModels:
    models = {model.slug: model for model in session.scalars(select(Model))}
    policy = load_policy(session)
    available = select(BaseRow).where(BaseRow.status == BaseModelStatus.AVAILABLE).order_by(BaseRow.name)
    facts: dict[str, BaseFacts] = {}
    for base in session.scalars(available):
        context = context_of(session, settings, base)
        spec = spec_for(settings, base).as_dict()
        facts[base.id] = BaseFacts(name=base.name, spec=spec, context=context, publisher=base_publisher(base))
    served = {key: BaseFacts(name=key, spec=spec, context=None) for key, spec in config.bases.items()}
    known = served | facts
    custom = [
        target(
            name,
            "custom",
            route.slug,
            models[route.slug].name if route.slug in models else route.slug,
            known[route.base_model],
            route,
            not_kept(policy, models.get(route.slug)),
            standings.of(route.base_model, route.pool),
        )
        for name, route in sorted(config.routes.items())
        if route.model_id is not None and route.base_model in known
    ]
    install = install_safety(session).as_route()
    bases_note = not_kept(policy, None)
    bases = [
        target(
            key,
            "base",
            key,
            found.name,
            found,
            replace(base_route_for(key), safety=install),
            bases_note,
            standings.of(key, deployed_pool(config, key)),
        )
        for key, found in facts.items()
        if not BaseModelSpec.from_dict(found.spec).guard and not is_embedder(found.spec.get("repo"))
    ]
    deployed = {key for key, route in config.routes.items() if route.model_id is None}
    bases = [found.model_copy(update={"deployed": found.key in deployed}) for found in bases]
    return PlaygroundModels(targets=custom + bases, guards=guards(session))


def deployed_pool(config: GatewayConfig, key: str) -> str | None:
    route = config.routes.get(key)
    return route.pool if route is not None and route.model_id is None else None


@router.get("/models", dependencies=[Depends(viewer)], summary="List models the Playground can call")
def list_targets(request: Request, session: SessionDep, settings: SettingsDep) -> PlaygroundModels:
    found = standings(request, session)
    return playground_models(session, settings, found.config, found)


@router.get(
    "/status",
    dependencies=[Depends(viewer)],
    summary="Where a Playground model's engine stands",
    description="For the Playground to poll while a message waits: the engine's state, its pool and why it waits. "
    "It never starts an engine; sending a message does.",
)
def model_status(model: str, request: Request, session: SessionDep) -> TargetStanding:
    found = standings(request, session)
    route = found.config.routes.get(model)
    if route is not None:
        return standing_of(found.of(route.base_model, route.pool))
    row = session.get(BaseRow, model)
    if row is None or row.status != BaseModelStatus.AVAILABLE:
        raise HTTPException(status_code=404, detail=str(no_model(session, model)))
    return standing_of(found.of(model))


class UnloadBody(BaseModel):
    model: str = Field(max_length=200)


@router.post(
    "/unload",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Unload a model loaded for trying",
    description="Stops the engine the Playground loaded for this model at the worker's next check-in, without waiting "
    "for it to sit idle. A deployed model is refused: undeploy it from its model page.",
)
def unload(body: UnloadBody, request: Request, session: SessionDep) -> None:
    config = request.app.state.gateway_config.current()
    route = config.routes.get(body.model)
    key = route.base_model if route is not None else body.model
    if key in config.placements:
        raise HTTPException(status_code=409, detail=f"{body.model} is deployed; undeploy it from its model page")
    if not request.app.state.demand.forget(key):
        raise HTTPException(status_code=404, detail=f"{body.model} is not loaded for trying")
    session.add(AuditEvent(actor=current_actor(), action="playground.unload", target=key, detail={"model": body.model}))
    session.commit()


def playground_route(
    session: Session, settings: Settings, config: GatewayConfig, name: str
) -> tuple[Route, BaseModelSpec, AdapterRef | None]:
    route = config.routes.get(name)
    if route is not None:
        base, adapter = checked_base(config, route)
        return route, base, adapter
    slug = name.partition("@")[0]
    if slug in config.stopping:
        raise HTTPException(status_code=409, detail=being_undeployed(slug))
    row = session.get(BaseRow, name)
    hidden = row is None or detect_guard(row.repo, row.name) or is_embedder(row.repo)
    if row is None or hidden or row.status != BaseModelStatus.AVAILABLE:
        raise HTTPException(status_code=404, detail=str(no_model(session, name)))
    try:
        require_usable(session, settings, name)
    except (ConflictError, NotFoundError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    chosen = replace(base_route_for(name), safety=install_safety(session).as_route())
    return chosen, spec_for(settings, row), None


def person_access(session: Session) -> Access:
    person = current_person()
    if person is not None and person.role == Role.ADMIN:
        return EVERYTHING
    user = session.get(User, person.id) if person is not None else None
    return Access(labels=frozenset(user.groups if user is not None else ()))


def audit_block(request: Request, actor: str, route: Route, identifier: str, verdict: Verdict | None) -> None:
    if verdict is None or verdict.safe:
        return
    detail = {
        "safety_model": verdict.model,
        "stage": verdict.stage,
        "categories": list(verdict.categories),
        "response_id": identifier,
        "playground": True,
    }
    with request.app.state.sessions() as session:
        session.add(AuditEvent(actor=actor, action="safety.block", target=served_model(route), detail=detail))
        session.commit()


@router.post(
    "/chat/completions",
    dependencies=[Depends(viewer)],
    response_model=None,
    summary="Chat in the Playground",
    description=CHAT_HELP,
    responses=CHAT_RESPONSES,
)
async def playground_chat(body: ChatCompletionRequest, request: Request) -> dict[str, Any] | StreamingResponse:
    playground: Generations = request.app.state.playground
    slot = playground.admit()
    return await playground.answer(slot, partial(played, body, request))


def planned_chat(session: Session, body: ChatCompletionRequest, request: Request) -> tuple[Route, ChatPlan]:
    config: GatewayConfig = request.app.state.gateway_config.current()
    key = current_key()
    if key is not None and model_reach(session, key, body.model.partition("@")[0], False).refused is not None:
        raise HTTPException(status_code=403, detail=not_covered(body.model))
    route, base, adapter = playground_route(session, request.app.state.settings, config, body.model)
    if key is not None and not key.grant.covers(route):
        raise HTTPException(status_code=403, detail=not_covered(body.model))
    chat = plan(body, route, base, adapter, safety_of(body, route, config))
    reader = key_access(key.grant) if key is not None else person_access(session)
    access = reader.narrowed(body.retrieval.groups if body.retrieval else None)
    chat = with_grounding(chat, ground(request.app.state.retriever, route, chat.conversation, access))
    touch(session, route.base_model)
    session.commit()
    return route, chat


def played(body: ChatCompletionRequest, request: Request) -> Answer:
    with request.app.state.sessions() as session:
        route, chat = planned_chat(session, body, request)
    actor = current_actor()
    identifier = response_id()
    backend = request.app.state.backend

    def finished(_completion: Completion | None, _error: BaseException | None) -> None:
        audit_block(request, actor, route, identifier, chat.verdict)

    if body.stream:
        events = chat_events(backend, chat)
        return sse(identifier, body.model, next(events), events, True, finished, chat.grounding)
    completion = answer(backend, chat)
    finished(completion, None)
    return response_body(identifier, body.model, completion, chat.verdict, chat.grounding)


def owner_id() -> int:
    person = current_person()
    if person is None:
        raise HTTPException(status_code=401, detail="sign in first")
    return person.id


def preset_info(preset: PlaygroundPreset) -> SavedPresetInfo:
    return SavedPresetInfo(id=preset.id, name=preset.name, settings=dict(preset.settings), is_default=preset.is_default)


def own_presets(session: Session, user_id: int) -> list[PlaygroundPreset]:
    query = select(PlaygroundPreset).where(PlaygroundPreset.user_id == user_id).order_by(PlaygroundPreset.name)
    return list(session.scalars(query))


def own_preset(session: Session, preset_id: int) -> PlaygroundPreset:
    preset = session.get(PlaygroundPreset, preset_id)
    if preset is None or preset.user_id != owner_id():
        raise HTTPException(status_code=404, detail="no such preset")
    return preset


def name_free(session: Session, user_id: int, name: str, keep: int | None = None) -> None:
    for preset in own_presets(session, user_id):
        if preset.name.casefold() == name.casefold() and preset.id != keep:
            raise ConflictError(f"you already have a preset named {name}")


def make_default(session: Session, chosen: PlaygroundPreset) -> None:
    for preset in own_presets(session, chosen.user_id):
        preset.is_default = preset.id == chosen.id


@router.get("/presets", dependencies=[Depends(viewer)], summary="List Playground presets")
def list_presets(session: SessionDep) -> list[SavedPresetInfo]:
    return [preset_info(preset) for preset in own_presets(session, owner_id())]


@router.post("/presets", status_code=201, dependencies=[Depends(viewer)], summary="Save a Playground preset")
def create_preset(body: SavedPresetBody, session: SessionDep) -> SavedPresetInfo:
    user_id = owner_id()
    name = body.name.strip()
    name_free(session, user_id, name)
    preset = PlaygroundPreset(user_id=user_id, name=name, settings=body.settings, is_default=False)
    session.add(preset)
    session.flush()
    if body.is_default:
        make_default(session, preset)
    session.commit()
    return preset_info(preset)


@router.put("/presets/{preset_id}", dependencies=[Depends(viewer)], summary="Change a Playground preset")
def update_preset(preset_id: int, body: SavedPresetUpdate, session: SessionDep) -> SavedPresetInfo:
    preset = own_preset(session, preset_id)
    if body.name is not None:
        name_free(session, preset.user_id, body.name.strip(), keep=preset.id)
        preset.name = body.name.strip()
    if body.settings is not None:
        preset.settings = body.settings
    if body.is_default is True:
        make_default(session, preset)
    elif body.is_default is False:
        preset.is_default = False
    preset.updated_at = now()
    session.commit()
    return preset_info(preset)


@router.delete(
    "/presets/{preset_id}", status_code=204, dependencies=[Depends(viewer)], summary="Delete a Playground preset"
)
def delete_preset(preset_id: int, session: SessionDep) -> None:
    session.delete(own_preset(session, preset_id))
    session.commit()
