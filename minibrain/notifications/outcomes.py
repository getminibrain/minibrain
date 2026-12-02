from datetime import datetime, timedelta
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.models.deployments import is_deployed, live_version, served_base, serving_pool
from minibrain.notifications.store import Category, Raise, Tone, known_keys
from minibrain.registry.compute import live_engines
from minibrain.registry.models import (
    AuditEvent,
    BaseModel,
    Job,
    JobKind,
    JobStatus,
    Model,
    User,
    Version,
    VersionStatus,
)
from minibrain.tasks.promotion import target_verdict
from minibrain.tasks.rescore import RESCORE
from minibrain.tasks.service import decision, held_out_score, rule_of

OUTCOME_WINDOW = timedelta(days=7)
DEPLOY_WINDOW = timedelta(days=1)
OUTCOME_KINDS = (JobKind.TRAIN, JobKind.EVAL, JobKind.EXPORT, JobKind.DOWNLOAD, JobKind.IMPORT)
SCORING_KINDS = (JobKind.EVAL, JobKind.JUDGE, JobKind.SQL)
REASON_CHARACTERS = 160
READY = "ready"
PROMOTE = "version.promote"
MINUS = "\u2212"


def reason(error: str | None) -> str:
    lines = (error or "").strip().splitlines()
    line = lines[0].strip() if lines else "no reason given"
    return line if len(line) <= REASON_CHARACTERS else f"{line[: REASON_CHARACTERS - 1]}…"


def percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def points(delta: float) -> str:
    size = f"{abs(delta) * 100:.1f}"
    if float(size) == 0:
        return "±0"
    return f"+{size}" if delta > 0 else f"{MINUS}{size}"


def versus(model: Model, version: Version, score: float) -> str:
    live = live_version(model)
    live_score = held_out_score(live) if live is not None and live.id != version.id else None
    return f", {points(score - live_score)} vs live" if live_score is not None else ""


def against_target(model: Model, score: float) -> str:
    verdict = target_verdict(rule_of(model).target, score)
    return f", {verdict}" if verdict else ""


def version_href(slug: str, number: int) -> str:
    return f"/models/{quote(slug, safe='')}/versions/{number}"


def name_of(job: Job) -> str:
    name = job.model_name or job.model_slug or f"job {job.id}"
    return f"{name} v{job.version_number}" if job.version_number is not None else name


def outcome(job: Job, kind: str, category: Category, tone: Tone, text: str, href: str, action: str) -> Raise:
    return Raise(
        key=f"job:{job.id}",
        kind=kind,
        category=category,
        tone=tone,
        text=text,
        href=href,
        action=action,
        needs_action=False,
        person_id=job.started_by_id,
    )


def scoring_error(session: Session, version: Version) -> str | None:
    query = select(Job.error).where(
        Job.version_id == version.id, Job.kind.in_(SCORING_KINDS), Job.status == JobStatus.FAILED
    )
    return session.scalar(query.order_by(Job.id.desc()).limit(1))


def settled(version: Version | None) -> Version | None:
    if version is None or version.model is None or version.status not in (VersionStatus.READY, VersionStatus.FAILED):
        return None
    return version


def trained(session: Session, job: Job) -> Raise | None:
    name = name_of(job)
    if job.status == JobStatus.FAILED:
        text = f"Training {name} failed: {reason(job.error)}"
        return outcome(job, "training_failed", "training", "destructive", text, f"/training/{job.id}", "Open run")
    version = settled(job.version)
    if version is None or job.model_slug is None:
        return None
    href = version_href(job.model_slug, version.number)
    label = f"Open v{version.number}"
    if version.status == VersionStatus.FAILED:
        text = f"{name} is trained, but scoring failed: {reason(scoring_error(session, version))}"
        return outcome(job, "training_finished", "training", "warning", text, href, label)
    score = held_out_score(version)
    if score is None:
        return outcome(job, "training_finished", "training", "success", f"{name} is trained", href, label)
    model = version.model
    deployable = model.current_version != version.number and decision(model, version).passed
    text = f"{name}: {percent(score)}{against_target(model, score)}{versus(model, version, score)}"
    action = f"Deploy v{version.number}" if deployable else label
    return outcome(job, "training_finished", "training", "success", text, href, action)


def evaluated(session: Session, job: Job) -> Raise | None:
    name = name_of(job)
    href = f"/evaluations?version={quote(job.model_slug or '', safe='')}@{job.version_number}"
    if job.status == JobStatus.FAILED:
        text = f"Scoring {name} failed: {reason(job.error)}"
        return outcome(job, "evaluation_failed", "evaluation", "destructive", text, href, "Open scores")
    version = settled(job.version)
    if version is None:
        return None
    if version.status == VersionStatus.FAILED:
        text = f"Scoring {name} failed: {reason(scoring_error(session, version))}"
        return outcome(job, "evaluation_failed", "evaluation", "destructive", text, href, "Open scores")
    score = held_out_score(version)
    model = version.model
    text = (
        f"{name} is scored"
        if score is None
        else f"{name} scored {percent(score)}{against_target(model, score)}{versus(model, version, score)}"
    )
    return outcome(job, "evaluation_done", "evaluation", "success", text, href, "Open scores")


def exported(job: Job) -> Raise | None:
    name = name_of(job)
    if job.status == JobStatus.FAILED:
        text = f"Exporting {name} failed: {reason(job.error)}"
        return outcome(job, "export_failed", "downloads", "destructive", text, f"/jobs/{job.id}", "Open job")
    if job.model_slug is None or job.version_number is None:
        return None
    href = version_href(job.model_slug, job.version_number)
    text = f"{name} is exported and ready to download"
    return outcome(job, "export_ready", "downloads", "success", text, href, f"Open v{job.version_number}")


def downloaded(session: Session, job: Job) -> Raise | None:
    base = session.get(BaseModel, job.base_model_id) if job.base_model_id else None
    name = base.name if base is not None else job.base_model_key or f"job {job.id}"
    verb = "Downloading" if job.kind == JobKind.DOWNLOAD else "Importing"
    if job.status == JobStatus.FAILED:
        text = f"{verb} {name} failed: {reason(job.error)}"
        return outcome(job, "download_failed", "downloads", "destructive", text, f"/jobs/{job.id}", "Open job")
    if base is None:
        return None
    done = "downloaded" if job.kind == JobKind.DOWNLOAD else "imported"
    href = f"/models/{quote(base.id, safe='')}"
    return outcome(
        job, "download_ready", "downloads", "success", f"{name} is {done} and ready to use", href, "Open model"
    )


def job_outcome(session: Session, job: Job) -> Raise | None:
    if job.kind == JobKind.TRAIN:
        return trained(session, job)
    if job.kind == JobKind.EVAL:
        return None if RESCORE in job.params else evaluated(session, job)
    if job.kind == JobKind.EXPORT:
        return exported(job)
    return downloaded(session, job)


def finished_jobs(session: Session, at: datetime) -> list[Job]:
    query = select(Job).where(
        Job.started_by_id.is_not(None),
        Job.kind.in_(OUTCOME_KINDS),
        Job.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
        Job.finished_at >= at - OUTCOME_WINDOW,
    )
    return list(session.scalars(query.order_by(Job.id)))


def job_outcomes(session: Session, at: datetime) -> list[Raise]:
    jobs = finished_jobs(session, at)
    seen = known_keys(session, (f"job:{job.id}" for job in jobs))
    found = (job_outcome(session, job) for job in jobs if f"job:{job.id}" not in seen)
    return [item for item in found if item is not None]


def serving(session: Session, model: Model) -> bool:
    found = model.deployment
    if found is None:
        return False
    base, pool = served_base(model), serving_pool(found)
    return any(item.base_model == base and item.pool == pool and item.state == READY for item in live_engines(session))


def promoted(event: AuditEvent) -> tuple[str, int] | None:
    slug, _, number = event.target.rpartition("@")
    return (slug, int(number)) if slug and number.isdigit() else None


def deploy_outcome(session: Session, event: AuditEvent) -> Raise | None:
    target = promoted(event)
    model = session.scalar(select(Model).where(Model.slug == target[0])) if target is not None else None
    if target is None or model is None or not is_deployed(model) or model.current_version != target[1]:
        return None
    if not serving(session, model):
        return None
    previous = event.detail.get("previous")
    back = bool(event.detail.get("was_deployed")) and isinstance(previous, int) and previous > target[1]
    text = f"{model.name} is rolled back to v{target[1]}" if back else f"{model.name} v{target[1]} is live"
    return Raise(
        key=f"deploy:{event.id}",
        kind="rolled_back" if back else "deployed",
        category="deploys",
        tone="success",
        text=text,
        href=f"/models/{quote(model.slug, safe='')}",
        action="Open model",
        needs_action=False,
        person_id=event.actor_id,
    )


def deploy_outcomes(session: Session, at: datetime) -> list[Raise]:
    query = select(AuditEvent).where(
        AuditEvent.action == PROMOTE, AuditEvent.at >= at - DEPLOY_WINDOW, AuditEvent.actor_id.in_(select(User.id))
    )
    events = list(session.scalars(query.order_by(AuditEvent.id)))
    seen = known_keys(session, (f"deploy:{event.id}" for event in events))
    found = (deploy_outcome(session, event) for event in events if f"deploy:{event.id}" not in seen)
    return [item for item in found if item is not None]


def outcomes(session: Session, at: datetime) -> list[Raise]:
    return job_outcomes(session, at) + deploy_outcomes(session, at)
