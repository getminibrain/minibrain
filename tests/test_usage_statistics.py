import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NoReturn, cast

import httpx
import pytest
import uvicorn
import yaml

from minibrain import cli
from minibrain.api.deps import local_node
from minibrain.auth.first_run import FirstRun
from minibrain.leader import SingleLeader
from minibrain.policy import load as load_policy
from minibrain.provision import ConfigError, problems
from minibrain.registry.models import RequestLog
from minibrain.telemetry import usage
from minibrain.telemetry.usage import (
    DESTINATION,
    NOTICE,
    RANGES,
    SCHEMA,
    URL_ENV,
    UsageReporter,
    in_range,
    payload,
    read_sent,
)
from tests.conftest import Harness
from tests.test_flow import create_model

TOP_LEVEL = {"schema", "install_id", "version", "os", "engines", "accelerators", "counts", "features"}
COUNTS = {"models", "versions", "datasets", "machines", "requests"}
LABELS = {label for _, label in RANGES}
TOKEN = set("abcdefghijklmnopqrstuvwxyz0123456789_")
START = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
SWITCHES = ("MINIBRAIN_TELEMETRY", "MINIBRAIN_OFFLINE", "MINIBRAIN_POLICY_USAGE_STATISTICS", URL_ENV)


@dataclass
class Sender:
    answer: bool = True
    sent: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def __call__(self, url: str, body: dict[str, Any]) -> bool:
        self.sent.append((url, body))
        return self.answer


@dataclass
class Clock:
    moment: datetime = START

    def __call__(self) -> datetime:
        return self.moment


@pytest.fixture(autouse=True)
def default_switches(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in SWITCHES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(tmp_path / "minibrain.yaml"))


@pytest.fixture
def sender(no_network: None) -> Sender:
    return Sender()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def reporter(harness: Harness, sender: Sender, clock: Clock) -> UsageReporter:
    return UsageReporter(harness.sessions, harness.settings, lambda: local_node(harness.app), sender, clock)


def built(harness: Harness) -> dict[str, Any]:
    with harness.sessions() as session:
        return payload(session, harness.settings, local_node(harness.app), "id", load_policy(session))


def set_policy(harness: Harness, name: str, value: Any) -> int:
    return harness.client.put(f"/api/policies/{name}", json={"value": value}).status_code


def log_requests(harness: Harness, count: int) -> None:
    with harness.sessions() as session:
        moment = datetime.now(UTC)
        for _ in range(count):
            session.add(RequestLog(at=moment, model="support-triage", status=200, latency_ms=1.0))
        session.commit()


def test_the_payload_holds_only_the_allowed_fields_and_no_names(harness: Harness) -> None:
    create_model(harness, "Support Triage")
    log_requests(harness, 3)
    found = built(harness)
    assert set(found) == TOP_LEVEL
    assert set(found["counts"]) == COUNTS
    assert found["schema"] == SCHEMA == 1
    assert found["os"] in {"linux", "macos", "windows", "other"}
    for listed in ("engines", "accelerators", "features"):
        assert all(set(item) <= TOKEN for item in found[listed]), listed
    assert "upload_sources" in found["features"] and "prompt_versions" in found["features"]
    text = json.dumps(found).lower()
    host = local_node(harness.app).host.lower()
    for name in ("support triage", "support-triage", "blank", host, harness.settings.home.name.lower()):
        assert name not in text, name
    assert len(text) < 2048


def test_counts_are_ranges_not_exact_numbers(harness: Harness) -> None:
    assert [in_range(count) for count in (0, 1, 5, 42, 999, 12_345, 5_000_000)] == [
        "0",
        "1",
        "2-9",
        "10-99",
        "100-999",
        "10000-99999",
        "1000000+",
    ]
    for index in range(3):
        create_model(harness, f"Model {index}")
    log_requests(harness, 12)
    counts = built(harness)["counts"]
    assert set(counts.values()) <= LABELS
    assert (counts["models"], counts["versions"], counts["machines"], counts["requests"]) == (
        "2-9",
        "2-9",
        "1",
        "10-99",
    )


def test_it_sends_once_a_day_to_getminibrain_com_and_keeps_what_it_sent(
    harness: Harness, sender: Sender, clock: Clock
) -> None:
    sending = reporter(harness, sender, clock)
    assert sending.run_once() is True
    [(url, body)] = sender.sent
    assert url == DESTINATION == "https://getminibrain.com/usage"
    sent = read_sent(harness.settings.home)
    assert (sent.sent_at, sent.delivered, sent.payload) == (START, True, body)
    assert sent.install_id == body["install_id"] and len(body["install_id"]) == 36
    clock.moment = START + timedelta(hours=23)
    assert sending.run_once() is False
    clock.moment = START + timedelta(days=1)
    assert sending.run_once() is True
    assert len(sender.sent) == 2 and sender.sent[1][1]["install_id"] == body["install_id"]


def test_a_failed_send_is_dropped_until_the_next_day(harness: Harness, sender: Sender, clock: Clock) -> None:
    sender.answer = False
    sending = reporter(harness, sender, clock)
    assert sending.run_once() is False
    sent = read_sent(harness.settings.home)
    assert (sent.sent_at, sent.delivered) == (START, False)
    clock.moment = START + timedelta(hours=1)
    assert sending.run_once() is False
    assert len(sender.sent) == 1


def test_post_drops_errors_and_refuses_plain_http(monkeypatch: pytest.MonkeyPatch, no_network: None) -> None:
    calls: list[str] = []

    def unreachable(url: str, **_kwargs: Any) -> NoReturn:
        calls.append(url)
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", unreachable)
    assert usage.post(DESTINATION, {"schema": 1}) is False
    assert usage.post("http://getminibrain.com/usage", {"schema": 1}) is False
    assert calls == [DESTINATION]


def test_the_url_can_be_pointed_elsewhere_for_tests(
    harness: Harness, sender: Sender, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(URL_ENV, "http://127.0.0.1:9/usage")
    reporter(harness, sender, clock).run_once()
    assert sender.sent[0][0] == "http://127.0.0.1:9/usage"


def turn_off_by_env(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_TELEMETRY", "0")


def turn_off_by_yaml(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    Path(os.environ["MINIBRAIN_CONFIG"]).write_text(yaml.safe_dump({"telemetry": False}))


def turn_off_by_setting(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    assert set_policy(harness, "usage_statistics", False) == 200


def turn_off_offline(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")


def turn_off_by_network(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    assert set_policy(harness, "network", "offline") == 200


def turn_off_by_allowlist(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    assert set_policy(harness, "network", "allowlist") == 200


@pytest.mark.parametrize(
    "turn_off",
    [
        turn_off_by_env,
        turn_off_by_yaml,
        turn_off_by_setting,
        turn_off_offline,
        turn_off_by_network,
        turn_off_by_allowlist,
    ],
)
def test_each_switch_turns_them_off(
    harness: Harness, sender: Sender, clock: Clock, monkeypatch: pytest.MonkeyPatch, turn_off: Any
) -> None:
    turn_off(harness, monkeypatch)
    assert reporter(harness, sender, clock).run_once() is False
    assert sender.sent == []
    assert harness.client.get("/api/auth/session").json()["usage_statistics"] is False
    found = harness.client.get("/api/system/install").json()["usage"]
    assert found["on"] is False and found["payload"] is None
    assert cli.usage_notice(harness.settings) is None


def test_under_allowlist_they_go_only_when_getminibrain_com_is_listed(
    harness: Harness, sender: Sender, clock: Clock
) -> None:
    assert set_policy(harness, "network", "allowlist") == 200
    endpoint = endpoint_of(harness)
    assert endpoint is not None and endpoint["allowed"] is False
    assert set_policy(harness, "allowed_hosts", ["getminibrain.com"]) == 200
    assert reporter(harness, sender, clock).run_once() is True
    endpoint = endpoint_of(harness)
    assert endpoint is not None and endpoint["allowed"] is True


def endpoint_of(harness: Harness) -> dict[str, Any] | None:
    endpoints = harness.client.get("/api/system/install").json()["network"]["endpoints"]
    return next((item for item in endpoints if item["name"] == "Usage statistics"), None)


@pytest.mark.parametrize(
    ("env", "yaml_body", "source"),
    [({"MINIBRAIN_TELEMETRY": "0"}, None, "environment"), ({}, {"telemetry": False}, "config file")],
)
def test_config_locks_the_switch(
    harness: Harness,
    monkeypatch: pytest.MonkeyPatch,
    env: dict[str, str],
    yaml_body: dict[str, Any] | None,
    source: str,
) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    if yaml_body is not None:
        Path(os.environ["MINIBRAIN_CONFIG"]).write_text(yaml.safe_dump(yaml_body))
    assert problems() == []
    found = harness.client.get("/api/system/install").json()["usage"]
    assert (found["switched_on"], found["locked"], found["source"]) == (False, True, source)
    assert set_policy(harness, "usage_statistics", True) == 409


def test_a_telemetry_key_that_is_not_true_or_false_stops_the_start(harness: Harness) -> None:
    Path(os.environ["MINIBRAIN_CONFIG"]).write_text(yaml.safe_dump({"telemetry": "maybe"}))
    with pytest.raises(ConfigError, match="telemetry: must be true or false"):
        problems()


def test_this_install_shows_the_line_the_switch_and_the_last_payload(
    harness: Harness, sender: Sender, clock: Clock
) -> None:
    found = harness.client.get("/api/system/install").json()["usage"]
    assert (found["on"], found["locked"], found["notice"], found["sent_at"]) == (True, False, NOTICE, None)
    assert endpoint_of(harness) == {
        "name": "Usage statistics",
        "url": DESTINATION,
        "allowed": True,
        "by_policy": True,
        "inside_network": False,
    }
    reporter(harness, sender, clock).run_once()
    found = harness.client.get("/api/system/install").json()["usage"]
    assert found["payload"] == sender.sent[0][1] and found["delivered"] is True
    assert set_policy(harness, "usage_statistics", False) == 200
    assert endpoint_of(harness) is None
    assert harness.client.get("/api/system/install").json()["usage"]["payload"] == sender.sent[0][1]


def test_serve_says_so_in_one_line_while_they_are_on(harness: Harness, capsys: pytest.CaptureFixture[str]) -> None:
    notice = cli.usage_notice(harness.settings)
    assert notice == NOTICE and "MINIBRAIN_TELEMETRY=0" in notice and "\n" not in notice
    server = cast(uvicorn.Server, SimpleNamespace(started=True))
    cli.announce(server, FirstRun(), "http://127.0.0.1:8000", False, "minibrain 0.1.2 · coordinator on x", notice)
    assert capsys.readouterr().err == f"minibrain 0.1.2 · coordinator on x\n{NOTICE}\n"


def test_only_the_leading_coordinator_sends(
    harness: Harness, sender: Sender, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(usage, "FIRST_DELAY_SECONDS", 0.0)
    standby = SimpleNamespace(held=lambda: False)
    for leader, expected in ((standby, 0), (SingleLeader(), 1)):
        stop = threading.Event()
        thread = threading.Thread(target=reporter(harness, sender, clock).forever, args=(stop, leader))
        thread.start()
        for _ in range(100):
            if len(sender.sent) >= expected:
                break
            threading.Event().wait(0.05)
        stop.set()
        thread.join(5)
        assert len(sender.sent) == expected


def test_nothing_is_sent_from_workers(harness: Harness, monkeypatch: pytest.MonkeyPatch, no_network: None) -> None:
    reports: list[UsageReporter] = []
    monkeypatch.setattr(UsageReporter, "run_once", lambda self: reports.append(self) or True)
    harness.worker().run_once()
    assert reports == []
    loaded = subprocess.run(
        [sys.executable, "-c", "import sys, minibrain.worker; print('minibrain.telemetry.usage' in sys.modules)"],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    assert loaded.stdout.strip() == "False"
