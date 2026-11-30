from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.registry.models import Job, JobKind, JobStatus

RUNS = "runs"


def merged_runs(jobs: list[Job]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for job in sorted(jobs, key=lambda item: item.id):
        found |= {str(key): dict(value) for key, value in ((job.result or {}).get(RUNS) or {}).items()}
    return found


def finished_sql_jobs(session: Session, **where: Any) -> list[Job]:
    query = select(Job).where(Job.kind == JobKind.SQL, Job.status == JobStatus.SUCCEEDED)
    for name, value in where.items():
        query = query.where(getattr(Job, name) == value)
    return list(session.scalars(query.order_by(Job.id)))


def version_runs(session: Session, version_id: int) -> dict[str, dict[str, Any]]:
    return merged_runs(finished_sql_jobs(session, version_id=version_id))
