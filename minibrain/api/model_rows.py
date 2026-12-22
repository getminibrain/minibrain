from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any, Protocol

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session, selectinload

from minibrain.api.data_sent import sent_runs
from minibrain.api.engine_failures import DeploymentFailure, deployment_failures, no_failures
from minibrain.api.model_health import HealthContext, base_health, custom_health, version_health
from minibrain.api.model_traffic import EMPTY, grouped_stats
from minibrain.api.schemas import (
    Activity,
    Availability,
    AvailabilityState,
    DecisionInfo,
    Deployment,
    DeploymentState,
    DeploymentWait,
    EngineClass,
    EngineFailureInfo,
    Health,
    ImportOrigin,
    ModelDatasetRef,
    ModelRow,
    ServeOnlyInfo,
    ServingReplica,
    TeardownInfo,
    Usage,
    VersionRow,
)
from minibrain.api.views import avatar_of, cost_info, refusal_of, serve_only_info, teardown_info
from minibrain.artifacts import ArtifactStore
from minibrain.data.demo_data import is_demo
from minibrain.jobs.side import is_side
from minibrain.models.deployments import is_deployed, moving_to, owner_row, served_name, serving_base, serving_pool
from minibrain.models.engine_waits import PORTS, EngineWait, wait_fix, wait_label
from minibrain.models.gpus import GpuClass
from minibrain.models.hardware import LOCAL_POOL, needed_bytes
from minibrain.models.health import CANT_RUN, NO_MEMORY, content_hash
from minibrain.models.on_demand import is_loading
from minibrain.models.registry import base_publisher, files_present
from minibrain.models.serving_memory import class_of, deployments_by_engine, strongest
from minibrain.registry.compute import engines_by_base, replica_host
from minibrain.registry.engine_failures import failure_index
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    ApiKey,
    BaseModel,
    BaseModelStatus,
    CatalogModel,
    CatalogVariant,
    Dataset,
    EngineReplica,
    Job,
    JobKind,
    JobStatus,
    KeyScope,
    Model,
    RequestLog,
    Teardown,
    TeardownKind,
    TeardownStatus,
    TeardownStep,
    Version,
    VersionStatus,
    now,
)
from minibrain.registry.models import Deployment as DeploymentRow
from minibrain.registry.prices import DevicePrices, load_prices
from minibrain.registry.service import latest_dataset_version
from minibrain.retrieval.embedders import is_embedder
from minibrain.settings import Settings
from minibrain.tasks.rebase import ServeOnly, serve_only
from minibrain.tasks.service import decision, held_out_score, upcoming_version_number, version_metric

FAILED_LABELS: dict[str, str] = {
    JobKind.TRAIN: "Training failed",
    JobKind.EVAL: "Scoring failed",
    JobKind.DOWNLOAD: "Download failed",
    JobKind.IMPORT: "Import failed",
    JobKind.VERIFY: "Verify failed",
    JobKind.REPAIR: "Download again failed",
}
TRANSFER_LABELS: dict[str, str] = {
    JobKind.DOWNLOAD: "Downloading",
    JobKind.IMPORT: "Importing",
    JobKind.VERIFY: "Verifying files",
    JobKind.REPAIR: "Downloading again",
}
STATE_LABELS = {
    "running": "Running",
    "starting": "Starting",
    "unloaded": "Unloaded",
    "unhealthy": "Unhealthy",
    "stopping": "Stopping",
    "stop_failed": "Stop failed",
}
FETCHING = "fetching"
FETCHING_LABEL = "Fetching weights"
WAITING = "waiting"
LOAD_STATES = frozenset({CANT_RUN, NO_MEMORY})
WAITING_LABEL = "Waiting for a machine"
LOADING_LABEL = "Loading"
SAFETENSORS = "safetensors"
USAGE_DAYS = 7
FAILED_STATUS = 500


class EngineHealth(Protocol):
    def __call__(self, key: str, pool: str) -> str | None: ...

    def wait(self, key: str, pool: str) -> EngineWait | None: ...

    def load_seconds(self, name: str) -> float | None: ...


def running_progress(job: Job) -> float | None:
    return job.progress if job.status == JobStatus.RUNNING and job.progress > 0 else None


def version_label(job: Job) -> str:
    number = job.version.number if job.version is not None else None
    verb = "training" if job.kind == JobKind.TRAIN else "evaluating"
    return f"v{number} {verb}" if number is not None else verb.capitalize()


def active_activity(job: Job) -> Activity:
    label = TRANSFER_LABELS.get(job.kind) or version_label(job)
    queued = job.status == JobStatus.QUEUED
    if queued:
        label += " · retrying" if job.attempt > 0 and job.error else " · queued"
    if job.status == JobStatus.PAUSED:
        label += " · paused"
    return Activity(
        state="paused" if job.status == JobStatus.PAUSED else "queued" if queued else "running",
        label=label,
        kind=job.kind,
        version=job.version.number if job.version is not None else None,
        progress=running_progress(job),
        job_id=job.id,
    )


def candidate(model: Model) -> Version | None:
    current = model.current_version if model.current_version is not None else -1
    ready = [
        v
        for v in model.versions
        if v.status == VersionStatus.READY and v.number > current and v.base_model == model.base_model
    ]
    return max(ready, key=lambda v: v.number, default=None)


def custom_activity(model: Model, jobs: list[Job]) -> Activity:
    active = next((job for job in jobs if job.status in ACTIVE_JOB_STATUSES), None)
    if active is not None:
        return active_activity(active)
    latest = jobs[0] if jobs else None
    if latest is not None and latest.status == JobStatus.FAILED:
        version = latest.version.number if latest.version is not None else None
        label = FAILED_LABELS.get(latest.kind, "Job failed")
        return Activity(state="failed", label=label, kind=latest.kind, version=version, job_id=latest.id)
    ready = candidate(model)
    if ready is not None:
        return Activity(state="ready", label=f"v{ready.number} ready", version=ready.number)
    if latest_dataset_version(model) is None:
        return Activity(state="needs_examples", label="Needs examples")
    return Activity(state="idle", label="No active jobs")


def scored(model: Model) -> list[Version]:
    return [v for v in model.versions if v.status == VersionStatus.READY and v.metrics]


def promotion_of(model: Model, version: Version) -> DecisionInfo | None:
    if version.status != VersionStatus.READY:
        return None
    return DecisionInfo.model_validate(decision(model, version).as_dict())


def shown_version(model: Model) -> Version | None:
    versions = scored(model)
    current = next((v for v in versions if v.number == model.current_version), None)
    return current or max(versions, key=lambda v: v.number, default=None)


def usage_window() -> tuple[datetime, list[str]]:
    today = now().astimezone(UTC).date()
    days = [today - timedelta(days=offset) for offset in range(USAGE_DAYS - 1, -1, -1)]
    return datetime.combine(days[0], time.min, tzinfo=UTC), [day.isoformat() for day in days]


def usage_for(
    session: Session, keys: Sequence[InstrumentedAttribute[Any]], scope: ColumnElement[bool]
) -> dict[tuple[Any, ...], Usage]:
    since, days = usage_window()
    before = since - timedelta(days=USAGE_DAYS)
    recent = RequestLog.at >= since
    day = func.date(RequestLog.at)
    width = len(keys)

    def grouped(*columns: Any, where: Sequence[ColumnElement[bool]]) -> list[Any]:
        return list(session.execute(select(*keys, *columns).where(scope, *where).group_by(*keys, *columns[:-1])))

    daily: dict[tuple[Any, ...], dict[str, int]] = {}
    for row in grouped(day, func.count(), where=[recent]):
        daily.setdefault(tuple(row[:width]), {})[str(row[width])[:10]] = row[width + 1]
    earlier = (RequestLog.at >= before) & (RequestLog.at < since)
    previous = {tuple(row[:width]): row[width] for row in grouped(func.count(), where=[earlier])}
    failing = RequestLog.status >= FAILED_STATUS
    failed = {tuple(row[:width]): row[width] for row in grouped(func.count(), where=[recent, failing])}
    last = {tuple(row[:width]): row[width] for row in grouped(func.max(RequestLog.at), where=[])}
    stats = grouped_stats(session, [scope, recent], {f"key_{index}": key for index, key in enumerate(keys)})
    found: dict[tuple[Any, ...], Usage] = {}
    for target, last_at in last.items():
        if any(part is None for part in target) or last_at is None:
            continue
        counts = daily.get(target, {})
        series = [counts.get(name, 0) for name in days]
        measured = stats.get(target, EMPTY)
        found[target] = Usage(
            days=days,
            daily=series,
            total=sum(series),
            previous=previous.get(target, 0),
            failed=failed.get(target, 0),
            last_at=last_at if last_at.tzinfo else last_at.replace(tzinfo=UTC),
            p50_ms=measured["p50_ms"],
            p95_ms=measured["p95_ms"],
            errors=measured["errors"],
            device_seconds=measured["device_seconds"],
            tokens=measured["tokens"],
        )
    return found


@dataclass(frozen=True)
class UsageIndex:
    custom: dict[int, Usage]
    base: dict[str, Usage]
    versions: dict[tuple[int, int], Usage]


def usage_index(session: Session) -> UsageIndex:
    custom = usage_for(session, [RequestLog.model_id], RequestLog.model_id.is_not(None))
    added = select(BaseModel.created_at).where(BaseModel.id == RequestLog.model).scalar_subquery()
    base = usage_for(session, [RequestLog.model], RequestLog.model_slug.is_(None) & (RequestLog.at >= added))
    versions = usage_for(session, [RequestLog.model_id, RequestLog.version], RequestLog.model_id.is_not(None))
    return UsageIndex(
        custom={target[0]: usage for target, usage in custom.items()},
        base={target[0]: usage for target, usage in base.items()},
        versions={(target[0], target[1]): usage for target, usage in versions.items()},
    )


SCORING_KINDS = (JobKind.EVAL, JobKind.JUDGE, JobKind.SQL)


def scored_at(version: Version, jobs: list[Job]) -> datetime | None:
    finished = [
        job.finished_at
        for job in jobs
        if job.version_id == version.id and job.kind in SCORING_KINDS and job.status == JobStatus.SUCCEEDED
    ]
    return max((moment for moment in finished if moment is not None), default=None)


def version_rows(
    model: Model,
    jobs: list[Job],
    version_usage: dict[tuple[int, int], Usage],
    hashes: dict[str, str | None] | None = None,
    prices: DevicePrices | None = None,
) -> list[VersionRow]:
    rows: list[VersionRow] = []
    for version in sorted(model.versions, key=lambda item: item.number, reverse=True):
        job = next((item for item in jobs if item.version_id == version.id), None)
        active = job is not None and job.status in ACTIVE_JOB_STATUSES
        latency = (version.metrics or {}).get("latency") or {}
        rows.append(
            VersionRow(
                number=version.number,
                kind=version.kind,
                status=version.status,
                live=is_deployed(model) and model.current_version == version.number,
                score=held_out_score(version),
                metric=version_metric(version),
                promotion=promotion_of(model, version),
                was_live=version.live_at is not None,
                progress=running_progress(job) if job is not None and active else None,
                job_id=job.id if job is not None else None,
                queued=job is not None and job.status == JobStatus.QUEUED,
                paused=job is not None and job.status == JobStatus.PAUSED,
                error=job.error if job is not None and version.status == VersionStatus.FAILED else None,
                usage=version_usage.get((model.id, version.number)),
                created_at=version.created_at,
                scored_at=scored_at(version, jobs),
                health=version_health(model, version, (hashes or {}).get(version.base_model)),
                base_model=version.base_model,
                base_refusal=refusal_of(model, version),
                latency_p50_ms=latency.get("p50_ms"),
                latency_p95_ms=latency.get("p95_ms"),
                cost=cost_info(version.metrics, prices or DevicePrices()),
                dataset_version=version.dataset_version.number if version.dataset_version else None,
                method=version.method if version.trained else None,
            )
        )
    return rows


def dataset_ref(model: Model) -> ModelDatasetRef | None:
    if model.dataset is None:
        return None
    current = next((v for v in model.versions if v.number == model.current_version), None)
    trained = current or max(model.versions, key=lambda v: v.number, default=None)
    used = trained.dataset_version if trained is not None else None
    latest = latest_dataset_version(model)
    return ModelDatasetRef(
        key=model.dataset.slug,
        name=model.dataset.name,
        demo=is_demo(model.dataset),
        version=used.number if used is not None else None,
        latest=latest.number if latest is not None else None,
    )


def custom_availability(model: Model, store: ArtifactStore) -> Availability:
    trained = [v for v in model.versions if v.trained and v.adapter_artifact_id is not None]
    if not trained:
        return Availability(state="none")
    present = all(store.has(v.adapter_artifact_id or "") for v in trained if v.status == VersionStatus.READY)
    return Availability(state="available" if present else "missing")


def stopping(teardown: Teardown | None) -> DeploymentState | None:
    if teardown is None:
        return None
    if teardown.kind == TeardownKind.UNDEPLOY:
        return "stopping" if teardown.status == TeardownStatus.RUNNING else "stop_failed"
    live = teardown.kind == TeardownKind.DELETE and teardown.detail.get("live")
    if live and teardown.status == TeardownStatus.RUNNING and teardown.step == TeardownStep.STOPPING:
        return "stopping"
    return None


@dataclass(frozen=True)
class Placed:
    pool: str
    replicas: int
    moving_to: str | None = None
    move_failure: str | None = None
    unloaded_at: datetime | None = None
    unload_reason: str | None = None
    loading: bool = False
    last_request_at: datetime | None = None
    load_seconds: float | None = None
    gpu_class: GpuClass | None = None


def placed(row: Model | BaseModel, health: EngineHealth) -> Placed | None:
    found = row.deployment
    if found is None:
        return None
    return Placed(
        serving_pool(found),
        found.replicas,
        moving_to(found),
        found.move_failure,
        found.unloaded_at,
        found.unload_reason,
        is_loading(found),
        found.last_request_at,
        health.load_seconds(served_name(row)),
        class_of(found),
    )


def served_health(health: EngineHealth, key: str, row: Model | BaseModel) -> str | None:
    found = row.deployment
    return health(key, serving_pool(found)) if found is not None else None


def served_wait(health: EngineHealth, key: str, row: Model | BaseModel) -> DeploymentWait | None:
    found = row.deployment
    wait = health.wait(key, serving_pool(found)) if found is not None else None
    if wait is None:
        return None
    return DeploymentWait(reason=PORTS, host=wait.host, label=wait_label(wait), fix=wait_fix(wait))


def shown_pools(row: Model | BaseModel) -> str | None:
    found = row.deployment
    return None if found is None or found.moving_from else serving_pool(found)


def deployment(
    label_prefix: str,
    deployed: bool,
    health: str | None,
    versions: list[int],
    teardown: Teardown | None = None,
    where: Placed | None = None,
    failure: EngineFailureInfo | None = None,
    wait: DeploymentWait | None = None,
) -> Deployment:
    halted = stopping(teardown)
    if halted is not None:
        label = STATE_LABELS[halted]
        return Deployment(state=halted, label=f"{label_prefix} · {label}" if label_prefix else label)
    if not deployed:
        return Deployment(state="not_deployed", label="Not deployed")
    where = where or Placed(LOCAL_POOL, 1)
    state: DeploymentState = "running" if health == "running" else "unhealthy" if health == "unhealthy" else "starting"
    if where.unloaded_at is not None:
        state = "unloaded"
    label = {FETCHING: FETCHING_LABEL, WAITING: WAITING_LABEL}.get(health or "", STATE_LABELS[state])
    blocked = wait if state == "starting" and health != FETCHING else None
    label = blocked.label if blocked is not None else LOADING_LABEL if where.loading and state == "starting" else label
    return Deployment(
        state=state,
        label=f"{label_prefix} · {label}" if label_prefix else label,
        versions=versions,
        pool=where.pool,
        replicas=where.replicas,
        waiting=health == WAITING and state == "starting",
        moving_to=where.moving_to,
        move_failure=where.move_failure,
        failure=failure if state not in ("running", "unloaded") else None,
        waiting_for=blocked,
        unloaded_at=where.unloaded_at,
        unload_reason=where.unload_reason,
        loading=where.loading and state == "starting",
        last_request_at=where.last_request_at,
        load_seconds=where.load_seconds,
        gpu_class=where.gpu_class,
    )


def unexplained(found: Health | None, failure: EngineFailureInfo | None) -> Health | None:
    return None if failure is not None and found is not None and found.state in LOAD_STATES else found


def latest_moment(*moments: datetime | None) -> datetime:
    return max(moment for moment in moments if moment is not None)


def custom_row(
    model: Model,
    jobs: list[Job],
    store: ArtifactStore,
    health: EngineHealth,
    base_weights: int | None = None,
    usage: Usage | None = None,
    version_usage: dict[tuple[int, int], Usage] | None = None,
    base: tuple[str, Health | None, str | None, Availability | None] | None = None,
    prices: DevicePrices | None = None,
    teardown: tuple[Teardown | None, TeardownInfo | None] = (None, None),
    hashes: dict[str, str | None] | None = None,
    serve_only: ServeOnlyInfo | None = None,
    failures: DeploymentFailure = no_failures,
) -> ModelRow:
    base_name, broken, base_hash, base_state = base or (model.base_model, None, None, None)
    served = served_health(health, serving_base(model), model)
    failure = failures(model, served)
    wait = served_wait(health, serving_base(model), model)
    known = {model.base_model: base_hash} | (hashes or {})
    found, info = teardown
    availability = custom_availability(model, store)
    if base_state is not None and base_state.state in ("downloading", "importing"):
        availability = base_state
    latest_version = max(model.versions, key=lambda v: v.number, default=None)
    latest_job = jobs[0] if jobs else None
    current = model.current_version
    ready = candidate(model)
    updated = latest_moment(
        model.created_at,
        model.updated_at,
        latest_version.created_at if latest_version else None,
        latest_job.finished_at or latest_job.started_at or latest_job.created_at if latest_job else None,
    )
    shown = shown_version(model)
    return ModelRow(
        kind="custom",
        key=model.slug,
        name=model.name,
        avatar=avatar_of(model),
        description=model.description,
        tags=list(model.tags or []),
        base_model=model.base_model,
        availability=availability,
        activity=custom_activity(model, jobs),
        deployment=deployment(
            f"v{current}" if current is not None else "Base model",
            is_deployed(model),
            served,
            [current] if is_deployed(model) and current is not None else [],
            found,
            placed(model, health),
            failure,
            wait,
        ),
        updated_at=updated,
        can_test=any(v.status == VersionStatus.READY for v in model.versions),
        update_available=False,
        current_version=current,
        error=jobs[0].error if jobs and jobs[0].status == JobStatus.FAILED else None,
        versions=version_rows(model, jobs, version_usage or {}, known, prices),
        active_jobs=sum(job.status in ACTIVE_JOB_STATUSES for job in jobs),
        ready_version=ready.number if ready is not None else None,
        next_version=upcoming_version_number(model),
        needed_bytes=needed_bytes(base_weights) if base_weights else None,
        score=held_out_score(shown) if shown is not None else None,
        metric=version_metric(shown) if shown is not None else None,
        usage=usage,
        health=custom_health(unexplained(broken, failure), base_name),
        teardown=info,
        serve_only=serve_only,
        dataset=dataset_ref(model),
    )


def base_availability(model: BaseModel, job: Job | None, settings: Settings) -> Availability:
    if model.status in (BaseModelStatus.DOWNLOADING, BaseModelStatus.IMPORTING):
        progress = running_progress(job) if job is not None else None
        state: AvailabilityState = "downloading" if model.status == BaseModelStatus.DOWNLOADING else "importing"
        return Availability(state=state, progress=progress, job_id=job.id if job else None)
    if model.status == BaseModelStatus.AVAILABLE:
        return Availability(state="available" if files_present(settings, model) else "missing")
    return Availability(state="not_downloaded", job_id=job.id if job else None)


def base_activity(job: Job | None) -> Activity:
    if job is not None and job.status in ACTIVE_JOB_STATUSES:
        return active_activity(job)
    if job is not None and job.status == JobStatus.FAILED:
        return Activity(state="failed", label=FAILED_LABELS.get(job.kind, "Job failed"), kind=job.kind, job_id=job.id)
    return Activity(state="idle", label="No active jobs")


def imported_from(model: BaseModel) -> ImportOrigin | None:
    if model.catalog_id is not None:
        return None
    kind, _, location = (model.source_path or "").partition(":")
    if kind == "s3" and location:
        return ImportOrigin(kind="s3", location=location)
    if kind == "folder" and location:
        return ImportOrigin(kind="folder", location=location)
    return ImportOrigin(kind="hub", location=model.repo) if model.repo else None


def base_row(
    model: BaseModel,
    job: Job | None,
    settings: Settings,
    health: EngineHealth,
    usage: Usage | None = None,
    context: HealthContext | None = None,
    teardown: Teardown | None = None,
    failures: DeploymentFailure = no_failures,
) -> ModelRow:
    availability = base_availability(model, job, settings)
    served = served_health(health, model.id, model)
    failure = failures(model, served)
    activity = base_activity(job)
    problem = base_health(model, job, context or HealthContext(settings=settings, hub_ok=False))
    variant = model.variant
    latest = variant.latest_revision if variant is not None else None
    weights = sum(entry["size"] for entry in model.files if entry["path"].endswith(".safetensors"))
    updated = latest_moment(model.updated_at, job.finished_at or job.created_at if job else None)
    return ModelRow(
        kind="base",
        key=model.id,
        name=model.name,
        description=model.description,
        tags=list(model.tags or []),
        base_model=None,
        availability=availability,
        activity=activity,
        deployment=deployment(
            "",
            is_deployed(model),
            served,
            [],
            teardown,
            placed(model, health),
            failure,
            served_wait(health, model.id, model),
        ),
        updated_at=updated,
        can_test=availability.state == "available" and problem is None,
        update_available=latest is not None and model.revision is not None and latest != model.revision,
        current_version=None,
        ready_version=None,
        needed_bytes=needed_bytes(weights) if weights else None,
        publisher=base_publisher(model),
        error=model.error or (job.error if job is not None and job.status == JobStatus.FAILED else None),
        size_bytes=model.size_bytes or None,
        usage=usage,
        revision=model.revision,
        health=unexplained(problem, failure),
        catalog_id=model.catalog_id,
        last_used_at=model.last_used_at or model.created_at,
        teardown=teardown_info(teardown),
        imported_from=imported_from(model),
        active_jobs=int(job is not None and job.status in ACTIVE_JOB_STATUSES),
        embedding=is_embedder(model.repo),
    )


def jobs_by(session: Session) -> tuple[dict[int, list[Job]], dict[str, Job]]:
    by_model: dict[int, list[Job]] = {}
    by_base: dict[str, Job] = {}
    for job in session.scalars(select(Job).order_by(Job.id.desc())):
        if job.model_id is not None and not is_side(job):
            by_model.setdefault(job.model_id, []).append(job)
        if job.base_model_id is not None and job.base_model_id not in by_base:
            by_base[job.base_model_id] = job
    return by_model, by_base


def base_weights(session: Session) -> dict[str, int]:
    weights: dict[str, int] = {}
    for variant in session.scalars(select(CatalogVariant).where(CatalogVariant.position == 0)):
        weights[variant.catalog_id] = variant.weights_bytes
    for model in session.scalars(select(BaseModel)):
        weights[model.id] = sum(entry["size"] for entry in model.files if entry["path"].endswith(".safetensors"))
    return weights


def row_id(row: ModelRow) -> str:
    return f"{row.kind}:{row.key}"


def variant_label(base: BaseModel, limit: ServeOnly | None) -> str | None:
    variant = base.variant
    if variant is None:
        return limit.format if limit is not None else None
    precision = variant.precision.upper()
    return precision if variant.format == SAFETENSORS else f"{variant.format.upper()} {precision}"


def replicas_of(
    engines: dict[str, list[EngineReplica]], key: str | None, pool: str | None = None
) -> list[ServingReplica]:
    found = engines.get(key, []) if key is not None else []
    return [
        ServingReplica(host=replica_host(item), pool=item.pool, state=item.state)
        for item in found
        if pool is None or item.pool == pool
    ]


def catalog_names(session: Session, bases: list[BaseModel]) -> dict[str, str]:
    ids = {base.catalog_id for base in bases if base.catalog_id}
    query = select(CatalogModel).where(CatalogModel.id.in_(ids)).options(selectinload(CatalogModel.variants))
    return {entry.id: entry.name for entry in session.scalars(query)} if ids else {}


def serving_facts(
    session: Session, settings: Settings, models: list[Model], bases: list[BaseModel]
) -> dict[str, dict[str, Any]]:
    engines = engines_by_base(session)
    names = catalog_names(session, bases)
    limits = {key: serve_only(session, settings, key) for key in {m.base_model for m in models} | {b.id for b in bases}}
    facts: dict[str, dict[str, Any]] = {
        f"custom:{model.slug}": {
            "replicas": replicas_of(engines, serving_base(model) if is_deployed(model) else None, shown_pools(model)),
            "serve_only": serve_only_info(limits.get(model.base_model)),
        }
        for model in models
    }
    for base in bases:
        facts[f"base:{base.id}"] = {
            "replicas": replicas_of(engines, base.id, shown_pools(base)),
            "serve_only": serve_only_info(limits.get(base.id)),
            "catalog_name": names.get(base.catalog_id or ""),
            "variant_label": variant_label(base, limits.get(base.id)),
        }
    return facts


def all_rows(
    session: Session, settings: Settings, store: ArtifactStore, health: EngineHealth, context: HealthContext
) -> list[ModelRow]:
    by_model, by_base = jobs_by(session)
    weights = base_weights(session)
    usage = usage_index(session)
    prices = load_prices(session)
    teardowns = list(session.scalars(select(Teardown)))
    parents = {teardown.id: teardown.name for teardown in teardowns}
    custom_teardowns = {item.model_id: item for item in teardowns if item.model_id is not None}
    base_teardowns = {item.base_model_id: item for item in teardowns if item.base_model_id is not None}
    bases_found = list(session.scalars(select(BaseModel).options(selectinload(BaseModel.variant))))
    failures = deployment_failures(failure_index(session))
    base_rows = [
        base_row(
            base,
            by_base.get(base.id),
            settings,
            health,
            usage.base.get(base.id),
            context,
            base_teardowns.get(base.id),
            failures,
        )
        for base in bases_found
    ]

    def custom_teardown(model: Model) -> tuple[Teardown | None, TeardownInfo | None]:
        found = custom_teardowns.get(model.id)
        part_of = parents.get(found.parent_id) if found is not None and found.parent_id is not None else None
        return found, teardown_info(found, part_of)

    bases = {
        base.id: (
            base.name,
            row.health,
            content_hash(base.files) if base.status == BaseModelStatus.AVAILABLE else None,
            row.availability,
        )
        for base, row in zip(bases_found, base_rows, strict=True)
    }
    hashes = {key: found[2] for key, found in bases.items()}
    loaded = select(Model).options(
        selectinload(Model.versions).selectinload(Version.dataset_version),
        selectinload(Model.dataset).selectinload(Dataset.versions),
    )
    models = list(session.scalars(loaded))
    facts = serving_facts(session, settings, models, bases_found)
    rows = [
        custom_row(
            model,
            by_model.get(model.id, []),
            store,
            health,
            weights.get(model.base_model),
            usage.custom.get(model.id),
            usage.versions,
            bases.get(model.base_model),
            prices,
            custom_teardown(model),
            hashes,
            failures=failures,
        )
        for model in models
    ]
    rows += base_rows
    custom_keys = dict(
        session.execute(
            select(KeyScope.model_id, func.count()).where(KeyScope.model_id.is_not(None)).group_by(KeyScope.model_id)
        ).all()
    )
    base_keys = dict(
        session.execute(
            select(KeyScope.base_model_id, func.count())
            .where(KeyScope.base_model_id.is_not(None))
            .group_by(KeyScope.base_model_id)
        ).all()
    )
    slugs = dict(session.execute(select(Model.slug, Model.id)).all())
    sent = sent_runs(session)
    every = session.scalar(select(func.count()).select_from(ApiKey).where(ApiKey.all_models.is_(True))) or 0
    counts = {
        row_id(row): every
        + (custom_keys.get(slugs.get(row.key), 0) if row.kind == "custom" else base_keys.get(row.key, 0))
        for row in rows
    }
    engines = shared_engines(session)
    rows = [
        row.model_copy(
            update=facts.get(row_id(row), {})
            | {"key_count": counts[row_id(row)]}
            | ({"data_sent": sent.get(row.key, [])} if row.kind == "custom" else {})
            | engine_update(row, engines.get(row.key))
        )
        for row in rows
    ]
    return sorted(rows, key=lambda row: row.updated_at, reverse=True)


def engine_of(rows: list[DeploymentRow]) -> EngineClass | None:
    setter = strongest(rows)
    if setter is None or len(rows) < 2:
        return None
    owner = owner_row(setter)
    return EngineClass(gpu_class=class_of(setter), set_by=owner.name, set_by_key=served_name(owner))


def shared_engines(session: Session) -> dict[str, EngineClass]:
    found: dict[str, EngineClass] = {}
    for (pool, _), rows in deployments_by_engine(session).items():
        engine = engine_of(rows)
        if engine is not None:
            found |= {served_name(owner_row(row)): engine for row in rows if row.pool == pool}
    return found


def engine_update(row: ModelRow, engine: EngineClass | None) -> dict[str, Any]:
    if engine is None:
        return {}
    return {"deployment": row.deployment.model_copy(update={"engine": engine})}


def model_job(session: Session, base_model_id: str) -> Job | None:
    return session.scalar(select(Job).where(Job.base_model_id == base_model_id).order_by(Job.id.desc()).limit(1))
