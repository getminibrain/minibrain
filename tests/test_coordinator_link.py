import logging
import socket
import threading
from pathlib import Path
from typing import Any

import httpx
import pytest

from minibrain import worker as worker_module
from minibrain.coordinator_link import CoordinatorLink, reason_of
from minibrain.gateway import config as gateway_config
from minibrain.gateway.config import EMPTY, GatewayConfig, RemoteConfig
from tests.conftest import Harness
from tests.test_worker import Outage, outage_worker, queued_training, train_job

URL = "http://127.0.0.1:9000"
REQUEST = httpx.Request("GET", f"{URL}/internal/gateway/config")


def refused() -> httpx.ConnectError:
    try:
        raise ConnectionRefusedError(61, "Connection refused")
    except ConnectionRefusedError as cause:
        error = httpx.ConnectError("[Errno 61] Connection refused")
        error.__cause__ = cause
        return error


def answered(status: int) -> httpx.HTTPStatusError:
    response = httpx.Response(status, request=REQUEST)
    return httpx.HTTPStatusError(f"{status}", request=REQUEST, response=response)


def flaky(failures: list[Exception], stop: threading.Event, then: int = 1) -> Any:
    left = {"answers": then}

    def fetch(version: str, wait: float) -> GatewayConfig | None:
        if failures:
            raise failures.pop(0)
        left["answers"] -= 1
        if left["answers"] <= 0:
            stop.set()
        return None

    return fetch


def followed(tmp_path: Path, failures: list[Exception], caplog: pytest.LogCaptureFixture) -> list[str]:
    stop = threading.Event()
    source = RemoteConfig(flaky(failures, stop), tmp_path / "gateway-config.json", URL)
    with caplog.at_level(logging.INFO, logger="minibrain.gateway"):
        source.follow(stop, wait=0.0)
    return [record.getMessage() for record in caplog.records if record.name == "minibrain.gateway"]


def test_the_gateway_says_once_why_it_cannot_reach_the_coordinator_and_once_when_it_is_back(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gateway_config, "FIRST_RETRY_SECONDS", 0.0)
    lines = followed(tmp_path, [refused() for _ in range(5)], caplog)
    assert lines == [
        f"cannot reach the coordinator at {URL} (connection refused); no routes yet; check --coordinator-url and "
        "that minibrain coordinator runs there",
        f"coordinator reachable again at {URL}",
    ]


def test_a_new_reason_is_said_again_and_a_refused_token_names_the_token(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gateway_config, "FIRST_RETRY_SECONDS", 0.0)
    cache = tmp_path / "gateway-config.json"
    cache.write_text(GatewayConfig(version="v1", routes={}).to_json())
    stop = threading.Event()
    failures: list[Exception] = [refused(), refused(), answered(401), answered(401)]
    source = RemoteConfig(flaky(failures, stop), cache, URL)
    with caplog.at_level(logging.INFO, logger="minibrain.gateway"):
        source.follow(stop, wait=0.0)
    assert [record.getMessage() for record in caplog.records] == [
        f"cannot reach the coordinator at {URL} (connection refused); serving the 0 routes it sent last; "
        "check --coordinator-url and that minibrain coordinator runs there",
        f"cannot reach the coordinator at {URL} (it answered 401 Unauthorized); serving the 0 routes it sent last; "
        "check MINIBRAIN_GATEWAY_TOKEN",
        f"coordinator reachable again at {URL}",
    ]
    assert source.current() != EMPTY


def test_reasons_are_plain_words() -> None:
    assert reason_of(refused()) == "connection refused"
    timeout = httpx.ConnectTimeout("timed out")
    assert reason_of(timeout) == "timed out"
    unknown = httpx.ConnectError("[Errno 8] nodename nor servname provided, or not known")
    unknown.__cause__ = socket.gaierror(8, "nodename nor servname provided, or not known")
    assert reason_of(unknown) == "name not found"
    assert reason_of(answered(502)) == "it answered 502 Bad Gateway"


def test_the_link_stays_quiet_while_the_reason_holds(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("minibrain.test-link")
    link = CoordinatorLink(logger, f"at {URL}", "--coordinator")
    with caplog.at_level(logging.INFO, logger="minibrain.test-link"):
        link.back()
        for _ in range(4):
            link.lost(refused())
        link.back()
        link.back()
    assert len(caplog.records) == 2


def test_a_worker_logs_an_outage_once_and_says_when_the_coordinator_is_back(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    queued_training(harness)
    monkeypatch.setattr(worker_module, "RETRIES", 2)
    monkeypatch.setattr(worker_module, "MAX_BACKOFF_SECONDS", 0.2)
    monkeypatch.setenv("FAKE_JOB_SECONDS", "2")
    outage = Outage(harness.client)
    outage.come_back_after(3.0)
    with caplog.at_level(logging.INFO, logger="minibrain.worker"):
        assert outage_worker(harness, outage).run_once()
    assert train_job(harness)["status"] == "succeeded" and outage.refused > 3
    lines = [record.getMessage() for record in caplog.records if "coordinator" in record.getMessage()]
    url = harness.worker_config().api_url
    assert [line for line in lines if line.startswith("cannot reach")] == [
        f"cannot reach the coordinator at {url} (the coordinator is restarting); check --coordinator and that "
        "minibrain coordinator runs there"
    ]
    assert lines.count(f"coordinator reachable again at {url}") == 1
    assert not any("could not renew the lease" in record.getMessage() for record in caplog.records)
