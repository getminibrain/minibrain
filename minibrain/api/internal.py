import hmac
import time
from collections.abc import Iterator
from datetime import datetime
from functools import partial
from typing import Annotated, Any, Literal

import anyio
import pydantic
from anyio import to_thread
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from minibrain.api.bases import BaseWeights, LiveBases, live
from minibrain.api.bases import base_file as file_of
from minibrain.api.bases import base_weights as weights_of
from minibrain.api.deps import LocalNodeDep, MetricsDep, QueueDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.internal_gateway import EngineAddress, placed_here, reached_from_elsewhere
from minibrain.api.machine_release import refuse_other_release, reported_release, same_release
from minibrain.api.problems import shared_warning
from minibrain.api.uploads import store_body
from minibrain.artifacts import ArtifactError, Packing, is_artifact_id, plain_name
from minibrain.auth.engine_tokens import engine_token
from minibrain.auth.join_requests import credential_caller
from minibrain.auth.join_tokens import (
    INVALID_WORKER,
    LOCAL_KEY_FILE,
    WORKER,
    Caller,
    address_of,
    admit,
    bearer,
    own_engine,
    refuse,
)
from minibrain.connections.s3 import job_env
from minibrain.connections.spec import ConnectionProblem
from minibrain.connections.store import get_connection, resolve
from minibrain.gateway.config import local_engines
from minibrain.jobs.queue import EventIn, SqlJobQueue, WorkerInfo
from minibrain.lifecycle import STOPPING
from minibrain.models.bucket import WEIGHTS, stored_files, writes_bucket
from minibrain.models.engine_waits import WaitReason
from minibrain.models.gpus import Grant, slot_model
from minibrain.models.hardware import LOCAL_POOL, NodeReport
from minibrain.models.machine_metrics import MachineSample, MetricsHistory
from minibrain.models.on_demand import latest_load_ask
from minibrain.models.placement import desired_engines
from minibrain.models.registry import check_job
from minibrain.models.trials import GIVES_WAY, trial_keys
from minibrain.policy import PolicyError
from minibrain.policy import load as load_policy
from minibrain.references.claims import claim_env
from minibrain.references.store import ReferenceProblem
from minibrain.registry.compute import DRAINING, node_id, record_node
from minibrain.registry.engine_failures import reason_of, record_failure
from minibrain.registry.files import register
from minibrain.registry.models import ACTIVE_JOB_STATUSES, Artifact, BaseModel, Job, JobKind, JobStatus, Worker
from minibrain.registry.service import ConflictError, NotFoundError
from minibrain.releases import VERSION_HEADER
from minibrain.serve.engine_output import LOG_LIMIT, TAIL_LINES, UNKNOWN_ENGINE, FailureReport
from minibrain.settings import Settings
from minibrain.worker import COORDINATOR_KINDS, LEASE_HEADER

CLAIM_POLL_SECONDS = 0.5
MAX_CHECK_IN_WAIT_SECONDS = 30.0
MAX_ENGINES = 256
MAX_GPUS = 64


def worker_caller(request: Request, session: SessionDep, authorization: Annotated[str, Header()] = "") -> Caller:
    token = bearer(authorization)
    if token and hmac.compare_digest(token.encode(), request.app.state.settings.secret(LOCAL_KEY_FILE).encode()):
        return Caller(LOCAL_POOL)
    found = credential_caller(session, token, address_of(request))
    if found is None:
        raise HTTPException(status_code=401, detail=INVALID_WORKER)
    return found


WorkerCaller = Annotated[Caller, Depends(worker_caller)]
NOT_LEASED = "a worker gets only what the jobs it holds need"
NOT_UPLOADING = "a worker uploads only for a job it holds, with that job's lease"
LOG_KIND = "log"
PRODUCES: dict[str, frozenset[str]] = {
    JobKind.TRAIN: frozenset({"adapter", "trained_weights"}),
    JobKind.EXPORT: frozenset({"export"}),
}


def strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def leased_job(session: Session, pool: str, lease: str) -> Job | None:
    running = select(Job).where(Job.status == JobStatus.RUNNING, Job.lease_token == lease)
    job = session.scalar(running) if lease else None
    owner = session.get(Worker, job.lease_owner) if job is not None and job.lease_owner else None
    return job if job is not None and owner is not None and owner.pool == pool else None


def leased_needs(session: Session, pool: str, lease: str) -> set[str]:
    job = leased_job(session, pool, lease)
    return set(strings(job.params)) if job is not None else set()


def produced(kind: str) -> frozenset[str]:
    return PRODUCES.get(kind, frozenset()) | {LOG_KIND}


def refuse_upload(session: Session, request: Request, caller: Caller, asked: dict[str, str], reason: str) -> None:
    detail = {"pool": caller.pool, "reason": reason, "address": address_of(request)}
    refuse(session, caller.target, detail, asked)
    raise HTTPException(status_code=403, detail=reason)


def check_upload(session: Session, request: Request, caller: Caller, kind: str, replace: bool) -> None:
    if not caller.remote:
        return
    asked = {"kind": kind}
    job = leased_job(session, caller.pool, request.headers.get(LEASE_HEADER, ""))
    if job is None:
        refuse_upload(session, request, caller, asked, NOT_UPLOADING)
    elif kind not in produced(job.kind) or replace:
        refuse_upload(session, request, caller, asked | {"job": str(job.id)}, f"job {job.id} does not produce {kind}")


def check_outputs(session: Session, caller: Caller, job_id: int, body: "CompleteBody") -> None:
    job = session.get(Job, job_id)
    if not caller.remote or job is None:
        return
    allowed = produced(job.kind) - {LOG_KIND}
    for name, artifact_id in body.outputs.items():
        found = session.get(Artifact, artifact_id)
        if found is None or found.kind not in allowed:
            raise HTTPException(status_code=403, detail=f"job {job_id} does not produce {name} {artifact_id}")
    logged = session.get(Artifact, body.log) if body.log else None
    if logged is not None and logged.kind != LOG_KIND:
        raise HTTPException(status_code=403, detail=f"{body.log} is not a log")


def needed(request: Request, session: Session, caller: Caller, wanted: str) -> None:
    if not caller.remote or wanted in leased_needs(session, caller.pool, request.headers.get(LEASE_HEADER, "")):
        return
    detail = {"pool": caller.pool, "reason": NOT_LEASED, "address": address_of(request)}
    refuse(session, caller.target, detail, {"asked": wanted})
    raise HTTPException(status_code=403, detail=f"{NOT_LEASED}; none needs {wanted}")


def needed_key(request: Request, session: SessionDep, caller: WorkerCaller, key: str) -> None:
    needed(request, session, caller, key)


def needed_model(request: Request, session: SessionDep, caller: WorkerCaller, base_model_id: str) -> None:
    needed(request, session, caller, base_model_id)


ForKey = [Depends(needed_key)]
router = APIRouter(
    prefix="/internal/worker",
    include_in_schema=False,
    dependencies=[Depends(worker_caller), Depends(same_release)],
)


class EngineGpu(pydantic.BaseModel):
    device: int = Field(ge=0)
    bytes: int = Field(ge=0)
    total_bytes: int = Field(gt=0)
    beside_bytes: int = Field(default=0, ge=0)
    devices: list[Annotated[int, Field(ge=0)]] = Field(default_factory=list, max_length=MAX_GPUS)
    gpu_class: Literal["always_on", "fixed", "on_demand"] | None = None
    context: int | None = Field(default=None, ge=1)

    def grant(self) -> Grant:
        devices = tuple(self.devices)
        return Grant(
            self.device, self.bytes, self.total_bytes, self.beside_bytes, devices, self.gpu_class, self.context
        )


class WorkerBody(pydantic.BaseModel):
    id: str
    host: str
    kinds: list[str]
    gpus: int = 1
    pool: str = LOCAL_POOL
    hardware: dict[str, Any] = Field(default_factory=dict)
    metrics: MachineSample | None = None
    engine_gpus: dict[str, EngineGpu] = Field(default_factory=dict, max_length=MAX_ENGINES)
    serves: bool = True
    zone: str | None = Field(default=None, max_length=63)
    engine_ports: int | None = Field(default=None, ge=1, le=65535)

    def info(self) -> WorkerInfo:
        return WorkerInfo(
            id=self.id,
            host=self.host,
            kinds=self.kinds,
            gpus=self.gpus,
            pool=self.pool,
            hardware=self.hardware,
            serves=self.serves,
            zone=self.zone,
        )

    def report(self) -> NodeReport:
        return NodeReport.from_dict(self.hardware | {"host": self.host})


class CheckIn(pydantic.BaseModel):
    worker: WorkerBody
    running: list[str] = Field(default=[], max_length=MAX_ENGINES)
    waiting: dict[str, WaitReason] = Field(default_factory=dict, max_length=MAX_ENGINES)
    job: bool = False
    wait: float = 0.0


class ClaimResponse(pydantic.BaseModel):
    job_id: int
    kind: str
    attempt: int
    token: str
    params: dict[str, Any]
    lease_seconds: int
    gpu: dict[str, Any] | None = None
    env: dict[str, str] = Field(default_factory=dict)
    trace_id: str | None = None


class HostedEngine(pydantic.BaseModel):
    model: str
    slot: str | None = None
    gpu: dict[str, Any] | None = None
    waiting: str | None = None


class CheckInReply(pydantic.BaseModel):
    engines: list[HostedEngine] | None
    engine_token: str | None = None
    engine_tls: bool = False
    unloaded: list[str] = []
    job: ClaimResponse | None = None


class EngineFailureBody(pydantic.BaseModel):
    id: str = Field(max_length=64)
    base_model: str
    pool: str
    host: str
    url: EngineAddress
    reason: str
    error: str
    exit_code: int | None = None
    tail: list[str] = Field(default=[], max_length=TAIL_LINES)
    log: str | None = Field(default=None, max_length=LOG_LIMIT)
    engine: str = UNKNOWN_ENGINE


class EngineFailedRequest(pydantic.BaseModel):
    worker: WorkerBody
    failure: EngineFailureBody


class TokenBody(pydantic.BaseModel):
    token: str


class HeartbeatResponse(pydantic.BaseModel):
    cancel: bool
    lease_expires_at: str
    pause: bool = False


class EventBody(pydantic.BaseModel):
    kind: Literal["event", "log"]
    message: str = ""
    data: dict[str, Any] | None = None
    level: Literal["debug", "info", "warning", "error"] = "info"
    name: str | None = None
    at: datetime | None = None


class EventsBody(TokenBody):
    events: list[EventBody] = Field(default_factory=list)


class CompleteBody(TokenBody):
    result: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, str] = Field(default_factory=dict)
    log: str | None = None


class PausedBody(TokenBody):
    log: str | None = None


class FailBody(TokenBody):
    error: str
    retryable: bool = True
    log: str | None = None
    code: str | None = None


class StoredArtifact(pydantic.BaseModel):
    id: str
    size: int


def require_artifacts(session: SessionDep, ids: list[str | None]) -> None:
    missing = [artifact for artifact in ids if artifact is not None and session.get(Artifact, artifact) is None]
    if missing:
        raise HTTPException(status_code=422, detail=f"unknown artifacts: {', '.join(missing)}")


def policy_refusal(session: SessionDep, job_id: int) -> str | None:
    session.expire_all()
    job = session.get(Job, job_id)
    if job is None:
        return None
    try:
        check_job(session, job)
    except (PolicyError, ConflictError) as error:
        return str(error)
    return None


def job_secrets(session: SessionDep, settings: Settings, job_id: int) -> dict[str, str]:
    job = session.get(Job, job_id)
    if job is not None and job.kind in (JobKind.REFERENCE, JobKind.LABEL):
        return claim_env(session, settings, job)
    connection_id = job.params.get("connection_id") if job is not None else None
    if job is None or job.kind not in (JobKind.IMPORT, JobKind.REPAIR, JobKind.SQL) or connection_id is None:
        return {}
    return job_env(resolve(session, settings, get_connection(session, int(connection_id))))


def same_moment(pool: str, host: str) -> str:
    return (
        f"another worker named {host} joined pool {pool} at the same moment; run one worker per machine, "
        "and give machines in one pool different names"
    )


def report_worker(
    session: SessionDep, metrics: MetricsDep, body: WorkerBody, rejoin: bool = False, address: str | None = None
) -> str:
    node = record_node(session, body.pool, body.host, "worker", body.hardware, rejoin, address)
    state = node.state
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=403, detail=same_moment(body.pool, body.host)) from error
    if body.metrics is not None:
        metrics.record(node_id(body.pool, body.host), body.metrics)
    return state


def admitted(session: SessionDep, request: Request, caller: Caller, body: WorkerBody) -> None:
    admit(session, caller, body.pool, body.host, WORKER, address_of(request))
    if VERSION_HEADER not in request.headers:
        refuse_other_release("worker", reported_release(body.hardware))


def report_engine_gpus(session: Session, request: Request, body: WorkerBody) -> None:
    running = {slot: found.grant() for slot, found in body.engine_gpus.items()}
    request.app.state.gpus.reported(session, node_id(body.pool, body.host), body.id, running)


def hosted(slot: str, found: Grant | str | None) -> HostedEngine:
    model = slot_model(slot)
    if isinstance(found, str):
        return HostedEngine(model=model, slot=slot, waiting=found)
    return HostedEngine(model=model, slot=slot, gpu=found.as_dict() if found is not None else None)


class Registered(pydantic.BaseModel):
    warning: str | None = None


@router.post("/register")
def register_worker(
    body: WorkerBody,
    request: Request,
    caller: WorkerCaller,
    queue: QueueDep,
    session: SessionDep,
    metrics: MetricsDep,
    local: LocalNodeDep,
) -> Registered:
    admitted(session, request, caller, body)
    report_worker(session, metrics, body, rejoin=True, address=address_of(request))
    report_engine_gpus(session, request, body)
    queue.register(body.info())
    return Registered(warning=shared_warning(session, local, node_id(body.pool, body.host)))


def checked_in(
    session: Session, request: Request, caller: Caller, queue: SqlJobQueue, metrics: MetricsHistory, worker: WorkerBody
) -> str:
    admitted(session, request, caller, worker)
    state = report_worker(session, metrics, worker, address=address_of(request))
    report_engine_gpus(session, request, worker)
    queue.register(worker.info())
    return state


def claim_once(session: Session, queue: SqlJobQueue, settings: Settings, worker: WorkerInfo) -> ClaimResponse | None:
    while (claimed := queue.claim(worker)) is not None:
        refusal = policy_refusal(session, claimed.job_id)
        if refusal is None:
            try:
                env = job_secrets(session, settings, claimed.job_id)
            except (ConnectionProblem, ReferenceProblem, PolicyError, NotFoundError) as error:
                refusal = str(error)
            else:
                return ClaimResponse(**claimed.__dict__, env=env)
        queue.fail(claimed.job_id, claimed.token, refusal, False, None)
    return None


def load_asked(sessions: sessionmaker[Session]) -> datetime | None:
    with sessions() as session:
        return latest_load_ask(session)


class LoadWatch:
    def __init__(self, sessions: sessionmaker[Session], since: datetime | None) -> None:
        self.sessions = sessions
        self.since = since

    async def asked(self) -> bool:
        found = await to_thread.run_sync(partial(load_asked, self.sessions))
        return found is not None and (self.since is None or found > self.since)


async def idle_until(deadline: float, loads: LoadWatch | None = None) -> None:
    while not STOPPING.is_set() and (left := deadline - time.monotonic()) > 0:
        await anyio.sleep(min(CLAIM_POLL_SECONDS, left))
        if loads is not None and await loads.asked():
            return


def wanted_engines(
    session: Session, request: Request, caller: Caller, settings: Settings, body: CheckIn
) -> CheckInReply:
    worker = body.worker
    if not worker.serves:
        return CheckInReply(engines=None)
    config = request.app.state.gateway_config.current()
    demand = request.app.state.demand
    demand.adopt(
        [slot_model(slot) for slot in body.running], worker.pool, set(config.placements) | set(config.unloaded)
    )
    tried = trial_keys(session, config, demand.placed(worker.pool), worker.pool)
    placements = {key: found for key, found in config.placements.items() if key not in config.problems}
    placements |= {key: {worker.pool: 1} for key in tried}
    local = local_engines(config, tried) if worker.pool == LOCAL_POOL else None
    waits = request.app.state.engine_waits
    waits.checked_in(worker.pool, worker.host, worker.engine_ports, body.running, body.waiting)
    wanted = desired_engines(session, placements, worker.pool, worker.host, worker.id, local, waits)
    live = [key for key in wanted if key not in tried]
    trials = [key for key in wanted if key in tried]
    machine = node_id(worker.pool, worker.host)
    grants = request.app.state.gpus.hosted(session, worker.report(), machine, live + trials, worker.id)
    if trials and any(isinstance(grants.get(key), str) for key in live):
        grants = request.app.state.gpus.hosted(session, worker.report(), machine, live, worker.id)
        request.app.state.gpus.give_way(machine, trials, f"{worker.host}: {GIVES_WAY}")
        trials = []
    engines = [hosted(key, grants.get(key)) for key in live + trials]
    held = {key: reason for key, reason in body.waiting.items() if key in live + trials}
    waits.reported(worker.pool, worker.host, held)
    tls = bool(load_policy(session)["engine_tls"])
    unloaded = sorted(key for key, pools in config.unloaded.items() if worker.pool in pools)
    return CheckInReply(engines=engines, engine_token=engine_token(settings, caller), engine_tls=tls, unloaded=unloaded)


def claim_in_own_session(
    sessions: sessionmaker[Session], queue: SqlJobQueue, settings: Settings, worker: WorkerInfo
) -> ClaimResponse | None:
    with sessions() as session:
        return claim_once(session, queue, settings, worker)


async def job_for(
    sessions: sessionmaker[Session],
    queue: SqlJobQueue,
    settings: Settings,
    body: CheckIn,
    state: str,
    loads: LoadWatch | None = None,
) -> ClaimResponse | None:
    deadline = time.monotonic() + max(0.0, min(body.wait, MAX_CHECK_IN_WAIT_SECONDS))
    if not body.job or state == DRAINING:
        await idle_until(deadline if body.job else 0.0, loads)
        return None
    worker = body.worker.info()
    worker.kinds = [kind for kind in worker.kinds if kind not in COORDINATOR_KINDS]
    while True:
        found = await to_thread.run_sync(partial(claim_in_own_session, sessions, queue, settings, worker))
        if found is not None or STOPPING.is_set() or time.monotonic() >= deadline:
            return found
        await anyio.sleep(CLAIM_POLL_SECONDS)
        if loads is not None and await loads.asked():
            return None


@router.post("/check-in")
async def check_in(
    body: CheckIn,
    request: Request,
    caller: WorkerCaller,
    queue: QueueDep,
    session: SessionDep,
    settings: SettingsDep,
    metrics: MetricsDep,
) -> CheckInReply:
    state = await to_thread.run_sync(partial(checked_in, session, request, caller, queue, metrics, body.worker))
    since = await to_thread.run_sync(partial(latest_load_ask, session))
    reply = await to_thread.run_sync(partial(wanted_engines, session, request, caller, settings, body))
    session.close()
    sessions = request.app.state.sessions
    loads = LoadWatch(sessions, since) if body.worker.serves else None
    reply.job = await job_for(sessions, queue, settings, body, state, loads)
    return reply


@router.post("/engines/failed", status_code=204)
def engine_failed(
    body: EngineFailedRequest, request: Request, caller: WorkerCaller, session: SessionDep, store: StoreDep
) -> None:
    admitted(session, request, caller, body.worker)
    failure = body.failure
    if (failure.pool, failure.host) != (body.worker.pool, body.worker.host):
        raise HTTPException(status_code=403, detail="a worker reports only the engines on its own machine")
    own_engine(session, caller, failure.id, node_id(caller.pool, failure.host), address_of(request))
    if caller.remote:
        placed_here(request, session, caller, failure.base_model)
        reached_from_elsewhere(caller, failure.url)
    report = FailureReport(
        id=failure.id,
        base_model=failure.base_model,
        pool=failure.pool,
        host=failure.host,
        url=failure.url,
        reason=reason_of(failure.reason),
        error=failure.error,
        exit_code=failure.exit_code,
        tail=failure.tail,
        log=failure.log,
        engine=failure.engine,
    )
    record_failure(session, store, report)
    session.commit()


@router.post("/jobs/{job_id}/heartbeat")
def heartbeat(job_id: int, body: TokenBody, queue: QueueDep) -> HeartbeatResponse:
    beat = queue.heartbeat(job_id, body.token)
    return HeartbeatResponse(cancel=beat.cancel, lease_expires_at=beat.lease_expires_at.isoformat(), pause=beat.pause)


@router.post("/jobs/{job_id}/events", status_code=204)
def events(job_id: int, body: EventsBody, queue: QueueDep) -> None:
    queue.record(
        job_id,
        body.token,
        [EventIn(e.kind, e.message, e.data, e.level, e.name, e.at) for e in body.events],
    )


@router.post("/jobs/{job_id}/complete", status_code=204)
def complete(job_id: int, body: CompleteBody, queue: QueueDep, session: SessionDep, caller: WorkerCaller) -> None:
    require_artifacts(session, [*body.outputs.values(), body.log])
    check_outputs(session, caller, job_id, body)
    queue.complete(job_id, body.token, body.result, body.outputs, body.log)


@router.post("/jobs/{job_id}/fail", status_code=204)
def fail(job_id: int, body: FailBody, queue: QueueDep, session: SessionDep) -> None:
    require_artifacts(session, [body.log])
    queue.fail(job_id, body.token, body.error, body.retryable, body.log, body.code)


@router.post("/jobs/{job_id}/paused", status_code=204)
def paused(job_id: int, body: PausedBody, queue: QueueDep, session: SessionDep) -> None:
    require_artifacts(session, [body.log])
    queue.paused(job_id, body.token, body.log)


@router.post("/jobs/{job_id}/interrupted", status_code=204)
def interrupted(job_id: int, body: TokenBody, queue: QueueDep) -> None:
    queue.interrupted(job_id, body.token)


@router.put("/artifacts/{artifact_id}")
async def upload_artifact(
    artifact_id: str,
    request: Request,
    session: SessionDep,
    store: StoreDep,
    x_artifact_kind: Annotated[str, Header()],
    x_artifact_packing: Annotated[str, Header()],
    x_artifact_name: Annotated[str, Header()],
    caller: WorkerCaller,
    x_artifact_replace: Annotated[str, Header()] = "",
) -> StoredArtifact:
    if x_artifact_packing not in (Packing.FILE, Packing.TAR) or not is_artifact_id(artifact_id):
        raise HTTPException(status_code=422, detail="bad artifact id or packing")
    if not plain_name(x_artifact_name):
        raise HTTPException(status_code=422, detail="an artifact's name is a plain file name, without folders")
    await run_in_threadpool(check_upload, session, request, caller, x_artifact_kind, x_artifact_replace == "1")
    if x_artifact_kind == WEIGHTS and not writes_bucket(store):
        raise HTTPException(status_code=422, detail="Storage is no longer a bucket; start the transfer again")
    await run_in_threadpool(session.close)
    try:
        stored = await store_body(store, request, artifact_id, replace=x_artifact_replace == "1")
    except ArtifactError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    def recorded() -> None:
        register(session, stored.id, x_artifact_kind, x_artifact_packing, x_artifact_name, stored.size)
        session.commit()

    await run_in_threadpool(recorded)
    return StoredArtifact(id=stored.id, size=stored.size)


@router.get("/artifacts/{artifact_id}")
def download_artifact(
    artifact_id: str, request: Request, session: SessionDep, caller: WorkerCaller, store: StoreDep
) -> StreamingResponse:
    if not is_artifact_id(artifact_id):
        raise HTTPException(status_code=404, detail=f"artifact {artifact_id} not found")
    needed(request, session, caller, artifact_id)
    if not store.has(artifact_id):
        raise HTTPException(status_code=404, detail=f"artifact {artifact_id} not found")
    return StreamingResponse(store.chunks(artifact_id), media_type="application/octet-stream")


class Leftovers(pydantic.BaseModel):
    jobs: list[int] = Field(default_factory=list, max_length=10_000)
    artifacts: list[str] = Field(default_factory=list, max_length=10_000)


def active_jobs(session: Session, pool: str) -> list[Job]:
    active = Job.status.in_(ACTIVE_JOB_STATUSES)
    return list(session.scalars(select(Job).where(active, or_(Job.pool.is_(None), Job.pool == pool))))


def kept_for(session: Session, pool: str, jobs: list[int], artifacts: list[str]) -> Leftovers:
    active = active_jobs(session, pool)
    needs = {value for job in active for value in strings(job.params)}
    running = sorted(job.id for job in active if job.id in set(jobs))
    return Leftovers(jobs=running, artifacts=sorted(set(artifacts) & needs))


@router.post("/kept")
def kept(body: Leftovers, session: SessionDep, caller: WorkerCaller) -> Leftovers:
    return kept_for(session, caller.pool, body.jobs, body.artifacts)


class StoredFiles(pydantic.BaseModel):
    files: list[dict[str, Any]]


@router.get("/bases/{base_model_id}/stored", dependencies=[Depends(needed_model)])
def stored(base_model_id: str, session: SessionDep, store: StoreDep) -> StoredFiles:
    model = session.get(BaseModel, base_model_id)
    if model is None:
        raise HTTPException(status_code=404, detail=f"model {base_model_id} not found")
    return StoredFiles(files=stored_files(session, store, model))


@router.get("/bases")
def bases(session: SessionDep) -> LiveBases:
    return live(session)


@router.get("/bases/{key}", dependencies=ForKey)
def base_weights(
    key: str, session: SessionDep, settings: SettingsDep, store: StoreDep, response: Response
) -> BaseWeights:
    return weights_of(session, settings, store, key, response)


@router.get("/bases/{key}/files/{path:path}", dependencies=ForKey)
def base_file(key: str, path: str, session: SessionDep, settings: SettingsDep) -> FileResponse:
    return file_of(session, settings, key, path)
