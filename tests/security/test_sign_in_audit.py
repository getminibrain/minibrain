from collections.abc import Iterator

import pytest

from minibrain.settings import Settings
from tests.test_accounts import ADMIN, PASSWORD
from tests.test_proxy import AUTH, PROXY, Proxied, as_person, proxied_install, set_up_admin

CLIENT = "203.0.113.5"


@pytest.fixture
def proxied(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Proxied]:
    yield from proxied_install(settings, monkeypatch, AUTH)


def test_a_proxy_sign_in_is_audited_with_the_address_the_proxy_vouches_for(proxied: Proxied) -> None:
    through = proxied.client()
    first = as_person("ada", "ada@example.com", "minibrain-admins") | {"X-Forwarded-For": CLIENT}
    assert through.get("/api/auth/session", headers=first).json()["person"]["role"] == "admin"
    for action in ("account.create", "auth.sign_in"):
        assert [event.ip for event in proxied.events(action)] == [CLIENT], action


def test_password_sign_ins_are_audited_with_the_callers_address(proxied: Proxied) -> None:
    through = proxied.client()
    set_up_admin(proxied, through)
    wrong = through.post(
        "/api/auth/login", json={"email": ADMIN, "password": "not it at all"}, headers={"X-Forwarded-For": CLIENT}
    )
    assert wrong.status_code == 401
    right = through.post(
        "/api/auth/login", json={"email": ADMIN, "password": PASSWORD}, headers={"X-Forwarded-For": CLIENT}
    )
    assert right.status_code == 200
    assert [event.ip for event in proxied.events("auth.sign_in_failed")] == [CLIENT]
    assert [event.ip for event in proxied.events("auth.sign_in")] == [PROXY, CLIENT]
    assert {event.detail["sign_in"] for event in proxied.events("auth.sign_in")} == {"local"}
