import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from starlette.routing import BaseRoute, Route

from minibrain.api.access import CSRF_MISSING, NO_ROLE, SIGN_IN_NEEDED, Guard
from minibrain.api.internal import worker_caller
from minibrain.api.internal_gateway import ENGINE_ONLY, engine_caller, gateway_token
from minibrain.api.key_reach import KEY_ROUTES, NOT_FOR_KEYS
from minibrain.auth import join_tokens
from minibrain.auth.engine_calls import REFUSED as ENGINE_REFUSED
from minibrain.auth.engine_calls import call_token
from minibrain.auth.engine_tokens import engine_token
from minibrain.auth.join_tokens import Caller
from minibrain.auth.key_access import EXPIRED_KEY, MODELS_ONLY, NO_OWNER, UNKNOWN_KEY
from minibrain.auth.roles import RANK, Role
from minibrain.base_models import QWEN3_0_6B
from minibrain.gateway import standalone
from minibrain.gateway.front_door import METHODS, open_front_door
from minibrain.gateway.routes import authorize
from minibrain.gateway.standalone import create_gateway_app
from minibrain.jobs.queue import enqueue
from minibrain.mcp.http import NO_KEY, McpEndpoint
from minibrain.models.hardware import LOCAL_POOL
from minibrain.notifications.store import Raise, raise_one
from minibrain.registry.models import JobKind, User
from minibrain.serve.engine import create_engine_app
from tests.conftest import FakeBackend, Harness, sign_in
from tests.test_engines import CPU
from tests.test_flow import SLUG, create_on_data
from tests.test_teardown import BASE, add_base

NOBODY = "nobody"
V1_KEY = "v1 key"
AGENT_VIEWER = "agent viewer key"
AGENT_BUILDER = "agent builder key"
VIEWER = "viewer session"
BUILDER = "builder session"
WORKER = "worker credential"
GATEWAY = "gateway credential"
ENGINE = "engine token"
ENGINE_CALL = "engine call token"
OTHER_CALL = "another pool's engine call token"
PEOPLE = (NOBODY, V1_KEY, AGENT_VIEWER, AGENT_BUILDER, VIEWER, BUILDER)
CALLERS = (*PEOPLE, WORKER, GATEWAY, ENGINE, ENGINE_CALL, OTHER_CALL)
AGENT_KEYS = {AGENT_VIEWER: Role.VIEWER, AGENT_BUILDER: Role.BUILDER}
SESSIONS = {VIEWER: Role.VIEWER, BUILDER: Role.BUILDER}
EVERYONE = frozenset(CALLERS)
POOL = "rack"
ARTIFACT = "0" * 64
COORDINATOR = "coordinator"
GATEWAY_APP = "gateway"
ENGINE_APP = "engine"
FRONT_DOOR = "front door"
FRONT_DOOR_KEY = "matrix-front-door-key"
FORWARDED = frozenset((method, "/{path:path}") for method in METHODS)

PUBLIC: dict[str, frozenset[tuple[str, str]]] = {
    COORDINATOR: frozenset(
        {
            ("GET", "/healthz"),
            ("GET", "/readyz"),
            ("GET", "/metrics"),
            ("POST", "/internal/join/requests"),
            ("GET", "/internal/join/requests/self"),
            ("GET", "/{path:path}"),
        }
    ),
    GATEWAY_APP: frozenset({("GET", "/healthz"), ("GET", "/readyz"), ("GET", "/metrics")}),
    ENGINE_APP: frozenset(),
    FRONT_DOOR: frozenset({("GET", "/gateway/healthz"), ("GET", "/gateway/readyz"), ("GET", "/gateway/metrics")})
    | FORWARDED,
}

GATE_REFUSALS = frozenset(
    {
        SIGN_IN_NEEDED,
        NO_ROLE,
        CSRF_MISSING,
        NOT_FOR_KEYS,
        UNKNOWN_KEY,
        EXPIRED_KEY,
        NO_OWNER,
        MODELS_ONLY,
        NO_KEY,
        ENGINE_ONLY,
        ENGINE_REFUSED,
        "invalid worker token",
        "invalid gateway token",
        "only the coordinator relays calls through a gateway",
        "Not authenticated",
    }
)


@dataclass(frozen=True)
class Endpoint:
    app: str
    method: str
    path: str
    gates: tuple[Any, ...]


def named(call: Any, name: str, module: str) -> bool:
    return getattr(call, "__name__", "") == name and getattr(call, "__module__", "") == module


def from_coordinator(call: Any) -> bool:
    return named(call, "from_coordinator", "minibrain.gateway.relay")


def gateways_only(call: Any) -> bool:
    return named(call, "gateways_only", "minibrain.serve.engine")


def gate_of(call: Any) -> Any | None:
    if isinstance(call, Guard) or from_coordinator(call) or gateways_only(call):
        return call
    if call in (worker_caller, engine_caller, gateway_token, authorize):
        return call
    return None


def gates_in(dependant: Any) -> Iterator[Any]:
    for found in dependant.dependencies:
        gate = gate_of(found.call)
        if gate is not None:
            yield gate
        yield from gates_in(found)


def flat(routes: list[BaseRoute]) -> Iterator[BaseRoute]:
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from flat(inner.routes)
        else:
            yield route


def endpoints(app: FastAPI, name: str) -> list[Endpoint]:
    found = []
    for route in flat(app.routes):
        if isinstance(route, APIRoute):
            gates = tuple(dict.fromkeys(gates_in(route.dependant)))
            found += [Endpoint(name, method, route.path, gates) for method in sorted(route.methods or ())]
        elif isinstance(route, Route):
            gates = (route.endpoint,) if isinstance(route.endpoint, McpEndpoint) else ()
            found += [Endpoint(name, method, route.path, gates) for method in sorted(route.methods or ())]
        else:
            found.append(Endpoint(name, "?", str(getattr(route, "path", route)), ()))
    return found


def key_may(method: str, path: str, level: Role | None) -> frozenset[str]:
    if (method, path) not in KEY_ROUTES:
        return frozenset()
    return frozenset(name for name, role in AGENT_KEYS.items() if level is None or RANK[role] >= RANK[level])


def guard_audience(guard: Guard, method: str, path: str) -> frozenset[str]:
    keys = key_may(method, path, guard.level)
    if guard.public:
        return frozenset({NOBODY, *SESSIONS}) | keys
    level = guard.level
    people = frozenset(name for name, role in SESSIONS.items() if level is None or RANK[role] >= RANK[level])
    return people | keys


def mcp_audience(method: str) -> frozenset[str]:
    return frozenset(AGENT_KEYS) if method == "POST" else frozenset()


def audience(endpoint: Endpoint) -> frozenset[str] | None:
    if (endpoint.method, endpoint.path) in PUBLIC[endpoint.app]:
        return EVERYONE
    gates = endpoint.gates
    if len(gates) == 1 and isinstance(gates[0], Guard):
        return guard_audience(gates[0], endpoint.method, endpoint.path)
    if len(gates) == 1 and isinstance(gates[0], McpEndpoint):
        return mcp_audience(endpoint.method)
    if len(gates) == 1 and from_coordinator(gates[0]):
        return frozenset({GATEWAY})
    if len(gates) == 1 and gateways_only(gates[0]):
        return frozenset({ENGINE_CALL})
    machine: dict[tuple[Any, ...], frozenset[str]] = {
        (worker_caller,): frozenset({WORKER}),
        (engine_caller,): frozenset({GATEWAY, WORKER, ENGINE}),
        (engine_caller, gateway_token): frozenset({GATEWAY}),
        (authorize,): frozenset({V1_KEY, *AGENT_KEYS}),
    }
    return machine.get(gates)


def sample(path: str) -> str:
    path = path.replace("{path:path}", "x").replace("{artifact_id}", ARTIFACT)
    return re.sub(r"\{[^}]+\}", "1", path)


@dataclass
class World:
    harness: Harness
    tokens: dict[str, str]
    apps: dict[str, FastAPI]

    def client(self, app: str, caller: str) -> TestClient:
        target = self.apps[app]
        if caller in SESSIONS:
            email = caller.replace(" ", "-") + "@example.com"
            signed = sign_in(self.harness.app, TestClient(self.harness.app), email, SESSIONS[caller])
            headers = dict(signed.headers)
            return TestClient(target, raise_server_exceptions=False, cookies=signed.cookies, headers=headers)
        headers = {"Authorization": f"Bearer {self.tokens[caller]}"} if caller in self.tokens else {}
        return TestClient(target, raise_server_exceptions=False, headers=headers)


def new_key(harness: Harness, name: str, role: Role | None) -> str:
    body: dict[str, Any] = {"name": name, "all_models": True}
    if role is not None:
        body["role"] = role.value
    created = harness.client.post("/api/keys", json=body)
    assert created.status_code == 201, created.text
    return created.json()["secret"]


def machine_tokens(harness: Harness) -> dict[str, str]:
    raw = harness.join_token(POOL)
    with harness.sessions() as session:
        row = join_tokens.find(session, raw)
        assert row is not None
        engine = engine_token(harness.settings, Caller(POOL, row))
    gateway = harness.settings.secret("gateway_token")
    calls = {ENGINE_CALL: call_token(gateway, POOL), OTHER_CALL: call_token(gateway, LOCAL_POOL)}
    return {WORKER: raw, GATEWAY: gateway, ENGINE: engine} | calls


def bearers(harness: Harness) -> dict[str, str]:
    keys = {
        V1_KEY: new_key(harness, "matrix v1", None),
        AGENT_VIEWER: new_key(harness, "matrix viewer", Role.VIEWER),
        AGENT_BUILDER: new_key(harness, "matrix builder", Role.BUILDER),
    }
    return keys | machine_tokens(harness)


def engine_app(harness: Harness) -> FastAPI:
    expected = call_token(harness.settings.secret("gateway_token"), POOL)
    home = harness.settings.home / "engine"
    return create_engine_app(
        QWEN3_0_6B, "http://coordinator", "t", home, backend=FakeBackend(), call_token=expected, node=CPU, pool=POOL
    )


def front_door_app(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    harness.app.state.front_door_key = FRONT_DOOR_KEY
    transport = httpx.ASGITransport(app=harness.app)
    monkeypatch.setattr(standalone, "open_front_door", partial(open_front_door, transport=transport))
    token = harness.settings.secret("gateway_token")
    home = harness.settings.home / "front-door"
    app = create_gateway_app(
        "http://testserver", token, home, http=harness.client, backend=FakeBackend(), front_door=FRONT_DOOR_KEY
    )
    app.state.gateway_config.poll(0)
    return app


@pytest.fixture
def world(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> World:
    apps = {
        COORDINATOR: harness.app,
        GATEWAY_APP: harness.gateway,
        ENGINE_APP: engine_app(harness),
        FRONT_DOOR: front_door_app(harness, monkeypatch),
    }
    found = World(harness, bearers(harness), apps)
    harness.gateway.state.gateway_config.poll(0)
    apps[FRONT_DOOR].state.gateway_config.poll(0)
    return found


def all_endpoints(world: World) -> list[Endpoint]:
    return [found for name, app in world.apps.items() for found in endpoints(app, name)]


def detail_of(reply: Response) -> str:
    try:
        body = reply.json()
    except ValueError:
        return reply.text
    if not isinstance(body, dict):
        return ""
    error = body.get("error")
    if isinstance(error, dict):
        return str(error.get("message", ""))
    return str(body.get("detail", ""))


def gate_refused(reply: Response) -> bool:
    if reply.status_code == 401:
        return True
    if reply.status_code != 403:
        return False
    detail = detail_of(reply)
    return detail in GATE_REFUSALS or detail.startswith("This needs the ") or detail.endswith("under API keys.")


def refused(reply: Response, allowed: frozenset[str]) -> bool:
    return gate_refused(reply) or (not allowed and reply.status_code == 405)


def answer(world: World, endpoint: Endpoint, caller: str) -> Response:
    return world.client(endpoint.app, caller).request(endpoint.method, sample(endpoint.path), json={})


def test_every_route_on_every_port_is_classified(world: World) -> None:
    found = all_endpoints(world)
    unclassified = [f"{item.app} {item.method} {item.path}" for item in found if audience(item) is None]
    assert unclassified == [], "give each of these routes one gate, or list it in PUBLIC"
    assert {item.app for item in found} == {COORDINATOR, GATEWAY_APP, ENGINE_APP, FRONT_DOOR}


def test_every_route_refuses_every_caller_outside_its_audience(world: World) -> None:
    let_through = []
    checked = 0
    for endpoint in all_endpoints(world):
        allowed = audience(endpoint)
        if allowed is None or allowed == EVERYONE:
            continue
        for caller in CALLERS:
            if caller in allowed:
                continue
            reply = answer(world, endpoint, caller)
            checked += 1
            if not refused(reply, allowed):
                let_through.append((endpoint.app, caller, endpoint.method, endpoint.path, reply.status_code))
    assert let_through == []
    assert checked > 3000


def test_every_route_lets_its_audience_past_the_gate(world: World) -> None:
    stopped = []
    for endpoint in all_endpoints(world):
        allowed = audience(endpoint)
        if allowed is None or allowed == EVERYONE:
            continue
        for caller in sorted(allowed):
            reply = answer(world, endpoint, caller)
            if gate_refused(reply):
                stopped.append((endpoint.app, caller, endpoint.method, endpoint.path, detail_of(reply)))
    assert stopped == []


def test_the_front_door_answers_every_coordinator_route_as_the_coordinator_does(world: World) -> None:
    differ = []
    checked = 0
    for endpoint in endpoints(world.harness.app, COORDINATOR):
        allowed = audience(endpoint)
        if allowed is None or allowed == EVERYONE:
            continue
        for caller in CALLERS:
            reply = world.client(FRONT_DOOR, caller).request(endpoint.method, sample(endpoint.path), json={})
            checked += 1
            expected = caller not in allowed
            if (refused(reply, allowed) if expected else not gate_refused(reply)) is False:
                differ.append((caller, endpoint.method, endpoint.path, reply.status_code))
    assert differ == []
    assert checked > 3000


def queued(harness: Harness, kind: str, base: str | None = None) -> int:
    with harness.sessions() as session:
        job = enqueue(session, kind, {}, base_model_id=base)
        session.commit()
        return job.id


def outcomes(results: list[dict[str, Any]]) -> dict[int, tuple[bool, str]]:
    return {item["id"]: (item["done"], item.get("error") or "") for item in results}


def test_bulk_job_actions_check_every_id_in_the_body(harness: Harness) -> None:
    builder = sign_in(harness.app, TestClient(harness.app), "builder@example.com", Role.BUILDER)
    missing = 10**6
    for action in ("cancel", "delete"):
        mine, admins = queued(harness, JobKind.EVAL), queued(harness, JobKind.VERIFY)
        body: dict[str, Any] = {"ids": [mine, admins, missing]} | ({"cancel_jobs": True} if action == "delete" else {})
        found = outcomes(builder.post(f"/api/jobs/{action}", json=body).json())
        assert found[mine][0] is True and found[missing][0] is False, action
        assert found[admins][0] is False and "Only an admin" in found[admins][1], action
    stopped = queued(harness, JobKind.VERIFY)
    harness.client.post(f"/api/jobs/{stopped}/cancel").raise_for_status()
    found = outcomes(builder.post("/api/jobs/retry", json={"ids": [stopped]}).json())
    assert found[stopped][0] is False and "Only an admin" in found[stopped][1]


def test_a_key_acts_only_on_jobs_of_its_own_models(harness: Harness) -> None:
    create_on_data(harness)
    body = {"name": "triage agent", "role": "builder", "models": [{"kind": "custom", "key": SLUG}]}
    created = harness.client.post("/api/keys", json=body)
    assert created.status_code == 201, created.text
    agent = TestClient(harness.app, headers={"Authorization": f"Bearer {created.json()['secret']}"})
    add_base(harness)
    other = queued(harness, JobKind.DOWNLOAD, base=BASE)
    for method, path in (("GET", ""), ("POST", "/pause"), ("POST", "/resume")):
        assert agent.request(method, f"/api/jobs/{other}{path}").status_code == 404, path
    for action in ("cancel", "retry", "delete"):
        refused = agent.post(f"/api/jobs/{action}", json={"ids": [other]})
        assert refused.status_code == 403 and detail_of(refused) == NOT_FOR_KEYS, action


def test_key_scope_writes_reach_only_the_callers_own_keys(harness: Harness) -> None:
    create_on_data(harness)
    owner = sign_in(harness.app, TestClient(harness.app), "owner@example.com", Role.BUILDER)
    stranger = sign_in(harness.app, TestClient(harness.app), "stranger@example.com", Role.BUILDER)
    created = owner.post("/api/keys", json={"name": "owned", "models": [{"kind": "custom", "key": SLUG}]})
    assert created.status_code == 201, created.text
    key_id = created.json()["id"]
    before = owner.get("/api/keys").json()
    wide = {"all_models": True}
    assert stranger.put(f"/api/keys/{key_id}/models", json=wide).status_code == 404
    assert stranger.put(f"/api/keys/{key_id}/documents", json={"access_groups": []}).status_code == 404
    assert stranger.delete(f"/api/keys/{key_id}").status_code == 404
    assert owner.put(f"/api/keys/{key_id}/models", json=wide).status_code == 403
    ghost = {"models": [{"kind": "route", "key": "no-such-route"}]}
    assert owner.put(f"/api/keys/{key_id}/models", json=ghost).status_code == 404
    assert owner.put(f"/api/keys/{key_id}/documents", json={"access_groups": ["hr"]}).status_code == 403
    assert owner.get("/api/keys").json() == before
    assert stranger.get("/api/keys").json() == []


def test_notification_ids_in_the_body_reach_only_the_callers_own(harness: Harness) -> None:
    owner = sign_in(harness.app, TestClient(harness.app), "owner@example.com", Role.BUILDER)
    stranger = sign_in(harness.app, TestClient(harness.app), "stranger@example.com", Role.BUILDER)
    with harness.sessions() as session:
        person = session.scalar(select(User.id).where(User.email == "owner@example.com"))
        item = Raise("matrix", "training_finished", "training", "success", "done", "/", "Open", False, person_id=person)
        found = raise_one(session, item).id
        session.commit()
    assert stranger.post("/api/notifications/read", json={"ids": [found]}).json() == {"marked": 0}
    assert stranger.post("/api/notifications/clear", json={"ids": [found]}).json() == {"cleared": 0}
    assert [row["id"] for row in owner.get("/api/notifications").json()["items"]] == [found]
    assert owner.post("/api/notifications/read", json={"ids": [found]}).json() == {"marked": 1}
