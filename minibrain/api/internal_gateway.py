import hmac
import time
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from minibrain.api.bases import BaseWeights, LiveBases, live
from minibrain.api.bases import base_file as file_of
from minibrain.api.bases import base_weights as weights_of
from minibrain.api.deps import MetricsDep, SessionDep, SettingsDep, StoreDep, standings
from minibrain.api.machine_release import same_release
from minibrain.artifacts import is_artifact_id
from minibrain.auth.engine_calls import call_token
from minibrain.auth.engine_certificates import GATEWAY_SOURCE, CertificateAsk, CertificateProblem, issue
from minibrain.auth.engine_tokens import engine_caller as derived_caller
from minibrain.auth.join_requests import credential_caller
from minibrain.auth.join_tokens import (
    ENGINE,
    INVALID_GATEWAY,
    Caller,
    address_of,
    admit,
    bearer,
    own_engine,
    refuse,
)
from minibrain.data.feedback import Submission, record
from minibrain.gateway.config import LocalConfig
from minibrain.gateway.logs import CHAT_KIND, LogEntry, database_sink
from minibrain.models.deployments import engine_key, serving_pool
from minibrain.models.engine_waits import PORTS
from minibrain.models.hardware import LOCAL_POOL
from minibrain.models.health import record_load_failure, record_loaded
from minibrain.models.machine_metrics import MachineSample
from minibrain.models.on_demand import became_ready, gpu_holder, load, making_room
from minibrain.models.trial_placements import placed_in
from minibrain.models.trials import GPU, MACHINE, UNAVAILABLE
from minibrain.models.usage import touch
from minibrain.policy import load as load_policy
from minibrain.registry.compute import (
    EngineReport,
    GatewayReport,
    live_engines,
    node_id,
    record_engine,
    record_gateway,
)
from minibrain.registry.engine_failures import FAILED, clear_failure, label_of, note_failure, reason_of, take_restart
from minibrain.registry.files import ArtifactKind
from minibrain.registry.models import Artifact, Version
from minibrain.retrieval.service import Plan, access_of, hit_dict
from minibrain.serve.engine_output import LOG_LIMIT, TAIL_LINES
from minibrain.serve.tls import address_problem, stays_plain

MAX_WAIT_SECONDS = 30.0
ENGINE_EXTRAS = {"error", "code", "metrics", "tail", "log"}


NOT_SERVED = "an engine token gets only the adapters of models served in pool"
NOT_PLACED = "an engine token gets only the weights of models placed in pool"
ENGINE_ONLY = "an engine token reaches only what engines need: announcing themselves, base weights and adapters"


def engine_caller(request: Request, session: SessionDep, authorization: Annotated[str, Header()] = "") -> Caller | None:
    settings = request.app.state.settings
    token = bearer(authorization)
    if token and hmac.compare_digest(token.encode(), settings.secret("gateway_token").encode()):
        return None
    joined = credential_caller(session, token, address_of(request))
    if joined is not None:
        return joined
    derived = derived_caller(session, settings, token, address_of(request)) if token else None
    if derived is None:
        raise HTTPException(status_code=401, detail=INVALID_GATEWAY)
    return derived


EngineCaller = Annotated[Caller | None, Depends(engine_caller)]


def gateway_token(caller: EngineCaller) -> None:
    if caller is not None:
        raise HTTPException(status_code=403, detail=ENGINE_ONLY)


router = APIRouter(
    prefix="/internal/gateway",
    include_in_schema=False,
    dependencies=[Depends(engine_caller), Depends(same_release)],
)
GatewayOnly = [Depends(gateway_token)]


class LogBody(BaseModel):
    at: datetime
    key_id: int | None
    model_id: int | None
    model: str
    version: int | None
    status: int
    latency_ms: float
    contract: int | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    response_id: str | None = None
    input: str | None = None
    output: str | None = None
    finish_reason: str | None = None
    safety: dict[str, Any] | None = None
    kind: str = CHAT_KIND
    trace_id: str | None = Field(default=None, max_length=32)
    upstream_route_id: int | None = None


class LogsBody(BaseModel):
    entries: list[LogBody]


class FeedbackBody(BaseModel):
    model_id: int
    origin: str
    rating: str
    response_id: str | None = None
    version: int | None = None
    key_id: int | None = None
    input: str | None = None
    output: str | None = None
    correction: str | None = None
    comment: str | None = None


class FeedbackStored(BaseModel):
    id: int


def reachable_address(url: str) -> str:
    problem = address_problem(url)
    if problem is not None:
        raise ValueError(problem)
    return url


EngineAddress = Annotated[str, StringConstraints(max_length=300), AfterValidator(reachable_address)]


class EngineBody(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    host: str
    url: EngineAddress
    base_model: str
    engine: str
    state: str
    pool: str = LOCAL_POOL
    hardware: dict[str, Any] = {}
    managed: bool = False
    error: str | None = None
    code: str | None = None
    metrics: MachineSample | None = None
    tail: list[str] = Field(default=[], max_length=TAIL_LINES)
    log: str | None = Field(default=None, max_length=LOG_LIMIT)
    in_flight: int = Field(default=0, ge=0, le=1_000_000)


class EngineRegistered(BaseModel):
    call_token: str
    tls: bool
    restart: bool = False


class CertificateBody(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    host: str = Field(max_length=253)
    pool: str = LOCAL_POOL
    url: EngineAddress
    csr: str = Field(max_length=4096)


class CertificateIssued(BaseModel):
    certificate: str | None


class GatewayBody(BaseModel):
    id: str
    host: str
    version: str
    routes: list[str] = []
    bases: list[str] = []
    address: str | None = Field(default=None, max_length=300)
    zone: str | None = Field(default=None, max_length=63)


@router.post("/engines")
def register_engine(
    body: EngineBody,
    request: Request,
    session: SessionDep,
    caller: EngineCaller,
    metrics: MetricsDep,
    settings: SettingsDep,
    store: StoreDep,
) -> EngineRegistered:
    if caller is not None:
        admit(session, caller, body.pool, body.host, ENGINE, address_of(request))
        own_engine(session, caller, body.id, node_id(caller.pool, body.host), address_of(request))
        placed_here(request, session, caller, body.base_model)
        reached_from_elsewhere(caller, body.url)
    replica = record_engine(session, EngineReport(**body.model_dump(exclude=ENGINE_EXTRAS)))
    if body.metrics is not None:
        metrics.record(node_id(body.pool, body.host), body.metrics)
    if body.state == FAILED:
        record_load_failure(session, body.base_model, body.code, body.error, body.host)
        note_failure(session, store, replica, reason_of(body.code), body.error, tail=body.tail, log=body.log)
    elif body.state == "ready":
        record_loaded(session, body.base_model)
        touch(session, body.base_model)
        clear_failure(session, store, replica)
        became_ready(session, body.base_model, body.pool)
    restart = take_restart(replica)
    session.commit()
    pool = caller.pool if caller is not None else body.pool
    tls = bool(load_policy(session)["engine_tls"])
    return EngineRegistered(call_token=call_token(settings.secret("gateway_token"), pool), tls=tls, restart=restart)


@router.post("/certificates")
def engine_certificate(
    body: CertificateBody, request: Request, session: SessionDep, caller: EngineCaller, settings: SettingsDep
) -> CertificateIssued:
    address = address_of(request)
    if caller is not None:
        admit(session, caller, body.pool, body.host, ENGINE, address)
        own_engine(session, caller, body.id, node_id(caller.pool, body.host), address)
    if not load_policy(session)["engine_tls"]:
        session.commit()
        return CertificateIssued(certificate=None)
    asked = CertificateAsk(engine_id=body.id, pool=body.pool, host=body.host, url=body.url, csr=body.csr)
    source = caller.target if caller is not None else GATEWAY_SOURCE
    try:
        issued = issue(session, settings, asked, source, address)
        session.commit()
    except CertificateProblem as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=503, detail="the coordinator was making its engine CA; ask again") from error
    return CertificateIssued(certificate=issued)


@router.post("/gateways", status_code=204, dependencies=GatewayOnly)
def report_gateway(body: GatewayBody, session: SessionDep) -> None:
    record_gateway(session, GatewayReport(kind="standalone", **body.model_dump()))
    session.commit()


@router.get("/bases")
def bases(session: SessionDep, caller: EngineCaller) -> LiveBases:
    found = live(session)
    if caller is None:
        return found
    placed = placed_in(session, caller.pool)
    return LiveBases(bases={key: value for key, value in found.bases.items() if key in placed})


def placed_here(request: Request, session: Session, caller: Caller, key: str) -> None:
    if key in placed_in(session, caller.pool):
        return
    detail = {"pool": caller.pool, "reason": NOT_PLACED, "address": address_of(request)}
    refuse(session, caller.target, detail, {"base_model": key})
    raise HTTPException(status_code=403, detail=f"{NOT_PLACED} {caller.pool}")


def reached_from_elsewhere(caller: Caller, url: str) -> None:
    if caller.pool == LOCAL_POOL or not stays_plain(url):
        return
    detail = (
        f"an engine in pool {caller.pool} is reached by gateways on other machines, never at a loopback address; "
        "start the worker with --advertise set to an address they reach"
    )
    raise HTTPException(status_code=422, detail=detail)


def placed_in_pool(key: str, request: Request, session: SessionDep, caller: EngineCaller) -> None:
    if caller is not None:
        placed_here(request, session, caller, key)


ForPool = [Depends(placed_in_pool)]


@router.get("/bases/{key}", dependencies=ForPool)
def base_weights(
    key: str, session: SessionDep, settings: SettingsDep, store: StoreDep, response: Response
) -> BaseWeights:
    return weights_of(session, settings, store, key, response)


@router.get("/bases/{key}/files/{path:path}", dependencies=ForPool)
def base_file(key: str, path: str, session: SessionDep, settings: SettingsDep) -> FileResponse:
    return file_of(session, settings, key, path)


@router.get("/config", dependencies=GatewayOnly)
async def config(request: Request, version: str = "", wait: float = 0.0) -> Response:
    source: LocalConfig = request.app.state.gateway_config
    current = await source.wait_for_change(version, max(0.0, min(wait, MAX_WAIT_SECONDS)))
    if current.version == version:
        return Response(status_code=304, headers={"ETag": current.version})
    sent = replace(current, built_at=time.time())
    return Response(content=sent.to_json(), media_type="application/json", headers={"ETag": current.version})


@router.post("/logs", status_code=204, dependencies=GatewayOnly)
def logs(body: LogsBody, request: Request) -> None:
    entries = [LogEntry(**entry.model_dump()) for entry in body.entries]
    routes = request.app.state.gateway_config.current().routes
    for entry in entries:
        route = routes.get(entry.model)
        if route is not None:
            request.app.state.demand.ask(route.base_model)
    database_sink(request.app.state.sessions)(entries)


class DemandBody(BaseModel):
    base: str = Field(max_length=200)
    pool: str | None = Field(default=None, max_length=63)


class DemandAnswer(BaseModel):
    starts: bool
    reason: str | None = None
    waiting_for: str | None = None
    failure: str | None = None
    held_by: str | None = None


def failed_label(session: Session, key: str, pool: str) -> str | None:
    found = [item for item in live_engines(session) if (item.base_model, item.pool) == (key, pool)]
    if not found or any(item.state != FAILED for item in found):
        return None
    return label_of(found[0].reason)


def loading_answer(request: Request, session: Session, key: str, pool: str) -> DemandAnswer:
    making = making_room(session, (key, pool))
    if making is not None:
        reason = f"{key} loads once {making.holder} has the GPU it unloaded {key} for"
        return DemandAnswer(starts=True, reason=reason, waiting_for=GPU, held_by=making.held_by)
    found = standings(request, session).of(key, pool)
    if found.state == UNAVAILABLE:
        return DemandAnswer(starts=False, reason=found.reason, failure=failed_label(session, key, pool))
    if request.app.state.engine_waits.of(pool, key) is not None:
        return DemandAnswer(starts=True, waiting_for=PORTS)
    if found.waiting_for == GPU:
        return DemandAnswer(starts=True, reason=found.reason, waiting_for=GPU, held_by=gpu_holder(session, pool))
    if found.waiting_for == MACHINE:
        return DemandAnswer(starts=True, reason=found.reason, waiting_for=MACHINE)
    return DemandAnswer(starts=True)


@router.post("/demand", dependencies=GatewayOnly)
def demand(body: DemandBody, request: Request, session: SessionDep) -> DemandAnswer:
    asked = load(session, body.base, body.pool)
    if asked:
        session.commit()
        return loading_answer(request, session, body.base, serving_pool(asked[0]))
    found = standings(request, session).asked(body.base, body.pool).demanded(body.base)
    session.commit()
    return DemandAnswer(starts=found.starts, reason=found.reason)


@router.post("/feedback", status_code=201, dependencies=GatewayOnly)
def feedback(body: FeedbackBody, session: SessionDep) -> FeedbackStored:
    item = record(session, Submission(**body.model_dump()))
    session.commit()
    return FeedbackStored(id=item.id)


class RetrieveBody(BaseModel):
    plan: dict[str, Any]
    query: str
    access: dict[str, Any]


class Retrieved(BaseModel):
    hits: list[dict[str, Any]]


@router.post("/retrieve", dependencies=GatewayOnly)
def retrieve(body: RetrieveBody, request: Request) -> Retrieved:
    hits = request.app.state.retriever.search(Plan.from_dict(body.plan), body.query, access_of(body.access))
    return Retrieved(hits=[hit_dict(hit) for hit in hits])


def served_in(session: Session, pool: str, artifact_id: str) -> bool:
    found = session.get(Artifact, artifact_id)
    if found is None or found.kind not in (ArtifactKind.ADAPTER, ArtifactKind.TRAINED_WEIGHTS):
        return False
    placed = placed_in(session, pool)
    versions = session.scalars(select(Version).where(Version.adapter_artifact_id == artifact_id))
    return any(version.base_model in placed or engine_key(version.model, version) in placed for version in versions)


@router.get("/artifacts/{artifact_id}")
def artifact(
    artifact_id: str, request: Request, store: StoreDep, session: SessionDep, caller: EngineCaller
) -> StreamingResponse:
    if not is_artifact_id(artifact_id):
        raise HTTPException(status_code=404, detail=f"artifact {artifact_id} not found")
    if caller is not None and not served_in(session, caller.pool, artifact_id):
        detail = {"pool": caller.pool, "reason": NOT_SERVED, "address": address_of(request)}
        refuse(session, caller.target, detail, {"artifact": artifact_id})
        raise HTTPException(status_code=403, detail=f"{NOT_SERVED} {caller.pool}")
    if not store.has(artifact_id):
        raise HTTPException(status_code=404, detail=f"artifact {artifact_id} not found")
    return StreamingResponse(store.chunks(artifact_id), media_type="application/octet-stream")
