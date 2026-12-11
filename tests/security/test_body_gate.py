from typing import Any, cast

import anyio
import pytest
from fastapi.testclient import TestClient

from minibrain import body_gate
from minibrain.auth.join_tokens import INVALID_GATEWAY, INVALID_WORKER
from minibrain.body_gate import BodyGate
from minibrain.gateway.errors import RELAY_ONLY
from tests.conftest import Harness

MIB = 1024 * 1024


def scope_for(path: str, length: int, token: str | None = None) -> dict[str, Any]:
    headers = [(b"content-type", b"application/json"), (b"content-length", str(length).encode())]
    if token is not None:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers,
        "client": ("203.0.113.9", 1),
        "server": ("testserver", 80),
    }


def call(app: Any, scope: dict[str, Any], body: bytes = b"{}") -> tuple[int, bool]:
    read = [False]
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        read[0] = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def run() -> None:
        await app(scope, receive, send)

    anyio.run(run)
    status = next(message["status"] for message in sent if message["type"] == "http.response.start")
    return status, read[0]


@pytest.mark.parametrize(
    "path",
    ["/internal/worker/check-in", "/internal/gateway/engines", "/internal/upstream/v1/chat/completions", "/mcp"],
)
@pytest.mark.parametrize("token", [None, "", "mbj_" + "x" * 43, "mbm_" + "x" * 43, "engine.t1.rack.00", "mb_unknown"])
def test_the_coordinator_refuses_a_body_without_a_known_credential_before_reading_it(
    harness: Harness, path: str, token: str | None
) -> None:
    status, read = call(harness.app, scope_for(path, 15 * MIB, token))
    assert (status, read) == (401, False)


def test_the_gateway_refuses_a_v1_body_without_a_known_key_before_reading_it(harness: Harness) -> None:
    for token in (None, "mb_" + "x" * 40, harness.settings.secret("gateway_token")):
        assert call(harness.gateway, scope_for("/v1/chat/completions", 7 * MIB, token)) == (401, False)
    assert call(harness.gateway, scope_for("/internal/relay/generate", 7 * MIB, "wrong")) == (401, False)


@pytest.mark.parametrize(
    ("path", "token", "detail"),
    [
        ("/v1/chat/completions", "mb_unknown", "invalid API key"),
        ("/v1/chat/completions", None, "invalid API key"),
        ("/mcp", "mb_unknown", "invalid API key"),
        ("/mcp", None, body_gate.NO_KEY),
        ("/internal/upstream/v1/chat/completions", "mb_unknown", "invalid API key"),
        ("/internal/worker/check-in", "mbm_unknown", INVALID_WORKER),
        ("/internal/worker/check-in", "mbj_" + "x" * 43, INVALID_WORKER),
        ("/internal/gateway/engines", "mbm_unknown", INVALID_GATEWAY),
        ("/internal/relay/generate", "wrong", RELAY_ONLY),
    ],
)
def test_a_refused_body_gets_the_routes_own_reason_and_a_bearer_challenge(
    harness: Harness, path: str, token: str | None, detail: str
) -> None:
    headers = {"authorization": f"Bearer {token}"} if token else {}
    app = harness.gateway if path.startswith(("/v1/", "/internal/relay/")) else harness.app
    with TestClient(app) as client:
        answer = client.post(path, content=b"{}", headers=headers)
    assert answer.status_code == 401 and answer.json()["detail"] == detail
    assert answer.headers["www-authenticate"].startswith("Bearer")


def test_a_known_credential_gets_its_body_read(harness: Harness) -> None:
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    harness.gateway.state.gateway_config.poll(0)
    status, read = call(harness.gateway, scope_for("/v1/chat/completions", 2, secret))
    assert read and status == 400
    worker = harness.settings.secret("worker_token")
    status, read = call(harness.app, scope_for("/internal/worker/check-in", 2, worker))
    assert read and status == 422


@pytest.mark.parametrize("path", ["/api/auth/login", "/api/auth/setup", "/api/auth/reset", "/internal/join/requests"])
def test_routes_open_to_strangers_read_at_most_64_kib(harness: Harness, path: str) -> None:
    status, read = call(harness.app, scope_for(path, 65 * 1024))
    assert (status, read) == (413, False)
    status, read = call(harness.app, scope_for(path, 70 * 1024), b"a" * 70 * 1024)
    assert status == 413


@pytest.mark.parametrize(("path", "limit"), [("/v1/x", 8), ("/internal/worker/x", 16), ("/internal/gateway/logs", 32)])
def test_body_limits(path: str, limit: int) -> None:
    from minibrain.body_limit import limit_for

    assert limit_for(path) == limit * MIB


def test_at_most_four_large_bodies_are_read_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(body_gate, "LARGE_WAIT_SECONDS", 0.3)
    release = anyio.Event()
    statuses: list[int] = []

    async def holding(scope: Any, receive: Any, send: Any) -> None:
        await release.wait()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    gate = BodyGate(holding, known=lambda _scope, _token: True, checked=("/v1/",))

    async def one(size: int) -> None:
        sent: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict[str, Any]) -> None:
            sent.append(message)

        await gate(scope_for("/v1/chat/completions", size, "mb_key"), receive, cast(Any, send))
        statuses.append(next(message["status"] for message in sent if message["type"] == "http.response.start"))

    async def run() -> None:
        async with anyio.create_task_group() as group:
            for _ in range(4):
                group.start_soon(one, 2 * MIB)
            await anyio.sleep(0.05)
            await one(2 * MIB)
            group.start_soon(one, 1024)
            await anyio.sleep(0.05)
            release.set()

    anyio.run(run)
    assert statuses[0] == 503 and statuses[1:] == [200] * 5
