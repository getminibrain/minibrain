from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.app import create_app
from minibrain.auth.accounts import create_local
from minibrain.auth.config import AuthConfigError, load_auth
from minibrain.auth.roles import Role
from minibrain.auth.throttle import LOCK_AFTER
from minibrain.registry.models import AuditEvent, User
from minibrain.settings import Settings
from tests.conftest import FakeBackend, blank_dataset
from tests.test_accounts import ADMIN, PASSWORD, csrf

PROXY = "10.0.0.2"
STRANGER = "198.51.100.7"
AUTH = {
    "proxy": {"addresses": ["10.0.0.0/30"]},
    "roles": {"minibrain-admins": "admin", "ML-Team": "builder"},
}


@dataclass
class Proxied:
    settings: Settings
    app: FastAPI

    def client(self, address: str = PROXY) -> TestClient:
        return TestClient(self.app, base_url="https://testserver", client=(address, 41000))

    def users(self) -> list[User]:
        with self.app.state.sessions() as session:
            return list(session.scalars(select(User).order_by(User.id)))

    def events(self, action: str) -> list[AuditEvent]:
        with self.app.state.sessions() as session:
            query = select(AuditEvent).where(AuditEvent.action == action).order_by(AuditEvent.id)
            return list(session.scalars(query))


def write_config(home: Path, monkeypatch: pytest.MonkeyPatch, auth: dict, policy: dict | None = None) -> None:
    path = home / "minibrain.yaml"
    path.write_text(yaml.safe_dump({"auth": auth} | ({"policy": policy} if policy else {})))
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(path))


def proxied_install(settings: Settings, monkeypatch: pytest.MonkeyPatch, auth: dict) -> Iterator[Proxied]:
    settings.home.mkdir(parents=True, exist_ok=True)
    write_config(settings.home, monkeypatch, auth)
    app = create_app(settings=settings, backend=FakeBackend(), background=False, config_max_age=0)
    with TestClient(app):
        yield Proxied(settings=settings, app=app)


@pytest.fixture
def proxied(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Proxied]:
    yield from proxied_install(settings, monkeypatch, AUTH)


def as_person(user: str, email: str | None = None, groups: str | None = None) -> dict[str, str]:
    headers = {"X-Forwarded-User": user}
    if email:
        headers["X-Forwarded-Email"] = email
    if groups is not None:
        headers["X-Forwarded-Groups"] = groups
    return headers


def test_proxy_headers_sign_people_in_and_map_their_groups(proxied: Proxied) -> None:
    client = proxied.client()
    admin = as_person("ada", "Ada@Example.com", "staff, minibrain-admins")
    info = client.get("/api/auth/session", headers=admin).json()
    assert info["methods"] == {"local": True, "oidc": None, "proxy": True}
    assert info["person"] | {"id": None} == {
        "id": None,
        "name": "ada",
        "email": "ada@example.com",
        "source": "proxy",
        "role": "admin",
        "role_locked": True,
    }
    assert client.get("/api/policies", headers=admin).status_code == 200
    builder = as_person("bea", "bea@example.com", "ml-team")
    assert client.get("/api/sources", headers=builder).status_code == 200
    assert client.get("/api/policies", headers=builder).status_code == 403
    assert [(user.subject, user.source, user.groups) for user in proxied.users()] == [
        ("ada", "proxy", ["staff", "minibrain-admins"]),
        ("bea", "proxy", ["ml-team"]),
    ]
    assert [(event.actor, event.detail["sign_in"]) for event in proxied.events("auth.sign_in")] == [
        ("ada@example.com", "proxy"),
        ("bea@example.com", "proxy"),
    ]
    assert [event.actor for event in proxied.events("account.create")] == ["ada@example.com", "bea@example.com"]


def test_proxy_headers_from_anywhere_else_are_ignored(proxied: Proxied) -> None:
    stranger = proxied.client(STRANGER)
    forged = as_person("ada", "ada@example.com", "minibrain-admins")
    assert stranger.get("/api/models", headers=forged).status_code == 401
    assert stranger.get("/api/auth/session", headers=forged).json()["person"] is None
    assert proxied.users() == []


def test_a_proxy_without_a_user_header_falls_back_to_sign_in(proxied: Proxied) -> None:
    client = proxied.client()
    assert client.get("/api/models").status_code == 401
    info = client.get("/api/auth/session").json()
    assert (info["setup"], info["person"]) == (False, None)


def test_unmapped_people_get_the_default_role(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    for proxied in proxied_install(settings, monkeypatch, AUTH):
        client = proxied.client()
        nobody = as_person("nia", "nia@example.com", "sales")
        refused = client.get("/api/models", headers=nobody)
        assert refused.status_code == 403 and "Ask an admin" in refused.json()["detail"]
        person = client.get("/api/auth/session", headers=nobody).json()["person"]
        assert (person["role"], person["role_locked"]) == (None, False)
        admin = as_person("ada", groups="minibrain-admins")
        changed = client.put("/api/policies/default_role", json={"value": "viewer"}, headers=admin)
        assert changed.status_code == 403
        headers = admin | csrf_for(client, admin)
        assert client.put("/api/policies/default_role", json={"value": "viewer"}, headers=headers).status_code == 200
        assert client.get("/api/models", headers=nobody).status_code == 200
        assert client.get("/api/sources", headers=nobody).status_code == 403


def csrf_for(client: TestClient, headers: dict[str, str]) -> dict[str, str]:
    return {"X-CSRF-Token": client.get("/api/auth/session", headers=headers).json()["csrf_token"]}


def test_proxy_people_need_the_csrf_token_too(proxied: Proxied) -> None:
    client = proxied.client()
    builder = as_person("bea", groups="ml-team")
    assert (
        client.post(
            "/api/models", json={"preset": "classify", "labels": ["billing", "bug"], "name": "Triage"}, headers=builder
        ).status_code
        == 403
    )
    token = csrf_for(client, builder)
    dataset = blank_dataset(client, builder | token)
    assert (
        client.post(
            "/api/models",
            json={"preset": "classify", "labels": ["billing", "bug"], "name": "Triage", "dataset": dataset},
            headers=builder | token,
        ).status_code
        == 201
    )
    other = as_person("cy", groups="ml-team")
    assert (
        client.post(
            "/api/models",
            json={"preset": "classify", "labels": ["billing", "bug"], "name": "Other", "dataset": dataset},
            headers=other | token,
        ).status_code
        == 403
    )


def test_admins_set_roles_unless_groups_decide(proxied: Proxied) -> None:
    client = proxied.client()
    admin = as_person("ada", groups="minibrain-admins")
    client.get("/api/auth/session", headers=as_person("nia", groups="sales"))
    people = client.get("/api/accounts", headers=admin).json()
    assert people["mapping"] == [
        {"group": "minibrain-admins", "role": "admin"},
        {"group": "ml-team", "role": "builder"},
    ]
    assert (people["default_role"], people["default_role_locked"]) == ("none", False)
    assert people["proxy_addresses"] == ["10.0.0.0/30"]
    ids = {person["name"]: person["id"] for person in people["people"]}
    headers = admin | csrf_for(client, admin)
    given = client.patch(f"/api/accounts/{ids['nia']}", json={"role": "builder"}, headers=headers)
    assert given.status_code == 200 and given.json()["role"] == "builder"
    assert client.get("/api/sources", headers=as_person("nia", groups="sales")).status_code == 200
    locked = client.patch(f"/api/accounts/{ids['ada']}", json={"role": "viewer"}, headers=headers)
    assert locked.status_code == 422 and "minibrain.yaml" in locked.json()["detail"]


def test_turned_off_proxy_people_are_refused(proxied: Proxied) -> None:
    client = proxied.client()
    admin = as_person("ada", groups="minibrain-admins")
    bea = as_person("bea", groups="ml-team")
    assert client.get("/api/models", headers=bea).status_code == 200
    bea_id = client.get("/api/auth/session", headers=bea).json()["person"]["id"]
    headers = admin | csrf_for(client, admin)
    assert client.patch(f"/api/accounts/{bea_id}", json={"disabled": True}, headers=headers).status_code == 200
    refused = client.get("/api/models", headers=bea)
    assert refused.status_code == 403 and "turned off" in refused.json()["detail"]


def test_forwarded_addresses_count_only_from_the_proxy(proxied: Proxied) -> None:
    admin = as_person("ada", groups="minibrain-admins")
    through = proxied.client()
    headers = admin | {"X-Forwarded-For": "203.0.113.5, 10.0.0.1", "X-Forwarded-Proto": "https"}
    headers |= csrf_for(through, headers)
    assert through.put("/api/policies/request_bodies", json={"value": True}, headers=headers).status_code == 200
    stranger = proxied.client(STRANGER)
    set_up_admin(proxied, stranger)
    token = csrf(stranger)
    spoofed = {"X-Forwarded-For": "203.0.113.99"} | token
    assert stranger.put("/api/policies/request_bodies", json={"value": False}, headers=spoofed).status_code == 200
    events = proxied.events("policy.update")
    assert [event.ip for event in events] == ["203.0.113.5", STRANGER]


def test_a_spoofed_first_forwarded_line_does_not_become_the_client(proxied: Proxied) -> None:
    admin = as_person("ada", groups="minibrain-admins")
    through = proxied.client()
    headers = admin | csrf_for(through, admin)
    lines = [*headers.items(), ("X-Forwarded-For", "6.6.6.6"), ("X-Forwarded-For", "203.0.113.9, 10.0.0.1")]
    assert through.put("/api/policies/request_bodies", json={"value": True}, headers=lines).status_code == 200
    assert [event.ip for event in proxied.events("policy.update")] == ["203.0.113.9"]


def set_up_admin(proxied: Proxied, client: TestClient) -> None:
    with proxied.app.state.sessions() as session:
        create_local(session, ADMIN, "Ada", Role.ADMIN, PASSWORD)
        session.commit()
    response = client.post("/api/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert response.status_code == 200, response.text


def test_sign_in_lockout_follows_the_address_the_proxy_vouches_for(proxied: Proxied) -> None:
    through = proxied.client()
    set_up_admin(proxied, through)
    wrong = {"email": ADMIN, "password": "guess guess guess"}
    for spoofed in range(LOCK_AFTER):
        stranger = proxied.client(STRANGER)
        assert (
            stranger.post("/api/auth/login", json=wrong, headers={"X-Forwarded-For": f"192.0.2.{spoofed}"}).status_code
            == 401
        )
    still = proxied.client(STRANGER).post("/api/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert "Too many failed sign-ins" in still.json()["detail"]
    for _ in range(LOCK_AFTER):
        assert (
            through.post("/api/auth/login", json=wrong, headers={"X-Forwarded-For": "203.0.113.5"}).status_code == 401
        )
    right = {"email": ADMIN, "password": PASSWORD}
    assert "Too many" in through.post("/api/auth/login", json=right, headers={"X-Forwarded-For": "203.0.113.5"}).text
    assert through.post("/api/auth/login", json=right, headers={"X-Forwarded-For": "203.0.113.6"}).status_code == 200


def test_local_accounts_still_work_behind_the_proxy(proxied: Proxied) -> None:
    client = proxied.client(STRANGER)
    set_up_admin(proxied, client)
    assert client.get("/api/models").status_code == 200
    assert client.get("/api/auth/session").json()["person"]["source"] == "local"


def test_auth_config_is_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for auth, message in (
        ({"proxy": {"addresses": []}}, "cannot be empty"),
        ({"proxy": {"addresses": ["not-an-ip"]}}, "not an address"),
        ({"roles": {"ops": "owner"}}, "not viewer, builder or admin"),
        ({"proxy": {"addresses": ["10.0.0.1"], "user_header": "X Forwarded"}}, "header name"),
    ):
        write_config(tmp_path, monkeypatch, auth)
        with pytest.raises(AuthConfigError, match=message):
            load_auth()
    write_config(tmp_path, monkeypatch, {"default_role": "viewer"})
    assert load_auth().proxy is None


def test_default_role_set_in_the_config_file_is_locked(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    for proxied in proxied_install(settings, monkeypatch, AUTH | {"default_role": "viewer"}):
        client = proxied.client()
        nobody = as_person("nia", groups="sales")
        assert client.get("/api/models", headers=nobody).status_code == 200
        admin = as_person("ada", groups="minibrain-admins")
        headers = admin | csrf_for(client, admin)
        refused = client.put("/api/policies/default_role", json={"value": "none"}, headers=headers)
        assert refused.status_code == 409
        people = client.get("/api/accounts", headers=admin).json()
        assert (people["default_role"], people["default_role_locked"]) == ("viewer", True)


def test_a_display_name_never_takes_over_someone_elses_keys(proxied: Proxied) -> None:
    client = proxied.client()
    owner = as_person("bea", "bea@example.com", "ml-team")
    owner |= csrf_for(client, owner)
    dataset = blank_dataset(client, owner)
    body = {"preset": "classify", "labels": ["billing", "bug"], "name": "Triage", "dataset": dataset}
    slug = client.post("/api/models", json=body, headers=owner).json()["slug"]
    models = [{"kind": "custom", "key": slug}]
    key = client.post("/api/keys", json={"name": "bea", "models": models}, headers=owner).json()
    mallory = as_person("mallory", groups="ml-team") | {"X-Forwarded-Preferred-Username": "bea@example.com"}
    mallory |= csrf_for(client, mallory)
    assert client.get("/api/keys", headers=mallory).json() == []
    assert client.put(f"/api/keys/{key['id']}/models", json={"models": models}, headers=mallory).status_code == 404
    assert client.delete(f"/api/keys/{key['id']}", headers=mallory).status_code == 404
    client.post("/api/keys", json={"name": "mine", "models": models}, headers=mallory)
    assert [item["name"] for item in client.get("/api/keys", headers=owner).json()] == ["bea"]
    bea, mal = proxied.users()
    created = proxied.events("key.create")
    assert [(event.actor, event.actor_id) for event in created] == [
        ("bea@example.com", bea.id),
        ("proxy:mallory", mal.id),
    ]


def test_a_role_change_in_the_proxy_groups_is_audited(proxied: Proxied) -> None:
    client = proxied.client()
    client.get("/api/auth/session", headers=as_person("bea", "bea@example.com", "ml-team"))
    client.get("/api/auth/session", headers=as_person("bea", "bea@example.com", "ml-team"))
    client.get("/api/auth/session", headers=as_person("bea", "bea@example.com", "ml-team, minibrain-admins"))
    [change] = proxied.events("account.provider_role")
    assert (change.actor, change.detail["from"], change.detail["to"], change.detail["sign_in"]) == (
        "bea@example.com",
        "builder",
        "admin",
        "proxy",
    )
    [signed] = proxied.events("auth.sign_in")
    assert signed.detail == {"sign_in": "proxy", "role": "builder"}


def test_no_role_for_a_proxy_person_never_falls_back_to_the_default_role(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    for proxied in proxied_install(settings, monkeypatch, AUTH):
        client = proxied.client()
        nobody = as_person("nia", "nia@example.com", "sales")
        admin = as_person("ada", groups="minibrain-admins")
        headers = admin | csrf_for(client, admin)
        assert client.put("/api/policies/default_role", json={"value": "builder"}, headers=headers).status_code == 200
        assert client.get("/api/sources", headers=nobody).status_code == 200
        nia = next(user.id for user in proxied.users() if user.email == "nia@example.com")
        for role in ("viewer", "none"):
            changed = client.patch(f"/api/accounts/{nia}", json={"role": role}, headers=headers)
            assert changed.status_code == 200, changed.text
        assert client.get("/api/models", headers=nobody).status_code == 403
        person = client.get("/api/auth/session", headers=nobody).json()["person"]
        assert person["role"] is None
        assert client.patch(f"/api/accounts/{nia}", json={"role": "viewer"}, headers=headers).status_code == 200
        assert client.get("/api/models", headers=nobody).status_code == 200
