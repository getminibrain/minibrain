import io
import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.artifacts import ArtifactStore, Packing
from minibrain.jobs.removal import referenced
from minibrain.models.health import CANT_RUN, NO_MEMORY
from minibrain.registry.compute import ENGINE_FRESH, record_node
from minibrain.registry.files import ArtifactKind, register
from minibrain.registry.models import Artifact, EngineReplica, now
from minibrain.serve.engine_output import (
    CRASHED,
    FETCH_FAILED,
    KILLED,
    LOG_FOLDER,
    PORT_IN_USE,
    START_TIMEOUT,
    UNRESPONSIVE,
    WEIGHTS_MISSING,
    FailureReport,
    Reporter,
    log_path,
    read_log,
)

FAILED = "failed"
RECOVERED = frozenset({"ready", "stopped"})
FORGET_FAILURES = timedelta(days=7)
KEEP_FAILURES = 5

log = logging.getLogger("minibrain.engines")

LABELS = {
    NO_MEMORY: "Out of memory",
    WEIGHTS_MISSING: "Weights missing",
    FETCH_FAILED: "Could not fetch weights",
    PORT_IN_USE: "Port in use",
    CANT_RUN: "Can't run here",
    START_TIMEOUT: "Did not start in time",
    UNRESPONSIVE: "Stopped responding",
    KILLED: "Stopped by the system",
    CRASHED: "Crashed",
}
ADVICE = {
    NO_MEMORY: (
        "The model needs more memory than the machine has free. Deploy a smaller base or a quantized variant, stop "
        "other models on that machine, or deploy to a pool with more memory."
    ),
    WEIGHTS_MISSING: (
        "Its weight files are missing or unreadable on that machine. Repair or download the base model again on its "
        "model page, then retry."
    ),
    FETCH_FAILED: (
        "The machine could not copy the weights from the coordinator or the bucket. Check that it reaches them "
        "and has disk "
        "space, then retry."
    ),
    PORT_IN_USE: (
        "Another process holds the port the engine listens on. Stop that process or restart minibrain on that "
        "machine, then retry."
    ),
    CANT_RUN: (
        "That machine lacks something the engine needs; the message names it. Install it there, or deploy to "
        "another pool."
    ),
    START_TIMEOUT: (
        "It was still loading when its time to start ran out. A slow disk or a model too large for the machine does "
        "this: deploy a smaller base, or deploy to a faster pool."
    ),
    UNRESPONSIVE: (
        "The engine froze: its process was running but did nothing, so minibrain stopped it and starts it again by "
        "itself. If it keeps happening, its log shows the last thing it printed before it froze."
    ),
    KILLED: (
        "The operating system stopped the engine, most often because the machine ran out of memory. Deploy a "
        "smaller base or a quantized variant, or deploy to a pool with more memory."
    ),
    CRASHED: "The engine stopped on its own. Its log shows the last thing it printed; retry once the cause is fixed.",
}


def label_of(reason: str | None) -> str:
    return LABELS.get(reason or CRASHED, LABELS[CRASHED])


def advice_of(reason: str | None) -> str:
    return ADVICE.get(reason or CRASHED, ADVICE[CRASHED])


def reason_of(code: str | None) -> str:
    return code if code in LABELS else CANT_RUN


def drop_log(session: Session, store: ArtifactStore, artifact_id: str | None) -> None:
    if artifact_id is None or referenced(session, artifact_id):
        return
    artifact = session.get(Artifact, artifact_id)
    if artifact is not None:
        session.delete(artifact)
    store.delete(artifact_id)


def keep_log(session: Session, store: ArtifactStore, replica: EngineReplica, text: str) -> None:
    stored = store.put_stream(io.BytesIO(text.encode()))
    register(session, stored.id, ArtifactKind.LOG, Packing.FILE, f"engine-{replica.id}.log", stored.size)
    before = replica.log_artifact_id
    replica.log_artifact_id = stored.id
    session.flush()
    if before != stored.id:
        drop_log(session, store, before)


def note_failure(
    session: Session,
    store: ArtifactStore,
    replica: EngineReplica,
    reason: str,
    error: str | None,
    exit_code: int | None = None,
    tail: list[str] | None = None,
    log: str | None = None,
) -> None:
    replica.state = FAILED
    replica.reason = reason
    replica.error = error or replica.error
    replica.exit_code = exit_code if exit_code is not None else replica.exit_code
    replica.tail = tail or replica.tail
    replica.failed_at = replica.failed_at or now()
    if log:
        keep_log(session, store, replica, log)


def clear_failure(session: Session, store: ArtifactStore, replica: EngineReplica) -> None:
    if replica.failed_at is None:
        return
    logged = replica.log_artifact_id
    replica.reason = None
    replica.error = None
    replica.exit_code = None
    replica.tail = None
    replica.failed_at = None
    replica.log_artifact_id = None
    session.flush()
    drop_log(session, store, logged)


def forget_failures(session: Session, store: ArtifactStore, pool: str, base: str) -> None:
    query = (
        select(EngineReplica)
        .where(EngineReplica.pool == pool, EngineReplica.base_model == base, EngineReplica.failed_at.is_not(None))
        .order_by(EngineReplica.failed_at.desc())
        .offset(KEEP_FAILURES)
    )
    fresh = now() - ENGINE_FRESH
    for replica in list(session.scalars(query)):
        if replica.seen_at < fresh:
            logged = replica.log_artifact_id
            session.delete(replica)
            session.flush()
            drop_log(session, store, logged)


def record_failure(session: Session, store: ArtifactStore, report: FailureReport) -> EngineReplica:
    replica = session.get(EngineReplica, report.id)
    if replica is None:
        node = record_node(session, report.pool, report.host, "engine", {})
        replica = EngineReplica(
            id=report.id,
            node_id=node.id,
            pool=report.pool,
            base_model=report.base_model,
            engine=report.engine,
            url=report.url,
            state=FAILED,
            managed=True,
        )
        session.add(replica)
    replica.seen_at = now()
    note_failure(session, store, replica, report.reason, report.error, report.exit_code, report.tail, report.log)
    session.flush()
    forget_failures(session, store, report.pool, report.base_model)
    return replica


def saver(sessions: sessionmaker[Session], store: ArtifactStore) -> Reporter:
    def save(report: FailureReport) -> None:
        log.warning("%s", report.error)
        with sessions() as session:
            record_failure(session, store, report)
            session.commit()

    return save


def take_restart(replica: EngineReplica) -> bool:
    asked = bool(replica.restart_requested)
    replica.restart_requested = False
    return asked


def alive(replica: EngineReplica, moment: datetime | None = None) -> bool:
    return replica.seen_at >= (moment or now()) - ENGINE_FRESH


def restartable(replica: EngineReplica) -> bool:
    return replica.state == FAILED and replica.exit_code is None and alive(replica)


Failures = dict[tuple[str, str], EngineReplica]


def failure_index(session: Session) -> Failures:
    moments: list[tuple[datetime, int, EngineReplica | None, tuple[str, str]]] = []
    for replica in session.scalars(select(EngineReplica)):
        where = (replica.pool, replica.base_model)
        if replica.failed_at is not None:
            moments.append((replica.failed_at, 1, replica, where))
        elif replica.state in RECOVERED:
            moments.append((replica.started_at, 0, None, where))
    found: dict[tuple[str, str], EngineReplica | None] = {}
    for _, _, replica, where in sorted(moments, key=lambda item: (item[0], item[1])):
        found[where] = replica
    return {where: replica for where, replica in found.items() if replica is not None}


def last_failure(failures: Failures, base: str, pool: str, since: datetime | None) -> EngineReplica | None:
    found = failures.get((pool, base))
    if found is None or found.failed_at is None or (since is not None and found.failed_at < since):
        return None
    return found


def local_log(home: Path, replica: EngineReplica) -> Path:
    return log_path(home / LOG_FOLDER, replica.id)


def log_text(home: Path, store: ArtifactStore, replica: EngineReplica) -> str | None:
    local = read_log(local_log(home, replica))
    if local is not None:
        return local
    if replica.log_artifact_id is not None and store.has(replica.log_artifact_id):
        with store.open(replica.log_artifact_id) as stream:
            return stream.read().decode(errors="replace")
    return None


def forget_old(session: Session, store: ArtifactStore) -> int:
    moment = now()
    stale = select(EngineReplica.id, EngineReplica.log_artifact_id).where(
        EngineReplica.failed_at.is_not(None), EngineReplica.seen_at < moment - FORGET_FAILURES
    )
    found = list(session.execute(stale))
    if not found:
        return 0
    session.execute(delete(EngineReplica).where(EngineReplica.id.in_([key for key, _ in found])))
    session.flush()
    for _, logged in found:
        drop_log(session, store, logged)
    return len(found)
