from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.models.registry import base_hash
from minibrain.registry.models import ACTIVE_JOB_STATUSES, Job, JobKind, Version, VersionKind
from minibrain.tasks.general_ability import DROP_WARNING, dropped, suite_digest
from minibrain.tasks.promotion import General, Rule


@dataclass(frozen=True)
class GeneralFacts:
    result: dict[str, Any] | None
    base: dict[str, Any] | None
    stale: bool

    @property
    def score(self) -> float | None:
        return float(self.result["score"]) if self.result else None

    @property
    def base_score(self) -> float | None:
        return float(self.base["score"]) if self.base else None

    def general(self) -> General:
        return General(self.score, self.base_score)


def current(found: dict[str, Any] | None) -> bool:
    return bool(found) and found.get("suite") == suite_digest() and "score" in found


def same_base(found: dict[str, Any], expected_hash: str | None) -> bool:
    kept = found.get("base_hash")
    return expected_hash is None or kept is None or kept == expected_hash


def prompt_versions_on(session: Session, base_model: str) -> list[Version]:
    query = select(Version).where(Version.base_model == base_model, Version.kind == VersionKind.PROMPT)
    return list(session.scalars(query.order_by(Version.id.desc())))


def base_result(session: Session, base_model: str) -> dict[str, Any] | None:
    expected = base_hash(session, base_model)
    for version in prompt_versions_on(session, base_model):
        if current(version.general) and same_base(version.general or {}, expected):
            return dict(version.general or {})
    return None


def facts(session: Session, version: Version) -> GeneralFacts:
    mine = version.general if current(version.general) else None
    stale = bool(version.general) and mine is None
    if version.kind == VersionKind.PROMPT:
        return GeneralFacts(mine, mine or base_result(session, version.base_model), stale)
    return GeneralFacts(mine, base_result(session, version.base_model), stale)


def warning_drop(rule: Rule) -> float:
    return rule.general_drop if rule.general_drop is not None else DROP_WARNING


def warned(found: GeneralFacts, rule: Rule) -> bool:
    return dropped(found.score, found.base_score, warning_drop(rule))


def general_jobs(session: Session, version: Version) -> list[Job]:
    query = select(Job).where(Job.kind == JobKind.GENERAL, Job.version_id == version.id)
    return list(session.scalars(query.order_by(Job.id.desc())))


def active_general(session: Session, version: Version) -> Job | None:
    return next((job for job in general_jobs(session, version) if job.status in ACTIVE_JOB_STATUSES), None)
