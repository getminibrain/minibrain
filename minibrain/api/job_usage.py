from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from minibrain.api.access import viewer
from minibrain.api.compute import planned_peak as started_peak
from minibrain.api.deps import GpusDep, MetricsDep, SessionDep
from minibrain.api.job_facts import TRAIN_START, number
from minibrain.api.jobs import get_job, worker_place
from minibrain.api.schemas import JobUsage, MemoryPoint, RunMemory
from minibrain.jobs.device_time import CPU, GPU, device_hours, device_kind, span_seconds
from minibrain.jobs.metrics import Eta, device_of, latest_data, latest_eta
from minibrain.models.gpu_book import GpuBook, job_holder
from minibrain.models.gpus import Grant
from minibrain.models.machine_metrics import MachineSample, MetricsHistory
from minibrain.models.ram import planned_peak
from minibrain.registry.compute import node_id
from minibrain.registry.models import Job, JobKind, JobStatus, now
from minibrain.registry.prices import load_prices
from minibrain.registry.service import NotFoundError

router = APIRouter(prefix="/api")

GPU_KINDS = ("cuda", "xpu")


@dataclass(frozen=True)
class Spent:
    kind: str
    devices: int
    seconds: float
    hours: float


def devices_of(session: Session, job: Job) -> int:
    started = latest_data(session, job.id, (TRAIN_START,)) or {}
    summary = (job.result or {}).get("summary") or {}
    found = number(started, "devices") or number(summary, "devices") or 1
    return max(1, int(found))


def attempt_end(job: Job, finished: datetime | None, moment: datetime) -> datetime | None:
    if finished is not None:
        return finished
    return moment if job.status == JobStatus.RUNNING else job.finished_at


def run_seconds(job: Job, moment: datetime) -> float:
    spans = [(attempt.started_at, attempt_end(job, attempt.finished_at, moment)) for attempt in job.attempts]
    return sum(span_seconds(started, ended) for started, ended in spans if ended is not None)


def recorded(job: Job) -> Spent | None:
    version = job.version
    found = version.device_time if version is not None and job.status == JobStatus.SUCCEEDED else None
    if not found:
        return None
    return Spent(str(found["kind"]), int(found["devices"]), float(found["seconds"]), float(found["hours"]))


def spent(session: Session, job: Job, device: str | None, moment: datetime) -> Spent:
    found = recorded(job)
    if found is not None:
        return found
    devices = devices_of(session, job)
    seconds = run_seconds(job, moment)
    return Spent(device_kind(device) if device else GPU, devices, seconds, device_hours(seconds, devices))


def eta_of(session: Session, job: Job, moment: datetime) -> Eta | None:
    return latest_eta(session, job.id, moment) if job.status == JobStatus.RUNNING else None


def held_gpus(job: Job, device: str | None, devices: int) -> list[int]:
    grant = job.gpu
    if isinstance(grant, dict) and isinstance(grant.get("device"), int):
        return list(Grant.from_dict(grant).devices)
    kind, _, index = (device or "").partition(":")
    if kind not in GPU_KINDS:
        return []
    if devices == 1 and index.isdigit():
        return [int(index)]
    return list(range(devices))


def fullest_gpu(sample: MachineSample, gpus: list[int], others: dict[int, int]) -> int | None:
    found = {gpu.index: gpu.memory_used_bytes for gpu in sample.gpus}
    used = [(index, found.get(index)) for index in gpus]
    if any(value is None for _, value in used):
        return None
    return max(max(0, (value or 0) - others.get(index, 0)) for index, value in used)


def others_on(session: Session, book: GpuBook, job: Job, node: str, gpus: list[int]) -> dict[int, int]:
    if not isinstance(job.gpu, dict):
        return {}
    own = job_holder(job.id, job.kind)
    with book.lock:
        holds = book.holds(session, node)
    found: dict[int, int] = {}
    for hold in holds:
        if hold.device in gpus and hold.holder != own:
            found[hold.device] = found.get(hold.device, 0) + hold.bytes
    return found


def plan_peak(session: Session, job: Job) -> int | None:
    return started_peak(session, job) or planned_peak(job.params or {})


@dataclass(frozen=True)
class Watched:
    node: str
    gpus: list[int]
    since: datetime


def memory_of(
    session: Session, book: GpuBook, metrics: MetricsHistory, job: Job, watched: Watched, planned: int | None
) -> RunMemory:
    others = others_on(session, book, job, watched.node, watched.gpus)
    history: list[MemoryPoint] = []
    for point in metrics.history(watched.node):
        used = fullest_gpu(point.sample, watched.gpus, others) if point.at >= watched.since else None
        if used is not None:
            history.append(MemoryPoint(at=point.at, used_bytes=used))
    fresh = metrics.latest(watched.node) is not None and bool(history)
    used_now = history[-1].used_bytes if fresh else None
    return RunMemory(
        used_bytes=used_now,
        peak_bytes=max((point.used_bytes for point in history), default=None),
        others_bytes=sum(others.values()),
        over=used_now is not None and planned is not None and used_now > planned,
        history=history,
    )


def watched_of(job: Job, place: dict[str, Any], gpus: list[int]) -> Watched | None:
    attempt = max(job.attempts, key=lambda item: item.number, default=None)
    if job.status != JobStatus.RUNNING or attempt is None or not gpus or not place["pool"] or not place["host"]:
        return None
    return Watched(node_id(place["pool"], place["host"]), gpus, attempt.started_at)


def price_of(amount: float | None, hourly: float | None) -> float | None:
    return None if amount is None or hourly is None else round(amount * hourly, 4)


def job_usage(session: Session, book: GpuBook, metrics: MetricsHistory, job: Job) -> JobUsage:
    moment = now()
    place = worker_place(session, job)
    device = device_of(session, job.id)
    used = spent(session, job, device, moment)
    eta = eta_of(session, job, moment)
    estimated = device_hours(used.seconds + eta.seconds, used.devices) if eta is not None else None
    gpus = held_gpus(job, device, used.devices) if used.kind != CPU else []
    watched = watched_of(job, place, gpus)
    prices = load_prices(session)
    hourly = prices.hourly_for(place["pool"])
    planned = plan_peak(session, job)
    return JobUsage(
        pool=place["pool"],
        host=place["host"],
        gpus=gpus,
        kind=CPU if used.kind == CPU else GPU,
        devices=used.devices,
        running=job.status == JobStatus.RUNNING,
        elapsed_seconds=round(used.seconds, 1),
        eta_seconds=eta.seconds if eta is not None else None,
        finishes_at=eta.finishes_at if eta is not None else None,
        device_hours=used.hours,
        estimated_device_hours=estimated,
        hourly_price=hourly,
        currency=prices.currency if hourly is not None else None,
        cost=price_of(used.hours, hourly),
        estimated_cost=price_of(estimated, hourly),
        planned_bytes=planned,
        memory=memory_of(session, book, metrics, job, watched, planned) if watched is not None else None,
    )


@router.get(
    "/jobs/{job_id}/usage",
    dependencies=[Depends(viewer)],
    summary="Read a training run's place, memory, time and cost",
    description=(
        "Where the run trains and the GPUs it holds, GPU memory measured against the planner's estimate, elapsed time "
        "and time left from the step rate, and GPU-hours with their cost at the pool's price."
    ),
)
def read_usage(job_id: int, session: SessionDep, gpus: GpusDep, metrics: MetricsDep) -> JobUsage:
    job = get_job(session, job_id)
    if job.kind != JobKind.TRAIN:
        raise NotFoundError(f"Job {job_id} is not a training run")
    return job_usage(session, gpus, metrics, job)
