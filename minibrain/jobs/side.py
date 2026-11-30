from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from minibrain.jobs.queue import add_state
from minibrain.registry.models import Job, JobKind, JobStatus, now

LIVE = "live"
NAMING = "naming"
CONTENT_KEYS = ("items", NAMING)


def is_side(job: Job) -> bool:
    if job.kind == JobKind.GENERAL:
        return True
    return job.kind == JobKind.JUDGE and bool(job.params.get(LIVE) or job.params.get(NAMING))


def stripped(params: dict[str, Any]) -> dict[str, Any]:
    kept = {key: value for key, value in params.items() if key not in CONTENT_KEYS}
    return kept | {"items": [], "items_count": len(params.get("items") or [])}


def drop_side_jobs(session: Session, jobs: Sequence[Job]) -> None:
    for job in jobs:
        if job.kind == JobKind.JUDGE:
            job.params = stripped(job.params)
        if job.status == JobStatus.QUEUED:
            job.status = JobStatus.CANCELLED
            job.finished_at = now()
            add_state(session, job, "cancelled: its model or version is being deleted", "warning")
        else:
            job.cancel_requested = True


def blocking(session: Session, jobs: Sequence[Job]) -> list[Job]:
    drop_side_jobs(session, [job for job in jobs if is_side(job)])
    return [job for job in jobs if not is_side(job)]
