from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from minibrain.api.access import builder, viewer
from minibrain.api.deps import SessionDep
from minibrain.api.document_access import reads_kept, require_every_document
from minibrain.api.overview import aligned, bucket_of
from minibrain.api.request_logs import aware
from minibrain.auth.identity import current_actor
from minibrain.data.feedback import DOWN, FeedbackError, Submission, record
from minibrain.models.deployments import live_version
from minibrain.registry.models import (
    AuditEvent,
    FailureMode,
    Feedback,
    FeedbackStatus,
    LiveScore,
    Model,
    RequestLog,
    Version,
    now,
)
from minibrain.registry.service import ConflictError, NotFoundError, get_model
from minibrain.tasks.graders import metric_values
from minibrain.tasks.live_scoring import (
    DEFAULT_SHARE,
    HOURLY,
    IN_LABEL_SET,
    JSON_VALID,
    JUDGE,
    LOW,
    SCORED,
    WINDOW,
    LiveSetting,
    keeps_content,
    live_graders,
    setting_of,
)

router = APIRouter(prefix="/api/models")

DAY = 86400
TREND_DAYS = 14
RECENT_DAYS = 7
GAP = 0.1
MIN_SCORED = 20
SENT_AT_ONCE = 50
ORIGIN_LIVE = "live"
Blocked = Literal["off", "content", "graders", "none"]


class LiveScoringUpdate(BaseModel):
    enabled: bool
    share: float = Field(default=DEFAULT_SHARE, gt=0, le=1, description="Share of live answers scored, 0.05 is 5%.")


class LiveScoringInfo(BaseModel):
    enabled: bool
    share: float
    active: bool = Field(description="Whether answers are being sampled and scored now.")
    blocked: Blocked = Field(
        description="Why it is not scoring: off, content (inputs and answers are not kept), graders (none works "
        "without an expected answer), or none when it is scoring."
    )
    graders: list[str] = Field(description="The graders that score live answers for the live version.")
    metric: str | None = Field(description="The main live metric: judge, or the contract check.")
    hourly: int = Field(description="At most this many answers are sampled per hour.")


class LiveDay(BaseModel):
    at: datetime
    score: float | None
    scored: int
    low: int


class HeldOut(BaseModel):
    version: int
    metric: str
    score: float


class LiveScoresReport(BaseModel):
    metric: str | None
    days: list[LiveDay]
    held_out: HeldOut | None = Field(description="The live version's held-out score on the same metric.")
    recent: float | None = Field(description=f"Mean live score over the last {RECENT_DAYS} days.")
    recent_scored: int
    gap: float | None = Field(description="Held-out minus the recent live score.")
    gap_warning: bool = Field(description=f"True when the gap is past {GAP} with at least {MIN_SCORED} scored.")
    waiting: int = Field(description="Sampled answers not scored yet.")


class FailureExample(BaseModel):
    request_id: int
    response_id: str | None
    at: datetime
    version: int | None
    score: float | None
    input: str
    output: str
    reason: str | None
    in_review: bool


class FailureModeInfo(BaseModel):
    id: int
    name: str | None = Field(description="Null for Viewers: names come from kept inputs and answers.")
    named_by: Literal["words", "judge"]
    count: int
    last_at: datetime | None
    trend: list[int] = Field(description=f"Low-scoring answers per day over the last {TREND_DAYS} days, oldest first.")
    examples: list[FailureExample] = Field(description="The newest examples, for Builders and Admins.")


class FailureModesReport(BaseModel):
    modes: list[FailureModeInfo]
    ungrouped: int = Field(description="Low-scoring answers in no group yet.")
    low: int = Field(description=f"Low-scoring answers (below {LOW}) in the last {WINDOW.days} days.")
    content: bool = Field(description="Whether this person may read kept inputs and answers.")


class ReviewResult(BaseModel):
    sent: int
    skipped: int


def blocked_of(session: Session, model: Model, graders: list[str]) -> Blocked:
    if not setting_of(model).enabled:
        return "off"
    if not keeps_content(session, model):
        return "content"
    return "none" if graders else "graders"


def scoring_info(session: Session, model: Model) -> LiveScoringInfo:
    setting = setting_of(model)
    live = live_version(model)
    graders = live_graders(live) if live is not None else None
    names = list(graders.names) if graders is not None else []
    blocked = blocked_of(session, model, names)
    return LiveScoringInfo(
        enabled=setting.enabled,
        share=setting.share,
        active=blocked == "none",
        blocked=blocked,
        graders=names,
        metric=graders.main if graders is not None else None,
        hourly=HOURLY,
    )


def newest_log(session: Session, model: Model) -> int:
    return session.scalar(select(func.max(RequestLog.id)).where(RequestLog.model_id == model.id)) or 0


@router.get("/{name}/live-scoring", dependencies=[Depends(viewer)], summary="Read a custom model's live scoring")
def read_live_scoring(name: str, session: SessionDep) -> LiveScoringInfo:
    return scoring_info(session, get_model(session, name))


@router.put("/{name}/live-scoring", dependencies=[Depends(builder)], summary="Turn live scoring on or off")
def update_live_scoring(name: str, body: LiveScoringUpdate, session: SessionDep) -> LiveScoringInfo:
    model = get_model(session, name)
    before = setting_of(model)
    if body.enabled and not keeps_content(session, model):
        raise ConflictError(
            f"Live scoring reads kept inputs and answers, and {model.name} does not keep them: turn on Keep request "
            "inputs and answers first."
        )
    after = LiveSetting(body.enabled, body.share)
    if after.enabled and not before.enabled:
        model.live_cursor = newest_log(session, model)
    if after != before:
        facts = {"name": model.name, "from": before.as_dict(), "to": after.as_dict()}
        session.add(AuditEvent(actor=current_actor(), action="model.live_scoring", target=model.slug, detail=facts))
    model.live_scoring = after.as_dict()
    model.updated_at = now()
    session.commit()
    return scoring_info(session, model)


def comparable(version: Version, metric: str | None) -> float | None:
    split = (version.metrics or {}).get("eval")
    if not split or metric is None:
        return None
    values = metric_values(split)
    if metric in values:
        return values[metric]
    if metric in (JSON_VALID, IN_LABEL_SET) and split.get("invalid_rate") is not None:
        return 1 - float(split["invalid_rate"])
    return None


def live_metric(model: Model) -> tuple[Version | None, str | None]:
    live = live_version(model)
    return live, (live_graders(live).main if live is not None else None)


def day_edges(moment: datetime, days: int) -> list[datetime]:
    start = aligned(moment, DAY) - timedelta(days=days - 1)
    return [start + timedelta(days=index) for index in range(days)]


def scored_where(model: Model, since: datetime) -> list:
    return [LiveScore.model_id == model.id, LiveScore.state == SCORED, LiveScore.at >= since]


def daily(session: Session, model: Model, edges: list[datetime]) -> list[LiveDay]:
    bucket = bucket_of(LiveScore.at, edges, 0, len(edges) - 1)
    low = func.sum(case((LiveScore.score < LOW, 1), else_=0))
    query = (
        select(bucket.label("bucket"), func.avg(LiveScore.score), func.count(), low)
        .where(*scored_where(model, edges[0]))
        .group_by(bucket)
    )
    found = {int(row[0]): row for row in session.execute(query)}
    days = []
    for index, edge in enumerate(edges):
        row = found.get(index)
        days.append(
            LiveDay(
                at=edge,
                score=float(row[1]) if row is not None and row[1] is not None else None,
                scored=int(row[2]) if row is not None else 0,
                low=int(row[3] or 0) if row is not None else 0,
            )
        )
    return days


def recent_of(session: Session, model: Model, moment: datetime) -> tuple[float | None, int]:
    since = moment - timedelta(days=RECENT_DAYS)
    row = session.execute(select(func.avg(LiveScore.score), func.count()).where(*scored_where(model, since))).one()
    return (float(row[0]) if row[0] is not None else None), int(row[1])


def live_report(session: Session, model: Model, days: int, moment: datetime | None = None) -> LiveScoresReport:
    moment = moment or now()
    live, metric = live_metric(model)
    reference = comparable(live, metric) if live is not None else None
    held = None
    if live is not None and metric is not None and reference is not None:
        held = HeldOut(version=live.number, metric=metric, score=reference)
    recent, counted = recent_of(session, model, moment)
    gap = None if held is None or recent is None else held.score - recent
    waiting = select(func.count()).where(LiveScore.model_id == model.id, LiveScore.state.in_(("pending", "judging")))
    return LiveScoresReport(
        metric=metric,
        days=daily(session, model, day_edges(moment, days)),
        held_out=held,
        recent=recent,
        recent_scored=counted,
        gap=gap,
        gap_warning=gap is not None and gap > GAP and counted >= MIN_SCORED,
        waiting=session.scalar(waiting) or 0,
    )


@router.get(
    "/{name}/live-scores",
    dependencies=[Depends(viewer)],
    summary="Read a custom model's live scores by day",
    description="The mean live score per day against the live version's held-out score on the same metric.",
)
def read_live_scores(name: str, session: SessionDep, days: Annotated[int, Query(ge=7, le=90)] = 30) -> LiveScoresReport:
    return live_report(session, get_model(session, name), days)


def reviewed_ids(session: Session, model: Model, response_ids: list[str]) -> set[str]:
    if not response_ids:
        return set()
    query = select(Feedback.response_id).where(
        Feedback.model_id == model.id,
        Feedback.response_id.in_(response_ids),
        Feedback.status != FeedbackStatus.REJECTED,
    )
    return {item for item in session.scalars(query) if item}


def examples_of(session: Session, model: Model, mode: FailureMode, since: datetime) -> list[FailureExample]:
    query = (
        select(LiveScore, RequestLog)
        .join(RequestLog, RequestLog.id == LiveScore.request_log_id)
        .where(LiveScore.failure_mode_id == mode.id, LiveScore.at >= since)
        .order_by(LiveScore.request_log_id.desc())
        .limit(SENT_AT_ONCE)
    )
    rows = list(session.execute(query))
    reviewed = reviewed_ids(session, model, [log.response_id for _, log in rows if log.response_id])
    return [
        FailureExample(
            request_id=log.id,
            response_id=log.response_id,
            at=aware(log.at),
            version=log.version,
            score=live.score,
            input=log.input or "",
            output=log.output or "",
            reason=live.reason,
            in_review=bool(log.response_id) and log.response_id in reviewed,
        )
        for live, log in rows
    ]


def trend_of(session: Session, mode: FailureMode, edges: list[datetime]) -> list[int]:
    bucket = bucket_of(LiveScore.at, edges, 0, len(edges) - 1)
    query = (
        select(bucket.label("bucket"), func.count())
        .where(LiveScore.failure_mode_id == mode.id, LiveScore.at >= edges[0])
        .group_by(bucket)
    )
    found = {int(row[0]): int(row[1]) for row in session.execute(query)}
    return [found.get(index, 0) for index in range(len(edges))]


def mode_info(
    session: Session, model: Model, mode: FailureMode, since: datetime, edges: list[datetime], content: bool
) -> FailureModeInfo | None:
    count, last = session.execute(
        select(func.count(), func.max(LiveScore.at)).where(LiveScore.failure_mode_id == mode.id, LiveScore.at >= since)
    ).one()
    if not count:
        return None
    return FailureModeInfo(
        id=mode.id,
        name=mode.name if content else None,
        named_by="judge" if mode.named_by == JUDGE else "words",
        count=int(count),
        last_at=aware(last) if last is not None else None,
        trend=trend_of(session, mode, edges),
        examples=examples_of(session, model, mode, since)[:5] if content else [],
    )


def failure_report(session: Session, model: Model, moment: datetime | None = None) -> FailureModesReport:
    moment = moment or now()
    since = moment - WINDOW
    content = reads_kept(session, model.id)
    edges = day_edges(moment, TREND_DAYS)
    modes = session.scalars(select(FailureMode).where(FailureMode.model_id == model.id))
    found = [info for mode in modes if (info := mode_info(session, model, mode, since, edges, content)) is not None]
    lows = [*scored_where(model, since), LiveScore.score < LOW]
    low = session.scalar(select(func.count()).where(*lows)) or 0
    ungrouped = session.scalar(select(func.count()).where(*lows, LiveScore.failure_mode_id.is_(None))) or 0
    return FailureModesReport(
        modes=sorted(found, key=lambda item: (-item.count, item.id)),
        ungrouped=ungrouped,
        low=low,
        content=content,
    )


@router.get(
    "/{name}/failure-modes",
    dependencies=[Depends(viewer)],
    summary="List a custom model's failure modes",
    description="Low-scoring live answers grouped by input and reason; names and examples need the Builder role.",
)
def list_failure_modes(name: str, session: SessionDep) -> FailureModesReport:
    return failure_report(session, get_model(session, name))


def get_mode(session: Session, model: Model, mode_id: int) -> FailureMode:
    mode = session.get(FailureMode, mode_id)
    if mode is None or mode.model_id != model.id:
        raise NotFoundError(f"{model.name} has no failure mode {mode_id}")
    return mode


@router.post(
    "/{name}/failure-modes/{mode_id}/review",
    dependencies=[Depends(builder)],
    summary="Send a failure mode's examples to the review queue",
    description="Each example becomes a thumbs-down in the review queue, where an accepted answer becomes a training "
    "row or a test example. Examples already in review are skipped.",
)
def review_failure_mode(name: str, mode_id: int, session: SessionDep) -> ReviewResult:
    model = get_model(session, name)
    require_every_document(session, model)
    mode = get_mode(session, model, mode_id)
    examples = examples_of(session, model, mode, now() - WINDOW)
    actor = current_actor()
    sent = skipped = 0
    for example in examples:
        if example.in_review or not example.response_id:
            skipped += 1
            continue
        comment = f"Failure mode: {mode.name}" + (f". {example.reason}" if example.reason else "")
        submission = Submission(
            model_id=model.id,
            origin=ORIGIN_LIVE,
            rating=DOWN,
            response_id=example.response_id,
            version=example.version,
            comment=comment[:500],
            sent_by=actor,
        )
        try:
            record(session, submission)
        except FeedbackError:
            skipped += 1
            continue
        sent += 1
    facts = {"name": model.name, "failure_mode": mode.id, "sent": sent, "skipped": skipped}
    session.add(AuditEvent(actor=actor, action="feedback.failure_mode", target=model.slug, detail=facts))
    session.commit()
    return ReviewResult(sent=sent, skipped=skipped)
