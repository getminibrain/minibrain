import logging
import secrets
import threading
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from minibrain.jobs.checkpoints import CHECKPOINT_WAIT, checkpoint_node, machine_gone, place_of, retry_node
from minibrain.jobs.make_way import BACKGROUND_KINDS, gives_way, waiting_behind
from minibrain.jobs.output import EVENT, STATE
from minibrain.jobs.policy import LEASE, backoff, policy
from minibrain.models.gpus import GRANT_NODE, Grant, on_gpus, shared
from minibrain.models.hardware import LOCAL_POOL, NodeReport, models_in_ram
from minibrain.registry.compute import node_id
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    FINAL_JOB_STATUSES,
    SIGNED_IN,
    AttemptOutcome,
    Job,
    JobAttempt,
    JobEvent,
    JobKind,
    JobStatus,
    Model,
    Node,
    Version,
    VersionStatus,
    Worker,
    now,
)
from minibrain.registry.pool_settings import TRAINING, TRAINING_KINDS, require, workload_of_job, workloads_of
from minibrain.telemetry.trace import current_trace_id

TERMINAL = tuple(str(status) for status in FINAL_JOB_STATUSES)
HELD = (JobStatus.QUEUED, JobStatus.PAUSED)
SCAN = 20
STOPPED_WITH_WORKER = "it stopped with its worker"

logger = logging.getLogger("minibrain.jobs")


class LeaseError(Exception):
    pass


class JobStateError(Exception):
    pass


class Effects(Protocol):
    def on_success(self, session: Session, job: Job) -> None: ...

    def on_failure(self, session: Session, job: Job) -> None: ...

    def on_retry(self, session: Session, job: Job) -> None: ...


class Gpus(Protocol):
    @property
    def lock(self) -> AbstractContextManager[Any]: ...

    def job_grant(self, session: Session, job: Job, report: NodeReport, node: str) -> Grant | None: ...

    def engines_waiting(self, node: str) -> list[str]: ...

    def ram_fitting(
        self, session: Session, jobs: Sequence[Job], report: NodeReport, machine: str, pool: str, moment: datetime
    ) -> tuple[Job | None, list[tuple[Job, str]]]: ...


@dataclass(frozen=True)
class Claim:
    job_id: int
    kind: str
    attempt: int
    token: str
    params: dict[str, Any]
    lease_seconds: int
    gpu: dict[str, Any] | None = None
    trace_id: str | None = None


@dataclass(frozen=True)
class Beat:
    cancel: bool
    lease_expires_at: datetime
    pause: bool = False


@dataclass(frozen=True)
class EventIn:
    kind: str
    message: str = ""
    data: dict[str, Any] | None = None
    level: str = "info"
    name: str | None = None
    at: datetime | None = None


@dataclass
class WorkerInfo:
    id: str
    host: str
    kinds: list[str] = field(default_factory=list)
    gpus: int = 1
    pool: str = LOCAL_POOL
    hardware: dict[str, Any] = field(default_factory=dict)
    serves: bool = True
    zone: str | None = None

    def report(self) -> NodeReport:
        return NodeReport.from_dict(self.hardware | {"host": self.host})


def add_event(
    session: Session,
    job: Job,
    kind: str,
    message: str,
    data: dict[str, Any] | None = None,
    level: str = "info",
    name: str | None = None,
    at: datetime | None = None,
) -> None:
    event = JobEvent(job_id=job.id, attempt=job.attempt, kind=kind, message=message, data=data, level=level, name=name)
    if at is not None:
        event.at = at if at.tzinfo is not None else at.replace(tzinfo=UTC)
    session.add(event)


def add_state(session: Session, job: Job, message: str, level: str = "info") -> None:
    add_event(session, job, STATE, message, level=level)


def starter() -> int | None:
    signed_in = SIGNED_IN.get()
    return signed_in[2] if signed_in is not None else None


def enqueue(
    session: Session,
    kind: str,
    params: dict[str, Any],
    model_id: int | None = None,
    version_id: int | None = None,
    idempotency_key: str | None = None,
    priority: int = 0,
    retry_of: int | None = None,
    base_model_id: str | None = None,
    pool: str | None = None,
) -> Job:
    existing = active_with_key(session, idempotency_key) if idempotency_key is not None else None
    if existing is not None:
        return existing
    workload = workload_of_job(kind)
    if pool is not None and workload is not None:
        require(session, pool, workload)
    rules = policy(kind)
    owner = session.get(Model, model_id) if model_id is not None else None
    version = session.get(Version, version_id) if version_id is not None else None
    values: dict[str, Any] = {
        "kind": kind,
        "params": params,
        "model_id": model_id,
        "version_id": version_id,
        "base_model_id": base_model_id,
        "model_slug": owner.slug if owner else None,
        "model_name": owner.name if owner else None,
        "version_number": version.number if version else None,
        "base_model_key": base_model_id,
        "needs_gpu": rules.needs_gpu,
        "max_attempts": rules.max_attempts,
        "idempotency_key": idempotency_key,
        "priority": priority,
        "retry_of": retry_of,
        "pool": pool,
        "outputs": {},
        "trace_id": current_trace_id(),
        "started_by_id": starter(),
    }
    if idempotency_key is None:
        job = Job(**values)
        session.add(job)
        session.flush()
    else:
        inserted = insert_once(session, values)
        if inserted is None:
            return taken_key(session, idempotency_key)
        job = inserted
    add_state(session, job, "queued")
    return job


def insert_once(session: Session, values: dict[str, Any]) -> Job | None:
    build = postgresql_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert
    return session.scalar(build(Job).values(values).on_conflict_do_nothing().returning(Job))


def taken_key(session: Session, key: str) -> Job:
    found = active_with_key(session, key)
    if found is None:
        raise JobStateError(f"another job took {key} and then finished")
    return found


def version_going(job: Job) -> bool:
    return job.version is not None and job.version.status == VersionStatus.DELETING


def orphaned(job: Job) -> bool:
    return job.owner_deleted or job.version_deleted or version_going(job)


def stopping(job: Job) -> bool:
    return job.cancel_requested or orphaned(job)


def note_orphan(session: Session, job: Job) -> None:
    if orphaned(job) and not job.cancel_requested:
        add_state(session, job, "its model or version was deleted", "warning")


def refuse_orphan(job: Job) -> None:
    name = job.model_name or job.model_slug or job.base_model_key
    if job.owner_deleted:
        raise JobStateError(f"{name} was deleted, so job {job.id} can't be retried")
    if job.version_deleted:
        raise JobStateError(f"{name} v{job.version_number} was deleted, so job {job.id} can't be retried")
    if version_going(job):
        raise JobStateError(f"{name} v{job.version_number} is being deleted, so job {job.id} can't be retried")


def retried_as(session: Session, job: Job) -> Job | None:
    return session.scalar(select(Job).where(Job.retry_of == job.id).order_by(Job.id.desc()).limit(1))


def same_work_active(session: Session, job: Job) -> Job | None:
    if job.version_id is not None:
        target = Job.version_id == job.version_id
    elif job.base_model_id is not None:
        target = Job.base_model_id == job.base_model_id
    else:
        return None
    query = select(Job).where(target, Job.kind == job.kind, Job.status.in_(ACTIVE_JOB_STATUSES))
    return session.scalar(query.order_by(Job.id).limit(1))


def retry_key(job: Job) -> str:
    if job.version_id is not None:
        return f"retry:{job.kind}:version:{job.version_id}"
    if job.base_model_id is not None:
        return f"retry:{job.kind}:base:{job.base_model_id}"
    return f"retry:{job.id}"


def active_with_key(session: Session, key: str) -> Job | None:
    return session.scalar(select(Job).where(Job.idempotency_key == key, Job.status.in_(ACTIVE_JOB_STATUSES)))


def refuse_rerun(session: Session, job: Job) -> None:
    again = retried_as(session, job)
    if again is not None:
        raise JobStateError(f"job {job.id} was already retried as job {again.id}")
    active = same_work_active(session, job)
    if active is not None:
        raise JobStateError(f"job {active.id} is already doing this work ({active.status})")


def expirable() -> Select[Job]:
    return select(Job).where(Job.status == JobStatus.RUNNING).with_for_update(skip_locked=True)


def attempt_of(job: Job) -> JobAttempt | None:
    return next((item for item in job.attempts if item.number == job.attempt), None)


def held_text(job: Job, reason: str) -> str:
    if job.pinned_node is None:
        return reason
    _, host = place_of(job.pinned_node)
    return f"{reason}; its checkpoint stays on {host}"


def same_error_twice(job: Job, error: str) -> bool:
    finished = [attempt for attempt in job.attempts if attempt.outcome != AttemptOutcome.RUNNING]
    return len(finished) >= 2 and finished[-2].error == error


class SqlJobQueue:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        effects: Effects,
        clock: Callable[[], datetime] = now,
        delay: Callable[[int], timedelta] = backoff,
        gpus: Gpus | None = None,
    ) -> None:
        self.sessions = sessions
        self.effects = effects
        self.clock = clock
        self.delay = delay
        self.gpus = gpus
        self.lock = threading.Lock()
        self.made_way: dict[int, set[int]] = {}
        self.made_way_for_engines: dict[int, set[str]] = {}

    def register(self, worker: WorkerInfo) -> None:
        with self.lock, self.sessions() as session:
            record = session.get(Worker, worker.id) or Worker(id=worker.id, host=worker.host)
            record.host = worker.host
            record.kinds = worker.kinds
            record.gpus = worker.gpus
            record.pool = worker.pool
            record.serves = worker.serves
            record.zone = worker.zone
            record.seen_at = self.clock()
            session.add(record)
            session.commit()

    def candidates(self, session: Session, worker: WorkerInfo, moment: datetime) -> Select[Job]:
        machine = node_id(worker.pool, worker.host)
        busy = session.scalar(
            select(func.count(Job.id)).where(
                Job.status == JobStatus.RUNNING, Job.lease_owner == worker.id, Job.needs_gpu.is_(True)
            )
        )
        candidate = select(Job).where(
            Job.status == JobStatus.QUEUED,
            Job.run_after <= moment,
            Job.kind.in_(worker.kinds),
            or_(Job.pool.is_(None), Job.pool == worker.pool),
            or_(Job.pinned_node.is_(None), Job.pinned_node == machine, Job.pinned_until <= moment),
        )
        if TRAINING not in workloads_of(session, worker.pool):
            candidate = candidate.where(Job.kind.not_in(TRAINING_KINDS))
        if (busy or 0) >= worker.gpus:
            candidate = candidate.where(Job.needs_gpu.is_(False))
        return candidate.order_by(Job.priority.desc(), Job.id).with_for_update(skip_locked=True)

    def fitting(
        self, session: Session, jobs: Sequence[Job], gpus: Gpus, report: NodeReport, machine: str
    ) -> tuple[Job | None, Grant | None]:
        for job in jobs:
            if not job.needs_gpu:
                return job, None
            found = gpus.job_grant(session, job, report, machine)
            if found is not None:
                return job, found
        return None, None

    def ram_fitting(
        self, session: Session, jobs: Sequence[Job], report: NodeReport, machine: str, pool: str, moment: datetime
    ) -> Job | None:
        if self.gpus is None:
            return jobs[0] if jobs else None
        chosen, refused = self.gpus.ram_fitting(session, jobs, report, machine, pool, moment)
        for job, error in refused:
            self.finish(session, job, JobStatus.FAILED, error)
        return chosen

    def claim(self, worker: WorkerInfo) -> Claim | None:
        report = worker.report()
        machine = node_id(worker.pool, worker.host)
        gpus = self.gpus if self.gpus is not None and shared(report) else None
        in_ram = models_in_ram(report)
        booked = self.gpus.lock if self.gpus is not None and (gpus is not None or in_ram) else nullcontext()
        with self.lock, booked, self.sessions() as session:
            if gpus is not None or in_ram:
                session.execute(select(Node.id).where(Node.id == machine).with_for_update())
            moment = self.clock()
            candidate = self.candidates(session, worker, moment)
            if in_ram:
                scanned = session.scalars(candidate.limit(SCAN)).all()
                chosen, grant = self.ram_fitting(session, scanned, report, machine, worker.pool, moment), None
            elif gpus is None:
                chosen, grant = session.scalar(candidate.limit(1)), None
            else:
                scanned = session.scalars(candidate.limit(SCAN)).all()
                chosen, grant = self.fitting(session, scanned, gpus, report, machine)
            if chosen is None:
                session.commit()
                return None
            token = secrets.token_urlsafe(24)
            gpu = grant.as_dict() | {GRANT_NODE: machine} if grant is not None else None
            claimed = session.scalar(
                update(Job)
                .where(Job.id == chosen.id, Job.status == JobStatus.QUEUED)
                .values(
                    status=JobStatus.RUNNING,
                    attempt=Job.attempt + 1,
                    lease_owner=worker.id,
                    lease_token=token,
                    lease_expires_at=moment + LEASE,
                    started_at=func.coalesce(Job.started_at, moment),
                    gpu=gpu,
                    pinned_node=None,
                    pinned_until=None,
                )
                .returning(Job.id)
            )
            if claimed is None:
                session.rollback()
                return None
            job = session.get(Job, claimed)
            if job is None:
                raise JobStateError(f"job {claimed} vanished during claim")
            session.refresh(job)
            session.add(
                JobAttempt(job_id=job.id, number=job.attempt, worker=worker.id, node_id=machine, started_at=moment)
            )
            on_gpu = on_gpus(grant)
            add_state(session, job, f"attempt {job.attempt} started in pool {worker.pool} ({worker.host}){on_gpu}")
            session.commit()
            return Claim(
                job_id=job.id,
                kind=job.kind,
                attempt=job.attempt,
                token=token,
                params=dict(job.params),
                lease_seconds=int(LEASE.total_seconds()),
                gpu=grant.as_dict() if grant is not None else None,
                trace_id=job.trace_id,
            )

    def leased(self, session: Session, job_id: int, token: str) -> Job:
        job = session.scalar(select(Job).where(Job.id == job_id).with_for_update())
        if job is None or job.status != JobStatus.RUNNING or job.lease_token != token:
            raise LeaseError(f"job {job_id} is not leased with this token")
        return job

    def heartbeat(self, job_id: int, token: str) -> Beat:
        with self.lock, self.sessions() as session:
            job = self.leased(session, job_id, token)
            expires = self.clock() + LEASE
            job.lease_expires_at = expires
            worker = session.get(Worker, job.lease_owner) if job.lease_owner else None
            if worker is not None:
                worker.seen_at = self.clock()
            self.make_way(session, job)
            session.commit()
            return Beat(cancel=stopping(job), lease_expires_at=expires, pause=job.pause_requested)

    def make_way(self, session: Session, job: Job) -> None:
        if not gives_way(job):
            return
        engines = self.made_way_for_engines.setdefault(job.id, set())
        engine = self.engine_waiting(job, engines)
        if engine is not None:
            engines.add(engine)
            job.pause_requested = True
            add_state(session, job, f"making way for the engine for {engine}; it carries on after", "warning")
            return
        passed = self.made_way.setdefault(job.id, set())
        waiting = waiting_behind(session, job, self.clock(), passed)
        if waiting is None:
            return
        passed.add(waiting.id)
        job.pause_requested = True
        add_state(session, job, f"making way for {waiting.kind} job {waiting.id}; it carries on after", "warning")

    def engine_waiting(self, job: Job, passed: set[str]) -> str | None:
        node = job.gpu.get(GRANT_NODE) if isinstance(job.gpu, dict) else None
        if self.gpus is None or not isinstance(node, str):
            return None
        return next((key for key in self.gpus.engines_waiting(node) if key not in passed), None)

    def queue_again(self, session: Session, job: Job) -> None:
        job.status = JobStatus.QUEUED
        job.run_after = self.clock()
        job.max_attempts = job.attempt + policy(job.kind).max_attempts
        self.release(job)
        add_state(session, job, "queued again; it carries on from its saved answers once the jobs ahead finish")

    def record(self, job_id: int, token: str, events: Sequence[EventIn]) -> None:
        with self.lock, self.sessions() as session:
            job = self.leased(session, job_id, token)
            for event in events:
                add_event(session, job, event.kind, event.message, event.data, event.level, event.name, event.at)
                progress = (event.data or {}).get("progress")
                if event.kind == EVENT and isinstance(progress, int | float):
                    job.progress = max(0.0, min(float(progress), 1.0))
            session.commit()

    def current_attempt(self, job: Job) -> JobAttempt:
        attempt = attempt_of(job)
        if attempt is None:
            raise JobStateError(f"job {job.id} has no attempt {job.attempt}")
        return attempt

    def close_attempt(self, job: Job, outcome: str, error: str | None, retryable: bool | None, log: str | None) -> None:
        attempt = self.current_attempt(job)
        attempt.outcome = outcome
        attempt.error = error
        attempt.retryable = retryable
        attempt.log_artifact_id = log or attempt.log_artifact_id
        attempt.finished_at = self.clock()

    def release(self, job: Job) -> None:
        job.lease_owner = None
        job.lease_token = None
        job.lease_expires_at = None
        job.pause_requested = False

    def hold(self, session: Session, job: Job, reason: str) -> None:
        job.status = JobStatus.PAUSED
        job.pinned_node = checkpoint_node(session, job)
        job.pinned_until = None
        self.release(job)
        add_state(session, job, held_text(job, reason))

    def finish(self, session: Session, job: Job, status: JobStatus, error: str | None = None) -> None:
        job.status = status
        job.error = error
        if error is None:
            job.error_code = None
        job.finished_at = self.clock()
        self.release(job)
        self.made_way.pop(job.id, None)
        self.made_way_for_engines.pop(job.id, None)
        if error is None:
            add_state(session, job, status, "warning" if status == JobStatus.CANCELLED else "info")
        else:
            add_state(session, job, f"{status}: {error}", "error")
        if status == JobStatus.SUCCEEDED:
            self.effects.on_success(session, job)
        else:
            self.effects.on_failure(session, job)

    def complete(
        self, job_id: int, token: str, result: dict[str, Any], outputs: dict[str, str], log: str | None
    ) -> None:
        with self.lock, self.sessions() as session:
            job = self.leased(session, job_id, token)
            if stopping(job):
                note_orphan(session, job)
                self.close_attempt(job, AttemptOutcome.CANCELLED, None, None, log)
                self.finish(session, job, JobStatus.CANCELLED)
                session.commit()
                return
            try:
                self.close_attempt(job, AttemptOutcome.SUCCEEDED, None, None, log)
                job.result = result
                job.outputs = outputs
                job.progress = 1.0
                self.finish(session, job, JobStatus.SUCCEEDED)
                session.commit()
            except Exception as error:
                session.rollback()
                logger.exception("job %s finished but its result could not be saved", job_id)
                self.reject(session, job_id, token, f"its result could not be saved: {error}", log)

    def reject(self, session: Session, job_id: int, token: str, error: str, log: str | None) -> None:
        job = self.leased(session, job_id, token)
        self.close_attempt(job, AttemptOutcome.FAILED, error, False, log)
        self.finish(session, job, JobStatus.FAILED, error)
        session.commit()

    def settle_failure(self, session: Session, job: Job, error: str, retryable: bool) -> None:
        if stopping(job):
            note_orphan(session, job)
            self.finish(session, job, JobStatus.CANCELLED)
            return
        if retryable and job.pause_requested:
            self.hold(session, job, f"paused after: {error}")
            return
        if retryable and job.attempt < job.max_attempts and not same_error_twice(job, error):
            wait = self.delay(job.attempt)
            job.status = JobStatus.QUEUED
            job.run_after = self.clock() + wait
            job.error = error
            self.release(job)
            where = self.back_to_checkpoint(session, job)
            add_state(session, job, f"retrying in {int(wait.total_seconds())} s{where}: {error}", "warning")
            return
        self.finish(session, job, JobStatus.FAILED, error)

    def back_to_checkpoint(self, session: Session, job: Job) -> str:
        node = retry_node(session, job, self.clock())
        job.pinned_node = node
        job.pinned_until = job.run_after + CHECKPOINT_WAIT if node is not None else None
        if node is None:
            return ""
        minutes = int(CHECKPOINT_WAIT.total_seconds() // 60)
        return f" on {place_of(node)[1]}, where its checkpoint is (any machine after {minutes} minutes)"

    def fail(
        self, job_id: int, token: str, error: str, retryable: bool, log: str | None, code: str | None = None
    ) -> None:
        with self.lock, self.sessions() as session:
            job = self.leased(session, job_id, token)
            outcome = AttemptOutcome.CANCELLED if stopping(job) else AttemptOutcome.FAILED
            self.close_attempt(job, outcome, error, retryable, log)
            job.error_code = code
            self.settle_failure(session, job, error, retryable)
            session.commit()

    def paused(self, job_id: int, token: str, log: str | None) -> None:
        with self.lock, self.sessions() as session:
            job = self.leased(session, job_id, token)
            if stopping(job):
                note_orphan(session, job)
                self.close_attempt(job, AttemptOutcome.CANCELLED, None, None, log)
                self.finish(session, job, JobStatus.CANCELLED)
            elif job.kind in BACKGROUND_KINDS:
                self.close_attempt(job, AttemptOutcome.PAUSED, None, None, log)
                self.queue_again(session, job)
            else:
                self.close_attempt(job, AttemptOutcome.PAUSED, None, None, log)
                self.hold(session, job, "paused")
            session.commit()

    def interrupted(self, job_id: int, token: str) -> None:
        with self.lock, self.sessions() as session:
            job = self.leased(session, job_id, token)
            self.close_attempt(job, AttemptOutcome.LOST, STOPPED_WITH_WORKER, True, None)
            if stopping(job):
                note_orphan(session, job)
                self.finish(session, job, JobStatus.CANCELLED)
            elif job.pause_requested:
                self.hold(session, job, f"paused after: {STOPPED_WITH_WORKER}")
            else:
                job.status = JobStatus.QUEUED
                job.run_after = self.clock()
                job.max_attempts += 1
                self.release(job)
                where = self.back_to_checkpoint(session, job)
                add_state(session, job, f"queued again{where}: {STOPPED_WITH_WORKER}", "warning")
            session.commit()

    def grace(self) -> int:
        with self.lock, self.sessions() as session:
            extended = self.clock() + LEASE
            running = list(session.scalars(select(Job).where(Job.status == JobStatus.RUNNING)))
            for job in running:
                if job.lease_expires_at is None or job.lease_expires_at < extended:
                    job.lease_expires_at = extended
            session.commit()
            return len(running)

    def expire(self) -> int:
        with self.lock, self.sessions() as session:
            moment = self.clock()
            expired = 0
            for job in list(session.scalars(expirable())):
                attempt = attempt_of(job)
                if attempt is None:
                    self.finish(session, job, JobStatus.FAILED, f"its run has no attempt {job.attempt} on record")
                    expired += 1
                    continue
                over_time = moment - attempt.started_at > policy(job.kind).max_runtime
                lost = job.lease_expires_at is not None and job.lease_expires_at < moment
                if not (lost or over_time):
                    continue
                error = "ran past its time limit" if over_time else "the worker stopped responding"
                self.close_attempt(job, AttemptOutcome.LOST, error, not over_time, None)
                self.settle_failure(session, job, error, retryable=not over_time)
                expired += 1
            session.commit()
            return expired

    def cancel(self, session: Session, job: Job) -> None:
        if job.status in TERMINAL:
            raise JobStateError(f"job {job.id} is already {job.status}")
        stopped = session.execute(
            update(Job)
            .where(Job.id == job.id, Job.status.in_(HELD))
            .values(status=JobStatus.CANCELLED)
            .returning(Job.id)
            .execution_options(synchronize_session=False)
        ).scalar()
        session.refresh(job)
        if stopped is not None:
            self.finish(session, job, JobStatus.CANCELLED)
            return
        if job.status in TERMINAL:
            raise JobStateError(f"job {job.id} is already {job.status}")
        job.cancel_requested = True
        add_state(session, job, "cancel requested", "warning")

    def pause(self, session: Session, job: Job) -> None:
        if job.kind != JobKind.TRAIN:
            raise JobStateError(f"job {job.id} is not a training run; only training can be paused")
        if job.status == JobStatus.PAUSED or job.pause_requested:
            raise JobStateError(f"job {job.id} is already paused")
        if job.status in TERMINAL:
            raise JobStateError(f"job {job.id} is already {job.status}")
        if job.cancel_requested:
            raise JobStateError(f"job {job.id} is being cancelled")
        held = session.execute(
            update(Job)
            .where(Job.id == job.id, Job.status == JobStatus.QUEUED)
            .values(status=JobStatus.PAUSED)
            .returning(Job.id)
            .execution_options(synchronize_session=False)
        ).scalar()
        session.refresh(job)
        if held is not None:
            self.hold(session, job, "paused before it started")
            return
        if job.status != JobStatus.RUNNING:
            raise JobStateError(f"job {job.id} is {job.status}; only a queued or running run can be paused")
        job.pause_requested = True
        add_state(session, job, "pause requested; it stops after saving a checkpoint", "warning")

    def resume(self, session: Session, job: Job) -> None:
        if job.status != JobStatus.PAUSED:
            raise JobStateError(f"job {job.id} is {job.status}; only a paused run can be resumed")
        gone = machine_gone(session, job.pinned_node)
        if gone is not None:
            raise JobStateError(gone)
        resumed = session.execute(
            update(Job)
            .where(Job.id == job.id, Job.status == JobStatus.PAUSED)
            .values(status=JobStatus.QUEUED)
            .returning(Job.id)
            .execution_options(synchronize_session=False)
        ).scalar()
        session.refresh(job)
        if resumed is None:
            raise JobStateError(f"job {job.id} is {job.status}; only a paused run can be resumed")
        job.run_after = self.clock()
        job.error = None
        job.error_code = None
        job.max_attempts = job.attempt + policy(job.kind).max_attempts
        where = f" on {place_of(job.pinned_node)[1]}, where its checkpoint is" if job.pinned_node else ""
        add_state(session, job, f"resumed; queued{where}")

    def retry(self, session: Session, job: Job) -> Job:
        if job.status not in (JobStatus.FAILED, JobStatus.CANCELLED):
            raise JobStateError(f"job {job.id} is {job.status}; only failed or cancelled jobs can be retried")
        refuse_orphan(job)
        refuse_rerun(session, job)
        again = enqueue(
            session,
            job.kind,
            dict(job.params),
            model_id=job.model_id,
            version_id=job.version_id,
            idempotency_key=retry_key(job),
            priority=job.priority,
            retry_of=job.id,
            base_model_id=job.base_model_id,
            pool=job.pool,
        )
        if again.attempt == 0:
            again.run_after = self.clock()
        self.effects.on_retry(session, again)
        return again
