from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.ml.methods import SFT, STARTS_FROM_VERSION, label_of
from minibrain.models.deployments import is_deployed, live_version
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    STOPPED_VERSIONS,
    AuditEvent,
    Job,
    JobKind,
    JobStatus,
    Model,
    RebaseModel,
    Version,
    VersionStatus,
    now,
)
from minibrain.tasks.rebase import base_name
from minibrain.tasks.service import decision

LEARNING_FIELDS = (
    "rank",
    "learning_rate",
    "warmup",
    "scheduler",
    "dropout",
    "weight_decay",
    "epochs",
    "max_rows",
    "eval_every",
    "seed",
    "generations",
    "general_share",
)
VERSION_JOBS = (JobKind.TRAIN, JobKind.EVAL, JobKind.JUDGE, JobKind.SQL)
REBUILDING = (VersionStatus.TRAINING, VersionStatus.EVALUATING)

State = Literal[
    "skipped",
    "queued",
    "training",
    "scoring",
    "cancelling",
    "paused",
    "passes",
    "below_rule",
    "live",
    "failed",
    "cancelled",
    "removed",
]
RUNNING_STATES = ("queued", "training", "scoring", "cancelling", "paused")
QUEUED_REASON = "Queued. Its job page says where it can start and why it waits."


@dataclass(frozen=True)
class Progress:
    state: State
    reason: str | None = None
    job: Job | None = None


def source_of(model: Model) -> Version | None:
    live = live_version(model)
    if live is not None:
        return live
    ready = [
        version
        for version in model.versions
        if version.status == VersionStatus.READY and version.base_model == model.base_model
    ]
    return max(ready, key=lambda version: version.number, default=None)


def carried_settings(version: Version) -> dict[str, Any]:
    recipe = version.recipe or {}
    found: dict[str, Any] = {name: recipe[name] for name in LEARNING_FIELDS if recipe.get(name) is not None}
    rank = recipe.get("rank")
    alpha = recipe.get("alpha")
    if alpha is not None and rank is not None and alpha != 2 * rank:
        found["alpha"] = alpha
    return {"method": version.method or SFT} | found


def continued_refusal(version: Version) -> str | None:
    start = (version.recipe or {}).get("start_version")
    if version.method not in STARTS_FROM_VERSION or start is None:
        return None
    return (
        f"v{version.number} continued v{start} with {label_of(version.method)}; a rebase rebuilds runs that start "
        f"from the base, so continue a rebuilt version on the new base by hand"
    )


def rebase_item(session: Session, version: Version) -> RebaseModel | None:
    query = select(RebaseModel).where(RebaseModel.version_id == version.id).order_by(RebaseModel.id.desc())
    return session.scalar(query.limit(1))


def rebuilding(session: Session, model: Model) -> RebaseModel | None:
    query = (
        select(RebaseModel)
        .join(Version, Version.id == RebaseModel.version_id)
        .where(RebaseModel.model_id == model.id, Version.status.in_(REBUILDING))
        .order_by(RebaseModel.id.desc())
    )
    return session.scalar(query.limit(1))


def version_job(session: Session, version: Version) -> Job | None:
    query = select(Job).where(Job.version_id == version.id, Job.kind.in_(VERSION_JOBS)).order_by(Job.id.desc()).limit(1)
    return session.scalar(query)


def active_jobs(session: Session, version: Version) -> list[Job]:
    query = select(Job).where(
        Job.version_id == version.id,
        Job.kind.in_(VERSION_JOBS),
        Job.status.in_(ACTIVE_JOB_STATUSES),
        Job.cancel_requested.is_(False),
    )
    return list(session.scalars(query.order_by(Job.id)))


def is_live(model: Model, version: Version) -> bool:
    return is_deployed(model) and model.current_version == version.number


def failure(job: Job | None) -> Progress:
    if job is not None and job.status == JobStatus.CANCELLED:
        return Progress("cancelled", "Cancelled before it finished.", job)
    reason = job.error if job is not None and job.error else "The rebuild failed; open its job for the log."
    return Progress("failed", reason, job)


def rebuilding_progress(version: Version, job: Job | None) -> Progress:
    if job is not None and job.cancel_requested and job.status in ACTIVE_JOB_STATUSES:
        return Progress("cancelling", None, job)
    if version.status == VersionStatus.EVALUATING:
        return Progress("scoring", None, job)
    if job is not None and job.status == JobStatus.QUEUED:
        return Progress("queued", QUEUED_REASON, job)
    if job is not None and job.status == JobStatus.PAUSED:
        return Progress("paused", "Paused; resume it on its job page.", job)
    return Progress("training", None, job)


def progress_of(session: Session, item: RebaseModel) -> Progress:
    if item.skipped is not None:
        return Progress("skipped", item.skipped)
    model, version = item.model, item.version
    if model is None:
        return Progress("removed", f"{item.model_name} was deleted.")
    if version is None or version.status == VersionStatus.DELETING:
        return Progress("removed", f"v{item.version_number} was deleted.")
    job = version_job(session, version)
    if version.status in REBUILDING:
        return rebuilding_progress(version, job)
    if version.status in STOPPED_VERSIONS:
        return failure(job)
    if is_live(model, version):
        return Progress("live", None, job)
    found = decision(model, version)
    return Progress("passes" if found.passed else "below_rule", None if found.passed else found.reason(), job)


def adopt_rebuilt(session: Session, model: Model, version: Version, actor: str, previous: int | None) -> None:
    item = rebase_item(session, version)
    if item is None:
        return
    moved_from = model.base_model
    if version.base_model != moved_from:
        model.base_model = version.base_model
        model.updated_at = now()
        facts = {
            "name": model.name,
            "from": moved_from,
            "to": version.base_model,
            "version": version.number,
            "rebase": item.rebase_id,
        }
        session.add(AuditEvent(actor=actor, action="model.base_change", target=model.slug, detail=facts))
    item.promoted_at = item.promoted_at or now()
    item.promoted_by = item.promoted_by or actor
    detail = {
        "name": f"Rebase #{item.rebase_id}",
        "model": model.slug,
        "model_name": model.name,
        "version": version.number,
        "base": version.base_model,
        "base_name": base_name(session, version.base_model),
        "previous": previous,
    }
    session.add(AuditEvent(actor=actor, action="rebase.promote", target=f"rebase:{item.rebase_id}", detail=detail))


def rebase_of_job(session: Session, job: Job) -> int | None:
    if job.version_id is None:
        return None
    query = select(RebaseModel.rebase_id).where(RebaseModel.version_id == job.version_id).order_by(RebaseModel.id)
    return session.scalar(query.limit(1))
