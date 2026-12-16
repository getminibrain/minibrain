from collections.abc import Iterator
from datetime import timedelta
from typing import Any, cast

import anyio
import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import update
from starlette.routing import Route

from minibrain import body_gate
from minibrain.api.access import PUBLIC_PATHS, SIGN_IN_NEEDED
from minibrain.auth.join_tokens import INVALID_GATEWAY, INVALID_WORKER
from minibrain.auth.key_access import UNKNOWN_KEY
from minibrain.body_gate import PUBLIC_BODIES, BodyGate, Credential
from minibrain.body_limit import BODY_METHODS
from minibrain.gateway.errors import RELAY_ONLY
from minibrain.gateway.front_door import open_front_door
from minibrain.registry.models import ApiKey, JoinRequest, JoinToken, now
from tests.conftest import Harness
from tests.security.test_route_matrix import flat
from tests.test_access import filled
from tests.test_join_requests import approved, asked
from tests.test_join_tokens import engine_token_for, issue

MIB = 1024 * 1024
STRANGE_KEY = "mb_" + "x" * 40
FORGED_SESSION = (b"cookie", b"minibrain_session=forged")


def scope_for(path: str, length: int, token: str | None = None, method: str = "POST") -> dict[str, Any]:
    headers = [(b"content-type", b"application/json"), (b"content-length", str(length).encode())]
    if token is not None:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": method,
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


@pytest.mark.parametrize(
    ("headers", "detail"),
    [
        ({}, SIGN_IN_NEEDED),
        ({"cookie": "minibrain_session=forged"}, SIGN_IN_NEEDED),
        ({"authorization": f"Bearer {STRANGE_KEY}"}, UNKNOWN_KEY),
    ],
)
def test_a_refused_api_body_gets_the_session_checks_own_reason(
    harness: Harness, headers: dict[str, str], detail: str
) -> None:
    answer = TestClient(harness.app).post("/api/playground/chat", content=b"{}", headers=headers)
    assert answer.status_code == 401 and answer.json()["detail"] == detail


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


def routes_of(app: FastAPI) -> list[tuple[str, str]]:
    found = []
    for route in flat(app.routes):
        assert isinstance(route, APIRoute | Route), f"{route!r} needs a place in the body gate"
        found += [(method, route.path) for method in sorted(route.methods or ())]
    return found


def strangers(method: str, path: str) -> Iterator[dict[str, Any]]:
    yield scope_for(path, 2 * MIB, None, method)
    yield scope_for(path, 2 * MIB, STRANGE_KEY, method)
    forged = scope_for(path, 2 * MIB, None, method)
    forged["headers"].append(FORGED_SESSION)
    yield forged


@pytest.mark.parametrize("which", ["app", "gateway"])
def test_no_route_reads_a_strangers_body_beyond_the_public_cap(harness: Harness, which: str) -> None:
    app = getattr(harness, which)
    opened = []
    for method, path in routes_of(app):
        for scope in strangers(method, filled(path)):
            status, read = call(app, scope)
            refused = status == 401 or (path in PUBLIC_BODIES and status == 413)
            if read or (method in BODY_METHODS and not refused):
                opened.append((method, path, status))
    assert opened == []


def test_the_public_list_is_exactly_the_routes_that_take_a_body_from_anyone(harness: Harness) -> None:
    taking = {path for method, path in routes_of(harness.app) if method in BODY_METHODS}
    assert taking.issuperset(PUBLIC_BODIES)
    assert {path for path in taking if path in PUBLIC_PATHS} == {path for path in PUBLIC_BODIES if path in PUBLIC_PATHS}


def test_the_front_door_hands_a_strangers_body_to_the_coordinators_refusal(harness: Harness) -> None:
    door = FastAPI()
    open_front_door(door, "http://coordinator", "front-door-key", transport=httpx.ASGITransport(app=harness.app))
    body = b"[" + b"{}," * MIB + b"{}]"
    answer = TestClient(door).post("/api/playground/chat", content=body, headers={"content-type": "application/json"})
    assert answer.status_code == 401 and answer.json()["detail"] == SIGN_IN_NEEDED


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

    gate = BodyGate(holding, known=lambda _scope, _token: Credential.KNOWN, checked=("/v1/",))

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


def test_a_waiting_machine_reads_its_request_through_a_proxy_that_streams_bodies(harness: Harness) -> None:
    key = "mbr_" + "w" * 43
    asked = harness.client.post(
        "/internal/join/requests", json={"host": "gpu-w", "hardware": {}}, headers={"Authorization": f"Bearer {key}"}
    )
    assert asked.status_code == 201
    streamed = {"Authorization": f"Bearer {key}", "Transfer-Encoding": "chunked"}
    answer = harness.client.get("/internal/join/requests/self", headers=streamed)
    assert answer.status_code == 200 and answer.json()["state"] == "pending"
    stranger = {"Authorization": "Bearer mbr_" + "s" * 43, "Transfer-Encoding": "chunked"}
    assert harness.client.get("/internal/join/requests/self", headers=stranger).status_code == 404
    status, read = call(harness.app, scope_for("/internal/join/requests/self", 15 * MIB, key, "GET"))
    assert (status, read) == (413, False)


def lapsed_credentials(harness: Harness) -> dict[str, tuple[str, str]]:
    machine = approved(harness).credential
    pending = asked(harness, host="gpu-waiting").key
    pool = issue(harness, "gpu")
    engine = engine_token_for(harness, pool["secret"], "gpu")
    key = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()
    with harness.sessions() as session:
        session.execute(update(JoinToken).values(revoked_at=now()))
        session.execute(update(JoinRequest).where(JoinRequest.credential_digest.is_not(None)).values(revoked_at=now()))
        session.execute(update(ApiKey).values(expires_at=now() - timedelta(minutes=1)))
        session.commit()
    return {
        "pending request on worker": (pending, "/internal/worker/check-in"),
        "pending request on gateway": (pending, "/internal/gateway/engines"),
        "revoked pool token": (pool["secret"], "/internal/worker/check-in"),
        "revoked machine": (machine, "/internal/worker/check-in"),
        "engine token of a revoked pool token": (engine, "/internal/gateway/engines"),
        "expired key on mcp": (key["secret"], "/mcp"),
    }


def test_a_pending_revoked_or_expired_credential_gets_at_most_the_public_cap(harness: Harness) -> None:
    for name, (token, path) in lapsed_credentials(harness).items():
        status, read = call(harness.app, scope_for(path, 15 * MIB, token))
        assert status in (401, 413) and not read, name


def test_an_engine_token_gets_a_body_read_only_on_engine_routes(harness: Harness) -> None:
    engine = engine_token_for(harness, issue(harness, "gpu")["secret"], "gpu")
    assert call(harness.app, scope_for("/internal/worker/check-in", 15 * MIB, engine)) == (401, False)
    status, read = call(harness.app, scope_for("/internal/gateway/engines", 2, engine))
    assert read and status == 422
