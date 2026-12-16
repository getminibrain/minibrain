import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.encryption.keys import keys_for
from minibrain.jobs.queue import enqueue
from minibrain.notifications.store import Raise, raise_one
from minibrain.registry.models import (
    AuditEvent,
    IndexDocument,
    JobKind,
    Model,
    PlaygroundSession,
    User,
    now,
)
from minibrain.registry.playground_sessions import seal_title
from tests.conftest import ADMIN_EMAIL, Harness
from tests.test_flow import SLUG, add_version, create_with_dataset

MANY = 1000
FAST_SECONDS = 1.0
TRIES = 3
DOCUMENTS = f"/api/models/{SLUG}/index/documents"
ACCOUNTS = "/api/accounts"
CHATS = "/api/playground/sessions"

Rows = Callable[[dict[str, Any]], list[dict[str, Any]]]


def fetch(harness: Harness, path: str, params: dict[str, Any]) -> dict[str, Any]:
    response = harness.client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def walk(harness: Harness, path: str, params: dict[str, Any], rows: Rows) -> tuple[list[dict[str, Any]], int]:
    seen: list[dict[str, Any]] = []
    cursor = None
    while True:
        body = fetch(harness, path, params | ({"cursor": cursor} if cursor else {}))
        seen += rows(body)
        cursor = body["next_cursor"]
        if cursor is None:
            return seen, body["total"]


def items(body: dict[str, Any]) -> list[dict[str, Any]]:
    return body["items"]


def people(body: dict[str, Any]) -> list[dict[str, Any]]:
    return body["people"]


def model_id(harness: Harness) -> int:
    with harness.sessions() as session:
        return session.scalars(select(Model.id).where(Model.slug == SLUG)).one()


def admin_id(harness: Harness) -> int:
    with harness.sessions() as session:
        return session.scalars(select(User.id).where(User.email == ADMIN_EMAIL)).one()


def add_documents(harness: Harness) -> None:
    create_with_dataset(harness)
    owner = model_id(harness)
    start = now()
    with harness.sessions() as session:
        for index in range(MANY):
            session.add(
                IndexDocument(
                    model_id=owner,
                    source="handbook",
                    key=f"doc-{index}",
                    title=f"Policy {index:04d}",
                    location=f"policies/{index:04d}.md",
                    content_hash=f"{index}",
                    synced_at=start + timedelta(seconds=index),
                )
            )
        session.commit()


def add_people(harness: Harness) -> None:
    moment = now()
    with harness.sessions() as session:
        for index in range(MANY):
            seen = moment - timedelta(minutes=index) if index % 2 == 0 else None
            session.add(
                User(
                    email=f"person{index:04d}@example.com",
                    name=f"Person {index:04d}",
                    source="oidc",
                    subject=f"subject-{index}",
                    last_sign_in_at=seen,
                )
            )
        session.commit()


def add_chats(harness: Harness) -> None:
    keys = keys_for(harness.settings)
    owner = admin_id(harness)
    start = now()
    with harness.sessions() as session:
        for index in range(MANY):
            row = PlaygroundSession(
                user_id=owner, model="spare-base", updated_at=start - timedelta(seconds=index), created_at=start
            )
            session.add(row)
            session.flush()
            seal_title(keys, row, f"Chat {index:04d}")
        session.commit()


def notice(key: str, text: str, needs_action: bool) -> Raise:
    return Raise(
        key=key,
        kind="machine_waiting" if needs_action else "training_finished",
        category="health",
        tone="warning" if needs_action else "success",
        text=text,
        href="/infrastructure",
        action="Open",
        needs_action=needs_action,
        role=Role.ADMIN,
    )


def best_seconds(harness: Harness, path: str, params: dict[str, Any]) -> float:
    found: list[float] = []
    for _ in range(TRIES):
        start = time.perf_counter()
        fetch(harness, path, params)
        found.append(time.perf_counter() - start)
    return min(found)


def deep_cursor(harness: Harness, path: str, rows: Rows) -> str:
    seen, _ = walk(harness, path, {"limit": 200}, rows)
    assert len(seen) >= MANY
    body = fetch(harness, path, {"limit": 200})
    for _ in range(3):
        body = fetch(harness, path, {"limit": 200, "cursor": body["next_cursor"]})
    return body["next_cursor"]


def test_index_documents_page_newest_synced_first_and_search_across_a_thousand(harness: Harness) -> None:
    add_documents(harness)
    first = fetch(harness, DOCUMENTS, {})
    assert len(first["items"]) == 50 and first["total"] == MANY and first["next_cursor"] is not None
    seen, total = walk(harness, DOCUMENTS, {"limit": 200}, items)
    assert total == MANY
    assert [item["title"] for item in seen] == [f"Policy {index:04d}" for index in reversed(range(MANY))]
    found, matched = walk(harness, DOCUMENTS, {"q": "policies/09", "limit": 30}, items)
    assert matched == 100 and len({item["id"] for item in found}) == 100
    assert all(item["location"].startswith("policies/09") for item in found)
    assert len(fetch(harness, DOCUMENTS, {"limit": 5000})["items"]) == 200


def test_accounts_page_search_and_sort_across_a_thousand(harness: Harness) -> None:
    add_people(harness)
    first = fetch(harness, ACCOUNTS, {})
    assert len(first["people"]) == 50 and first["total"] == MANY + 1 and first["mapping"] == []
    by_name, total = walk(harness, ACCOUNTS, {"limit": 200}, people)
    names = [person["name"] for person in by_name]
    assert total == MANY + 1 and len(set(names)) == MANY + 1 and names == sorted(names, key=str.lower)
    latest, _ = walk(harness, ACCOUNTS, {"sort": "last", "order": "desc", "limit": 150}, people)
    signed_in = [person["last_sign_in_at"] for person in latest if person["last_sign_in_at"] is not None]
    assert len(latest) == MANY + 1 and signed_in == sorted(signed_in, reverse=True)
    assert latest[0]["name"] in {"Person 0000", "admin"} and latest[-1]["last_sign_in_at"] is None
    found, matched = walk(harness, ACCOUNTS, {"q": "person09", "limit": 40}, people)
    assert matched == 100 and {person["email"][:8] for person in found} == {"person09"}


def test_playground_chats_page_newest_first_across_a_thousand(harness: Harness) -> None:
    add_chats(harness)
    first = fetch(harness, CHATS, {})
    assert len(first["items"]) == 100 and first["total"] == MANY
    seen, total = walk(harness, CHATS, {"limit": 300}, items)
    assert total == MANY and [item["title"] for item in seen] == [f"Chat {index:04d}" for index in range(MANY)]


def test_an_old_version_keeps_its_training_run_past_fifty_newer_jobs(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    with harness.sessions() as session:
        for index in range(60):
            enqueue(session, JobKind.LABEL, {"n": index}, model_id=model_id(harness))
        session.commit()
    listed: list[dict[str, Any]] = harness.client.get(f"/api/models/{SLUG}/versions").json()
    versions = {item["number"]: item for item in listed}
    assert versions[1]["run"]["kind"] == "train" and versions[1]["run"]["version"] == 1
    newest = fetch(harness, "/api/jobs", {"model": SLUG})["items"]
    assert versions[1]["run"]["id"] not in {job["id"] for job in newest}


def test_the_inbox_keeps_every_open_action_past_the_newest_fifty(harness: Harness) -> None:
    start = now() - timedelta(days=1)
    with harness.sessions() as session:
        raise_one(session, notice("machine:waiting", "A machine waits for approval.", True), start)
        for index in range(80):
            later = start + timedelta(minutes=index + 1)
            raise_one(session, notice(f"job:{index}", f"Run {index} finished.", False), later)
        session.commit()
    inbox = fetch(harness, "/api/notifications", {})
    assert inbox["total"] == 81 and len(inbox["items"]) == 51
    assert inbox["items"][-1]["kind"] == "machine_waiting"
    assert [item["text"] for item in inbox["items"][:2]] == ["Run 79 finished.", "Run 78 finished."]


def test_model_activity_says_how_many_events_lie_past_the_latest_two_hundred(harness: Harness) -> None:
    create_with_dataset(harness)
    with harness.sessions() as session:
        for index in range(250):
            session.add(AuditEvent(actor="admin", action="model.update", target=SLUG, detail={"n": index}))
        session.commit()
    activity = fetch(harness, f"/api/models/{SLUG}/activity", {"limit": 200})
    assert len(activity["events"]) == 200 and activity["total"] > 250


@pytest.mark.serial
def test_first_and_deep_pages_stay_fast_across_a_thousand(harness: Harness) -> None:
    add_documents(harness)
    add_people(harness)
    add_chats(harness)
    for path, rows in ((DOCUMENTS, items), (ACCOUNTS, people), (CHATS, items)):
        for params in ({}, {"q": "9"}, {"limit": 200, "cursor": deep_cursor(harness, path, rows)}):
            took = best_seconds(harness, path, params)
            assert took < FAST_SECONDS, f"{path} {params} took {took:.2f}s"


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("/api/requests", "model"),
        ("/api/requests/overview", "model"),
        ("/api/jobs", "model"),
        ("/api/audit", "target"),
        ("/api/feedback", "model"),
    ],
)
def test_a_filter_takes_up_to_200_values_and_refuses_more(harness: Harness, path: str, name: str) -> None:
    values = [f"model-{index}" for index in range(201)]
    assert harness.client.get(path, params={name: values[:200]}).status_code == 200
    assert harness.client.get(path, params={name: values}).status_code == 422
