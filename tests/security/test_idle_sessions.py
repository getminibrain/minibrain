from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from minibrain.api.access import still_allowed
from minibrain.auth.accounts import SESSION_COOKIE
from minibrain.auth.gate import RequestFacts
from minibrain.auth.roles import Role
from minibrain.registry.models import LoginSession, now
from minibrain.settings import Settings
from tests.test_accounts import Install, csrf, install, set_up
from tests.test_proxy import AUTH, Proxied, as_person, proxied_install

__all__ = ["install"]

BACKGROUND = {"X-Minibrain-Background": "1"}
IDLE_SECONDS = 480 * 60


@pytest.fixture
def proxied(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Proxied]:
    yield from proxied_install(settings, monkeypatch, AUTH)


def last_seen(install: Install) -> datetime:
    with install.sessions() as session:
        return session.scalars(select(LoginSession.last_seen_at)).one()


def seen_ago(install: Install, **delta: float) -> datetime:
    moment = now() - timedelta(**delta)
    with install.sessions() as session:
        session.execute(update(LoginSession).values(last_seen_at=moment))
        session.commit()
    return moment


def test_only_what_a_person_does_keeps_a_session_from_idling(install: Install) -> None:
    admin = set_up(install)
    before = seen_ago(install, minutes=10)
    polled = admin.get("/api/models", headers=BACKGROUND)
    assert polled.status_code == 200 and last_seen(install) == before
    assert IDLE_SECONDS - 10 * 60 - 5 <= int(polled.headers["x-signed-out-in"]) <= IDLE_SECONDS - 10 * 60
    used = admin.get("/api/models")
    assert last_seen(install) > before
    assert IDLE_SECONDS - 5 <= int(used.headers["x-signed-out-in"]) <= IDLE_SECONDS
    seen_ago(install, minutes=481)
    ended = admin.get("/api/models", headers=BACKGROUND)
    assert (ended.status_code, ended.headers.get("x-signed-out")) == (401, "idle:480")


def test_the_last_minute_before_the_idle_end_always_counts_what_a_person_does(install: Install) -> None:
    admin = set_up(install)
    assert admin.put("/api/policies/session_idle_minutes", json={"value": 1}, headers=csrf(admin)).status_code == 200
    before = seen_ago(install, seconds=10)
    assert admin.get("/api/models", headers=BACKGROUND).status_code == 200
    assert last_seen(install) == before
    used = admin.get("/api/models")
    assert last_seen(install) > before and int(used.headers["x-signed-out-in"]) >= 55
    assert admin.put("/api/policies/session_idle_minutes", json={"value": 0}, headers=csrf(admin)).status_code == 200
    assert "x-signed-out-in" not in admin.get("/api/models").headers


def test_a_job_event_stream_checking_its_session_does_not_count_as_use(install: Install) -> None:
    admin = set_up(install)
    before = seen_ago(install, minutes=10)
    token = admin.cookies.get(SESSION_COOKIE)
    facts = RequestFacts(path="/api/jobs/1/events", method="GET", token=token)
    app = install.client.app
    assert isinstance(app, FastAPI)
    assert still_allowed(app.state, facts, Role.VIEWER)
    assert last_seen(install) == before


def test_people_signed_in_by_a_proxy_get_no_idle_countdown(proxied: Proxied) -> None:
    client = proxied.client()
    reply = client.get("/api/models", headers=as_person("ada", "ada@example.com", "minibrain-admins"))
    assert reply.status_code == 200 and "x-signed-out-in" not in reply.headers
