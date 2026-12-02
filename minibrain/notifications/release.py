import re

from sqlalchemy.orm import Session

from minibrain.auth.roles import Role
from minibrain.notifications.store import Raise
from minibrain.registry.settings_store import read, write

SEEN_KEY = "release.seen"
KIND = "updated"
WHATS_NEW_HREF = "#whats-new"
RELEASE_PARTS = 3
STAGES = ("a", "b", "rc")
RELEASE = re.compile(r"^v?(?P<release>\d+(?:\.\d+)*)(?:(?P<stage>a|b|rc)(?P<number>\d+))?$")

Order = tuple[tuple[int, ...], tuple[int, int]]


def order(version: str) -> Order | None:
    found = RELEASE.match(version.strip())
    if found is None:
        return None
    parts = [int(part) for part in found["release"].split(".")]
    release = tuple(parts + [0] * (RELEASE_PARTS - len(parts)))
    stage = (STAGES.index(found["stage"]), int(found["number"])) if found["stage"] else (len(STAGES), 0)
    return release, stage


def newer(running: str, seen: str) -> bool:
    now, before = order(running), order(seen)
    return now is not None and before is not None and now > before


def updated(running: str) -> Raise:
    return Raise(
        key=f"release:{running}",
        kind=KIND,
        category="updates",
        tone="info",
        text=f"minibrain is updated to v{running}: see what's new",
        href=WHATS_NEW_HREF,
        action="What's new",
        needs_action=False,
        role=Role.ADMIN,
    )


def release_raise(session: Session, running: str | None) -> Raise | None:
    if running is None:
        return None
    seen = read(session, SEEN_KEY)
    if not isinstance(seen, str):
        write(session, SEEN_KEY, running)
        return None
    if not newer(running, seen):
        return None
    write(session, SEEN_KEY, running)
    return updated(running)
