import datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from minibrain import cli
from minibrain.api import whats_new
from minibrain.auth.first_run import FirstRun
from minibrain.auth.roles import Role
from minibrain.changelog import MOST_HIGHLIGHTS, Highlight, bundled, release, running_release
from minibrain.notifications.release import SEEN_KEY, newer
from minibrain.product_feedback import THANKS
from minibrain.registry.models import Notification
from minibrain.registry.settings_store import read
from minibrain.versions import library_version
from tests.conftest import Harness

CHANGELOG = Path(__file__).resolve().parent / "fixtures" / "changelog.md"
HIGHLIGHTS = [
    "One",
    "Two, which runs on to a second line with [a link](https://example.com/docs).",
    "Three",
    "Four",
    "Five",
]
SHOWN = [Highlight(title=None, text=text) for text in HIGHLIGHTS]


def notices(harness: Harness, role: Role = Role.ADMIN, email: str | None = None) -> list[dict[str, Any]]:
    client = harness.client if email is None else harness.person(role, email)
    items = client.get("/api/notifications").json()["items"]
    return [item for item in items if item["kind"] == "updated"]


def start(harness: Harness, version: str) -> None:
    harness.app.state.notifier.version = version
    harness.app.state.notifier.run_once()


def seen(harness: Harness) -> Any:
    with harness.sessions() as session:
        return read(session, SEEN_KEY)


def test_a_fresh_install_records_its_version_without_a_notification(harness: Harness) -> None:
    start(harness, "0.2.0")
    assert seen(harness) == "0.2.0"
    assert notices(harness) == []


def test_admins_hear_once_per_new_version_and_can_clear_it(harness: Harness) -> None:
    start(harness, "0.2.0")
    start(harness, "0.3.0")
    [notice] = notices(harness)
    assert notice["text"] == "minibrain is updated to v0.3.0: see what's new"
    assert (notice["href"], notice["action"], notice["tone"]) == ("#whats-new", "What's new", "info")
    assert (notice["category"], notice["needs_action"]) == ("updates", False)
    start(harness, "0.3.0")
    assert len(notices(harness)) == 1

    cleared = harness.client.post("/api/notifications/clear", json={"ids": [notice["id"]]})
    assert cleared.json() == {"cleared": 1}
    start(harness, "0.3.0")
    assert notices(harness) == []
    with harness.sessions() as session:
        keys = list(session.scalars(select(Notification.key).where(Notification.kind == "updated")))
    assert keys == ["release:0.3.0"]

    start(harness, "0.2.0")
    start(harness, "0.3.0")
    assert notices(harness) == []
    assert seen(harness) == "0.3.0"
    start(harness, "0.3.1")
    assert [item["text"] for item in notices(harness)] == ["minibrain is updated to v0.3.1: see what's new"]


def test_only_admins_hear_about_an_update(harness: Harness) -> None:
    start(harness, "0.2.0")
    start(harness, "0.3.0")
    assert len(notices(harness)) == 1
    assert notices(harness, Role.BUILDER, "bea@example.com") == []
    assert notices(harness, Role.VIEWER, "vic@example.com") == []
    categories = harness.person(Role.BUILDER, "bea@example.com").get("/api/notifications/categories").json()
    assert "updates" not in [item["category"] for item in categories]


@pytest.mark.parametrize(
    ("running", "before", "expected"),
    [
        ("0.3.0", "0.2.9", True),
        ("0.10.0", "0.9.0", True),
        ("0.3.0", "0.3.0rc1", True),
        ("0.3.0rc2", "0.3.0rc1", True),
        ("0.3", "0.3.0", False),
        ("0.2.0", "0.3.0", False),
        ("0.3.0.dev1", "0.2.0", False),
    ],
)
def test_only_a_newer_release_counts_as_an_update(running: str, before: str, expected: bool) -> None:
    assert newer(running, before) is expected


def test_the_highlights_come_from_the_running_versions_entry() -> None:
    text = CHANGELOG.read_text()
    found = release(text, "0.3.0")
    assert found is not None
    assert found.date == datetime.date(2026, 12, 10)
    assert found.summary == "A release about **speed**."
    assert found.highlights == SHOWN
    assert len(found.highlights) == MOST_HIGHLIGHTS
    older = release(text, "0.2.0")
    assert older is not None
    assert (older.summary, older.highlights) == (None, [Highlight(title=None, text="Older")])
    assert release(text, "0.4.0") is None
    assert release(text, "Unreleased") is None


def test_whats_new_reads_the_changelog_that_ships_with_the_running_version(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(whats_new, "library_version", lambda name: "0.3.0")
    monkeypatch.setattr(whats_new, "running_release", lambda version: running_release(version, CHANGELOG))
    found = harness.person(None, "nobody@example.com").get("/api/system/whats-new")
    assert found.status_code == 200, found.text
    assert found.json() == {
        "version": "0.3.0",
        "date": "2026-12-10",
        "summary": "A release about **speed**.",
        "highlights": [{"title": None, "text": text, "screenshot": None} for text in HIGHLIGHTS],
        "sections": [],
    }
    monkeypatch.setattr(whats_new, "library_version", lambda name: "0.9.0")
    unknown = harness.client.get("/api/system/whats-new").json()
    assert unknown == {"version": "0.9.0", "date": None, "summary": None, "highlights": [], "sections": []}


def test_a_prerelease_without_its_own_entry_shows_what_is_unreleased() -> None:
    upcoming = running_release("0.4.0rc1", CHANGELOG)
    assert upcoming is not None
    assert (upcoming.version, upcoming.date, upcoming.highlights) == (
        "0.4.0rc1",
        None,
        [Highlight(None, "not out yet")],
    )
    assert running_release("0.4.0", CHANGELOG) is None
    assert running_release("0.4.0.dev1", CHANGELOG) is None


def test_the_bundled_changelog_has_highlights_for_this_version() -> None:
    assert bundled().is_file()
    found = running_release(library_version("minibrain"))
    assert found is not None
    assert found.highlights


@pytest.mark.parametrize(
    ("found", "thanked"),
    [
        (FirstRun(token="abc"), True),
        (FirstRun(admin="ada@example.com"), True),
        (FirstRun(waiting=True), False),
        (FirstRun(), False),
    ],
)
def test_only_the_first_start_says_thanks(found: FirstRun, thanked: bool, capsys: pytest.CaptureFixture[str]) -> None:
    cli.announce(lambda: True, found, "http://127.0.0.1:8000", False, "minibrain 0.1.2 · coordinator on x")
    output = capsys.readouterr().out
    assert output.count(THANKS) == (1 if thanked else 0)
    assert THANKS == (
        "Thank you for using minibrain!\nIdeas or problems: https://github.com/getminibrain/minibrain/discussions"
    )
