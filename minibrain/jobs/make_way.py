from collections.abc import Collection
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from minibrain.registry.compute import node_id
from minibrain.registry.models import Job, JobKind, JobStatus, Worker

BACKGROUND_PRIORITY = -1
BACKGROUND_KINDS = frozenset({JobKind.GENERAL})
WAITED = timedelta(seconds=30)


def gives_way(job: Job) -> bool:
    return job.kind in BACKGROUND_KINDS and not job.pause_requested and not job.cancel_requested


def waiting_behind(session: Session, job: Job, moment: datetime, passed: Collection[int]) -> Job | None:
    worker = session.get(Worker, job.lease_owner) if job.lease_owner else None
    if worker is None:
        return None
    machine = node_id(worker.pool, worker.host)
    found = select(Job).where(
        Job.status == JobStatus.QUEUED,
        Job.kind.not_in(BACKGROUND_KINDS),
        Job.kind.in_(worker.kinds),
        Job.run_after <= moment - WAITED,
        or_(Job.pool.is_(None), Job.pool == worker.pool),
        or_(Job.pinned_node.is_(None), Job.pinned_node == machine, Job.pinned_until <= moment),
        Job.id.not_in(passed),
    )
    return session.scalar(found.order_by(Job.priority.desc(), Job.id).limit(1))
