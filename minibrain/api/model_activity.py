from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import ColumnElement, String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from minibrain.api.access import viewer
from minibrain.api.deps import SessionDep
from minibrain.api.request_logs import aware
from minibrain.auth.accounts import users_by_handle
from minibrain.registry.models import (
    SYSTEM_ACTOR,
    AuditEvent,
    Job,
    JobKind,
    JobStatus,
    Model,
    User,
    VersionKind,
    VersionStatus,
)
from minibrain.registry.models import BaseModel as BaseRow
from minibrain.registry.service import no_model
from minibrain.tasks.rescore import RESCORE
from minibrain.tasks.service import held_out_score

router = APIRouter(prefix="/api")

LinkKind = Literal["model", "version", "job", "key", "base", "monitoring"]
Tone = Literal["neutral", "success", "failed"]
DEFAULT_LIMIT = 40
CREATING = ("model.create", "model.duplicate", "model.download", "model.import")
MAX_LIMIT = 200


class ActivityLink(BaseModel):
    kind: LinkKind
    label: str
    version: int | None = None
    job_id: int | None = None
    job_kind: str | None = None
    key: str | None = None
    deleted: bool = False


class ModelActivityEvent(BaseModel):
    id: int
    at: datetime
    actor: str
    actor_id: int | None = None
    actor_name: str | None
    action: str
    text: str
    link: ActivityLink | None
    tone: Tone
    score: float | None = None


class ModelActivity(BaseModel):
    events: list[ModelActivityEvent]
    total: int


@dataclass(frozen=True)
class Owner:
    key: str
    name: str
    custom: bool
    created_at: datetime
    made: int | None = None
    model_id: int | None = None
    numbers: frozenset[int] = frozenset()


@dataclass(frozen=True)
class Said:
    text: str
    link: ActivityLink | None = None
    tone: Tone = "neutral"


def creation_event(session: Session, key: str) -> int | None:
    query = select(func.max(AuditEvent.id)).where(AuditEvent.target == key, AuditEvent.action.in_(CREATING))
    return session.scalar(query)


def owner_of(session: Session, name: str) -> Owner:
    custom = session.scalar(select(Model).where(Model.slug == name))
    if custom is not None:
        made = creation_event(session, custom.slug)
        numbers = frozenset(item.number for item in custom.versions if item.status != VersionStatus.DELETING)
        return Owner(custom.slug, custom.name, True, custom.created_at, made, custom.id, numbers)
    base = session.get(BaseRow, name)
    if base is None:
        raise no_model(session, name)
    return Owner(base.id, base.name, False, base.created_at)


def this_instance(owner: Owner) -> ColumnElement[bool]:
    if owner.made is not None:
        return AuditEvent.id >= owner.made
    return AuditEvent.at >= owner.created_at


def number_of(target: str) -> int | None:
    _, _, number = target.rpartition("@")
    return int(number) if number.isdigit() else None


def detail_text(event: AuditEvent, field: str) -> str | None:
    value = (event.detail or {}).get(field)
    return str(value) if value is not None and value != "" else None


def humanised(action: str) -> str:
    return action.replace(".", " ").replace("_", " ")


def version_link(owner: Owner, number: int | None) -> ActivityLink:
    name = f"v{number}"
    return ActivityLink(kind="version", label=name, version=number, deleted=number not in owner.numbers)


def version_said(owner: Owner, event: AuditEvent) -> Said:
    number = number_of(event.target)
    name = f"v{number}"
    link = version_link(owner, number)
    if event.action == "version.create":
        if (event.detail or {}).get("rebase") is not None:
            base = detail_text(event, "base_name") or "a new base"
            return Said(f"started rebuilding {name} on {base} (rebase #{event.detail['rebase']})", link)
        if (event.detail or {}).get("duplicated_from"):
            return Said(f"copied {name} from another model", link)
        golden = (event.detail or {}).get("golden_set")
        if detail_text(event, "kind") == "prompt" and detail_text(event, "dataset_version") is None and golden:
            return Said(f"queued {name} for scoring on golden set v{golden}, prompt only", link)
        if detail_text(event, "kind") == "prompt" and detail_text(event, "dataset_version") is None:
            return Said(f"added {name}, prompt only", link)
        if detail_text(event, "kind") == "prompt":
            return Said(f"queued {name} for scoring, prompt only", link)
        return Said(f"started training {name}", link)
    if event.action == "version.promote":
        return Said(f"deployed {name}", link, "success")
    if event.action in ("version.delete", "version.delete_finished"):
        return Said(f"deleted {name}")
    if event.action == "version.rescore":
        return Said(f"started scoring {name} again", link)
    if event.action == "version.card":
        return Said(f"edited the {name} model card", link)
    if event.action == "version.note":
        return Said(f"edited the {name} note", link)
    if event.action == "version.general":
        return Said(f"started scoring the general ability of {name}", link)
    return Said(f"{humanised(event.action)} {name}", link)


def key_said(event: AuditEvent) -> Said:
    name = detail_text(event, "name") or event.target
    link = ActivityLink(kind="key", label=name, key=event.target)
    verbs = {
        "key.create": f"created API key {name}",
        "key.revoke": f"revoked API key {name}",
        "key.update": f"changed the models of API key {name}",
    }
    return Said(verbs.get(event.action, f"{humanised(event.action)} {name}"), link)


def job_said(session: Session, event: AuditEvent) -> Said:
    raw = event.target.removeprefix("job:")
    number = int(raw) if raw.isdigit() else None
    label = f"job #{number}" if number is not None else event.target
    kind = event.detail.get("kind") if isinstance(event.detail.get("kind"), str) else None
    exists = number is not None and session.get(Job, number) is not None
    link = ActivityLink(kind="job", label=label, job_id=number, job_kind=kind) if exists else None
    verbs = {
        "job.cancel": f"cancelled {label}",
        "job.pause": f"paused {label}",
        "job.resume": f"resumed {label}",
        "job.retry": f"retried {label}",
        "job.delete": f"deleted {label}",
    }
    return Said(verbs.get(event.action, f"{humanised(event.action)} {label}"), link)


def imported_examples(event: AuditEvent) -> str:
    added = int((event.detail or {}).get("added") or 0)
    where = "from the dataset" if (event.detail or {}).get("origin") == "dataset" else "from a file"
    return f"added {added} test example{'' if added == 1 else 's'} to the golden set {where}"


def feedback_said(event: AuditEvent) -> Said:
    _, _, number = event.target.rpartition("/")
    row = f"feedback row #{number}" if number.isdigit() else "a feedback row"
    verbs = {
        "feedback.accept": f"accepted {row}",
        "feedback.fix": f"corrected {row}",
        "feedback.reject": f"rejected {row}",
        "feedback.example": f"added {row} to the examples",
        "feedback.example_remove": f"removed {row} from the examples",
        "feedback.example_import": imported_examples(event),
        "feedback.assign": f"assigned {row}",
        "feedback.unassign": f"unassigned {row}",
        "feedback.failure_mode": f"sent {(event.detail or {}).get('sent', 0)} live answers of a failure mode to review",
    }
    return Said(verbs.get(event.action, f"{humanised(event.action)} {row}"))


def changed_fields(event: AuditEvent) -> dict[str, Any]:
    after = (event.detail or {}).get("to")
    return after if isinstance(after, dict) else {}


def update_said(event: AuditEvent) -> Said:
    after = changed_fields(event)
    if after.get("name"):
        return Said(f"renamed it to {after['name']}")
    if set(after) == {"tags"}:
        return Said("changed the tags")
    if set(after) == {"description"}:
        return Said("changed the description")
    return Said("changed the description and tags")


def base_change_said(session: Session, event: AuditEvent) -> Said:
    key = detail_text(event, "to") or ""
    base = session.get(BaseRow, key) if key else None
    name = base.name if base is not None else key
    return Said(f"switched the base to {name}", ActivityLink(kind="base", label=name, key=key))


def fixed(text: str, tone: Tone = "neutral") -> Callable[[Owner, AuditEvent], Said]:
    return lambda owner, event: Said(text, None, tone)


def created(owner: Owner, event: AuditEvent) -> Said:
    name = detail_text(event, "name") or owner.name
    return Said(f"created {name}", ActivityLink(kind="model", label=name, key=owner.key))


def duplicated(owner: Owner, event: AuditEvent) -> Said:
    name = detail_text(event, "name") or owner.name
    source = detail_text(event, "source") or "another model"
    return Said(f"duplicated {source} as {name}", ActivityLink(kind="model", label=name, key=owner.key))


def downloaded(owner: Owner, event: AuditEvent) -> Said:
    name = detail_text(event, "name") or owner.name
    return Said(f"started downloading {name}", ActivityLink(kind="model", label=name, key=owner.key))


def imported(owner: Owner, event: AuditEvent) -> Said:
    name = detail_text(event, "name") or owner.name
    return Said(f"started importing {name}", ActivityLink(kind="model", label=name, key=owner.key))


def deployed(owner: Owner, event: AuditEvent) -> Said:
    return Said(f"deployed {owner.key}", ActivityLink(kind="monitoring", label=owner.key, key=owner.key), "success")


def undeployed(owner: Owner, event: AuditEvent) -> Said:
    return Said(f"undeployed {owner.key}")


def deleted(owner: Owner, event: AuditEvent) -> Said:
    return Said(f"deleted {owner.name}", None, "failed")


def kept(owner: Owner, event: AuditEvent) -> Said:
    return Said(f"turned keeping inputs and answers {'on' if (event.detail or {}).get('to') else 'off'}")


def live_scoring(owner: Owner, event: AuditEvent) -> Said:
    after = (event.detail or {}).get("to") or {}
    if not after.get("enabled"):
        return Said("turned live scoring off")
    return Said(f"turned live scoring on for {round(float(after.get('share') or 0) * 100)}% of answers")


def rescored(owner: Owner, event: AuditEvent) -> Said:
    count = len((event.detail or {}).get("versions") or [])
    return Said(f"started re-scoring {count} version{'' if count == 1 else 's'}")


def golden_scored(owner: Owner, event: AuditEvent) -> Said:
    count = len((event.detail or {}).get("versions") or [])
    golden = (event.detail or {}).get("golden_set")
    on = f"golden set v{golden}" if golden else "the held-out rows alone"
    return Said(f"started scoring {count} version{'' if count == 1 else 's'} on {on}")


def target_set(owner: Owner, event: AuditEvent) -> Said:
    after = (event.detail or {}).get("to") or {}
    target = after.get("target")
    if target is None:
        return Said("cleared the target score")
    rule = "" if after.get("requires_target", True) else ", not required to deploy"
    return Said(f"set the target score to {float(target) * 100:g}%{rule}")


def updated(owner: Owner, event: AuditEvent) -> Said:
    return update_said(event)


def reference_scored(owner: Owner, event: AuditEvent) -> Said:
    name = detail_text(event, "reference") or "a reference model"
    rows = detail_text(event, "rows") or "the held-out"
    return Said(f"sent {rows} rows to {name} to compare with v0")


def labelled(owner: Owner, event: AuditEvent) -> Said:
    name = detail_text(event, "reference") or "a reference model"
    rows = detail_text(event, "rows") or "its"
    return Said(f"sent {rows} rows without answers to {name} for labelling")


def reference_removed(owner: Owner, event: AuditEvent) -> Said:
    return Said(f"removed the score of {detail_text(event, 'reference') or 'a reference model'}")


SENTENCES: dict[str, Callable[[Owner, AuditEvent], Said]] = {
    "model.create": created,
    "model.duplicate": duplicated,
    "model.download": downloaded,
    "model.import": imported,
    "model.deploy": deployed,
    "model.undeploy": undeployed,
    "model.undeploy_finished": fixed("finished undeploying"),
    "model.delete": deleted,
    "model.instructions": fixed("changed the instructions"),
    "model.graders": fixed("changed the graders"),
    "model.promotion": fixed("changed the deploy rule"),
    "model.rescore": rescored,
    "model.golden_score": golden_scored,
    "model.target": target_set,
    "model.contract": fixed("changed the answers"),
    "model.judge": fixed("changed the judge"),
    "model.database": fixed("changed the database"),
    "model.safety": fixed("changed the safety model"),
    "model.labels_dismiss": fixed("dismissed the proposed labels"),
    "model.request_bodies": kept,
    "model.live_scoring": live_scoring,
    "model.update": updated,
    "model.avatar": fixed("changed the avatar"),
    "model.verify": fixed("started checking the files"),
    "model.repair": fixed("started repairing the files"),
    "model.reimport": fixed("started importing the files again"),
    "model.relocate": fixed("started moving the files"),
    "model.reference_score": reference_scored,
    "model.reference_remove": reference_removed,
    "model.label": labelled,
    "index.update": fixed("changed retrieval"),
    "index.source_add": fixed("added an index source"),
    "index.source_remove": fixed("removed an index source"),
    "index.file_add": fixed("uploaded a document to the index"),
    "index.file_remove": fixed("removed a document from the index"),
    "index.sync": fixed("started an index sync"),
}


def said(session: Session, owner: Owner, event: AuditEvent) -> Said:
    if event.action.startswith("version."):
        return version_said(owner, event)
    if event.action.startswith("key."):
        return key_said(event)
    if event.action.startswith("job."):
        return job_said(session, event)
    if event.action.startswith("feedback."):
        return feedback_said(event)
    if event.action == "model.base_change":
        return base_change_said(session, event)
    sentence = SENTENCES.get(event.action)
    return sentence(owner, event) if sentence is not None else Said(humanised(event.action))


def candidates(owner: Owner) -> ColumnElement[bool]:
    text = cast(AuditEvent.detail, String)
    mentioned = text.contains(f'"{owner.key}"', autoescape=True)
    targeted = AuditEvent.target == owner.key
    if owner.custom:
        own = or_(AuditEvent.target.like(f"{owner.key}@%"), AuditEvent.target.like(f"{owner.key}/feedback/%"))
        targeted = or_(targeted, own)
    related = or_(AuditEvent.action.like("key.%"), AuditEvent.action.like("job.%"))
    return and_(this_instance(owner), or_(targeted, and_(related, mentioned)))


def belongs(owner: Owner, event: AuditEvent) -> bool:
    detail: dict[str, Any] = event.detail or {}
    if event.action.startswith("key."):
        return owner.key in (detail.get("models") or [])
    if event.action.startswith("job."):
        return detail.get("model") == owner.key
    owned = event.target.startswith((f"{owner.key}@", f"{owner.key}/feedback/"))
    return event.target == owner.key or (owner.custom and owned)


@dataclass(frozen=True)
class Names:
    by_id: dict[int, str]
    by_handle: dict[str, str]

    def of(self, actor: str, actor_id: int | None) -> str | None:
        if actor == SYSTEM_ACTOR:
            return None
        named = self.by_id.get(actor_id) if actor_id is not None else None
        return named or self.by_handle.get(actor) or actor.partition("@")[0] or actor


def display_names(session: Session, actors: set[str]) -> dict[str, str]:
    found = users_by_handle(session, actors)
    return {handle: user.name for handle, user in found.items() if user.name and user.name != handle}


def activity_names(session: Session, people: set[tuple[str, int | None]]) -> Names:
    ids = {actor_id for _, actor_id in people if actor_id is not None}
    handles = {actor for actor, actor_id in people if actor_id is None}
    accounts = session.scalars(select(User).where(User.id.in_(ids))) if ids else []
    return Names(
        by_id={user.id: user.name for user in accounts if user.name}, by_handle=display_names(session, handles)
    )


def failure_reason(job: Job) -> str:
    return ": out of memory" if "memory" in (job.error or "").lower() else ""


def outcome_of(owner: Owner, job: Job, started: AuditEvent | None, names: Names) -> ModelActivityEvent:
    number = job.version_number
    name = f"v{number}"
    failed = job.status == JobStatus.FAILED
    actor = SYSTEM_ACTOR if failed or started is None else started.actor
    actor_id = None if failed or started is None else started.actor_id
    verb = "trained" if job.kind == JobKind.TRAIN else "scored"
    if started is not None and (started.detail or {}).get("rebase") is not None:
        verb = "rebuilt"
    if failed:
        text = f"{name} failed{failure_reason(job)}"
    else:
        text = f"{name} {verb}" if actor == SYSTEM_ACTOR else f"{verb} {name}"
    return ModelActivityEvent(
        id=-job.id,
        at=aware(job.finished_at or job.created_at),
        actor=actor,
        actor_id=actor_id,
        actor_name=names.of(actor, actor_id),
        action="version.failed" if failed else f"version.{verb}",
        text=text,
        link=version_link(owner, number),
        tone="failed" if failed else "neutral",
        score=None if failed or job.version is None else held_out_score(job.version),
    )


def prompt_scoring(job: Job) -> bool:
    return job.version is not None and job.version.kind == VersionKind.PROMPT and RESCORE not in job.params


def finished_runs(session: Session, owner: Owner) -> list[Job]:
    if owner.model_id is None:
        return []
    query = select(Job).where(
        Job.model_id == owner.model_id,
        Job.kind.in_((JobKind.TRAIN, JobKind.EVAL)),
        Job.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
        Job.version_number.is_not(None),
        Job.finished_at >= owner.created_at,
    )
    return [job for job in session.scalars(query) if job.kind == JobKind.TRAIN or prompt_scoring(job)]


def starts_of(found: list[AuditEvent], jobs: list[Job]) -> dict[int, AuditEvent]:
    starts = {number_of(event.target): event for event in reversed(found) if event.action == "version.create"}
    return {
        job.id: starts[job.version_number]
        for job in jobs
        if job.status == JobStatus.SUCCEEDED and job.version_number in starts
    }


def event_of(session: Session, owner: Owner, event: AuditEvent, names: Names) -> ModelActivityEvent:
    sentence = said(session, owner, event)
    return ModelActivityEvent(
        id=event.id,
        at=aware(event.at),
        actor=event.actor,
        actor_id=event.actor_id,
        actor_name=names.of(event.actor, event.actor_id),
        action=event.action,
        text=sentence.text,
        link=sentence.link,
        tone=sentence.tone,
    )


def activity_of(session: Session, name: str, limit: int) -> ModelActivity:
    owner = owner_of(session, name)
    query = select(AuditEvent).where(candidates(owner)).order_by(AuditEvent.id.desc())
    found = [event for event in session.scalars(query) if belongs(owner, event)]
    jobs = finished_runs(session, owner)
    starts = starts_of(found, jobs)
    merged = {event.id for event in starts.values()}
    kept = [event for event in found if event.id not in merged]
    moments = sorted(
        [(aware(event.at), event.id, event) for event in kept]
        + [(aware(job.finished_at or job.created_at), -job.id, job) for job in jobs],
        key=lambda entry: (entry[0], entry[1]),
        reverse=True,
    )[:limit]
    sources = [item if isinstance(item, AuditEvent) else starts.get(item.id) for _, _, item in moments]
    names = activity_names(session, {(source.actor, source.actor_id) for source in sources if source is not None})
    events = [
        event_of(session, owner, item, names)
        if isinstance(item, AuditEvent)
        else outcome_of(owner, item, starts.get(item.id), names)
        for _, _, item in moments
    ]
    return ModelActivity(events=events, total=len(kept) + len(jobs))


@router.get(
    "/models/{name}/activity",
    dependencies=[Depends(viewer)],
    summary="List what changed on a model",
    description="Audited changes to the model, its versions, its keys and its jobs, newest first, as sentences.",
)
def read_model_activity(
    name: str, session: SessionDep, limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT
) -> ModelActivity:
    return activity_of(session, name, limit)
