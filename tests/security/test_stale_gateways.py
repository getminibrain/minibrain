import threading
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from minibrain.gateway.config import RemoteConfig
from tests.conftest import Harness

HOUR = 3600.0


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


def unreachable(*_args: Any, **_kwargs: Any) -> Any:
    raise httpx.ConnectError("connection refused")


def refused(*_args: Any, **_kwargs: Any) -> Any:
    request = httpx.Request("GET", "http://coordinator/internal/gateway/config")
    raise httpx.HTTPStatusError("refused", request=request, response=httpx.Response(401, request=request))


def deleted_key(harness: Harness, clock: Clock) -> tuple[RemoteConfig, TestClient, dict[str, str]]:
    key = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()
    source: RemoteConfig = harness.gateway.state.gateway_config
    source.clock = clock
    source.poll(0)
    client = TestClient(harness.gateway)
    auth = {"Authorization": f"Bearer {key['secret']}"}
    assert client.get("/v1/models", headers=auth).status_code == 200
    assert harness.client.delete(f"/api/keys/{key['id']}").status_code < 300
    source.fetch = unreachable
    with pytest.raises(httpx.ConnectError):
        source.poll(0)
    return source, client, auth


def test_a_gateway_that_has_not_heard_from_a_coordinator_for_a_day_answers_no_call(harness: Harness) -> None:
    clock = Clock()
    _, client, auth = deleted_key(harness, clock)
    clock.now += 23 * HOUR
    assert client.get("/v1/models", headers=auth).status_code == 200
    assert client.get("/readyz").status_code == 200
    clock.now += 2 * HOUR
    stale = client.get("/v1/models", headers=auth)
    assert stale.status_code == 503 and "has not heard from a coordinator for more than 24 hours" in stale.text
    assert client.get("/readyz").status_code == 503


def test_a_restarted_gateway_checks_its_saved_configuration_the_same_way(harness: Harness) -> None:
    clock = Clock()
    source, _, _ = deleted_key(harness, clock)
    again = RemoteConfig(unreachable, source.cache, "http://coordinator")
    again.clock = clock
    assert again.serving_problem() is None and again.config.keys
    clock.now += 25 * HOUR
    assert again.serving_problem() is not None
    source.heard_file().unlink()
    fresh = RemoteConfig(unreachable, source.cache, "http://coordinator")
    fresh.clock = clock
    assert fresh.config.built_at > 0 and fresh.serving_problem() is not None


def test_a_gateway_whose_token_a_coordinator_refuses_stops_at_once(harness: Harness) -> None:
    clock = Clock()
    source, client, auth = deleted_key(harness, clock)
    source.fetch = refused
    stop = threading.Event()
    threading.Thread(target=source.follow, args=(stop,), daemon=True).start()
    for _ in range(100):
        if source.refused:
            break
        stop.wait(0.05)
    stop.set()
    answer = client.get("/v1/models", headers=auth)
    assert answer.status_code == 503 and "refused this gateway's token" in answer.text


def test_the_limit_is_a_policy_the_gateway_gets_with_its_configuration(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIBRAIN_POLICY_GATEWAY_STALE_HOURS", "2")
    config = harness.client.get("/internal/gateway/config", headers=harness.gateway_headers).json()
    assert config["limits"] == {"stale_hours": 2, "stream_minutes": 60} and config["built_at"] > 0
    policies = {item["name"]: item for item in harness.client.get("/api/policies").json()}
    assert policies["gateway_stale_hours"]["value"] == 2 and policies["gateway_stale_hours"]["locked"]
