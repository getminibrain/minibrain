import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from minibrain.jobs.queue import enqueue
from minibrain.jobs.side import LIVE, NAMING, stripped
from minibrain.jobs.specs import judge_params
from minibrain.models.deployments import live_version
from minibrain.models.registry import base_readiness
from minibrain.policy import load as load_policy
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    FailureMode,
    Job,
    JobKind,
    LiveScore,
    Model,
    RequestLog,
    Version,
    now,
)
from minibrain.serve.structured import violation
from minibrain.settings import Settings
from minibrain.tasks.contracts import Contract, parse_json, parse_label
from minibrain.tasks.failure_modes import Low, cluster, common_words, words_name
from minibrain.tasks.graders import Judge
from minibrain.tasks.judge import REASON_CHARACTERS, Item, judge_of
from minibrain.tasks.judges import judge_choice
from minibrain.tasks.service import graders_of, version_contract

DEFAULT_SHARE = 0.05
HOURLY = 200
SCAN = 2000
BATCH = 50
LOW = 0.5
WINDOW = timedelta(days=30)
CLUSTERED = 1000
NAME_AT = 3
EXAMPLES = 5
CHAT = "chat"
OK = 200
PENDING = "pending"
JUDGING = "judging"
SCORED = "scored"
SKIPPED = "skipped"
JSON_VALID = "json_valid"
IN_LABEL_SET = "in_label_set"
JUDGE = "judge"
WORDS = "words"
UNNAMED = "unnamed"

log = logging.getLogger("minibrain")


@dataclass(frozen=True)
class LiveSetting:
    enabled: bool = False
    share: float = DEFAULT_SHARE

    def as_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "share": self.share}

    @staticmethod
    def from_dict(data: dict[str, Any] | None) -> "LiveSetting":
        found = data or {}
        return LiveSetting(bool(found.get("enabled", False)), float(found.get("share", DEFAULT_SHARE)))


@dataclass(frozen=True)
class LiveGraders:
    checks: tuple[str, ...]
    judge: Judge | None
    contract: Contract

    @property
    def main(self) -> str | None:
        if self.judge is not None:
            return JUDGE
        return self.checks[0] if self.checks else None

    @property
    def names(self) -> tuple[str, ...]:
        return (*((JUDGE,) if self.judge is not None else ()), *self.checks)


@dataclass(frozen=True)
class Checked:
    scores: dict[str, float]
    reason: str | None


@dataclass
class TickResult:
    sampled: int = 0
    scored: int = 0
    job: Job | None = None
    regrouped: bool = False


def setting_of(model: Model) -> LiveSetting:
    return LiveSetting.from_dict(model.live_scoring)


def keeps_content(session: Session, model: Model) -> bool:
    return load_policy(session).keeps_bodies(model.request_bodies)


def sampled(response_id: str | None, request_id: int, share: float) -> bool:
    text = response_id or f"request:{request_id}"
    digest = hashlib.sha256(text.encode(), usedforsecurity=False).digest()
    return int.from_bytes(digest[:8], "big") / 2**64 < share


def contract_checks(contract: Contract) -> tuple[str, ...]:
    if contract.labels is not None:
        return (IN_LABEL_SET,)
    return (JSON_VALID,) if contract.schema is not None else ()


def live_graders(version: Version) -> LiveGraders:
    contract = version_contract(version)
    return LiveGraders(contract_checks(contract), judge_of(graders_of(version)), contract)


def checked(graders: LiveGraders, answer: str) -> Checked:
    scores: dict[str, float] = {}
    reasons: list[str] = []
    labels = graders.contract.labels
    if IN_LABEL_SET in graders.checks and labels is not None:
        found = parse_label(answer, labels) is not None
        scores[IN_LABEL_SET] = float(found)
        if not found:
            reasons.append("not one of the labels")
    if JSON_VALID in graders.checks:
        parsed, value = parse_json(answer)
        problem = (
            "not valid JSON"
            if not parsed
            else (violation(graders.contract.schema, value) if graders.contract.schema else None)
        )
        scores[JSON_VALID] = float(problem is None)
        if problem is not None:
            reasons.append(problem)
    return Checked(scores, "; ".join(reasons)[:REASON_CHARACTERS] or None)


def version_of(model: Model, number: int | None) -> Version | None:
    return next((version for version in model.versions if version.number == number), None)


def recent_samples(session: Session, model: Model, moment: datetime) -> int:
    since = moment - timedelta(hours=1)
    query = select(func.count()).where(LiveScore.model_id == model.id, LiveScore.sampled_at >= since)
    return session.scalar(query) or 0


def eligible(row: Any) -> bool:
    return (
        row.kind == CHAT
        and row.status == OK
        and row.version is not None
        and row.input is not None
        and row.output is not None
    )


def sample_new(session: Session, model: Model, setting: LiveSetting, moment: datetime) -> int:
    query = (
        select(
            RequestLog.id,
            RequestLog.response_id,
            RequestLog.version,
            RequestLog.at,
            RequestLog.status,
            RequestLog.kind,
            RequestLog.input,
            RequestLog.output,
        )
        .outerjoin(LiveScore, LiveScore.request_log_id == RequestLog.id)
        .where(RequestLog.model_id == model.id, RequestLog.id > model.live_cursor, LiveScore.request_log_id.is_(None))
        .order_by(RequestLog.id)
        .limit(SCAN)
    )
    budget = HOURLY - recent_samples(session, model, moment)
    taken = 0
    for row in session.execute(query):
        model.live_cursor = row.id
        if taken >= budget or not eligible(row) or not sampled(row.response_id, row.id, setting.share):
            continue
        session.add(
            LiveScore(
                request_log_id=row.id,
                model_id=model.id,
                version=row.version,
                at=row.at,
                state=PENDING,
                sampled_at=moment,
            )
        )
        taken += 1
    session.flush()
    return taken


def grade_pending(session: Session, model: Model, moment: datetime) -> int:
    query = select(LiveScore).where(LiveScore.model_id == model.id, LiveScore.state == PENDING)
    scored = 0
    for live in session.scalars(query.order_by(LiveScore.request_log_id)):
        log = session.get(RequestLog, live.request_log_id)
        version = version_of(model, live.version)
        graders = live_graders(version) if version is not None else None
        if log is None or log.output is None or graders is None or graders.main is None:
            live.state = SKIPPED
            continue
        found = checked(graders, log.output)
        live.scores = found.scores
        live.reason = found.reason
        live.metric = graders.main
        if graders.judge is not None:
            live.state = JUDGING
            continue
        finish(live, moment)
        scored += 1
    return scored


def finish(live: LiveScore, moment: datetime) -> None:
    value = live.scores.get(live.metric or "")
    live.score = value
    live.state = SCORED if value is not None else SKIPPED
    live.scored_at = moment


def active_job(session: Session, model: Model, flag: str) -> Job | None:
    query = select(Job).where(Job.model_id == model.id, Job.kind == JobKind.JUDGE, Job.status.in_(ACTIVE_JOB_STATUSES))
    return next((job for job in session.scalars(query) if job.params.get(flag)), None)


def awaiting_judge(session: Session, model: Model) -> list[LiveScore]:
    query = select(LiveScore).where(
        LiveScore.model_id == model.id, LiveScore.state == JUDGING, LiveScore.job_id.is_(None)
    )
    return list(session.scalars(query.order_by(LiveScore.request_log_id).limit(BATCH)))


def queue_judge(session: Session, settings: Settings, model: Model) -> Job | None:
    if active_job(session, model, LIVE) is not None:
        return None
    waiting = awaiting_judge(session, model)
    if not waiting:
        return None
    version = version_of(model, waiting[0].version)
    judge = live_graders(version).judge if version is not None else None
    batch = [live for live in waiting if live.version == waiting[0].version]
    if version is None or judge is None:
        for live in batch:
            finish(live, now())
        return None
    if base_readiness(session, judge.model) != "ready":
        return None
    items: list[Item] = []
    for live in batch:
        log = session.get(RequestLog, live.request_log_id)
        if log is not None and log.input is not None and log.output is not None:
            items.append(Item(str(live.request_log_id), log.input, "", log.output))
    if not items:
        return None
    params = judge_params(session, settings, version, judge, items) | {LIVE: True}
    job = enqueue(session, JobKind.JUDGE, params, model.id, None, f"live-judge:{model.id}:{batch[0].request_log_id}")
    for live in batch:
        live.job_id = job.id
    return job


def apply_live_judge(session: Session, job: Job) -> None:
    result = job.result or {}
    scores, reasons = dict(result.get("scores") or {}), dict(result.get("reasons") or {})
    moment = now()
    for live in session.scalars(select(LiveScore).where(LiveScore.job_id == job.id)):
        key = str(live.request_log_id)
        merged = dict(live.scores)
        if key in scores:
            merged[JUDGE] = float(scores[key])
        live.scores = merged
        reason = reasons.get(key)
        if reason and JUDGE in merged:
            live.reason = str(reason)[:REASON_CHARACTERS]
        finish(live, moment)
    job.params = stripped(job.params)
    owner = session.get(Model, job.model_id) if job.model_id is not None else None
    if owner is not None:
        session.flush()
        regroup(session, owner, moment)


def live_judge_failed(session: Session, job: Job) -> None:
    moment = now()
    for live in session.scalars(select(LiveScore).where(LiveScore.job_id == job.id)):
        finish(live, moment)
    job.params = stripped(job.params)


@dataclass(frozen=True)
class LowRow:
    live: LiveScore
    input: str
    output: str


def low_rows(session: Session, model: Model, moment: datetime) -> list[LowRow]:
    query = (
        select(LiveScore, RequestLog.input, RequestLog.output)
        .join(RequestLog, RequestLog.id == LiveScore.request_log_id)
        .where(
            LiveScore.model_id == model.id,
            LiveScore.state == SCORED,
            LiveScore.score < LOW,
            LiveScore.at >= moment - WINDOW,
        )
        .order_by(LiveScore.request_log_id.desc())
        .limit(CLUSTERED)
    )
    return [LowRow(row[0], row[1] or "", row[2] or "") for row in session.execute(query)]


def matched(groups: list[list[int]], current: dict[int, set[int]]) -> dict[int, int]:
    pairs = sorted(
        (
            (-len(set(group) & members), index, mode)
            for index, group in enumerate(groups)
            for mode, members in current.items()
            if set(group) & members
        ),
    )
    chosen: dict[int, int] = {}
    used: set[int] = set()
    for _, index, mode in pairs:
        if index in chosen or mode in used:
            continue
        chosen[index] = mode
        used.add(mode)
    return chosen


def regroup(session: Session, model: Model, moment: datetime) -> list[FailureMode]:
    rows = low_rows(session, model, moment)
    by_id = {row.live.request_log_id: row for row in rows}
    lows = [Low(row.live.request_log_id, row.input, row.live.reason or "") for row in rows]
    groups = cluster(lows)
    modes = {mode.id: mode for mode in session.scalars(select(FailureMode).where(FailureMode.model_id == model.id))}
    current: dict[int, set[int]] = {}
    for row in rows:
        if row.live.failure_mode_id is not None:
            current.setdefault(row.live.failure_mode_id, set()).add(row.live.request_log_id)
    chosen = matched(groups, current)
    kept: list[FailureMode] = []
    grouped: set[int] = set()
    for index, group in enumerate(groups):
        mode = modes.get(chosen[index]) if index in chosen else None
        words = common_words([Low(member, by_id[member].input, by_id[member].live.reason or "") for member in group])
        if mode is None:
            mode = FailureMode(model_id=model.id, name=words_name(words), named_by=WORDS, created_at=moment)
            session.add(mode)
        if mode.named_by in (WORDS, UNNAMED):
            mode.name = words_name(words)
        if mode.size != len(group) or list(mode.terms) != words:
            mode.updated_at = moment
        mode.terms = words
        mode.size = len(group)
        session.flush()
        for member in group:
            by_id[member].live.failure_mode_id = mode.id
        grouped.update(group)
        kept.append(mode)
    for row in rows:
        if row.live.request_log_id not in grouped:
            row.live.failure_mode_id = None
    session.flush()
    kept_ids = {mode.id for mode in kept}
    for mode in modes.values():
        if mode.id not in kept_ids:
            session.delete(mode)
    session.flush()
    return kept


def naming_judge(session: Session, model: Model) -> str | None:
    live = live_version(model)
    found = live_graders(live).judge if live is not None else None
    if found is not None:
        return found.model
    choice = judge_choice(session, model)
    return choice.model if choice.configured else None


def examples_of(session: Session, mode: FailureMode, limit: int = EXAMPLES) -> list[dict[str, Any]]:
    query = (
        select(LiveScore, RequestLog)
        .join(RequestLog, RequestLog.id == LiveScore.request_log_id)
        .where(LiveScore.failure_mode_id == mode.id)
        .order_by(LiveScore.request_log_id.desc())
        .limit(limit)
    )
    return [
        {"input": log.input or "", "output": log.output or "", "reason": live.reason or ""}
        for live, log in session.execute(query)
    ]


def queue_naming(session: Session, settings: Settings, model: Model, modes: Sequence[FailureMode]) -> Job | None:
    waiting = [mode for mode in modes if mode.named_by == WORDS and mode.size >= NAME_AT]
    judge = naming_judge(session, model)
    version = live_version(model)
    if not waiting or judge is None or version is None or active_job(session, model, NAMING) is not None:
        return None
    if base_readiness(session, judge) != "ready":
        return None
    groups = [{"mode": mode.id, "examples": examples_of(session, mode)} for mode in waiting]
    naming = Judge(rubric="", model=judge)
    params = judge_params(session, settings, version, naming, []) | {NAMING: groups}
    return enqueue(session, JobKind.JUDGE, params, model.id, None, f"live-naming:{model.id}:{waiting[0].id}")


def asked_modes(session: Session, job: Job) -> list[FailureMode]:
    found = [session.get(FailureMode, int(group["mode"])) for group in job.params.get(NAMING) or []]
    return [mode for mode in found if mode is not None and mode.model_id == job.model_id]


def apply_names(session: Session, job: Job) -> None:
    names = {str(key): str(name).strip() for key, name in dict((job.result or {}).get("names") or {}).items()}
    for mode in asked_modes(session, job):
        name = names.get(str(mode.id))
        if name:
            mode.name = name
            mode.named_by = JUDGE
        elif mode.named_by == WORDS:
            mode.named_by = UNNAMED
    job.params = stripped(job.params)


def naming_failed(session: Session, job: Job) -> None:
    for mode in asked_modes(session, job):
        if mode.named_by == WORDS:
            mode.named_by = UNNAMED
    job.params = stripped(job.params)


def tick(session: Session, settings: Settings, model: Model, moment: datetime | None = None) -> TickResult:
    moment = moment or now()
    result = TickResult()
    if not setting_of(model).enabled or not keeps_content(session, model):
        return result
    result.sampled = sample_new(session, model, setting_of(model), moment)
    result.scored = grade_pending(session, model, moment)
    result.job = queue_judge(session, settings, model)
    if result.scored:
        modes = regroup(session, model, moment)
        result.regrouped = True
        queue_naming(session, settings, model, modes)
    elif active_job(session, model, NAMING) is None:
        queue_naming(session, settings, model, list(modes_of(session, model)))
    return result


def modes_of(session: Session, model: Model) -> Sequence[FailureMode]:
    return session.scalars(select(FailureMode).where(FailureMode.model_id == model.id)).all()


def scoring_models(session: Session) -> list[Model]:
    return [model for model in session.scalars(select(Model)) if setting_of(model).enabled]


def tick_all(session: Session, settings: Settings, moment: datetime | None = None) -> int:
    ticked = 0
    for model_id in [model.id for model in scoring_models(session)]:
        model = session.get(Model, model_id)
        if model is None:
            continue
        try:
            tick(session, settings, model, moment)
            session.commit()
            ticked += 1
        except Exception:
            session.rollback()
            log.exception("live scoring of model %s failed", model_id)
    forget_empty_modes(session)
    session.commit()
    return ticked


def forget_empty_modes(session: Session) -> int:
    used = select(LiveScore.failure_mode_id).where(LiveScore.failure_mode_id.is_not(None)).distinct()
    empty = list(session.scalars(select(FailureMode).where(FailureMode.id.not_in(used))))
    for mode in empty:
        session.delete(mode)
    return len(empty)
