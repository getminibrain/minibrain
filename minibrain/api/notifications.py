from datetime import datetime
from typing import Literal, cast

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from minibrain.api.access import viewer
from minibrain.api.deps import SessionDep
from minibrain.auth.identity import Person, current_person
from minibrain.auth.roles import RANK
from minibrain.notifications import store
from minibrain.notifications.store import CATEGORIES, INBOX_SIZE, Category, Tone
from minibrain.registry.models import Notification

router = APIRouter(prefix="/api/notifications")

Show = Literal["all", "action"]


class NotificationInfo(BaseModel):
    id: int
    kind: str = Field(description="What happened, such as coordinator_short, model_down or training_finished.")
    category: Category
    needs_action: bool = Field(description="Stays until what it is about is fixed; outcomes are only news.")
    tone: Tone
    text: str
    href: str = Field(description="The page its action opens, or #whats-new for the What's new dialog.")
    action: str = Field(description="The label of its one action, such as Deploy v7.")
    raised_at: datetime
    read: bool


class NotificationInbox(BaseModel):
    items: list[NotificationInfo] = Field(
        description=f"Newest first: every open one that needs action, and the newest {INBOX_SIZE} of the rest."
    )
    unread: int
    needs_action: int = Field(description="Open notifications that need someone to act.")
    total: int = Field(description="Every notification you can see, including those past the newest shown.")


class NotificationReadRequest(BaseModel):
    ids: list[int] | None = Field(default=None, max_length=500, description="Leave out to mark every one read.")


class NotificationsMarked(BaseModel):
    marked: int


class NotificationClearRequest(BaseModel):
    ids: list[int] | None = Field(
        default=None,
        max_length=500,
        description="Leave out to clear every finished one. What needs action cannot be cleared: it leaves when fixed.",
    )


class NotificationsCleared(BaseModel):
    cleared: int


class NotificationCategory(BaseModel):
    category: Category
    label: str
    description: str
    muted: bool


class NotificationMuteChange(BaseModel):
    muted: bool


def person() -> Person:
    found = current_person()
    if found is None:
        raise HTTPException(status_code=401, detail="Sign in to read notifications.")
    return found


def info(row: Notification, read: bool) -> NotificationInfo:
    return NotificationInfo(
        id=row.id,
        kind=row.kind,
        category=cast(Category, row.category),
        needs_action=row.needs_action,
        tone=cast(Tone, row.tone),
        text=row.text,
        href=row.href,
        action=row.action,
        raised_at=row.raised_at,
        read=read,
    )


@router.get("", dependencies=[Depends(viewer)], summary="Read your notifications")
def read_inbox(session: SessionDep, show: Show = "all") -> NotificationInbox:
    me = person()
    rows = store.inbox(session, me.id, me.role, needs_action=show == "action")
    unread, action, total = store.counts(session, me.id, me.role)
    return NotificationInbox(
        items=[info(row, read) for row, read in rows], unread=unread, needs_action=action, total=total
    )


@router.post("/read", dependencies=[Depends(viewer)], summary="Mark notifications read")
def mark_read(body: NotificationReadRequest, session: SessionDep) -> NotificationsMarked:
    me = person()
    marked = store.mark_read(session, me.id, me.role, body.ids)
    session.commit()
    return NotificationsMarked(marked=marked)


@router.post("/clear", dependencies=[Depends(viewer)], summary="Clear finished notifications")
def clear(body: NotificationClearRequest, session: SessionDep) -> NotificationsCleared:
    me = person()
    cleared = store.clear(session, me.id, me.role, body.ids)
    session.commit()
    return NotificationsCleared(cleared=cleared)


def categories_for(session: Session, me: Person) -> list[NotificationCategory]:
    muted = store.muted(session, me.id)
    return [
        NotificationCategory(category=name, label=entry.label, description=entry.description, muted=name in muted)
        for name, entry in CATEGORIES.items()
        if me.role is not None and RANK[entry.role] <= RANK[me.role]
    ]


@router.get("/categories", dependencies=[Depends(viewer)], summary="List the kinds of notification you can mute")
def list_categories(session: SessionDep) -> list[NotificationCategory]:
    return categories_for(session, person())


@router.put("/categories/{category}", dependencies=[Depends(viewer)], summary="Mute or unmute a kind of notification")
def change_category(
    category: Category, body: NotificationMuteChange, session: SessionDep
) -> list[NotificationCategory]:
    me = person()
    if me.role is None or RANK[CATEGORIES[category].role] > RANK[me.role]:
        raise HTTPException(status_code=403, detail="Your role gets no notifications of this kind.")
    store.set_muted(session, me.id, category, body.muted)
    session.commit()
    return categories_for(session, me)
