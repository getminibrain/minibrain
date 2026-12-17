import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import psutil
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect

from minibrain import cli
from minibrain.api.access import through_front_door
from minibrain.api.sections import routes_of
from minibrain.base_models import QWEN3_0_6B
from minibrain.gateway.front_door import FRONT_DOOR_HEADER, FRONT_DOOR_KEY_ENV, open_front_door
from minibrain.gateway.relay import NO_GATEWAY, GatewayDrain, NoGateway, RelayBackend, no_gateway_drain
from minibrain.gateway.standalone import create_gateway_app
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engines import EngineBackend, free_port
from minibrain.settings import GATEWAY_URL_ENV, Settings
from minibrain.telemetry.context import RequestContext
from minibrain.upstream.forward import UPSTREAM_PREFIX
from tests.conftest import Harness
from tests.test_gateway import CHAT, servable

KEY = "front-door-key"
REQUEST = CompletionRequest(QWEN3_0_6B, [{"role": "user", "content": "hi"}], None, 8)


def coordinator_app(seen: list[dict[str, Any]]) -> FastAPI:
    app = FastAPI()

    @app.api_route("/{path:path}", methods=["GET", "POST"])
    async def echo(path: str, request: Request) -> dict[str, Any]:
        seen.append({"path": path, "headers": dict(request.headers), "body": (await request.body()).decode()})
        return {"path": path}

    return app


def front_door(transport: httpx.AsyncBaseTransport) -> TestClient:
    app = FastAPI()

    @app.get("/v1/models")
    def models() -> dict[str, str]:
        return {"answered": "gateway"}

    open_front_door(app, "http://coordinator", KEY, transport=transport)
    return TestClient(app)


def test_the_front_door_answers_v1_itself_and_passes_everything_else_to_the_coordinator() -> None:
    seen: list[dict[str, Any]] = []
    client = front_door(httpx.ASGITransport(app=coordinator_app(seen)))
    assert client.get("/v1/models").json() == {"answered": "gateway"}
    reply = client.post("/api/models?sort=name", content="body", headers={"X-Forwarded-For": "198.51.100.7"})
    assert reply.json() == {"path": "api/models"}
    [forwarded] = seen
    assert forwarded["body"] == "body" and forwarded["headers"][FRONT_DOOR_HEADER] == KEY
    assert forwarded["headers"]["x-forwarded-for"] == "198.51.100.7, testclient"


def test_the_front_door_says_when_the_coordinator_is_not_answering() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    reply = front_door(httpx.MockTransport(refuse)).get("/api/system")
    assert reply.status_code == 502 and reply.headers["Retry-After"] == "2"
    assert "not answering yet" in reply.json()["detail"]


def test_the_front_door_lets_a_caller_go_quietly(caplog: pytest.LogCaptureFixture) -> None:
    async def gone(_request: httpx.Request) -> httpx.Response:
        raise ClientDisconnect()

    reply = front_door(httpx.MockTransport(gone)).post("/api/files", content=b"half")
    assert reply.status_code == 499 and not caplog.records


def test_one_response_through_the_front_door_carries_one_request_id() -> None:
    seen: list[str] = []
    coordinator = FastAPI()

    @coordinator.get("/api/system")
    def system(request: Request) -> dict[str, str]:
        seen.append(request.headers["x-request-id"])
        return {"ok": "yes"}

    @coordinator.post("/api/auth/login")
    def refused(request: Request) -> None:
        seen.append(request.headers["x-request-id"])
        raise HTTPException(status_code=401, detail="Wrong email or password")

    coordinator.add_middleware(RequestContext)
    app = FastAPI()
    open_front_door(app, "http://coordinator", KEY, transport=httpx.ASGITransport(app=coordinator))
    app.add_middleware(RequestContext)
    client = TestClient(app)
    answered = client.get("/api/system")
    refused_reply = client.post("/api/auth/login", json={}, headers={"X-Request-ID": "edge-7"})
    assert answered.status_code == 200 and refused_reply.status_code == 401
    for reply in (answered, refused_reply):
        assert len(reply.headers.get_list("x-request-id")) == 1 and len(reply.headers.get_list("x-trace-id")) == 1
        assert len(reply.headers.get_list("date")) <= 1 and len(reply.headers.get_list("server")) <= 1
    assert [answered.headers["x-request-id"], refused_reply.headers["x-request-id"]] == seen
    assert seen[1] == "edge-7"


def scope_with(headers: list[tuple[bytes, bytes]]) -> dict[str, Any]:
    return {"type": "http", "headers": headers, "client": ("127.0.0.1", 50000)}


def test_the_coordinator_takes_the_callers_address_only_from_its_own_front_door() -> None:
    chain = (b"x-forwarded-for", b"203.0.113.9, 198.51.100.7")
    through = through_front_door(scope_with([chain, (FRONT_DOOR_HEADER.encode(), KEY.encode())]), KEY)
    assert through["client"] == ("198.51.100.7", 0)
    assert through["headers"] == [(b"x-forwarded-for", b"203.0.113.9")]
    forged = scope_with([chain, (FRONT_DOOR_HEADER.encode(), b"guess")])
    assert through_front_door(forged, KEY) is forged


def test_the_coordinator_reaches_models_only_through_a_gateway(harness: Harness) -> None:
    paths = [route.path for route in routes_of(harness.app.routes)]
    assert "/api/models" in paths
    assert not [path for path in paths if path.startswith("/v1")]
    assert [path for path in paths if path.startswith(UPSTREAM_PREFIX)] == [f"{UPSTREAM_PREFIX}/v1/chat/completions"]
    sideways = harness.client.post(f"{UPSTREAM_PREFIX}/v1/chat/completions", headers=servable(harness), json=CHAT)
    assert sideways.status_code == 404 and "not a reference model route" in sideways.text
    asked: list[str] = []
    token = harness.settings.secret("gateway_token")
    with TestClient(harness.gateway) as gateway:
        relay = RelayBackend("http://testserver", token, asked.append, http=gateway)
        assert relay.complete(REQUEST).text
        assert asked == [QWEN3_0_6B.key]
        refused = RelayBackend("http://testserver", "wrong", asked.append, http=gateway)
        with pytest.raises(EngineUnavailableError, match="only the coordinator relays calls through a gateway"):
            refused.complete(REQUEST)
    with pytest.raises(EngineUnavailableError, match="MINIBRAIN_GATEWAY_URL"):
        NoGateway().complete(REQUEST)
    assert "MINIBRAIN_GATEWAY_URL" in NO_GATEWAY


def test_serve_runs_the_coordinator_the_gateway_and_the_worker_side_by_side(settings: Settings) -> None:
    coordinator, gateway, worker = cli.serve_children(settings, "127.0.0.1", 8000, 8123)
    assert coordinator.command[-6:-2] == ["--host", "127.0.0.1", "--port", "8123"]
    assert "coordinator" in coordinator.command and "--parent" in coordinator.command
    assert gateway.command[gateway.command.index("--coordinator-url") + 1] == "http://127.0.0.1:8123"
    assert gateway.command[gateway.command.index("--port") + 1] == "8000" and "--front-door" in gateway.command
    assert worker.command[worker.command.index("--api-url") + 1] == "http://127.0.0.1:8123"
    keys = {child.env[FRONT_DOOR_KEY_ENV] for child in (coordinator, gateway, worker)}
    assert len(keys) == 1 and len(keys.pop()) > 20
    assert coordinator.env[GATEWAY_URL_ENV] == "http://127.0.0.1:8000"


class DrainingEngine:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def request(self, method: str, url: str, *, json: Any = None, headers: Any = None, **_: Any) -> httpx.Response:
        self.calls.append((url, json, dict(headers or {})))
        report = {"in_flight": 0, "total": 0, "loaded": []}
        return httpx.Response(200, json=report, request=httpx.Request(method, url))

    def stream(self, method: str, url: str, **_: Any) -> Any:
        raise NotImplementedError(url)


def test_the_coordinator_drains_engines_only_through_a_gateway(harness: Harness) -> None:
    token = harness.settings.secret("gateway_token")
    engine = DrainingEngine()
    known = "http://gpu-01:8300"
    backend = EngineBackend(lambda: {"qwen": [{"url": known, "pool": "rack", "state": "ready"}]}, token, http=engine)
    app = create_gateway_app(
        "http://testserver",
        token,
        harness.settings.home / "edge",
        http=harness.client,
        backend=backend,
        background=False,
    )
    with TestClient(app) as gateway:
        drain = GatewayDrain("http://testserver", token, http=gateway)
        assert drain(known, "rack", ["support"], ["support-v1"]) == {"in_flight": 0, "total": 0, "loaded": []}
        [(url, body, headers)] = engine.calls
        assert url == f"{known}/drain" and body == {"routes": ["support"], "adapters": ["support-v1"]}
        assert "authorization" in {name.lower() for name in headers}
        with pytest.raises(EngineUnavailableError, match="no engine of this gateway's configuration"):
            drain("http://169.254.169.254", "rack", [], [])
        with pytest.raises(EngineUnavailableError, match="only the coordinator relays calls through a gateway"):
            GatewayDrain("http://testserver", "wrong", http=gateway)(known, "rack", [], [])
    with pytest.raises(EngineUnavailableError, match="MINIBRAIN_GATEWAY_URL"):
        no_gateway_drain(known, "rack", [], [])


def test_serve_stops_every_process_it_started_on_sigterm(tmp_path: Path) -> None:
    port = free_port()
    env = os.environ | {"MINIBRAIN_HOME": str(tmp_path / "home"), "MINIBRAIN_TELEMETRY": "0"}
    command = [sys.executable, "-m", "minibrain.cli", "serve", "--port", str(port), "--no-browser"]
    serve = subprocess.Popen(command, env=env, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            with contextlib.suppress(httpx.HTTPError):
                if httpx.get(f"http://127.0.0.1:{port}/gateway/readyz", timeout=2).status_code == 200:
                    break
            time.sleep(0.5)
        children = psutil.Process(serve.pid).children()
        assert len(children) == 3
        started = time.monotonic()
        serve.send_signal(signal.SIGTERM)
        _, said = serve.communicate(timeout=30)
        assert serve.returncode == 0 and time.monotonic() - started < 15
        assert said.count("minibrain: stopping…") == 1 and "Traceback" not in said
        assert not [child for child in children if child.is_running() and child.status() != psutil.STATUS_ZOMBIE]
    finally:
        if serve.poll() is None:
            os.killpg(serve.pid, signal.SIGKILL)
