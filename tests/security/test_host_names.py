from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from minibrain import check
from minibrain.auth.config import AuthConfigError
from minibrain.auth.hosts import HOSTS_ENV, REBINDING, load_hosts
from minibrain.gateway.relay import RELAY_PATH
from minibrain.gateway.standalone import create_gateway_app
from minibrain.provision import ConfigError, problems
from minibrain.settings import Settings
from tests.conftest import FakeBackend
from tests.security.test_trusted_proxies import FORGED, started, write
from tests.test_cli_check import Machine
from tests.test_gateway import Down

PUBLIC = "minibrain.corp.example"
REBOUND = "http://rebind.attack.example:8000"
LOOPBACK = "127.0.0.1"
ON_THIS_MACHINE = {"auth": {"proxy": {"addresses": [LOOPBACK]}, "roles": {"minibrain-admins": "admin"}}}


def listing(*names: str) -> dict[str, Any]:
    return ON_THIS_MACHINE | {"server": {"hosts": list(names)}}


@pytest.fixture(autouse=True)
def no_hosts_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(HOSTS_ENV, raising=False)


@pytest.fixture
def listed(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    yield from started(settings, monkeypatch, listing(PUBLIC, "*.apps.corp.example"))


def browser(app: FastAPI, base: str) -> TestClient:
    return TestClient(app, base_url=base, client=(LOOPBACK, 41000), follow_redirects=False)


def person(app: FastAPI, base: str) -> Any:
    answer = browser(app, base).get("/api/auth/session", headers=FORGED)
    assert answer.status_code == 200, answer.text
    return answer.json()["person"]


@pytest.mark.parametrize(
    "base",
    [
        f"https://{PUBLIC}",
        f"https://{PUBLIC.upper()}:8443",
        "https://team.apps.corp.example",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://[::1]:8000",
        "http://10.0.4.7:8000",
    ],
)
def test_a_listed_name_a_loopback_name_or_an_address_reaches_minibrain(listed: FastAPI, base: str) -> None:
    assert person(listed, base)["role"] == "admin"


@pytest.mark.parametrize(
    "base", [REBOUND, "https://corp.example", "https://apps.corp.example", f"https://{PUBLIC}.attack.example"]
)
def test_any_other_name_is_refused_on_every_path(listed: FastAPI, base: str) -> None:
    door = browser(listed, base)
    for path in ("/api/auth/session", "/healthz", "/", "/v1/models"):
        refused = door.get(path)
        assert refused.status_code == 421, (path, refused.text)
        assert "server.hosts" in refused.json()["detail"]
        assert refused.headers["x-content-type-options"] == "nosniff"


def test_proxy_headers_under_a_rebound_name_sign_no_one_in(listed: FastAPI) -> None:
    rebound = browser(listed, REBOUND)
    forged = rebound.get("/api/auth/session", headers=FORGED)
    assert forged.status_code == 421
    assert "person" not in forged.json()
    changed = rebound.post("/api/accounts", headers=FORGED, json={"email": "mallory@example.com"})
    assert changed.status_code == 421
    assert person(listed, f"https://{PUBLIC}")["role"] == "admin"


def test_machine_calls_reach_the_coordinator_under_its_own_name(listed: FastAPI) -> None:
    joined = browser(listed, "http://minibrain-coordinator:8000").post("/internal/worker/register", json={})
    assert joined.status_code == 401


def test_with_no_list_every_name_still_reaches_minibrain(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    for app in started(settings, monkeypatch, ON_THIS_MACHINE):
        assert person(app, REBOUND)["role"] == "admin"
        assert browser(app, REBOUND).get("/healthz").status_code == 200


def test_the_gateway_refuses_other_names_but_not_the_coordinators_relay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(tmp_path / "absent.yaml"))
    monkeypatch.setenv(HOSTS_ENV, f"{PUBLIC}, *.apps.corp.example")
    app = create_gateway_app(
        "http://coordinator", "token", tmp_path / "gateway", http=Down(), backend=FakeBackend(), background=False
    )
    with TestClient(app, base_url=f"https://{PUBLIC}") as gateway:
        assert gateway.get("/healthz").status_code == 200
        assert gateway.get("/healthz", headers={"Host": "10.0.4.8:8001"}).status_code == 200
        assert gateway.get("/healthz", headers={"Host": "rebind.attack.example"}).status_code == 421
        models = gateway.get("/v1/models", headers={"Host": "rebind.attack.example"})
        assert models.status_code == 421
        relayed = gateway.post(RELAY_PATH, headers={"Host": "minibrain-gateway:8001"}, json={})
        assert relayed.status_code == 401


def test_a_bad_entry_stops_the_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for given, message in (
        ([f"https://{PUBLIC}"], rf"server\.hosts: https://{PUBLIC} is not a host name"),
        ([f"{PUBLIC}:8443"], r"without a scheme or port"),
        ({"name": PUBLIC}, r"server\.hosts is a list"),
    ):
        write(tmp_path, monkeypatch, {"server": {"hosts": given}})
        with pytest.raises(AuthConfigError, match=message):
            load_hosts()
        with pytest.raises(ConfigError, match=message):
            problems()
    write(tmp_path, monkeypatch, {"server": {"hosts": f"{PUBLIC}, *.Apps.corp.example."}})
    found = load_hosts()
    assert (found.names, found.suffixes) == (frozenset({PUBLIC}), (".apps.corp.example",))
    monkeypatch.setenv(HOSTS_ENV, "other.corp.example")
    assert load_hosts().names == frozenset({"other.corp.example"})
    monkeypatch.setenv(HOSTS_ENV, "other.corp.example/path")
    with pytest.raises(ConfigError, match=f"{HOSTS_ENV}: other.corp.example/path"):
        problems()


@pytest.mark.parametrize(
    ("config", "warned"),
    [
        (ON_THIS_MACHINE, True),
        ({"auth": {"proxy": {"addresses": ["0.0.0.0/0"]}}}, True),
        ({"auth": {"proxy": {"addresses": ["::1"]}}}, True),
        (listing(PUBLIC), False),
        ({"auth": {"proxy": {"addresses": ["10.0.0.10/32"]}}}, False),
        ({"server": {"trusted_proxies": [LOOPBACK]}}, False),
    ],
)
def test_check_warns_when_a_proxy_on_this_machine_signs_people_in_and_no_names_are_listed(
    machine: Machine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config: dict[str, Any], warned: bool
) -> None:
    write(tmp_path, monkeypatch, config)
    assert (f"minibrain.yaml: {REBINDING}" in problems()) is warned
    result = check.run_check()
    assert (REBINDING in result.warnings) is warned
    assert ("server.hosts" in check.render(result, styled=False)) is warned


def test_check_warns_when_single_sign_on_returns_to_a_name_not_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oidc = {"issuer": "https://login.corp.example", "client_id": "minibrain"}
    redirect = {"redirect_url": "https://sso.corp.example/api/auth/oidc/callback"}
    write(tmp_path, monkeypatch, listing(PUBLIC) | {"auth": {"oidc": oidc | redirect}})
    assert "minibrain.yaml: auth.oidc.redirect_url names sso.corp.example, which server.hosts does not list" in (
        problems()
    )
    write(tmp_path, monkeypatch, listing(PUBLIC, "sso.corp.example") | {"auth": {"oidc": oidc | redirect}})
    assert not [warning for warning in problems() if "redirect_url" in warning]


@pytest.fixture
def machine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Machine:
    return Machine(monkeypatch, tmp_path)
