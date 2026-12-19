from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from minibrain import provision
from minibrain.api.access import admin, builder, viewer
from minibrain.api.audit_targets import actor_names
from minibrain.api.deps import EngineWaitsDep, GpusDep, LocalNodeDep, MetricsDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.engine_failures import EngineLog, failure_of, log_lines, tail_lines
from minibrain.api.job_facts import TRAIN_START
from minibrain.api.job_waits import job_wait
from minibrain.api.schemas import EngineFailureInfo, ServedModel
from minibrain.api.served import served_models
from minibrain.auth.engine_certificates import revoke_machine as revoke_certificates
from minibrain.auth.identity import current_actor
from minibrain.auth.join_requests import approval_events, live_approvals, revoke_machine
from minibrain.jobs.metrics import latest_data
from minibrain.models.engine_waits import EngineWaits
from minibrain.models.full_versions import base_key_of
from minibrain.models.gpu_book import AFTER, HOLDER, RESERVED, GpuBook, fresh_rows, model_gpus, reserved
from minibrain.models.gpus import GRANT_NODE, GpuClass, Grant, shared, slot_copy, slot_model
from minibrain.models.hardware import LOCAL_POOL, NodeReport, needed_bytes, usable
from minibrain.models.machine_metrics import (
    DiskSample,
    GpuSample,
    MachineSample,
    MetricsHistory,
    gpu_percent,
    largest_free,
    measured_memory,
)
from minibrain.models.on_demand import LOAD_ACTION, UNLOAD_ACTION, unloaded_places
from minibrain.models.placement import weights_of
from minibrain.models.ram import job_holder
from minibrain.models.room import Free, pool_room
from minibrain.registry.compute import (
    ACTIVE,
    GATEWAY_FRESH,
    REMOVED,
    Pool,
    PoolNode,
    known_gateways,
    node_id,
    pools,
    replica_host,
)
from minibrain.registry.engine_failures import log_text, restartable
from minibrain.registry.machines import drain, remove, undrain
from minibrain.registry.models import (
    AuditEvent,
    CatalogModel,
    EngineReplica,
    Gateway,
    Job,
    JobAttempt,
    JobKind,
    JobStatus,
    Node,
    Worker,
    now,
)
from minibrain.registry.models import BaseModel as BaseRow
from minibrain.registry.models import Model as ModelTable
from minibrain.registry.pool_settings import (
    ANY,
    DESCRIPTION_LIMIT,
    PoolSettings,
    Workload,
    all_workloads,
    clean_description,
    listed,
    save_settings,
    settings_of,
)
from minibrain.registry.prices import KEY, DevicePrices, load_prices, locked_pools, save_prices

router = APIRouter(prefix="/api/compute")

MAX_HOURLY_PRICE = 1_000_000
RECENT_PER_NODE = 5
RECENT_SCAN = 500
QUEUED_SHOWN = 10
DECISIONS_SCAN = 200
DECISIONS_SHOWN = 10
Joined = Literal["coordinator", "local", "token", "approval"]
PoolName = Annotated[str, StringConstraints(min_length=1, max_length=200)]
HourlyPrice = Annotated[float, Field(ge=0, le=MAX_HOURLY_PRICE)]


class GpuInfo(BaseModel):
    name: str
    memory_bytes: int


class GpuHolder(BaseModel):
    label: str = Field(description="The model, with its copy when it runs more than one, or the job.")
    kind: Literal["engine", "job"]
    gpu_class: GpuClass | None = Field(description="The engine's GPU class; null for a job.")
    bytes: int = Field(description="GPU memory placement gave it.")
    model: str | None = Field(default=None, description="The API name to link to, for an engine.")
    job_id: int | None = Field(default=None, description="The job, for a job.")
    job_kind: str | None = Field(default=None, description="The job's kind, for a job.")
    unloading: bool = Field(default=False, description="It is being unloaded to make room.")
    starting: bool = Field(default=False, description="Reserved, waiting for others to unload before it starts.")


class GpuUse(BaseModel):
    index: int
    name: str
    total_bytes: int
    usable_bytes: int = Field(description="What placement gives out: 90% of the GPU.")
    free_bytes: int = Field(description="Usable memory no engine or job holds.")
    holders: list[GpuHolder]


class PoolWaitLine(BaseModel):
    what: str = Field(description="The model or job that waits.")
    reason: str = Field(description="Why, in a sentence.")


class PoolDecision(BaseModel):
    at: datetime
    text: str = Field(description="An automatic decision placement made, such as unloading an on-demand model.")
    host: str | None


class NodeJob(BaseModel):
    id: int
    kind: str
    model: str | None
    model_name: str | None
    version: int | None
    progress: float
    memory_bytes: int | None = Field(default=None, description="The training plan's peak memory, once planned.")


class RecentJob(BaseModel):
    id: int
    kind: str
    model: str | None
    model_name: str | None
    version: int | None
    outcome: str = Field(description="How this machine's attempt ended: succeeded, failed, lost or cancelled.")
    finished_at: datetime


class NodeMetrics(BaseModel):
    at: datetime
    gpus: list[GpuSample]
    ram_used_bytes: int | None
    ram_total_bytes: int | None
    cpu_percent: float | None
    gpu_percent: float | None = Field(description="Mean busy share of the machine's GPUs, in percent.")
    memory_used_bytes: int | None = Field(description="Measured memory in use where models run.")
    memory_total_bytes: int | None


class MetricsPoint(BaseModel):
    at: datetime
    gpu_percent: float | None
    memory_used_bytes: int | None
    memory_total_bytes: int | None
    cpu_percent: float | None
    ram_used_bytes: int | None = None
    ram_total_bytes: int | None = None


class MachineMetricsInfo(BaseModel):
    current: NodeMetrics | None
    history: list[MetricsPoint] = Field(description="Samples of the last hour, oldest first.")


class NodeDisk(DiskSample):
    reported_at: datetime


class MachineApproval(BaseModel):
    event_id: int = Field(description="The audit event that approved it.")
    code: str = Field(description="The join request's code, the audit event's target.")
    actor: str
    actor_name: str | None
    at: datetime


class WaitingModel(BaseModel):
    base_model: str
    name: str


class NodeInfo(BaseModel):
    id: str
    host: str
    roles: list[str] = Field(
        description="What runs on it: coordinator, worker, engine, and gateway while a gateway on it checks in."
    )
    serves: bool = Field(
        default=True, description="False for a worker started with --no-serve: it runs jobs and never engines."
    )
    online: bool
    state: Literal["active", "draining"] = Field(
        default="active", description="A draining machine finishes its work and takes no new jobs or engines."
    )
    metrics: NodeMetrics | None = Field(default=None, description="The latest measured sample, while fresh.")
    disks: list[NodeDisk] = Field(default=[], description="The disk this machine keeps models on, last reported.")
    seen_at: datetime | None
    system: str
    arch: str
    cpu_count: int
    ram_bytes: int | None
    accelerator: str
    accelerator_name: str
    usable_bytes: int | None
    gpus: list[GpuInfo]
    visible_devices: list[str] = Field(
        default=[],
        description="The NVIDIA GPU ids its worker may use (CUDA_VISIBLE_DEVICES or --gpus device=); empty for all.",
    )
    engines: list[str]
    versions: dict[str, str] = {}
    jobs: list[NodeJob]
    recent: list[RecentJob] = Field(default=[], description="The last jobs this machine finished, newest first.")
    address: str | None = Field(
        default=None, description="The address the coordinator last saw it check in from; null for the coordinator."
    )
    waiting: list[WaitingModel] = Field(
        default=[], description="Models placed here whose engine waits for a free engine port."
    )
    engine_gpus: dict[str, list[list[int]]] = Field(
        default={}, description="By base model, the GPU indexes each of its engine copies here holds, copy 1 first."
    )
    gpu_use: list[GpuUse] = Field(
        default=[], description="On NVIDIA machines, each GPU with what holds it and what is free."
    )
    joined: Joined = Field(
        description="How it joined: the coordinator itself, the local token, a pool token or approval."
    )
    approval: MachineApproval | None = Field(
        default=None, description="Who approved it and when, read from the audit log, for a machine that joined so."
    )


class DeployedModel(ServedModel):
    base_model: str = Field(description="The base its engines load.")


class ReplicaInfo(BaseModel):
    id: str
    base_model: str
    base_name: str | None = Field(default=None, description="The base model's display name.")
    engine: str
    url: str
    state: str
    host: str
    seen_at: datetime
    weights_bytes: int | None = Field(description="Size of the base model's weight files.")
    serves: list[ServedModel]
    failure: EngineFailureInfo | None = Field(default=None, description="Why it failed, while it reads failed.")


class EngineRestart(BaseModel):
    engine_id: str
    message: str


class PoolRoom(BaseModel):
    serve_count: int
    serve_size: str | None
    serve_bytes: int | None
    train_size: str | None
    train_strategy: str | None
    free_bytes: int
    measured: bool
    basis: str


POOL_DESCRIPTION = "What the pool is for, in a line; null when none."
PoolDescription = Annotated[str, AfterValidator(clean_description)]


class PoolInfo(BaseModel):
    name: str
    label: str
    description: str | None = Field(default=None, description=POOL_DESCRIPTION)
    nodes: list[NodeInfo]
    engines: list[ReplicaInfo]
    room: PoolRoom | None = Field(default=None, description="What still fits on the online machines that take work.")
    deployed: list[DeployedModel] = Field(
        default=[], description="Models deployed on this pool, whether or not an engine runs them yet."
    )
    workloads: list[Workload] = Field(
        default=["serving", "training"], description="What the pool is used for; both means any work."
    )
    waits: list[PoolWaitLine] = Field(default=[], description="Models and GPU jobs waiting for memory in this pool.")
    decisions: list[PoolDecision] = Field(
        default=[], description="The latest automatic decisions in this pool, newest first."
    )


class PoolSettingsInfo(BaseModel):
    pool: str
    description: str | None = Field(default=None, description=POOL_DESCRIPTION)
    workloads: list[Workload] = Field(description="What the pool is used for; both means any work.")


class PoolSettingsUpdate(BaseModel):
    description: PoolDescription | None = Field(
        default=None,
        description=(
            f"Plain text up to {DESCRIPTION_LIMIT} characters, trimmed; empty or null clears it, left out keeps it."
        ),
    )
    workloads: Annotated[list[Workload], Field(min_length=1)] | None = Field(
        default=None, description="Serving, training (with scoring), or both; left out keeps them."
    )


def planned_peak(session: Session, job: Job) -> int | None:
    started = latest_data(session, job.id, (TRAIN_START,)) or {}
    recipe = started.get("recipe")
    plan = recipe.get("plan") if isinstance(recipe, dict) else None
    peak = plan.get("peak_bytes") if isinstance(plan, dict) else None
    return int(peak) if isinstance(peak, int | float) and not isinstance(peak, bool) else None


def machine_of_attempt(attempt: JobAttempt | None, worker: Worker) -> str:
    return attempt.node_id if attempt is not None and attempt.node_id else node_id(worker.pool, worker.host)


def running_jobs(session: Session) -> dict[str, list[NodeJob]]:
    found: dict[str, list[NodeJob]] = {}
    query = (
        select(Job, Worker, JobAttempt)
        .join(Worker, Worker.id == Job.lease_owner)
        .outerjoin(JobAttempt, (JobAttempt.job_id == Job.id) & (JobAttempt.number == Job.attempt))
        .where(Job.status == JobStatus.RUNNING)
    )
    for job, worker, attempt in session.execute(query.order_by(Job.id)):
        found.setdefault(machine_of_attempt(attempt, worker), []).append(
            NodeJob(
                id=job.id,
                kind=job.kind,
                model=job.model_slug,
                model_name=job.model_name,
                version=job.version_number,
                progress=job.progress,
                memory_bytes=planned_peak(session, job) if job.kind == JobKind.TRAIN else None,
            )
        )
    return found


def recent_jobs(session: Session) -> dict[str, list[RecentJob]]:
    found: dict[str, list[RecentJob]] = {}
    query = (
        select(JobAttempt, Job, Worker)
        .join(Job, Job.id == JobAttempt.job_id)
        .join(Worker, Worker.id == JobAttempt.worker)
        .where(JobAttempt.finished_at.is_not(None))
        .order_by(JobAttempt.finished_at.desc(), JobAttempt.id.desc())
        .limit(RECENT_SCAN)
    )
    for attempt, job, worker in session.execute(query):
        listed = found.setdefault(machine_of_attempt(attempt, worker), [])
        if len(listed) < RECENT_PER_NODE and attempt.finished_at is not None:
            listed.append(
                RecentJob(
                    id=job.id,
                    kind=job.kind,
                    model=job.model_slug,
                    model_name=job.model_name,
                    version=job.version_number,
                    outcome=attempt.outcome,
                    finished_at=attempt.finished_at,
                )
            )
    return found


def base_name(session: Session, key: str) -> str:
    found = base_key_of(session, key)
    base = session.get(BaseRow, found)
    if base is not None:
        return base.name
    entry = session.get(CatalogModel, found)
    return entry.name if entry is not None else key


def replica_info(
    session: Session, replica: EngineReplica, served: dict[tuple[str, str], list[ServedModel]]
) -> ReplicaInfo:
    weights = weights_of(session, replica.base_model)[0]
    return ReplicaInfo(
        id=replica.id,
        base_model=replica.base_model,
        base_name=base_name(session, replica.base_model),
        engine=replica.engine,
        url=replica.url,
        state=replica.state,
        host=replica_host(replica),
        seen_at=replica.seen_at,
        weights_bytes=weights or None,
        serves=served.get((replica.pool, replica.base_model), []),
        failure=failure_of(replica),
    )


def node_metrics(sample: MachineSample, at: datetime, accelerator: str) -> NodeMetrics:
    memory = measured_memory(sample, accelerator)
    return NodeMetrics(
        at=at,
        gpus=sample.gpus,
        ram_used_bytes=sample.ram_used_bytes,
        ram_total_bytes=sample.ram_total_bytes,
        cpu_percent=sample.cpu_percent,
        gpu_percent=gpu_percent(sample),
        memory_used_bytes=memory[0] if memory else None,
        memory_total_bytes=memory[1] if memory else None,
    )


def estimated_use(engines: list[ReplicaInfo], jobs: list[NodeJob]) -> int:
    weights = sum(needed_bytes(engine.weights_bytes or 0) for engine in engines if engine.state != "failed")
    adapters = sum(served.adapter_bytes or 0 for engine in engines for served in engine.serves)
    return weights + adapters + sum(job.memory_bytes or 0 for job in jobs)


def measured_free(item: PoolNode, sample: MachineSample) -> Free | None:
    report = item.report
    memory = measured_memory(sample, report.accelerator)
    if memory is None:
        return None
    free = max(0, memory[1] - memory[0])
    largest = largest_free(sample, report.accelerator) or 0
    if report.usable_bytes and report.accelerator == "mps":
        free, largest = min(free, report.usable_bytes), min(largest, report.usable_bytes)
    return Free(report, item.roles, free, largest, True)


def free_of(
    item: PoolNode, sample: MachineSample | None, engines: list[ReplicaInfo], jobs: list[NodeJob]
) -> Free | None:
    found = measured_free(item, sample) if sample is not None else None
    if found is not None:
        return found
    usable = item.report.usable_bytes
    if not usable:
        return None
    free = max(0, usable - estimated_use(engines, jobs))
    biggest = max((gpu.memory_bytes for gpu in item.report.gpus), default=usable)
    return Free(item.report, item.roles, free, min(biggest, free), False)


Sampled = tuple[MachineSample, datetime]


def node_disks(metrics: MetricsHistory, item: PoolNode) -> list[NodeDisk]:
    found = metrics.disks(item.id)
    if found is None:
        return []
    at, disks = found
    return [NodeDisk(reported_at=at, **disk.model_dump()) for disk in disks]


def joined_by(item: PoolNode, pool: str, approved: set[tuple[str, str]]) -> Joined:
    if "coordinator" in item.roles:
        return "coordinator"
    if pool == LOCAL_POOL:
        return "local"
    return "approval" if (pool, item.host) in approved else "token"


Served = dict[tuple[str, str], list[ServedModel]]


def engine_label(session: Session, served: Served, pool: str, slot: str) -> str:
    names = served.get((pool, slot_model(slot)), [])
    label = names[0].name if names else base_name(session, slot_model(slot))
    label += f" +{len(names) - 1}" if len(names) > 1 else ""
    copy = slot_copy(slot)
    return f"{label}, copy {copy}" if copy > 1 else label


def slot_holder(
    session: Session, served: Served, pool: str, slot: str, data: dict, gone: set[tuple[str, str]]
) -> GpuHolder:
    grant = Grant.from_dict(data)
    if reserved(slot):
        number = slot.removeprefix(RESERVED)
        label = str(data.get(HOLDER) or "a job")
        label = label[:1].upper() + label[1:]
        job_id = int(number) if number.isdigit() else None
        return GpuHolder(label=label, kind="job", gpu_class=None, bytes=grant.bytes, job_id=job_id, starting=True)
    names = served.get((pool, slot_model(slot)), [])
    return GpuHolder(
        label=engine_label(session, served, pool, slot),
        kind="engine",
        gpu_class=grant.gpu_class,
        bytes=grant.bytes,
        model=names[0].model if names else slot_model(slot),
        unloading=(slot_model(slot), pool) in gone,
        starting=bool(data.get(AFTER)),
    )


def gpu_uses(session: Session, item: PoolNode, served: Served, pool: str) -> list[GpuUse]:
    report = item.report
    if not shared(report):
        return []
    found: dict[int, list[GpuHolder]] = {index: [] for index in range(len(report.gpus))}
    gone = unloaded_places(session)
    for slot, data in fresh_rows(session, item.id, now()).items():
        holder = slot_holder(session, served, pool, slot, data, gone)
        for device in Grant.from_dict(data).devices:
            found.setdefault(device, []).append(holder)
    running = select(Job.id, Job.kind, Job.gpu, Job.model_name).where(Job.status == JobStatus.RUNNING)
    for job_id, kind, gpu, model_name in session.execute(running):
        if not isinstance(gpu, dict) or gpu.get(GRANT_NODE) != item.id:
            continue
        grant = Grant.from_dict(gpu)
        label = job_holder(job_id, kind).capitalize() + (f" · {model_name}" if model_name else "")
        for device in grant.devices:
            holder = GpuHolder(label=label, kind="job", gpu_class=None, bytes=grant.bytes, job_id=job_id, job_kind=kind)
            found.setdefault(device, []).append(holder)
    uses: list[GpuUse] = []
    for index, gpu in enumerate(report.gpus):
        held = found.get(index, [])
        room = usable(gpu.memory_bytes) - sum(holder.bytes for holder in held)
        uses.append(
            GpuUse(
                index=index,
                name=gpu.name,
                total_bytes=gpu.memory_bytes,
                usable_bytes=usable(gpu.memory_bytes),
                free_bytes=max(0, room),
                holders=held,
            )
        )
    return uses


def pool_waits(session: Session, book: GpuBook, pool: Pool, served: Served) -> list[PoolWaitLine]:
    found: list[PoolWaitLine] = []
    for item in pool.nodes:
        for key, text in book.node_waits(item.id).items():
            found.append(PoolWaitLine(what=engine_label(session, served, pool.name, key), reason=text))
    queued = (
        select(Job)
        .where(Job.status == JobStatus.QUEUED, Job.needs_gpu.is_(True), or_(Job.pool.is_(None), Job.pool == pool.name))
        .order_by(Job.priority.desc(), Job.id)
        .limit(QUEUED_SHOWN)
    )
    for job in session.scalars(queued):
        wait = job_wait(session, book, job)
        here = next((row for row in wait.pools if row.pool == pool.name), None) if wait is not None else None
        if here is not None and here.state in ("short", "waits"):
            label = job_holder(job.id, job.kind).capitalize() + (f" · {job.model_name}" if job.model_name else "")
            found.append(PoolWaitLine(what=label, reason=here.reason))
    return found


def display_name(session: Session, name: str) -> str:
    found = session.scalar(select(ModelTable.name).where(ModelTable.slug == name))
    return found or base_name(session, name)


def decision_text(session: Session, event: AuditEvent) -> str:
    detail = event.detail or {}
    name = display_name(session, str(detail.get("model") or event.target))
    reason = str(detail.get("reason") or "")
    if event.action == UNLOAD_ACTION:
        return f"Unloaded {name}, {reason}" if reason else f"Unloaded {name}"
    seconds = detail.get("seconds")
    took = f" in {float(seconds):.0f} s" if isinstance(seconds, int | float) else ""
    if detail.get("outcome") == "failed":
        return f"Could not load {name} on request: {reason}"
    return f"Loaded {name} on request{took}"


def pool_decisions(session: Session, pool: str) -> list[PoolDecision]:
    query = select(AuditEvent).where(AuditEvent.action.in_((UNLOAD_ACTION, LOAD_ACTION)))
    query = query.order_by(AuditEvent.id.desc()).limit(DECISIONS_SCAN)
    found = [event for event in session.scalars(query) if (event.detail or {}).get("pool") == pool]
    return [
        PoolDecision(at=event.at, text=decision_text(session, event), host=None) for event in found[:DECISIONS_SHOWN]
    ]


def node_info(
    item: PoolNode,
    jobs: list[NodeJob],
    recent: list[RecentJob],
    sample: Sampled | None,
    disks: list[NodeDisk],
    joined: Joined,
    approval: MachineApproval | None,
    waiting: list[WaitingModel] | None = None,
    engine_gpus: dict[str, list[list[int]]] | None = None,
    gpu_use: list[GpuUse] | None = None,
) -> NodeInfo:
    fields = {key: value for key, value in item.report.as_dict().items() if key != "host"}
    fields |= {
        "id": item.id,
        "host": item.host,
        "roles": item.roles,
        "serves": item.serves,
        "online": item.online,
        "state": "draining" if item.state != ACTIVE else "active",
        "metrics": node_metrics(sample[0], sample[1], item.report.accelerator) if sample else None,
        "seen_at": item.seen_at,
        "jobs": jobs,
        "recent": recent,
        "disks": disks,
        "joined": joined,
        "approval": approval if joined == "approval" else None,
        "address": item.address,
        "waiting": waiting or [],
        "engine_gpus": engine_gpus or {},
        "gpu_use": gpu_use or [],
    }
    return NodeInfo.model_validate(fields)


def latest_sample(metrics: MetricsHistory, item: PoolNode) -> Sampled | None:
    point = metrics.latest(item.id) if item.online else None
    return (point.sample, point.at) if point is not None else None


def deployed_on(pool: str, served: dict[tuple[str, str], list[ServedModel]]) -> list[DeployedModel]:
    return [
        DeployedModel(base_model=base, **item.model_dump())
        for (name, base), items in served.items()
        if name == pool
        for item in items
    ]


def pool_info(
    session: Session,
    pool: Pool,
    jobs: dict[str, list[NodeJob]],
    recent: dict[str, list[RecentJob]],
    served: dict[tuple[str, str], list[ServedModel]],
    metrics: MetricsHistory,
    approved: set[tuple[str, str]],
    approvals: dict[tuple[str, str], MachineApproval],
    workloads: frozenset[str],
    waits: EngineWaits | None = None,
    book: GpuBook | None = None,
) -> PoolInfo:
    engines = [replica_info(session, replica, served) for replica in pool.engines]
    nodes: list[NodeInfo] = []
    machines: list[Free] = []
    for item in pool.nodes:
        sample = latest_sample(metrics, item)
        disks = node_disks(metrics, item)
        joined = joined_by(item, pool.name, approved)
        approval = approvals.get((pool.name, item.host))
        held = waits.held_on(pool.name, item.host) if waits is not None else []
        waiting = [WaitingModel(base_model=key, name=base_name(session, key)) for key in held]
        held_gpus = model_gpus(session, item.id, now())
        running, ended = jobs.get(item.id, []), recent.get(item.id, [])
        uses = gpu_uses(session, item, served, pool.name)
        nodes.append(node_info(item, running, ended, sample, disks, joined, approval, waiting, held_gpus, uses))
        here = [engine for engine in engines if engine.host == item.host]
        free = free_of(item, sample[0] if sample else None, here, jobs.get(item.id, []))
        if item.online and item.state == ACTIVE and free is not None:
            machines.append(free)
    room = pool_room(session, pool.name, machines, sorted({engine.base_model for engine in engines}))
    return PoolInfo(
        name=pool.name,
        label=pool.label,
        description=pool.description,
        nodes=nodes,
        engines=engines,
        room=PoolRoom.model_validate(room.__dict__) if room is not None else None,
        deployed=deployed_on(pool.name, served),
        workloads=listed(workloads),
        waits=pool_waits(session, book, pool, served) if book is not None else [],
        decisions=pool_decisions(session, pool.name),
    )


def machine_approvals(session: Session, live: dict[tuple[str, str], str]) -> dict[tuple[str, str], MachineApproval]:
    events = approval_events(session, live)
    names = actor_names(session, list(events.values()))
    return {
        machine: MachineApproval(
            event_id=event.id, code=event.target, actor=event.actor, actor_name=names.get(event.id), at=event.at
        )
        for machine, event in events.items()
    }


@router.get("/pools", dependencies=[Depends(viewer)], summary="List compute pools")
def list_pools(
    session: SessionDep, node: LocalNodeDep, metrics: MetricsDep, waits: EngineWaitsDep, book: GpusDep
) -> list[PoolInfo]:
    jobs = running_jobs(session)
    recent = recent_jobs(session)
    served = served_models(session)
    live = live_approvals(session)
    approved = set(live)
    approvals = machine_approvals(session, live)
    uses = all_workloads(session)
    return [
        pool_info(
            session, pool, jobs, recent, served, metrics, approved, approvals, uses.get(pool.name, ANY), waits, book
        )
        for pool in pools(session, node)
    ]


class GatewayInfo(BaseModel):
    id: str
    host: str
    address: str | None = Field(description="Where it answers /v1, as it reported.")
    zone: str | None
    online: bool = Field(description="Checked in within the last 90 seconds.")
    current: bool = Field(description="Serves the coordinator's latest configuration.")
    routes: int = Field(description="The model names it answers.")
    started_at: datetime
    seen_at: datetime = Field(description="Its last check-in.")
    machine: str | None = Field(
        description="The coordinator or worker machine on the same host, whose row shows it; null for a machine "
        "that runs only a gateway."
    )


def newest_per_host(found: list[Gateway]) -> list[Gateway]:
    newest: dict[str, Gateway] = {}
    for gateway in found:
        kept = newest.get(gateway.host)
        if kept is None or gateway.seen_at > kept.seen_at:
            newest[gateway.host] = gateway
    return sorted(newest.values(), key=lambda gateway: gateway.host)


@router.get(
    "/gateways",
    dependencies=[Depends(viewer)],
    summary="List gateways",
    description="The gateway on each host seen in the last hour; a host's newest when it restarted.",
)
def list_gateways(request: Request, session: SessionDep, node: LocalNodeDep) -> list[GatewayInfo]:
    moment = now()
    current = request.app.state.gateway_config.current().version
    machines: dict[str, str] = {}
    for pool in pools(session, node):
        for item in pool.nodes:
            machines.setdefault(item.host, item.id)
    return [
        GatewayInfo(
            id=gateway.id,
            host=gateway.host,
            address=gateway.address,
            zone=gateway.zone,
            online=gateway.seen_at >= moment - GATEWAY_FRESH,
            current=gateway.version == current,
            routes=len(gateway.routes),
            started_at=gateway.started_at,
            seen_at=gateway.seen_at,
            machine=machines.get(gateway.host),
        )
        for gateway in newest_per_host(known_gateways(session))
    ]


SETTINGS = "/pools/{pool}/settings"


def settings_info(pool: str, found: PoolSettings) -> PoolSettingsInfo:
    return PoolSettingsInfo(pool=pool, description=found.description, workloads=listed(found.workloads))


def wanted_settings(body: PoolSettingsUpdate, before: PoolSettings) -> PoolSettings:
    workloads = frozenset(body.workloads) if body.workloads is not None else before.workloads
    described = "description" in body.model_fields_set
    return PoolSettings(workloads, (body.description or None) if described else before.description)


def audit_settings(session: Session, actor: str, pool: str, before: PoolSettings, after: PoolSettings) -> None:
    if after.workloads != before.workloads:
        detail = {"pool": pool, "from": listed(before.workloads), "to": listed(after.workloads)}
        session.add(AuditEvent(actor=actor, action="pool.workloads", target=pool, detail=detail))
    if after.description != before.description:
        detail = {"pool": pool, "from": before.description, "to": after.description}
        session.add(AuditEvent(actor=actor, action="pool.description", target=pool, detail=detail))


@router.get(SETTINGS, dependencies=[Depends(admin)], summary="Read a pool's settings")
def read_pool_settings(pool: PoolName, session: SessionDep) -> PoolSettingsInfo:
    return settings_info(pool, settings_of(session, pool))


@router.put(SETTINGS, dependencies=[Depends(admin)], summary="Change a pool's description and what it is used for")
def update_pool_settings(pool: PoolName, body: PoolSettingsUpdate, session: SessionDep) -> PoolSettingsInfo:
    actor = current_actor()
    before = settings_of(session, pool)
    after = save_settings(session, pool, wanted_settings(body, before), actor)
    audit_settings(session, actor, pool, before, after)
    session.commit()
    return settings_info(pool, after)


def machine_of(session: Session, local: str, pool: str, host: str) -> Node:
    if pool == LOCAL_POOL and host == local:
        raise HTTPException(
            status_code=409, detail=f"{host} is the coordinator: it runs minibrain itself and stays in its pool"
        )
    found = session.get(Node, node_id(pool, host))
    if found is None or found.state == REMOVED:
        raise HTTPException(status_code=404, detail=f"No machine {host} in pool {pool}")
    return found


def audit_machine(session: Session, action: str, machine: Node) -> None:
    detail = {"pool": machine.pool, "host": machine.host}
    session.add(AuditEvent(actor=current_actor(), action=action, target=machine.id, detail=detail))


def accelerator_of(session: Session, local: NodeReport, pool: str, host: str) -> str:
    if pool == LOCAL_POOL and host == local.host:
        return local.accelerator
    found = session.get(Node, node_id(pool, host))
    if found is None or found.state == REMOVED:
        raise HTTPException(status_code=404, detail=f"No machine {host} in pool {pool}")
    return str(found.hardware.get("accelerator") or "cpu")


MACHINE = "/pools/{pool}/machines/{host}"


def metrics_point(found: NodeMetrics) -> MetricsPoint:
    return MetricsPoint(
        at=found.at,
        gpu_percent=found.gpu_percent,
        memory_used_bytes=found.memory_used_bytes,
        memory_total_bytes=found.memory_total_bytes,
        cpu_percent=found.cpu_percent,
        ram_used_bytes=found.ram_used_bytes,
        ram_total_bytes=found.ram_total_bytes,
    )


@router.get(f"{MACHINE}/metrics", dependencies=[Depends(viewer)], summary="Read a machine's live metrics")
def machine_metrics(
    pool: str, host: str, session: SessionDep, node: LocalNodeDep, metrics: MetricsDep
) -> MachineMetricsInfo:
    accelerator = accelerator_of(session, node, pool, host)
    key = node_id(pool, host)
    latest = metrics.latest(key)
    return MachineMetricsInfo(
        current=node_metrics(latest.sample, latest.at, accelerator) if latest else None,
        history=[metrics_point(node_metrics(point.sample, point.at, accelerator)) for point in metrics.history(key)],
    )


@router.post(f"{MACHINE}/drain", status_code=204, dependencies=[Depends(admin)], summary="Drain a machine")
def drain_machine(pool: str, host: str, session: SessionDep, node: LocalNodeDep) -> Response:
    machine = machine_of(session, node.host, pool, host)
    if drain(machine):
        audit_machine(session, "machine.drain", machine)
    session.commit()
    return Response(status_code=204)


@router.post(f"{MACHINE}/undrain", status_code=204, dependencies=[Depends(admin)], summary="Undrain a machine")
def undrain_machine(pool: str, host: str, session: SessionDep, node: LocalNodeDep) -> Response:
    machine = machine_of(session, node.host, pool, host)
    if undrain(machine):
        audit_machine(session, "machine.undrain", machine)
    session.commit()
    return Response(status_code=204)


@router.delete(MACHINE, status_code=204, dependencies=[Depends(admin)], summary="Remove a machine from its pool")
def remove_machine(
    pool: str, host: str, session: SessionDep, node: LocalNodeDep, metrics: MetricsDep, settings: SettingsDep
) -> Response:
    machine = machine_of(session, node.host, pool, host)
    remove(session, machine)
    audit_machine(session, "machine.remove", machine)
    approvals = revoke_machine(session, machine.pool, machine.host, current_actor())
    revoke_certificates(session, settings, machine.pool, machine.host, current_actor(), approvals)
    session.commit()
    metrics.forget(machine.id)
    return Response(status_code=204)


class PoolPrice(BaseModel):
    pool: str
    label: str
    accelerators: list[str]
    hourly_price: float | None
    locked: str | None = None


class DevicePricesInfo(BaseModel):
    currency: str
    currency_locked: str | None = None
    pools: list[PoolPrice]


class DevicePricesUpdate(BaseModel):
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    hourly: dict[PoolName, HourlyPrice] | None = None


def accelerators(pool: Pool) -> list[str]:
    names = [node.report.accelerator_name for node in pool.nodes if node.report.accelerator_name]
    return list(dict.fromkeys(names))


def prices_info(found: list[Pool], prices: DevicePrices) -> DevicePricesInfo:
    provided = provision.provided("compute")
    fixed = locked_pools(provided)

    def lock(name: str) -> str | None:
        return provided.source("prices") if name in fixed else None

    listed = [
        PoolPrice(
            pool=pool.name,
            label=pool.label,
            accelerators=accelerators(pool),
            hourly_price=prices.hourly_for(pool.name),
            locked=lock(pool.name),
        )
        for pool in found
    ]
    known = {pool.name for pool in found}
    gone = [
        PoolPrice(pool=name, label=name, accelerators=[], hourly_price=price, locked=lock(name))
        for name, price in sorted(prices.hourly.items())
        if name not in known
    ]
    return DevicePricesInfo(currency=prices.currency, currency_locked=provided.source("currency"), pools=listed + gone)


@router.get("/prices", dependencies=[Depends(viewer)], summary="Read device prices")
def read_prices(session: SessionDep, node: LocalNodeDep) -> DevicePricesInfo:
    return prices_info(pools(session, node), load_prices(session))


@router.put("/prices", dependencies=[Depends(admin)], summary="Change device prices")
def update_prices(body: DevicePricesUpdate, session: SessionDep, node: LocalNodeDep) -> DevicePricesInfo:
    before = load_prices(session)
    saved = save_prices(session, body.currency, body.hourly)
    if saved != before:
        detail = {"from": before.as_dict(), "to": saved.as_dict()}
        session.add(AuditEvent(actor=current_actor(), action="settings.prices", target=KEY, detail=detail))
    session.commit()
    return prices_info(pools(session, node), saved)


FORGOTTEN = "minibrain forgets an engine an hour after it stops, and a failed one after 7 days"


def replica_of(session: Session, engine_id: str) -> EngineReplica:
    replica = session.get(EngineReplica, engine_id)
    if replica is None:
        raise HTTPException(status_code=404, detail=f"engine {engine_id} not found; {FORGOTTEN}")
    return replica


@router.get(
    "/engines/{engine_id}/log",
    dependencies=[Depends(viewer)],
    summary="Read an engine's log",
    description="What the engine printed, oldest first: its whole log when the coordinator holds it, else "
    "its last lines.",
)
def engine_log(engine_id: str, session: SessionDep, settings: SettingsDep, store: StoreDep) -> EngineLog:
    replica = replica_of(session, engine_id)
    text = log_text(settings.home, store, replica)
    return EngineLog(
        engine_id=replica.id,
        base_model=replica.base_model,
        pool=replica.pool,
        host=replica_host(replica),
        state=replica.state,
        complete=text is not None,
        lines=log_lines(text) if text is not None else tail_lines(replica),
        failure=failure_of(replica),
    )


@router.post(
    "/engines/{engine_id}/restart",
    status_code=202,
    dependencies=[Depends(builder)],
    summary="Restart a failed engine",
    description="A failed engine that still runs restarts within about 10 seconds and tries to load its model again.",
)
def restart_engine(engine_id: str, session: SessionDep) -> EngineRestart:
    replica = replica_of(session, engine_id)
    host = replica_host(replica)
    if not restartable(replica):
        detail = f"The engine for {replica.base_model} on {host} is not waiting in a failed state"
        raise HTTPException(status_code=409, detail=f"{detail}; an engine that exits restarts on its own")
    replica.restart_requested = True
    detail = {"pool": replica.pool, "host": host, "base_model": replica.base_model, "reason": replica.reason}
    session.add(AuditEvent(actor=current_actor(), action="engine.restart", target=replica.id, detail=detail))
    session.commit()
    return EngineRestart(engine_id=replica.id, message=f"The engine for {replica.base_model} restarts within 10 s.")
