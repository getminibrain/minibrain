import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import ColumnElement, and_, false, func, or_, select
from sqlalchemy.orm import Session, joinedload
from starlette.concurrency import run_in_threadpool

from minibrain.api.access import builder, facts_of, still_allowed, viewer
from minibrain.api.deps import GpusDep, QueueDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.document_access import reads_kept
from minibrain.api.exports import reused_export
from minibrain.api.job_facts import TRAINING_METHODS, job_setup
from minibrain.api.job_rows import list_extras
from minibrain.api.job_sorting import JobSort, job_keyset
from minibrain.api.job_waits import job_wait
from minibrain.api.key_reach import covered_jobs
from minibrain.api.owners import custom_owned, custom_token, split_token
from minibrain.api.path_ids import whole_number
from minibrain.api.schemas import (
    JobActionResult,
    JobDeletion,
    JobDetail,
    JobEventInfo,
    JobFacets,
    JobIds,
    JobInfo,
    JobPage,
)
from minibrain.api.sorting import CURSOR_PATTERN, FILTER_VALUES, Order, keyset_rows
from minibrain.api.views import job_detail, job_info
from minibrain.artifacts import ArtifactStore
from minibrain.auth.identity import current_actor, current_role
from minibrain.auth.roles import Role, allows
from minibrain.jobs.checkpoints import resumed_from
from minibrain.jobs.metrics import device_of, fallback_of
from minibrain.jobs.output import SOURCES, level_of
from minibrain.jobs.queue import JobStateError, SqlJobQueue, add_state, refuse_orphan
from minibrain.jobs.removal import DeleteRefused, Leftovers, active_refusal, kept_by, remove_job
from minibrain.ml.methods import SFT
from minibrain.models.deployments import is_deployed
from minibrain.policy import PolicyError
from minibrain.registry.compute import pool_of_host
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    FINAL_JOB_STATUSES,
    Artifact,
    AuditEvent,
    BaseModel,
    CatalogVariant,
    DatasetVersion,
    Job,
    JobEvent,
    JobKind,
    JobStatus,
    Model,
    Version,
    VersionExport,
    Worker,
    now,
)
from minibrain.registry.service import NotFoundError
from minibrain.settings import Settings
from minibrain.tasks.rebasing import rebase_of_job

router = APIRouter(prefix="/api")

EVENT_POLL_SECONDS = 0.5
RECHECK_SECONDS = 10.0
EVENT_BATCH = 500
JOB_PAGE = 50
JOB_PAGE_MAX = 200

Facet = Literal["status", "model", "kind", "method"]


def get_job(session: SessionDep, job_id: int) -> Job:
    job = session.get(Job, job_id)
    if job is None:
        raise NotFoundError(f"No job {job_id}")
    return job


@dataclass(frozen=True)
class JobFilter:
    models: list[str]
    kinds: list[str]
    methods: list[str]
    statuses: list[str]
    ids: list[int]
    q: str
    since: datetime | None
    until: datetime | None


def job_filter(
    model: Annotated[list[str] | None, Query(max_length=FILTER_VALUES)] = None,
    kind: Annotated[list[str] | None, Query(max_length=FILTER_VALUES)] = None,
    method: Annotated[list[str] | None, Query(max_length=FILTER_VALUES)] = None,
    status: Annotated[list[str] | None, Query(max_length=FILTER_VALUES)] = None,
    ids: Annotated[list[int] | None, Query(alias="id", max_length=FILTER_VALUES)] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    since: datetime | None = None,
    until: datetime | None = None,
) -> JobFilter:
    return JobFilter(
        models=model or [],
        kinds=kind or [],
        methods=method or [],
        statuses=status or [],
        ids=ids or [],
        q=q.strip(),
        since=since,
        until=until,
    )


FilterDep = Annotated[JobFilter, Depends(job_filter)]


def text_match(text: str) -> ColumnElement[bool]:
    term = text.removeprefix("#")
    named = select(Model.id).where(
        or_(Model.name.icontains(term, autoescape=True), Model.slug.icontains(term, autoescape=True))
    )
    matches = [
        Job.model_id.in_(named),
        Job.model_name.icontains(term, autoescape=True),
        Job.model_slug.icontains(term, autoescape=True),
        Job.base_model_key.icontains(term, autoescape=True),
    ]
    number = whole_number(term)
    if number is not None:
        matches.append(Job.id == number)
    return or_(*matches)


def stored_method() -> ColumnElement[str]:
    return Job.params["recipe"]["method"].as_string()


def method_match(methods: list[str]) -> ColumnElement[bool]:
    known = [method for method in methods if method in TRAINING_METHODS]
    if not known:
        return false()
    stored = stored_method()
    picked = or_(stored.in_(known), stored.is_(None)) if SFT in known else stored.in_(known)
    return and_(Job.kind == JobKind.TRAIN, picked)


def conditions(filters: JobFilter, skip: Facet | None = None) -> list[ColumnElement[bool]]:
    where: list[ColumnElement[bool]] = []
    if filters.models and skip != "model":
        where.append(or_(*(custom_owned(Job.model_slug, Job.model_id, token) for token in filters.models)))
    if filters.statuses and skip != "status":
        where.append(Job.status.in_(filters.statuses))
    if filters.kinds and skip != "kind":
        where.append(Job.kind.in_(filters.kinds))
    if filters.methods and skip != "method":
        where.append(method_match(filters.methods))
    if filters.ids:
        where.append(Job.id.in_(filters.ids))
    if filters.q:
        where.append(text_match(filters.q))
    if filters.since is not None:
        where.append(Job.created_at >= filters.since)
    if filters.until is not None:
        where.append(Job.created_at < filters.until)
    return where


def count_jobs(session: Session, where: list[ColumnElement[bool]]) -> int:
    return session.scalar(select(func.count()).select_from(Job).where(*where)) or 0


@router.get("/jobs", dependencies=[Depends(viewer)], summary="List jobs")
def list_jobs(
    session: SessionDep,
    filters: FilterDep,
    limit: int = JOB_PAGE,
    cursor: Annotated[str | None, Query(pattern=CURSOR_PATTERN)] = None,
    sort: JobSort = "id",
    order: Order = "desc",
) -> JobPage:
    where = conditions(filters) + covered_jobs(session)
    size = max(1, min(limit, JOB_PAGE_MAX))
    loads = (
        joinedload(Job.model),
        joinedload(Job.version).joinedload(Version.dataset_version).joinedload(DatasetVersion.dataset),
        joinedload(Job.version).joinedload(Version.dataset_version).joinedload(DatasetVersion.base),
        joinedload(Job.base_model).joinedload(BaseModel.variant).joinedload(CatalogVariant.model),
    )
    keyset = job_keyset(sort, order, cursor)
    found = keyset_rows(session, select(Job).options(*loads).where(*where), keyset, cursor, size)
    shown: list[Job] = [row[0] for row in found.rows]
    infos = [job_info(job) for job in shown]
    extras = list_extras(session, shown, {info.id: info.score for info in infos})
    return JobPage(
        items=[info.model_copy(update=extras[info.id]) for info in infos],
        next_cursor=keyset.encode(found.last) if found.more and found.last is not None else None,
        total=count_jobs(session, where),
    )


@router.get("/jobs/facets", dependencies=[Depends(viewer)], summary="Count jobs by filter")
def job_facets(session: SessionDep, filters: FilterDep) -> JobFacets:
    by_status = select(Job.status, func.count()).where(*conditions(filters, "status")).group_by(Job.status)
    by_kind = select(Job.kind, func.count()).where(*conditions(filters, "kind")).group_by(Job.kind)
    method = func.coalesce(stored_method(), SFT)
    by_method = (
        select(method, func.count()).where(Job.kind == JobKind.TRAIN, *conditions(filters, "method")).group_by(method)
    )
    token = custom_token(Job.model_slug, Job.model_id)
    by_model = (
        select(token, func.count(), func.max(Job.model_name))
        .where(Job.model_slug.is_not(None), *conditions(filters, "model"))
        .group_by(token)
    )
    found = list(session.execute(by_model))
    live = set(session.scalars(select(Model.slug).where(Model.slug.in_([row[0] for row in found]))))
    return JobFacets(
        total=count_jobs(session, conditions(filters)),
        statuses={status: count for status, count in session.execute(by_status)},
        models={str(slug): count for slug, count, _ in found},
        kinds={kind: count for kind, count in session.execute(by_kind)},
        methods={str(name): count for name, count in session.execute(by_method)},
        deleted_models={str(slug): str(name or split_token(slug)[0]) for slug, _, name in found if slug not in live},
    )


def serving(job: Job) -> bool:
    model, version = job.model, job.version
    return model is not None and version is not None and is_deployed(model) and model.current_version == version.number


def worker_place(session: Session, job: Job) -> dict[str, str | None]:
    attempt = max(job.attempts, key=lambda item: item.number, default=None)
    if attempt is not None and attempt.node_id:
        pool, _, host = attempt.node_id.partition("/")
        return {"host": host, "pool": pool}
    worker = session.get(Worker, attempt.worker) if attempt is not None else None
    if worker is None:
        return {"host": None, "pool": job.pool}
    return {"host": worker.host, "pool": pool_of_host(session, worker.host)}


@router.get(
    "/jobs/{job_id}",
    dependencies=[Depends(viewer)],
    summary="Read a job",
    description="A queued job also says, per pool, whether it would start there next or why it waits.",
)
def read_job(job_id: int, session: SessionDep, gpus: GpusDep) -> JobDetail:
    job = get_job(session, job_id)
    context = {
        "device": device_of(session, job.id),
        "fallback": fallback_of(session, job.id),
        "resumed_from": resumed_from(session, job),
        **worker_place(session, job),
        "live": serving(job),
        "setup": job_setup(session, job),
        "rebase": rebase_of_job(session, job),
        "wait": job_wait(session, gpus, job),
    }
    found = job_detail(job).model_copy(update=context)
    return found if reads_kept(session, job.model_id) else found.model_copy(update={"result": None, "outputs": {}})


def event_info(event: JobEvent) -> JobEventInfo:
    return JobEventInfo(
        id=event.id,
        attempt=event.attempt,
        kind=event.kind,
        source=SOURCES.get(event.kind, "library"),
        level=level_of(event.level),
        name=event.name,
        message=event.message,
        data=event.data,
        at=event.at,
    )


def events_after(request: Request, job_id: int, after: int) -> tuple[list[JobEventInfo], bool]:
    with request.app.state.sessions() as session:
        status = session.scalar(select(Job.status).where(Job.id == job_id))
        if status is None:
            raise NotFoundError(f"No job {job_id}")
        query = select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.id > after).order_by(JobEvent.id)
        events = [event_info(event) for event in session.scalars(query.limit(EVENT_BATCH))]
        return events, status in FINAL_JOB_STATUSES


@router.get("/jobs/{job_id}/events", response_class=StreamingResponse, dependencies=[Depends(viewer)])
async def stream_events(job_id: int, request: Request, session: SessionDep, after: int = 0) -> StreamingResponse:
    await run_in_threadpool(get_job, session, job_id)
    await run_in_threadpool(session.close)
    facts = facts_of(request.scope)

    async def stream() -> AsyncIterator[str]:
        cursor = after
        checked = time.monotonic()
        while not await request.is_disconnected():
            if time.monotonic() - checked >= RECHECK_SECONDS:
                if not await run_in_threadpool(still_allowed, request.app.state, facts, Role.VIEWER):
                    yield f"event: signed_out\ndata: {json.dumps({'job': job_id})}\n\n"
                    return
                checked = time.monotonic()
            events, finished = await run_in_threadpool(events_after, request, job_id, cursor)
            for event in events:
                cursor = event.id
                yield f"id: {event.id}\ndata: {event.model_dump_json()}\n\n"
            if finished and not events:
                yield f"event: end\ndata: {json.dumps({'job': job_id})}\n\n"
                return
            if not events:
                await asyncio.sleep(EVENT_POLL_SECONDS)

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)


def audit(session: Session, action: str, subject: Job, **detail: Any) -> None:
    owner = subject.model_slug or subject.base_model_key
    facts = {"name": f"Job #{subject.id}", "kind": subject.kind} | ({"model": owner} if owner else {}) | detail
    session.add(AuditEvent(actor=current_actor(), action=action, target=f"job:{subject.id}", detail=facts))


def cancel(session: Session, queue: SqlJobQueue, job: Job, **detail: Any) -> None:
    before = job.status
    queue.cancel(session, job)
    audit(session, "job.cancel", job, status=before, **detail)


def pause(session: Session, queue: SqlJobQueue, job: Job) -> None:
    before = job.status
    queue.pause(session, job)
    audit(session, "job.pause", job, status=before)


def resume(session: Session, queue: SqlJobQueue, job: Job) -> None:
    queue.resume(session, job)
    audit(session, "job.resume", job, node=job.pinned_node)


def canceller(session: Session, queue: SqlJobQueue, cancel_jobs: bool) -> Callable[[Job], None] | None:
    if not cancel_jobs:
        return None
    return lambda job: cancel(session, queue, job, reason="delete")


def retry(session: Session, queue: SqlJobQueue, job: Job) -> Job:
    again = queue.retry(session, job)
    audit(session, "job.retry", job, job=again.id)
    return again


DOWNLOADED = "artifact.download"
DOWNLOAD_QUIET = timedelta(hours=1)
ADMIN_KINDS = frozenset(
    {JobKind.DOWNLOAD, JobKind.IMPORT, JobKind.REPAIR, JobKind.VERIFY, JobKind.CATALOG_SYNC, JobKind.NAMES_MODEL}
)
ADMIN_ONLY = "Only an admin {action} a {kind} job, as only an admin starts one"


def require_admin_for(job: Job, action: str) -> None:
    if job.kind in ADMIN_KINDS and not allows(current_role(), Role.ADMIN):
        raise PolicyError(ADMIN_ONLY.format(action=action, kind=job.kind))


def cancel_as_caller(session: Session, queue: SqlJobQueue, job: Job) -> None:
    require_admin_for(job, "cancels")
    cancel(session, queue, job)


def retry_or_reuse(session: Session, queue: SqlJobQueue, settings: Settings, store: ArtifactStore, job: Job) -> Job:
    require_admin_for(job, "retries")
    if job.kind == JobKind.EXPORT and job.status in (JobStatus.FAILED, JobStatus.CANCELLED):
        refuse_orphan(job)
        found = reused_export(session, settings, store, job)
        if found is not None:
            return found
    return retry(session, queue, job)


def each_job(session: Session, ids: list[int], act: Callable[[Job], Job | None]) -> list[JobActionResult]:
    results: list[JobActionResult] = []
    for job_id in dict.fromkeys(ids):
        job = session.get(Job, job_id)
        if job is None:
            results.append(JobActionResult(id=job_id, done=False, status=None, error=f"No job {job_id}"))
            continue
        try:
            made = act(job)
        except (JobStateError, PolicyError) as refused:
            results.append(JobActionResult(id=job_id, done=False, status=job.status, error=str(refused)))
            continue
        retried = job_info(made) if made is not None else None
        results.append(JobActionResult(id=job_id, done=True, status=job.status, retry=retried))
    session.commit()
    return results


@router.post("/jobs/cancel", dependencies=[Depends(builder)], summary="Cancel jobs")
def cancel_jobs(body: JobIds, session: SessionDep, queue: QueueDep) -> list[JobActionResult]:
    return each_job(session, body.ids, lambda job: cancel_as_caller(session, queue, job))


@router.post(
    "/jobs/pause",
    dependencies=[Depends(builder)],
    summary="Pause training runs",
    description="Each running run saves a checkpoint and stops; each queued run waits. Other jobs are refused.",
)
def pause_jobs(body: JobIds, session: SessionDep, queue: QueueDep) -> list[JobActionResult]:
    return each_job(session, body.ids, lambda job: pause(session, queue, job))


@router.post(
    "/jobs/resume",
    dependencies=[Depends(builder)],
    summary="Resume paused training runs",
    description="Queues each paused run again on the machine that holds its checkpoint.",
)
def resume_jobs(body: JobIds, session: SessionDep, queue: QueueDep) -> list[JobActionResult]:
    return each_job(session, body.ids, lambda job: resume(session, queue, job))


@router.post("/jobs/retry", dependencies=[Depends(builder)], summary="Retry jobs")
def retry_jobs(
    body: JobIds, session: SessionDep, queue: QueueDep, settings: SettingsDep, store: StoreDep
) -> list[JobActionResult]:
    return each_job(session, body.ids, lambda job: retry_or_reuse(session, queue, settings, store, job))


@router.post("/jobs/{job_id}/cancel", dependencies=[Depends(builder)], summary="Cancel a job")
def cancel_job(job_id: int, session: SessionDep, queue: QueueDep) -> JobInfo:
    job = get_job(session, job_id)
    cancel_as_caller(session, queue, job)
    session.commit()
    return job_info(job)


@router.post(
    "/jobs/{job_id}/pause",
    dependencies=[Depends(builder)],
    summary="Pause a training run",
    description="A running run saves a checkpoint at its current step and stops, freeing its GPU; a queued run waits.",
)
def pause_job(job_id: int, session: SessionDep, queue: QueueDep) -> JobInfo:
    job = get_job(session, job_id)
    pause(session, queue, job)
    session.commit()
    return job_info(job)


@router.post(
    "/jobs/{job_id}/resume",
    dependencies=[Depends(builder)],
    summary="Resume a paused training run",
    description="Queues it again on the machine that holds its checkpoint, where it continues from that step.",
)
def resume_job(job_id: int, session: SessionDep, queue: QueueDep) -> JobInfo:
    job = get_job(session, job_id)
    resume(session, queue, job)
    session.commit()
    return job_info(job)


@router.post("/jobs/{job_id}/retry", status_code=201, dependencies=[Depends(builder)], summary="Retry a job")
def retry_job(job_id: int, session: SessionDep, queue: QueueDep, settings: SettingsDep, store: StoreDep) -> JobInfo:
    again = retry_or_reuse(session, queue, settings, store, get_job(session, job_id))
    session.commit()
    return job_info(again)


def snapshot(job: Job) -> dict[str, Any]:
    facts: dict[str, Any] = {"status": job.status}
    if job.model_name:
        facts["model_name"] = job.model_name
    if job.version_number is not None:
        facts["version"] = job.version_number
    return facts


def stop_for_delete(session: Session, queue: SqlJobQueue, job: Job, cancel_jobs: bool) -> None:
    if job.status not in ACTIVE_JOB_STATUSES or job.cancel_requested:
        return
    if not cancel_jobs:
        raise DeleteRefused(active_refusal(job), "active")
    cancel(session, queue, job, reason="delete")


def delete(session: Session, queue: SqlJobQueue, settings: Settings, job: Job, cancel_jobs: bool) -> Leftovers:
    if job.delete_requested:
        return Leftovers()
    refusal = kept_by(job)
    if refusal is not None:
        raise DeleteRefused(refusal, "in_use")
    facts = snapshot(job)
    stop_for_delete(session, queue, job, cancel_jobs)
    audit(session, "job.delete", job, **facts)
    if job.status in ACTIVE_JOB_STATUSES:
        job.delete_requested = True
        add_state(session, job, "delete requested; it goes once it stops", "warning")
        return Leftovers()
    return remove_job(session, settings.work_dir(), job)


def delete_one(
    session: Session, queue: SqlJobQueue, settings: Settings, job_id: int, cancel_jobs: bool, leftovers: Leftovers
) -> JobActionResult:
    job = session.get(Job, job_id)
    if job is None:
        return JobActionResult(id=job_id, done=False, status=None, error=f"No job {job_id}", reason="not_found")
    before = job.status
    try:
        require_admin_for(job, "deletes")
    except PolicyError as refused:
        return JobActionResult(id=job_id, done=False, status=before, error=str(refused))
    try:
        left = delete(session, queue, settings, job, cancel_jobs)
    except DeleteRefused as refused:
        return JobActionResult(id=job_id, done=False, status=before, error=str(refused), reason=refused.reason)
    leftovers.merge(left)
    return JobActionResult(id=job_id, done=True, status=before if left.removed else job.status)


@router.post("/jobs/delete", dependencies=[Depends(builder)], summary="Delete jobs")
def delete_jobs(
    body: JobDeletion, session: SessionDep, queue: QueueDep, settings: SettingsDep, store: StoreDep
) -> list[JobActionResult]:
    leftovers = Leftovers()
    ids = dict.fromkeys(body.ids)
    results = [delete_one(session, queue, settings, job_id, body.cancel_jobs, leftovers) for job_id in ids]
    session.commit()
    leftovers.clear(store)
    return results


def audit_artifact_download(session: Session, artifact: Artifact) -> None:
    actor = current_actor()
    recent = select(AuditEvent.id).where(
        AuditEvent.action == DOWNLOADED,
        AuditEvent.actor == actor,
        AuditEvent.target == artifact.id,
        AuditEvent.at >= now() - DOWNLOAD_QUIET,
    )
    if session.scalar(recent.limit(1)) is not None:
        return
    facts = {"kind": artifact.kind, "name": artifact.name, "size_bytes": artifact.size}
    session.add(AuditEvent(actor=actor, action=DOWNLOADED, target=artifact.id, detail=facts))
    session.commit()


def audit_export_download(session: Session, artifact: Artifact) -> None:
    export = session.scalar(select(VersionExport).where(VersionExport.artifact_id == artifact.id).limit(1))
    if export is None:
        audit_artifact_download(session, artifact)
        return
    version = export.version
    facts = {"name": version.model.name, "format": export.format, "sha256": artifact.id, "size_bytes": artifact.size}
    target = f"{version.model.slug}@{version.number}"
    session.add(AuditEvent(actor=current_actor(), action="version.export_download", target=target, detail=facts))
    session.commit()


def attachment(filename: str) -> str:
    plain = "".join(char for char in filename if char.isascii() and char.isprintable() and char not in '"\\').strip()
    if plain == filename:
        return f'attachment; filename="{plain}"'
    return f"attachment; filename=\"{plain or 'download'}\"; filename*=UTF-8''{quote(filename, safe='')}"


@router.get(
    "/artifacts/{artifact_id}",
    response_class=StreamingResponse,
    dependencies=[Depends(builder)],
    summary="Download a job artifact",
)
def download(artifact_id: str, session: SessionDep, store: StoreDep) -> StreamingResponse:
    artifact = session.get(Artifact, artifact_id)
    if artifact is None or not store.has(artifact_id):
        raise NotFoundError(f"artifact {artifact_id} not found")
    audit_export_download(session, artifact)
    filename = artifact.name if artifact.packing == "file" else f"{artifact.name}.tar"
    headers = {"Content-Disposition": attachment(filename)}
    return StreamingResponse(store.chunks(artifact_id), media_type="application/octet-stream", headers=headers)
