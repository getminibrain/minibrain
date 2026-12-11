from collections.abc import Iterator
from functools import partial
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from minibrain import cli
from minibrain.auth.throttle import ADDRESS_LIMIT
from minibrain.coordinator_link import GATEWAY_KEY_ENV
from minibrain.gateway import standalone
from minibrain.gateway.front_door import FRONT_DOOR_KEY_ENV, open_front_door
from minibrain.gateway.standalone import create_gateway_app
from minibrain.settings import Settings
from tests.conftest import FakeBackend
from tests.test_proxy import AUTH, PROXY, Proxied, as_person, proxied_install

KEY = "front-door-key"
LOCAL = ("127.0.0.1", 50000)
FORGED = as_person("mallory", "mallory@example.com", "minibrain-admins")


class Captured:
    config: uvicorn.Config | None = None

    def __init__(self, config: uvicorn.Config) -> None:
        Captured.config = config
        self.started = True

    def run(self) -> None:
        return None


@pytest.fixture
def proxied(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Proxied]:
    yield from proxied_install(settings, monkeypatch, AUTH)


def served_front_door(proxied: Proxied, monkeypatch: pytest.MonkeyPatch) -> Any:
    proxied.app.state.front_door_key = KEY
    transport = httpx.ASGITransport(app=proxied.app)
    monkeypatch.setattr(standalone, "open_front_door", partial(open_front_door, transport=transport))
    home = proxied.settings.home
    app = create_gateway_app("http://testserver", "t", home / "front-door", backend=FakeBackend(), front_door=KEY)
    monkeypatch.setattr(standalone, "create_gateway_app", lambda *_args, **_kwargs: app)
    monkeypatch.setattr(cli.uvicorn, "Server", Captured)
    monkeypatch.setattr(cli, "quiet_lifecycle", lambda: None)
    monkeypatch.setenv("MINIBRAIN_HOME", str(home))
    monkeypatch.setenv(FRONT_DOOR_KEY_ENV, KEY)
    monkeypatch.setenv(GATEWAY_KEY_ENV, "t")
    cli.gateway("http://testserver", "127.0.0.1", 8000, front_door=True, parent=None)
    config = Captured.config
    assert config is not None
    config.load()
    return config.loaded_app


def test_a_local_caller_never_borrows_the_proxys_address_through_the_front_door(
    proxied: Proxied, monkeypatch: pytest.MonkeyPatch
) -> None:
    door = served_front_door(proxied, monkeypatch)
    local = TestClient(door, client=LOCAL)
    borrowed = FORGED | {"X-Forwarded-For": PROXY, "X-Forwarded-Proto": "https"}
    assert local.get("/api/auth/session", headers=borrowed).json()["person"] is None
    assert local.get("/api/policies", headers=borrowed).status_code == 401
    assert proxied.users() == []
    real = TestClient(door, client=(PROXY, 41000))
    person = real.get("/api/auth/session", headers=FORGED).json()["person"]
    assert (person["name"], person["role"]) == ("mallory", "admin")


def test_a_local_caller_cannot_spread_sign_in_attempts_over_made_up_addresses(
    proxied: Proxied, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = TestClient(served_front_door(proxied, monkeypatch), client=LOCAL)
    wrong = {"email": "ada@example.com", "password": "not the password at all"}
    answers = [
        local.post("/api/auth/login", json=wrong, headers={"X-Forwarded-For": f"203.0.113.{index}"}).status_code
        for index in range(ADDRESS_LIMIT + 1)
    ]
    assert answers == [401] * ADDRESS_LIMIT + [429]
