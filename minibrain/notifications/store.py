from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, Select, and_, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from minibrain.auth.roles import RANK, Role
from minibrain.registry.models import Notification, NotificationMute, NotificationRead, now

KEEP_FOR = timedelta(days=30)
REOPEN_WITHIN = timedelta(hours=1)
READ_KEY = ["notification_id", "user_id"]
INBOX_SIZE = 50

Category = Literal["health", "models", "review", "keys", "training", "evaluation", "deploys", "downloads", "updates"]
Tone = Literal["success", "info", "warning", "destructive"]


@dataclass(frozen=True)
class CategoryInfo:
    label: str
    description: str
    role: Role


CATEGORIES: dict[Category, CategoryInfo] = {
    "health": CategoryInfo(
        "Platform health",
        "The coordinator short of resources, disks nearly full, machines offline, the audit log.",
        Role.ADMIN,
    ),
    "models": CategoryInfo(
        "Model problems", "A live model not serving, a failed engine, a version its deploy rule blocks.", Role.VIEWER
    ),
    "review": CategoryInfo("Review queue", "Answers waiting for review in Feedback.", Role.BUILDER),
    "keys": CategoryInfo("API keys", "Keys that expire within a week.", Role.BUILDER),
    "training": CategoryInfo("Your training runs", "A run you started finished or failed.", Role.BUILDER),
    "evaluation": CategoryInfo("Your evaluations", "Scoring you started is done.", Role.BUILDER),
    "deploys": CategoryInfo("Your deploys", "A version you deployed or rolled back to is live.", Role.BUILDER),
    "downloads": CategoryInfo(
        "Your exports and downloads", "An export or a base model download is ready.", Role.BUILDER
    ),
    "updates": CategoryInfo("Updates", "minibrain is updated to a new version, with what's new.", Role.ADMIN),
}


@dataclass(frozen=True)
class Raise:
    key: str
    kind: str
    category: Category
    tone: Tone
    text: str
    href: str
    action: str
    needs_action: bool
    person_id: int | None = None
    role: Role | None = None


def open_row(session: Session, key: str) -> Notification | None:
    return session.scalar(select(Notification).where(Notification.key == key, Notification.resolved_at.is_(None)))


def recently_resolved(session: Session, key: str, at: datetime) -> Notification | None:
    query = select(Notification).where(Notification.key == key, Notification.resolved_at >= at - REOPEN_WITHIN)
    return session.scalar(query.order_by(Notification.resolved_at.desc()).limit(1))


def refresh(row: Notification, item: Raise, at: datetime) -> None:
    shown = (row.tone, row.text, row.href, row.action)
    row.tone, row.text, row.href, row.action = item.tone, item.text, item.href, item.action
    if shown != (row.tone, row.text, row.href, row.action) or row.needs_action:
        row.updated_at = at


def raise_one(session: Session, item: Raise, at: datetime | None = None) -> Notification:
    moment = at or now()
    found = open_row(session, item.key)
    if found is not None:
        refresh(found, item, moment)
        return found
    again = recently_resolved(session, item.key, moment) if item.needs_action else None
    if again is not None:
        again.resolved_at = None
        again.raised_at = moment
        again.repeats += 1
        refresh(again, item, moment)
        session.execute(delete(NotificationRead).where(NotificationRead.notification_id == again.id))
        return again
    row = Notification(
        key=item.key,
        kind=item.kind,
        category=item.category,
        needs_action=item.needs_action,
        tone=item.tone,
        text=item.text,
        href=item.href,
        action=item.action,
        person_id=item.person_id,
        role=item.role.value if item.role is not None else None,
        raised_at=moment,
        updated_at=moment,
    )
    session.add(row)
    session.flush()
    return row


def open_needs(*where: ColumnElement[bool]) -> Select[Notification]:
    return select(Notification).where(Notification.resolved_at.is_(None), Notification.needs_action.is_(True), *where)


def resolve_missing(session: Session, kinds: Iterable[str], still: set[str], at: datetime | None = None) -> int:
    moment = at or now()
    gone = [row for row in session.scalars(open_needs(Notification.kind.in_(list(kinds)))) if row.key not in still]
    for row in gone:
        row.resolved_at = moment
    return len(gone)


def resolve_key(session: Session, key: str, at: datetime | None = None) -> bool:
    found = open_row(session, key)
    if found is None:
        return False
    found.resolved_at = at or now()
    return True


def resolve_stale(session: Session, kind: str, before: datetime, at: datetime | None = None) -> int:
    moment = at or now()
    gone = list(session.scalars(open_needs(Notification.kind == kind, Notification.updated_at < before)))
    for row in gone:
        row.resolved_at = moment
    return len(gone)


def known_keys(session: Session, keys: Iterable[str]) -> set[str]:
    wanted = list(set(keys))
    if not wanted:
        return set()
    return set(session.scalars(select(Notification.key).where(Notification.key.in_(wanted))))


def prune(session: Session, at: datetime | None = None) -> int:
    cutoff = (at or now()) - KEEP_FOR
    old = or_(
        Notification.resolved_at < cutoff,
        and_(Notification.needs_action.is_(False), Notification.raised_at < cutoff),
    )
    result = session.execute(delete(Notification).where(old))
    return int(getattr(result, "rowcount", 0) or 0)


def roles_up_to(role: Role | None) -> list[str]:
    if role is None:
        return []
    return [item.value for item in Role if RANK[item] <= RANK[role]]


def visible_to(person_id: int, role: Role | None, at: datetime | None = None) -> ColumnElement[bool]:
    moment = at or now()
    muted = select(NotificationMute.category).where(NotificationMute.user_id == person_id)
    allowed = [name for name, info in CATEGORIES.items() if role is not None and RANK[info.role] <= RANK[role]]
    return and_(
        or_(Notification.person_id == person_id, Notification.role.in_(roles_up_to(role))),
        Notification.category.in_(allowed),
        Notification.category.not_in(muted),
        Notification.resolved_at.is_(None),
        or_(Notification.needs_action.is_(True), Notification.raised_at >= moment - KEEP_FOR),
        ~cleared_by(person_id),
    )


def read_by(person_id: int) -> ColumnElement[bool]:
    return exists().where(NotificationRead.notification_id == Notification.id, NotificationRead.user_id == person_id)


def cleared_by(person_id: int) -> ColumnElement[bool]:
    return exists().where(
        NotificationRead.notification_id == Notification.id,
        NotificationRead.user_id == person_id,
        NotificationRead.cleared_at.is_not(None),
    )


def inbox(
    session: Session, person_id: int, role: Role | None, needs_action: bool = False, at: datetime | None = None
) -> list[tuple[Notification, bool]]:
    query = select(Notification, read_by(person_id)).where(visible_to(person_id, role, at))
    newest = (Notification.raised_at.desc(), Notification.id.desc())
    acting = query.where(Notification.needs_action.is_(True)).order_by(*newest)
    rows = list(session.execute(acting))
    if not needs_action:
        rest = query.where(Notification.needs_action.is_(False)).order_by(*newest).limit(INBOX_SIZE)
        rows = sorted([*rows, *session.execute(rest)], key=lambda row: (row[0].raised_at, row[0].id), reverse=True)
    return [(row, bool(seen)) for row, seen in rows]


def insert_for(session: Session) -> Callable[..., Any]:
    return postgresql_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert


def count(session: Session, *where: ColumnElement[bool]) -> int:
    return int(session.scalar(select(func.count()).select_from(Notification).where(*where)) or 0)


def counts(session: Session, person_id: int, role: Role | None, at: datetime | None = None) -> tuple[int, int, int]:
    shown = visible_to(person_id, role, at)
    unread = count(session, shown, ~read_by(person_id))
    action = count(session, shown, Notification.needs_action.is_(True))
    return unread, action, count(session, shown)


def mark_read(
    session: Session, person_id: int, role: Role | None, ids: list[int] | None, at: datetime | None = None
) -> int:
    moment = at or now()
    query = select(Notification.id).where(visible_to(person_id, role, moment), ~read_by(person_id))
    if ids is not None:
        query = query.where(Notification.id.in_(ids))
    found = list(session.scalars(query))
    if found:
        rows = [{"notification_id": item, "user_id": person_id, "read_at": moment} for item in found]
        session.execute(insert_for(session)(NotificationRead).values(rows).on_conflict_do_nothing())
    return len(found)


def clear(
    session: Session, person_id: int, role: Role | None, ids: list[int] | None, at: datetime | None = None
) -> int:
    moment = at or now()
    query = select(Notification.id).where(visible_to(person_id, role, moment), Notification.needs_action.is_(False))
    if ids is not None:
        query = query.where(Notification.id.in_(ids))
    found = list(session.scalars(query))
    if found:
        rows = [{"notification_id": i, "user_id": person_id, "read_at": moment, "cleared_at": moment} for i in found]
        statement = insert_for(session)(NotificationRead).values(rows)
        session.execute(
            statement.on_conflict_do_update(index_elements=READ_KEY, set_={"cleared_at": statement.excluded.cleared_at})
        )
    return len(found)


def muted(session: Session, person_id: int) -> set[str]:
    return set(session.scalars(select(NotificationMute.category).where(NotificationMute.user_id == person_id)))


def set_muted(session: Session, person_id: int, category: Category, on: bool) -> None:
    if on:
        row = {"user_id": person_id, "category": category}
        session.execute(insert_for(session)(NotificationMute).values(row).on_conflict_do_nothing())
        return
    session.execute(
        delete(NotificationMute).where(NotificationMute.user_id == person_id, NotificationMute.category == category)
    )
