from sqlalchemy import func, select

from minibrain.auth.roles import Role
from minibrain.jobs.queue import enqueue
from minibrain.registry.models import Job, JobKind, JobStatus
from tests.conftest import Harness
from tests.test_teardown import BASE, add_base

ADMIN_ONLY = (
    JobKind.DOWNLOAD,
    JobKind.IMPORT,
    JobKind.REPAIR,
    JobKind.VERIFY,
    JobKind.CATALOG_SYNC,
    JobKind.NAMES_MODEL,
)


def stopped_job(harness: Harness, kind: str) -> int:
    with harness.sessions() as session:
        job = enqueue(session, kind, {"base_model_id": BASE}, base_model_id=BASE)
        job.status = JobStatus.CANCELLED
        session.commit()
        return job.id


def retries_of(harness: Harness, job_id: int) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.count(Job.id)).where(Job.retry_of == job_id)) or 0)


def test_a_builder_never_restarts_a_job_only_an_admin_starts(harness: Harness) -> None:
    add_base(harness)
    builder = harness.person(Role.BUILDER)
    for kind in ADMIN_ONLY:
        job_id = stopped_job(harness, kind)
        single = builder.post(f"/api/jobs/{job_id}/retry")
        assert single.status_code == 403 and "Only an admin" in single.json()["detail"], kind
        [bulk] = builder.post("/api/jobs/retry", json={"ids": [job_id]}).json()
        assert not bulk["done"] and "Only an admin" in bulk["error"], kind
        assert retries_of(harness, job_id) == 0, kind
        assert harness.client.post(f"/api/jobs/{job_id}/retry").status_code == 201, kind
        assert retries_of(harness, job_id) == 1, kind


def queued_job(harness: Harness, kind: str) -> int:
    with harness.sessions() as session:
        job = enqueue(session, kind, {"base_model_id": BASE}, base_model_id=BASE)
        session.commit()
        return job.id


def status_of(harness: Harness, job_id: int) -> str | None:
    with harness.sessions() as session:
        found = session.get(Job, job_id)
        return found.status if found is not None else None


def test_a_builder_never_cancels_or_deletes_a_job_only_an_admin_starts(harness: Harness) -> None:
    add_base(harness)
    builder = harness.person(Role.BUILDER)
    for kind in ADMIN_ONLY:
        job_id = queued_job(harness, kind)
        single = builder.post(f"/api/jobs/{job_id}/cancel")
        assert single.status_code == 403 and "Only an admin cancels" in single.json()["detail"], kind
        [bulk] = builder.post("/api/jobs/cancel", json={"ids": [job_id]}).json()
        assert not bulk["done"] and "Only an admin cancels" in bulk["error"], kind
        [gone] = builder.post("/api/jobs/delete", json={"ids": [job_id], "cancel_jobs": True}).json()
        assert not gone["done"] and "Only an admin deletes" in gone["error"], kind
        assert status_of(harness, job_id) == JobStatus.QUEUED, kind
        assert harness.client.post(f"/api/jobs/{job_id}/cancel").status_code == 200, kind
        [deleted] = harness.client.post("/api/jobs/delete", json={"ids": [job_id]}).json()
        assert deleted["done"] and status_of(harness, job_id) is None, kind
