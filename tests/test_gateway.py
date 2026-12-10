import socket
import time
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from minibrain.base_models import base_model
from minibrain.gateway.standalone import create_gateway_app
from minibrain.registry.models import ApiKey, RequestLog
from minibrain.serve import engines as engines_module
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engine import create_engine_app
from minibrain.serve.engines import EngineBackend
from tests.conftest import ENGINE_CALL_TOKEN, ENGINE_CALLS, GATEWAY_TOKEN, FakeBackend, Harness
from tests.test_flow import SLUG, add_version, bearer, create_on_data, deploy, finish

CHAT = {"model": SLUG, "messages": [{"role": "user", "content": "I was charged twice"}]}


def servable(harness: Harness) -> dict[str, str]:
    create_on_data(harness)
    finish(harness, "eval", accuracy=0.4)
    deploy(harness)
    return bearer(harness)


def config(harness: Harness, query: str = ""):
    return harness.client.get(f"/internal/gateway/config{query}", headers=harness.gateway_headers)


class Down:
    def request(self, method: str, url: str, *, content: Any = None, json: Any = None, headers: Any = None) -> Any:
        raise ConnectionError(f"the coordinator is down: {method} {url}")

    def stream(self, method: str, url: str, *, headers: Any = None, json: Any = None) -> AbstractContextManager[Any]:
        raise ConnectionError(f"the coordinator is down: {method} {url}")


def test_config_snapshot_lists_routes_and_key_hashes(harness: Harness) -> None:
    servable(harness)
    response = config(harness)
    body = response.json()
    assert set(body["routes"]) == {SLUG, f"{SLUG}@0"}
    assert body["routes"][SLUG]["prompting"]["contract"]["schema"]["properties"]["label"]["enum"] == [
        "account",
        "billing",
        "bug",
        "feature",
    ]
    assert body["routes"][SLUG]["contract"] == 1
    assert len(body["keys"]) == 1
    version = response.headers["etag"]
    assert config(harness, f"?version={version}&wait=0").status_code == 304
    assert harness.client.get("/internal/gateway/config").status_code == 401


def test_config_version_changes_when_routes_change(harness: Harness) -> None:
    servable(harness)
    before = config(harness).headers["etag"]
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    deploy(harness, 1)
    after = config(harness, f"?version={before}&wait=1").json()
    assert after["version"] != before
    assert after["routes"][SLUG]["version"] == 1
    assert after["routes"][SLUG]["adapter"]["name"] == f"{SLUG}-v1"


def test_request_logs_are_written_in_batches(harness: Harness) -> None:
    headers = servable(harness)
    assert harness.client.post("/v1/chat/completions", headers=headers, json=CHAT).status_code == 200
    missing = CHAT | {"model": "nope"}
    assert harness.client.post("/v1/chat/completions", headers=headers, json=missing).status_code == 404
    with harness.sessions() as session:
        assert session.query(RequestLog).count() == 0
    assert harness.flush_logs() == 2
    with harness.sessions() as session:
        logs = session.query(RequestLog).order_by(RequestLog.id).all()
        assert [(log.model, log.status, log.version) for log in logs] == [(SLUG, 200, 0), ("nope", 404, None)]
        assert session.query(ApiKey).one().last_used_at is not None


def test_standalone_gateway_keeps_serving_while_coordinator_is_down(harness: Harness, tmp_path: Path) -> None:
    headers = servable(harness)
    token = harness.settings.secret("gateway_token")
    backend = FakeBackend()
    home = tmp_path / "gateway"
    app = create_gateway_app("http://coordinator", token, home, http=harness.client, backend=backend, background=False)
    assert app.state.gateway_config.poll(0)
    with TestClient(app) as gateway:
        assert gateway.post("/v1/chat/completions", headers=headers, json=CHAT).status_code == 200
        assert app.state.request_logs.flush() == 1
    with harness.sessions() as session:
        assert session.query(RequestLog).count() == 1
    offline = create_gateway_app("http://coordinator", token, home, http=Down(), backend=backend, background=False)
    with pytest.raises(ConnectionError):
        offline.state.gateway_config.poll(0)
    with TestClient(offline) as gateway:
        assert gateway.get("/readyz").status_code == 200
        reply = gateway.post("/v1/chat/completions", headers=headers, json=CHAT)
        assert reply.json()["choices"][0]["message"]["content"] == "billing"
        assert gateway.post("/v1/chat/completions", json=CHAT).status_code == 401
        with pytest.raises(ConnectionError):
            offline.state.request_logs.flush()
        assert len(offline.state.request_logs.entries) == 1


def test_engine_serves_generate_and_health(harness: Harness, tmp_path: Path) -> None:
    fake = FakeBackend(output="bug")
    app = create_engine_app(
        base_model("qwen3-0.6b"),
        "http://coordinator",
        "t",
        tmp_path / "engine",
        backend=fake,
        http=harness.client,
        call_token=ENGINE_CALL_TOKEN,
    )
    with TestClient(app, headers=ENGINE_CALLS) as engine:
        assert engine.get("/health").json()["base_model"] == "qwen3-0.6b"
        backend = EngineBackend(
            lambda: {"qwen3-0.6b": [{"url": "http://testserver", "state": "ready"}]}, GATEWAY_TOKEN, http=engine
        )
        request = CompletionRequest(base_model("qwen3-0.6b"), [{"role": "user", "content": "x"}], None, 8)
        assert backend.complete(request).text == "bug"
        assert fake.requests[-1].max_tokens == 8


def test_unknown_engine_is_a_503(harness: Harness) -> None:
    headers = servable(harness)
    harness.use_backend(EngineBackend(dict, GATEWAY_TOKEN))
    assert harness.client.post("/v1/chat/completions", headers=headers, json=CHAT).status_code == 503


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_an_engine_that_reports_ready_but_cannot_be_reached_fails_fast_naming_its_pool(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    headers = servable(harness)
    monkeypatch.setattr(engines_module, "UNREACHABLE_SECONDS", 0.5)
    replica = {"url": f"http://127.0.0.1:{closed_port()}", "state": "ready", "pool": "local"}
    harness.use_backend(EngineBackend(lambda: {"qwen3-0.6b": [replica]}, GATEWAY_TOKEN))
    started = time.monotonic()
    reply = harness.client.post("/v1/chat/completions", headers=headers, json=CHAT)
    assert reply.status_code == 503
    assert time.monotonic() - started < 10
    message = reply.json()["detail"]
    assert message.startswith("the engine for qwen3-0.6b cannot be reached right now") and replica["url"] not in message
    logged = " ".join(record.getMessage() for record in caplog.records)
    assert "pool local reports ready but this gateway cannot reach it" in logged and replica["url"] in logged


def test_an_engine_still_starting_is_waited_for_past_the_unreachable_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engines_module, "UNREACHABLE_SECONDS", 0.0)
    monkeypatch.setattr(engines_module, "STARTUP_SECONDS", 1.5)
    replica = {"url": f"http://127.0.0.1:{closed_port()}", "state": "loading", "pool": "gpu-east"}
    backend = EngineBackend(lambda: {"qwen3-0.6b": [replica]}, GATEWAY_TOKEN)
    request = CompletionRequest(base_model("qwen3-0.6b"), [{"role": "user", "content": "x"}], None, 8)
    started = time.monotonic()
    with pytest.raises(EngineUnavailableError, match=r"no engine for qwen3-0\.6b is reachable"):
        backend.complete(request)
    assert time.monotonic() - started >= 1.5
