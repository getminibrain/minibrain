from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from minibrain.api.access import viewer
from minibrain.api.deps import SessionDep
from minibrain.api.jobs import get_job
from minibrain.api.schemas import (
    ComparableRun,
    CountedMetrics,
    EvalPoint,
    JobMetrics,
    PreviousTraining,
    TrainingMetrics,
    TrainPoint,
    TransferMetrics,
)
from minibrain.jobs.metrics import (
    COUNTED,
    MAX_POINTS,
    PREVIOUS_POINTS,
    STEP,
    TRANSFER,
    comparable_runs,
    default_comparison,
    latest_data,
    latest_eta,
    rising_from,
    thinned,
    training_run,
)
from minibrain.registry.models import Job, JobKind, JobStatus, now
from minibrain.registry.service import NotFoundError

router = APIRouter(prefix="/api")


def number(data: dict[str, Any], key: str) -> float | None:
    value = data.get(key)
    return float(value) if isinstance(value, int | float) else None


def whole(data: dict[str, Any], key: str) -> int | None:
    value = number(data, key)
    return None if value is None else int(value)


def train_point(data: dict[str, Any]) -> TrainPoint:
    return TrainPoint(
        step=int(data["step"]),
        epoch=number(data, "epoch"),
        loss=number(data, "loss"),
        learning_rate=number(data, "learning_rate"),
        grad_norm=number(data, "grad_norm"),
        tokens_per_second=number(data, "tokens_per_second"),
        memory_bytes=whole(data, "memory_bytes"),
        elapsed_seconds=number(data, "elapsed_seconds"),
    )


def mean_speed(points: list[dict[str, Any]]) -> float | None:
    speeds = [float(p["tokens_per_second"]) for p in points if isinstance(p.get("tokens_per_second"), int | float)]
    return round(sum(speeds) / len(speeds), 1) if speeds else None


def peak_memory(points: list[dict[str, Any]]) -> int | None:
    return max((int(p["memory_bytes"]) for p in points if isinstance(p.get("memory_bytes"), int)), default=None)


def training(session: Session, job: Job) -> TrainingMetrics | None:
    run = training_run(session, job.id)
    if not run.points and not run.evals:
        return None
    latest = latest_data(session, job.id, (STEP,)) or {}
    left = latest_eta(session, job.id, now())
    return TrainingMetrics(
        points=[train_point(point) for point in thinned(run.points, MAX_POINTS)],
        evals=[EvalPoint.model_validate(point) for point in run.evals],
        step=whole(latest, "step"),
        steps=whole(latest, "steps"),
        epoch=number(latest, "epoch"),
        eta_seconds=left.seconds if left is not None and job.status == JobStatus.RUNNING else None,
        tokens_per_second=number(latest, "tokens_per_second") if job.finished_at is None else mean_speed(run.points),
        memory_bytes=peak_memory(run.points),
        rising_from=rising_from(run.points, run.evals),
    )


def compared(session: Session, job: Job, other: Job) -> PreviousTraining | None:
    run = training_run(session, other.id)
    if not run.points or other.version is None:
        return None
    own = job.version.dataset_version_id if job.version is not None else None
    return PreviousTraining(
        job_id=other.id,
        version=other.version.number,
        same_data=other.version.dataset_version_id == own,
        points=[train_point(point) for point in thinned(run.points, PREVIOUS_POINTS)],
        evals=[EvalPoint.model_validate(point) for point in run.evals],
    )


def train_metrics(session: Session, job: Job, versus: int | None) -> JobMetrics:
    if job.model is None:
        return JobMetrics(training=training(session, job))
    live = job.model.current_version
    runs = comparable_runs(session, job)
    if versus is None:
        chosen = default_comparison(job, runs, live)
    elif versus in runs:
        chosen = runs[versus]
    else:
        raise NotFoundError(f"v{versus} of {job.model.slug} has no training run to compare with")
    return JobMetrics(
        training=training(session, job),
        previous=compared(session, job, chosen) if chosen is not None else None,
        comparable=[ComparableRun(version=number, live=number == live) for number in sorted(runs)],
    )


def transfer(session: Session, job: Job) -> TransferMetrics | None:
    data = latest_data(session, job.id, (TRANSFER,))
    if data is None:
        return None
    return TransferMetrics(
        bytes=whole(data, "bytes") or 0,
        total=whole(data, "total") or 0,
        bytes_per_second=number(data, "bytes_per_second") if job.finished_at is None else None,
        file=str(data["file"]) if data.get("file") else None,
    )


def counted(session: Session, job: Job) -> CountedMetrics | None:
    data = latest_data(session, job.id, COUNTED)
    if data is None:
        return None
    return CountedMetrics(done=whole(data, "done") or 0, total=whole(data, "total") or 0)


@router.get("/jobs/{job_id}/metrics", dependencies=[Depends(viewer)], summary="Read a job's training metrics")
def job_metrics(
    job_id: int,
    session: SessionDep,
    versus: Annotated[int | None, Query(description="Version number whose training run to compare with")] = None,
) -> JobMetrics:
    job = get_job(session, job_id)
    if job.kind == JobKind.TRAIN:
        return train_metrics(session, job, versus)
    if job.kind in (JobKind.EVAL, JobKind.JUDGE, JobKind.SQL, JobKind.GENERAL):
        return JobMetrics(counted=counted(session, job))
    return JobMetrics(transfer=transfer(session, job))
