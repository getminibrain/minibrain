from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from minibrain.ml.planner import HEADROOM, REFERENCE_SEQ, Base, Machine, Need, gigabytes, settings_of, smallest_need
from minibrain.models.full_versions import base_key_of
from minibrain.models.hardware import GIB, NodeReport, half_precision, loaded_bytes, models_in_ram, needed_bytes
from minibrain.models.placement import weights_of
from minibrain.registry.compute import NODE_FRESH, node_id
from minibrain.registry.models import BaseModel, Job, JobAttempt, JobKind, JobStatus, Node, Worker

RUNTIME_BYTES = int(0.5 * GIB)
JOB_NOUNS: dict[str, str] = {
    JobKind.TRAIN: "training",
    JobKind.EVAL: "scoring",
    JobKind.JUDGE: "judging",
    JobKind.GENERAL: "general ability",
    JobKind.EXPORT: "export",
}
HEADROOM_PERCENT = round((1 - HEADROOM) * 100)
HALF_SUFFIXES = (".safetensors", ".bin")
GPU_SHARE_FALLBACK = 2 / 3


@dataclass(frozen=True)
class RamHold:
    holder: str
    bytes: int


def engine_holder(key: str) -> str:
    return f"the engine for {key}"


def job_holder(job_id: int, kind: str) -> str:
    return f"{JOB_NOUNS.get(kind, kind)} job {job_id}"


def unified(report: NodeReport) -> bool:
    return report.accelerator == "mps"


def ram_budget(report: NodeReport) -> int:
    if unified(report):
        return int(report.usable_bytes or (report.ram_bytes or 0) * GPU_SHARE_FALLBACK)
    return int((report.ram_bytes or 0) * HEADROOM)


def memory_noun(report: NodeReport) -> str:
    return "unified memory" if unified(report) else "RAM"


def budget_text(report: NodeReport) -> str:
    if unified(report):
        return f"of the {gigabytes(ram_budget(report))} macOS lets the GPU use"
    return f"after {HEADROOM_PERCENT}% headroom"


def half_weights(session: Session, key: str) -> bool:
    base = session.get(BaseModel, base_key_of(session, key))
    if base is None:
        return True
    if base.variant is not None:
        return half_precision(base.variant.format, base.variant.precision)
    return any(str(entry["path"]).endswith(HALF_SUFFIXES) for entry in base.files)


def model_ram(session: Session, key: str, report: NodeReport) -> int:
    weights = weights_of(session, key)[0]
    loaded = loaded_bytes(weights, half_weights(session, key), report.hardware())
    return needed_bytes(loaded) + RUNTIME_BYTES


def planned_peak(params: Mapping[str, Any]) -> int | None:
    recipe = params.get("recipe")
    plan = recipe.get("plan") if isinstance(recipe, dict) else None
    peak = plan.get("peak_bytes") if isinstance(plan, dict) else None
    return int(peak) if isinstance(peak, int | float) and not isinstance(peak, bool) and peak > 0 else None


def training_peak(params: Mapping[str, Any], machine: Machine) -> Need | None:
    recipe = params.get("recipe")
    found = params.get("plan_base")
    if not isinstance(recipe, dict) or not isinstance(found, dict):
        return None
    try:
        settings = settings_of(recipe, ())
        base = Base.from_dict(found)
    except (KeyError, TypeError, ValueError):
        return None
    seq = recipe.get("seq_len")
    return smallest_need(base, machine, settings, int(seq) if isinstance(seq, int) and seq > 0 else REFERENCE_SEQ)


def job_model(job: Job) -> str | None:
    key = (job.params or {}).get("base_model") or job.base_model_key
    return str(key) if key else None


def training_ram(session: Session, job: Job, report: NodeReport) -> int | None:
    params = job.params or {}
    found = training_peak(params, Machine.from_report(report))
    peak = found.peak if found is not None else planned_peak(params)
    if peak is not None:
        return int(peak) + RUNTIME_BYTES
    return scoring_ram(session, job, report)


def scoring_ram(session: Session, job: Job, report: NodeReport) -> int | None:
    key = job_model(job)
    return model_ram(session, key, report) if key else None


def export_ram(session: Session, job: Job, report: NodeReport) -> int | None:
    key = job_model(job)
    if key is None:
        return None
    weights = weights_of(session, key)[0]
    doubled = weights * 2 if half_weights(session, key) else weights
    return needed_bytes(doubled) + RUNTIME_BYTES


def engine_ram(session: Session, key: str, report: NodeReport) -> int:
    return model_ram(session, key, report)


JOB_RAM: dict[str, Callable[[Session, Job, NodeReport], int | None]] = {
    JobKind.TRAIN: training_ram,
    JobKind.EVAL: scoring_ram,
    JobKind.JUDGE: scoring_ram,
    JobKind.GENERAL: scoring_ram,
    JobKind.EXPORT: export_ram,
}


def job_ram(session: Session, job: Job, report: NodeReport) -> int | None:
    estimate = JOB_RAM.get(job.kind)
    return estimate(session, job, report) if estimate is not None else None


def too_large_text(what: str, need: int, report: NodeReport) -> str:
    total = gigabytes(report.ram_bytes or 0)
    budget = gigabytes(ram_budget(report))
    if unified(report):
        return (
            f"{what} does not fit on {report.host}: it needs about {gigabytes(need)} of unified memory, and macOS "
            f"lets the GPU on {report.host} use {budget} of its {total}. "
            "Use a smaller base, or a machine with more memory."
        )
    return (
        f"{what} does not fit on {report.host}: it needs about {gigabytes(need)} of RAM, and {report.host} has "
        f"{total} of RAM ({budget} after {HEADROOM_PERCENT}% headroom). "
        "Use a smaller base, or a machine with more RAM or a GPU."
    )


def running_on(session: Session, node: str) -> list[Job]:
    current = and_(JobAttempt.job_id == Job.id, JobAttempt.number == Job.attempt)
    query = select(Job).join(JobAttempt, current).where(Job.status == JobStatus.RUNNING, JobAttempt.node_id == node)
    return list(session.scalars(query.order_by(Job.id)))


def job_holds(session: Session, report: NodeReport, node: str) -> list[RamHold]:
    found = [(job, job_ram(session, job, report)) for job in running_on(session, node)]
    return [RamHold(job_holder(job.id, job.kind), need) for job, need in found if need]


def ram_holds(session: Session, report: NodeReport, node: str, engines: list[str]) -> list[RamHold]:
    held = [RamHold(engine_holder(key), engine_ram(session, key, report)) for key in engines]
    return held + job_holds(session, report, node)


def ram_free(report: NodeReport, holds: list[RamHold]) -> int:
    return ram_budget(report) - sum(hold.bytes for hold in holds)


def holders_text(holds: list[RamHold]) -> str:
    found = [f"{hold.holder} holds {gigabytes(hold.bytes)}" for hold in holds]
    return f" ({', '.join(found)})" if found else ""


def ram_wait_text(what: str, need: int, report: NodeReport, holds: list[RamHold]) -> str:
    free = max(0, ram_free(report, holds))
    return (
        f"Waiting for {gigabytes(need)} of {memory_noun(report)} on {report.host} for {what}: {gigabytes(free)} free "
        f"{budget_text(report)}{holders_text(holds)}."
    )


def pool_reports(session: Session, pool: str, moment: datetime) -> list[NodeReport]:
    workers = session.scalars(select(Worker).where(Worker.pool == pool, Worker.seen_at >= moment - NODE_FRESH))
    found: list[NodeReport] = []
    for host in sorted({worker.host for worker in workers}):
        node = session.get(Node, node_id(pool, host))
        hardware = node.hardware if node is not None and node.hardware else {}
        found.append(NodeReport.from_dict(hardware | {"host": host}))
    return found


def fits_some_machine(reports: list[NodeReport], need: int) -> bool:
    return any(not models_in_ram(report) or need <= ram_budget(report) for report in reports)
