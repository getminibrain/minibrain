from collections.abc import Iterator
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx2
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.app import create_app
from minibrain.auth.accounts import SESSION_COOKIE, create_local
from minibrain.auth.config import OIDC_CREDENTIAL_ENV, TRUSTED_PROXIES_ENV, AuthConfigError, load_auth
from minibrain.auth.oidc import PENDING_COOKIE
from minibrain.auth.roles import Role
from minibrain.auth.throttle import ADDRESS_LIMIT, LOCK_AFTER
from minibrain.provision import ConfigError, problems
from minibrain.registry.models import AuditEvent
from minibrain.settings import Settings
from tests.conftest import FakeBackend
from tests.fake_oidc import CLIENT_CREDENTIAL, FakeProvider
from tests.test_oidc import ADA, OIDC

TLS_PROXY = "10.0.0.9"
IDENTITY_PROXY = "10.0.0.2"
ADMIN = "ada@example.com"
PASSWORD = "correct horse battery"
WRONG = {"email": ADMIN, "password": "not it, not it"}
RIGHT = {"email": ADMIN, "password": PASSWORD}
FORGED = {"X-Forwarded-User": "mallory", "X-Forwarded-Groups": "minibrain-admins"}
LOOPBACK_HOST = "http://127.0.0.1:8000"


def write(home: Path, monkeypatch: pytest.MonkeyPatch, config: dict[str, Any]) -> None:
    home.mkdir(parents=True, exist_ok=True)
    path = home / "minibrain.yaml"
    path.write_text(yaml.safe_dump(config))
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(path))


def started(settings: Settings, monkeypatch: pytest.MonkeyPatch, config: dict[str, Any]) -> Iterator[FastAPI]:
    write(settings.home, monkeypatch, config)
    monkeypatch.setenv(OIDC_CREDENTIAL_ENV, CLIENT_CREDENTIAL)
    app = create_app(settings=settings, backend=FakeBackend(), background=False)
    with app.state.sessions() as session:
        create_local(session, ADMIN, "Ada", Role.ADMIN, PASSWORD)
        session.commit()
    with TestClient(app):
        yield app


@pytest.fixture
def behind_tls(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    config = {
        "server": {"trusted_proxies": [f"{TLS_PROXY}/32"]},
        "auth": {"proxy": {"addresses": [IDENTITY_PROXY]}, "roles": {"minibrain-admins": "admin"}},
    }
    yield from started(settings, monkeypatch, config)


def through(app: FastAPI, peer: str = TLS_PROXY, base: str = "https://minibrain.example") -> TestClient:
    return TestClient(app, base_url=base, client=(peer, 41000), follow_redirects=False)


def from_client(address: str) -> dict[str, str]:
    return {"X-Forwarded-For": f"198.51.100.200, {address}", "X-Forwarded-Proto": "https"}


def events(app: FastAPI, action: str) -> list[AuditEvent]:
    with app.state.sessions() as session:
        return list(session.scalars(select(AuditEvent).where(AuditEvent.action == action).order_by(AuditEvent.id)))


def test_a_proxy_trusted_for_addresses_passes_on_each_clients_address_and_no_identity(behind_tls: FastAPI) -> None:
    door = through(behind_tls)
    assert door.get("/api/auth/session", headers=FORGED | from_client("203.0.113.5")).json()["person"] is None
    stranger = through(behind_tls, peer="203.0.113.77")
    assert (
        stranger.get("/api/auth/session", headers=FORGED | {"X-Forwarded-For": IDENTITY_PROXY}).json()["person"] is None
    )
    signed = through(behind_tls, peer=IDENTITY_PROXY).get("/api/auth/session", headers=FORGED).json()["person"]
    assert signed["role"] == "admin"
    for _ in range(LOCK_AFTER):
        assert door.post("/api/auth/login", json=WRONG, headers=from_client("203.0.113.66")).status_code == 401
    assert "Too many" in door.post("/api/auth/login", json=RIGHT, headers=from_client("203.0.113.66")).text
    assert door.post("/api/auth/login", json=RIGHT, headers=from_client("203.0.113.5")).status_code == 200
    spent = [
        door.post(
            "/api/auth/login", json=WRONG | {"email": f"x{index}@example.com"}, headers=from_client("203.0.113.8")
        )
        for index in range(ADDRESS_LIMIT + 1)
    ]
    assert spent[-1].status_code == 429
    assert door.post("/api/auth/login", json=RIGHT, headers=from_client("203.0.113.5")).status_code == 200
    assert {event.ip for event in events(behind_tls, "auth.sign_in") if event.detail["sign_in"] == "local"} == {
        "203.0.113.5"
    }
    assert {event.ip for event in events(behind_tls, "auth.sign_in_failed")} == {"203.0.113.66", "203.0.113.8"}


@pytest.mark.parametrize(("schemes", "secure"), [("http, https", True), ("https, http", False)])
def test_the_scheme_is_the_one_the_listed_proxy_added_last(behind_tls: FastAPI, schemes: str, secure: bool) -> None:
    door = through(behind_tls, base=LOOPBACK_HOST)
    signed = door.post("/api/auth/login", json=RIGHT, headers={"X-Forwarded-Proto": schemes})
    assert signed.status_code == 200
    assert bool(SimpleCookie(signed.headers["set-cookie"])[SESSION_COOKIE]["secure"]) is secure
    assert ("strict-transport-security" in signed.headers) is secure


def sso_cookie_through(app: FastAPI, peer: str) -> str:
    provider = FakeProvider(claims=dict(ADA))
    app.state.oidc.transport = httpx2.MockTransport(provider.handle)
    browser = through(app, peer=peer, base=LOOPBACK_HOST)
    browser.headers["X-Forwarded-Proto"] = "https"
    begun = browser.get("/api/auth/oidc/start", params={"next": "/models"})
    pending = SimpleCookie(begun.headers["set-cookie"])[PENDING_COOKIE].value
    callback = urlparse(provider.authorize(begun.headers["location"]))
    done = browser.get(f"{callback.path}?{callback.query}", headers={"Cookie": f"{PENDING_COOKIE}={pending}"})
    assert done.headers["location"] == "/models", done.headers["location"]
    [session] = [value for value in done.headers.get_list("set-cookie") if value.startswith(f"{SESSION_COOKIE}=")]
    return session


@pytest.mark.parametrize(("listed", "secure"), [(True, True), (False, False)])
def test_single_sign_on_behind_a_proxy_that_rewrites_host_sets_a_secure_cookie_once_the_proxy_is_listed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, listed: bool, secure: bool
) -> None:
    config: dict[str, Any] = {"auth": {"oidc": OIDC}}
    if listed:
        config["server"] = {"trusted_proxies": [TLS_PROXY]}
    for app in started(settings, monkeypatch, config):
        cookie = sso_cookie_through(app, TLS_PROXY)
        assert bool(SimpleCookie(cookie)[SESSION_COOKIE]["secure"]) is secure


def test_trusted_proxies_are_checked_at_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(TRUSTED_PROXIES_ENV, raising=False)
    for given, message in (
        (["10.0.0.0/33"], r"server\.trusted_proxies: 10\.0\.0\.0/33"),
        (["proxy.internal"], r"server\.trusted_proxies: proxy\.internal"),
        ({"ingress": "10.0.0.9"}, r"server\.trusted_proxies is a list"),
    ):
        write(tmp_path, monkeypatch, {"server": {"trusted_proxies": given}})
        with pytest.raises(AuthConfigError, match=message):
            load_auth()
        with pytest.raises(ConfigError, match=message):
            problems()
    write(tmp_path, monkeypatch, {"server": {"trusted_proxies": "10.0.0.9, 10.1.0.0/16", "listen": "x"}})
    assert [str(network) for network in load_auth().forwarders] == ["10.0.0.9/32", "10.1.0.0/16"]
    assert "minibrain.yaml: unknown setting server.listen, ignored" in problems()
    monkeypatch.setenv(TRUSTED_PROXIES_ENV, "192.0.2.0/24")
    assert [str(network) for network in load_auth().forwarders] == ["192.0.2.0/24"]
    monkeypatch.setenv(TRUSTED_PROXIES_ENV, "192.0.2.0/24, not-an-address")
    with pytest.raises(ConfigError, match=f"{TRUSTED_PROXIES_ENV}: not-an-address"):
        problems()
