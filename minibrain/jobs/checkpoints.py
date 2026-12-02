from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.ml.checkpoints import SAVED
from minibrain.registry.compute import ACTIVE, NODE_FRESH, REMOVED
from minibrain.registry.models import Job, JobEvent, JobKind, Node, Worker
from minibrain.registry.pool_settings import TRAINING, allows

STARTED = "train.start"
CHECKPOINT_WAIT = timedelta(minutes=5)


def place_of(node: str) -> tuple[str, str]:
    pool, _, host = node.partition("/")
    return pool, host


def checkpoint_node(session: Session, job: Job) -> str | None:
    saved_in = session.scalar(
        select(JobEvent.attempt)
        .where(JobEvent.job_id == job.id, JobEvent.name == SAVED)
        .order_by(JobEvent.id.desc())
        .limit(1)
    )
    attempt = next((item for item in job.attempts if item.number == saved_in), None)
    return attempt.node_id if attempt is not None else None


def machine_gone(session: Session, node: str | None) -> str | None:
    if node is None:
        return None
    pool, host = place_of(node)
    found = session.get(Node, node)
    if found is None or found.state == REMOVED:
        return (
            f"Can't resume: {host} is no longer in pool {pool}, and the checkpoint is only on that machine. "
            "Cancel this run and train again."
        )
    if not allows(session, pool, TRAINING):
        return (
            f"Can't resume: pool {pool} is no longer used for training, and the checkpoint is only on {host}. "
            "Cancel this run and train again."
        )
    return None


def takes_training(session: Session, node: str, moment: datetime) -> bool:
    pool, host = place_of(node)
    found = session.get(Node, node)
    if found is None or found.state != ACTIVE or not allows(session, pool, TRAINING):
        return False
    online = select(Worker.kinds).where(Worker.pool == pool, Worker.host == host, Worker.seen_at >= moment - NODE_FRESH)
    return any(JobKind.TRAIN in (kinds or []) for kinds in session.scalars(online))


def retry_node(session: Session, job: Job, moment: datetime) -> str | None:
    if job.kind != JobKind.TRAIN:
        return None
    node = checkpoint_node(session, job)
    return node if node is not None and takes_training(session, node, moment) else None


def resumed_from(session: Session, job: Job) -> int | None:
    data = session.scalar(
        select(JobEvent.data)
        .where(JobEvent.job_id == job.id, JobEvent.attempt == job.attempt, JobEvent.name == STARTED)
        .order_by(JobEvent.id.desc())
        .limit(1)
    )
    step = (data or {}).get("resumed_from")
    return int(step) if isinstance(step, int) else None
