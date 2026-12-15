from sqlalchemy.orm import Session

from minibrain.api.schemas import GeneralAbilityInfo, GeneralState, GeneralSuiteScore
from minibrain.registry.models import Job, JobStatus, Model, Version, VersionKind
from minibrain.tasks.general_ability import SUITES
from minibrain.tasks.general_jobs import base_running, cpu_only
from minibrain.tasks.general_runs import GeneralFacts, facts, general_jobs, warned, warning_drop
from minibrain.tasks.service import rule_of

JOB_STATES: dict[str, GeneralState] = {
    JobStatus.QUEUED: "queued",
    JobStatus.RUNNING: "running",
    JobStatus.FAILED: "failed",
    JobStatus.CANCELLED: "failed",
}


def suite_score(found: dict | None, key: str) -> float | None:
    value = ((found or {}).get("suites") or {}).get(key, {}).get("score")
    return float(value) if value is not None else None


def suite_rows(found: dict | None, key: str) -> int:
    return int(((found or {}).get("suites") or {}).get(key, {}).get("rows") or 0)


def state_of(session: Session, version: Version, known: GeneralFacts) -> tuple[GeneralState, Job | None]:
    jobs = general_jobs(session, version)
    newest = jobs[0] if jobs else None
    if version.kind == VersionKind.PROMPT and newest is None:
        newest = base_running(session, version.base_model)
    if newest is not None and newest.status != JobStatus.SUCCEEDED:
        return JOB_STATES[JobStatus(newest.status)], newest
    if known.result is not None:
        return "scored", newest
    return "none", newest


def general_info(session: Session, model: Model, version: Version) -> GeneralAbilityInfo:
    known = facts(session, version)
    rule = rule_of(model)
    state, job = state_of(session, version, known)
    score, base = known.score, known.base_score
    return GeneralAbilityInfo(
        state=state,
        score=score,
        base_score=base,
        change=None if score is None or base is None else score - base,
        warning=warned(known, rule),
        threshold=warning_drop(rule),
        stale=known.stale,
        job_id=job.id if job is not None else None,
        slow_here=cpu_only(session),
        suites=[
            GeneralSuiteScore(
                key=suite.key,
                label=suite.label,
                source=suite.source,
                licence=suite.licence,
                rows=suite_rows(known.result or known.base, suite.key),
                score=suite_score(known.result, suite.key),
                base_score=suite_score(known.base, suite.key),
            )
            for suite in SUITES
        ],
    )
