import math
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from minibrain.api.compute import NodeJob, running_jobs
from minibrain.api.model_status import baseline, beats_live, passing_candidate
from minibrain.api.problems import Problem, machine_href, model_href
from minibrain.auth.roles import Role
from minibrain.models.deployments import model_deployed
from minibrain.models.registry import missing_bases
from minibrain.notifications.pressure import DISK, Shortage, shortage_text
from minibrain.notifications.store import Category, Raise, Tone
from minibrain.registry.compute import live_engines
from minibrain.registry.models import (
    ApiKey,
    BaseModel,
    Feedback,
    FeedbackStatus,
    Model,
    Version,
    VersionStatus,
)
from minibrain.settings import Settings
from minibrain.tasks.service import decision, held_out_score

COORDINATOR_SHORT = "coordinator_short"
DEPLOY_BLOCKED = "deploy_blocked"
KEY_EXPIRING = "key_expiring"
REVIEW_WAITING = "review_waiting"
MISSING_BASES = "missing_bases"
KEY_NOTICE = timedelta(days=7)
MISSING_HREF = "/models"
READY = "ready"
TONES: dict[str, Tone] = {"critical": "destructive", "warning": "warning", "info": "info"}
FROM_PROBLEMS: dict[str, tuple[Category, Role, str]] = {
    "disk_low": ("health", Role.ADMIN, "Free up space"),
    "machine_offline": ("health", Role.ADMIN, "Open machine"),
    "shared_machine": ("health", Role.ADMIN, "Open machine"),
    "audit_chain_broken": ("health", Role.ADMIN, "Open audit log"),
    "model_down": ("models", Role.VIEWER, "Open model"),
    "model_waiting": ("models", Role.VIEWER, "Open model"),
    "engine_failed": ("models", Role.VIEWER, "Open model"),
}
LEADER_KINDS = (*FROM_PROBLEMS, DEPLOY_BLOCKED, KEY_EXPIRING, REVIEW_WAITING, MISSING_BASES)
JOB_WORDS = {
    "train": "training",
    "eval": "scoring",
    "judge": "judging",
    "general": "checking general ability",
    "export": "exporting",
    "download": "downloading",
    "import": "importing",
}


def job_text(job: NodeJob) -> str:
    verb = JOB_WORDS.get(job.kind, job.kind)
    name = job.model_name or job.model
    if not name:
        return verb
    return f"{verb} {name}" if job.version is None else f"{verb} {name} v{job.version}"


def engine_names(session: Session, node: str) -> list[str]:
    bases = sorted({item.base_model for item in live_engines(session) if item.node_id == node and item.state == READY})
    found = session.scalars(select(BaseModel).where(BaseModel.id.in_(bases))) if bases else []
    names = {row.id: row.name for row in found}
    return [names.get(base, base) for base in bases]


def coordinator_work(session: Session, node: str) -> str | None:
    jobs = running_jobs(session).get(node, [])
    if jobs:
        first = job_text(jobs[0])
        return first if len(jobs) == 1 else f"{first} and {len(jobs) - 1} more"
    served = engine_names(session, node)
    if not served:
        return None
    return f"serving {served[0]}" if len(served) == 1 else f"serving {served[0]} and {len(served) - 1} more"


def shortage_raise(session: Session, shortage: Shortage) -> Raise:
    return Raise(
        key=f"{COORDINATOR_SHORT}:{shortage.node}",
        kind=COORDINATOR_SHORT,
        category="health",
        tone="warning",
        text=shortage_text(shortage, coordinator_work(session, shortage.node)),
        href=machine_href(shortage.node),
        action="Open machine",
        needs_action=True,
        role=Role.ADMIN,
    )


def from_problem(problem: Problem) -> Raise:
    category, role, action = FROM_PROBLEMS[problem.kind]
    return Raise(
        key=f"problem:{problem.id}",
        kind=problem.kind,
        category=category,
        tone=TONES[problem.severity],
        text=problem.text,
        href=problem.href,
        action=action,
        needs_action=True,
        role=role,
    )


def covered_by_shortage(problem: Problem, shortage: Shortage | None) -> bool:
    return (
        shortage is not None
        and DISK in shortage.signals
        and problem.kind == "disk_low"
        and problem.machine == shortage.node
    )


def problem_raises(problems: list[Problem], shortage: Shortage | None) -> list[Raise]:
    return [
        from_problem(problem)
        for problem in problems
        if problem.kind in FROM_PROBLEMS and not covered_by_shortage(problem, shortage)
    ]


def blocked_version(model: Model) -> Version | None:
    if passing_candidate(model) is not None or model.current_version is None:
        return None
    waiting = [
        version
        for version in model.versions
        if version.status == VersionStatus.READY
        and version.number > model.current_version
        and version.base_model == model.base_model
        and not baseline(version)
        and held_out_score(version) is not None
    ]
    newest = max(waiting, key=lambda version: version.number, default=None)
    if newest is None or not beats_live(model, newest) or decision(model, newest).passed:
        return None
    return newest


def blocked_deploys(session: Session) -> list[Raise]:
    found = []
    for model in session.scalars(select(Model).where(model_deployed()).order_by(Model.name)):
        version = blocked_version(model) if model.teardown is None else None
        if version is None:
            continue
        found.append(
            Raise(
                key=f"{DEPLOY_BLOCKED}:{model.slug}:{version.number}",
                kind=DEPLOY_BLOCKED,
                category="models",
                tone="warning",
                text=(
                    f"{model.name} v{version.number} beats live, but its deploy rule blocks it: "
                    f"{decision(model, version).reason()}"
                ),
                href=f"{model_href(model.slug)}/evaluation",
                action="Open evaluation",
                needs_action=True,
                role=Role.BUILDER,
            )
        )
    return found


def expiry_text(key: ApiKey, at: datetime) -> str:
    expires = key.expires_at or at
    left = expires - at
    if left <= timedelta(0):
        return f"API key {key.name} has expired; apps that use it are refused"
    if left < timedelta(days=1):
        return f"API key {key.name} expires in under a day"
    days = math.ceil(left / timedelta(days=1))
    return f"API key {key.name} expires in {days} days"


def expiring_keys(session: Session, at: datetime) -> list[Raise]:
    query = select(ApiKey).where(ApiKey.expires_at <= at + KEY_NOTICE, ApiKey.expires_at > at - KEY_NOTICE)
    return [
        Raise(
            key=f"{KEY_EXPIRING}:{key.id}",
            kind=KEY_EXPIRING,
            category="keys",
            tone="destructive" if key.expires_at is not None and key.expires_at <= at else "warning",
            text=expiry_text(key, at),
            href="/api-keys",
            action="Open API keys",
            needs_action=True,
            person_id=key.created_by_id,
            role=None if key.created_by_id is not None else Role.BUILDER,
        )
        for key in session.scalars(query.order_by(ApiKey.id))
    ]


def answers(count: int) -> str:
    return f"{count:,} answer waits" if count == 1 else f"{count:,} answers wait"


def review_queue(session: Session) -> list[Raise]:
    query = (
        select(Model.name, func.count(Feedback.id))
        .join(Model, Model.id == Feedback.model_id)
        .where(Feedback.status == FeedbackStatus.PENDING)
        .group_by(Model.id, Model.name)
    )
    waiting = [(name, count) for name, count in session.execute(query)]
    total = sum(count for _, count in waiting)
    if not total:
        return []
    where = f"for {waiting[0][0]}" if len(waiting) == 1 else f"across {len(waiting)} models"
    return [
        Raise(
            key=REVIEW_WAITING,
            kind=REVIEW_WAITING,
            category="review",
            tone="info",
            text=f"{answers(total)} for review {where}",
            href="/feedback",
            action="Review",
            needs_action=True,
            role=Role.BUILDER,
        )
    ]


def missing_text(models: list[BaseModel]) -> str:
    if len(models) == 1:
        return f"{models[0].name} has missing files"
    return f"{len(models)} base models have missing files"


def missing_raises(session: Session, settings: Settings) -> list[Raise]:
    models = missing_bases(session, settings)
    if not models:
        return []
    return [
        Raise(
            key=MISSING_BASES,
            kind=MISSING_BASES,
            category="models",
            tone="warning",
            text=missing_text(models),
            href=MISSING_HREF,
            action="Download missing",
            needs_action=True,
            role=Role.ADMIN,
        )
    ]


def platform_raises(
    session: Session, settings: Settings, problems: list[Problem], shortage: Shortage | None, at: datetime
) -> list[Raise]:
    return (
        problem_raises(problems, shortage)
        + blocked_deploys(session)
        + expiring_keys(session, at)
        + review_queue(session)
        + missing_raises(session, settings)
    )
