import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import anyio
import httpx2
import mcp_types as types
import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp import Client, StdioServerParameters
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from sqlalchemy import func, select

from minibrain.auth.clients import CLIENT_HEADER
from minibrain.auth.roles import Role
from minibrain.mcp.tools import TOOLS
from minibrain.registry.models import ApiKey, AuditEvent, User, now
from tests.conftest import ADMIN_EMAIL, LABELS, Harness, tickets_csv
from tests.test_accounts import csrf
from tests.test_flow import SLUG, finish

Session = Callable[[Client], Awaitable[Any]]
CHANGING = {spec.name for spec in TOOLS if spec.changes}
BUILDER_TOOLS = {spec.name for spec in TOOLS if spec.role == Role.BUILDER}


def management_key(harness: Harness, role: str | None = "builder", name: str = "agent") -> dict[str, Any]:
    body = {"name": name, "all_models": True, "role": role}
    response = harness.client.post("/api/keys", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


def over_http(harness: Harness, secret: str, session: Session, mode: str = "legacy") -> Any:
    async def run() -> Any:
        http = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=harness.app), base_url="http://testserver", headers=bearer(secret)
        )
        async with http, Client(streamable_http_client("http://testserver/mcp", http_client=http), mode=mode) as mcp:
            return await session(mcp)

    return anyio.run(run)


def call(harness: Harness, secret: str, tool: str, arguments: dict[str, Any] | None = None) -> types.CallToolResult:
    async def calling(mcp: Client) -> types.CallToolResult:
        return await mcp.call_tool(tool, arguments or {})

    return over_http(harness, secret, calling)


def text_of(result: types.CallToolResult) -> str:
    block = result.content[0]
    assert isinstance(block, types.TextContent)
    return block.text


def answer(harness: Harness, secret: str, tool: str, arguments: dict[str, Any] | None = None) -> Any:
    result = call(harness, secret, tool, arguments)
    assert not result.is_error, text_of(result)
    return json.loads(text_of(result))


def tool_names(harness: Harness, secret: str, mode: str = "legacy") -> set[str]:
    async def listing(mcp: Client) -> set[str]:
        return {tool.name for tool in (await mcp.list_tools()).tools}

    return over_http(harness, secret, listing, mode)


def last_event_id(harness: Harness) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.max(AuditEvent.id))) or 0)


def events_since(harness: Harness, after: int) -> list[AuditEvent]:
    with harness.sessions() as session:
        return list(session.scalars(select(AuditEvent).where(AuditEvent.id > after).order_by(AuditEvent.id)))


def dataset_slug(harness: Harness, name: str = "tickets") -> str:
    files = {"file": ("tickets.csv", tickets_csv(), "text/csv")}
    source = harness.client.post("/api/sources", files=files).json()
    dataset = harness.client.post("/api/datasets", json={"name": name, "source_id": source["id"]})
    assert dataset.status_code == 201, dataset.text
    return dataset.json()["slug"]


def set_role(harness: Harness, email: str, role: Role | None) -> None:
    with harness.sessions() as session:
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        user.role = role.value if role is not None else None
        session.commit()


def test_builders_create_keys_with_mcp_access_that_expire_within_90_days(harness: Harness) -> None:
    created = management_key(harness)
    assert created["role"] == "builder" and created["secret"].startswith("mb_")
    builder = harness.person(Role.BUILDER)
    body = {"name": "mine", "models": [], "all_models": False, "role": "viewer"}
    refused = builder.post("/api/keys", json=body, headers=csrf(builder))
    assert refused.status_code == 422
    with_model = harness.client.post("/api/models", json={"name": "Triage", "dataset": dataset_slug(harness)}).json()
    body["models"] = [{"kind": "custom", "key": with_model["slug"]}]
    refused = builder.post("/api/keys", json=body, headers=csrf(builder))
    assert refused.status_code == 403 and "for agents expires within 90 days" in refused.json()["detail"]
    short = builder.post("/api/keys", json={**body, "name": "agent-90", "expires_in_days": 90}, headers=csrf(builder))
    assert short.status_code == 201 and short.json()["role"] == "viewer"
    assert harness.client.post("/api/keys", json={**body, "name": "too-much", "role": "admin"}).status_code == 422
    listed = {key["name"]: key["role"] for key in harness.client.get("/api/keys").json()}
    assert listed["agent"] == "builder"
    with harness.sessions() as session:
        made = session.scalar(select(AuditEvent).where(AuditEvent.action == "key.create").order_by(AuditEvent.id))
        assert made is not None and made.detail["role"] == "builder"


def test_a_key_with_mcp_access_reaches_the_api_as_its_creator(harness: Harness) -> None:
    secret = management_key(harness)["secret"]
    anonymous = TestClient(harness.app)
    session = anonymous.get("/api/auth/session", headers=bearer(secret)).json()
    assert (session["person"]["email"], session["person"]["role"]) == (ADMIN_EMAIL, "builder")
    assert anonymous.get("/api/models", headers=bearer(secret)).status_code == 200
    dataset = dataset_slug(harness)
    created = anonymous.post("/api/models", json={"name": "Triage", "dataset": dataset}, headers=bearer(secret))
    assert created.status_code == 201, created.text
    assert anonymous.get("/api/audit", headers=bearer(secret)).status_code == 403
    with harness.sessions() as session_:
        event = session_.scalar(select(AuditEvent).where(AuditEvent.action == "model.create"))
        assert event is not None and event.actor == ADMIN_EMAIL
        assert event.detail["sign_in"] == "api_key"
        assert (event.detail["key"], event.detail["key_name"], event.detail["via"]) == (secret[:10], "agent", "api")
        key = session_.scalar(select(ApiKey).where(ApiKey.name == "agent"))
        assert key is not None and key.last_used_at is not None


def test_keys_cannot_manage_keys_accounts_or_sign_ins(harness: Harness) -> None:
    headers = bearer(management_key(harness)["secret"])
    client = TestClient(harness.app)
    for method, path in (
        ("GET", "/api/keys"),
        ("POST", "/api/keys"),
        ("DELETE", "/api/keys/1"),
        ("GET", "/api/me"),
        ("GET", "/api/me/sessions"),
        ("POST", "/api/auth/logout"),
        ("GET", "/api/accounts"),
    ):
        refused = client.request(method, path, headers=headers, json={})
        assert refused.status_code == 403, (method, path)
        assert "cannot manage API keys" in refused.json()["detail"]


def test_model_keys_unknown_keys_and_expired_keys_reach_no_api(harness: Harness) -> None:
    model = harness.client.post("/api/models", json={"name": "Triage", "dataset": dataset_slug(harness)}).json()
    plain = harness.client.post(
        "/api/keys", json={"name": "app", "models": [{"kind": "custom", "key": model["slug"]}]}
    ).json()
    client = TestClient(harness.app)
    refused = client.get("/api/models", headers=bearer(plain["secret"]))
    assert refused.status_code == 403 and "/v1 only" in refused.json()["detail"]
    assert client.get("/api/models", headers=bearer("mb_not-a-key")).status_code == 401
    assert client.get("/api/models", headers=bearer("not-a-key")).status_code == 401
    expiring = management_key(harness, name="old")
    with harness.sessions() as session:
        key = session.scalar(select(ApiKey).where(ApiKey.name == "old"))
        assert key is not None
        key.expires_at = now() - timedelta(minutes=1)
        session.commit()
    refused = client.get("/api/models", headers=bearer(expiring["secret"]))
    assert refused.status_code == 401 and refused.json()["detail"] == "API key expired"


def test_a_key_never_does_more_than_its_creator_can_now(harness: Harness) -> None:
    headers = bearer(management_key(harness)["secret"])
    client = TestClient(harness.app)
    dataset = dataset_slug(harness)
    set_role(harness, ADMIN_EMAIL, Role.VIEWER)
    refused = client.post("/api/models", json={"name": "Triage", "dataset": dataset}, headers=headers)
    assert refused.status_code == 403 and refused.json()["detail"] == "This needs the Builder role"
    assert client.get("/api/models", headers=headers).status_code == 200
    set_role(harness, ADMIN_EMAIL, None)
    assert client.get("/api/models", headers=headers).status_code == 403
    set_role(harness, ADMIN_EMAIL, Role.ADMIN)
    viewer = bearer(management_key(harness, role="viewer", name="reader")["secret"])
    refused = client.post("/api/models", json={"name": "Triage", "dataset": dataset}, headers=viewer)
    assert refused.status_code == 403


def test_mcp_needs_a_key_with_mcp_access(harness: Harness) -> None:
    anonymous = TestClient(harness.app)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    missing = anonymous.post("/mcp", json=body)
    assert missing.status_code == 401 and missing.headers["www-authenticate"].startswith("Bearer")
    assert harness.client.post("/mcp", json=body).status_code == 401
    assert anonymous.post("/mcp", json=body, headers=bearer("mb_unknown")).status_code == 401
    model = harness.client.post("/api/models", json={"name": "Triage", "dataset": dataset_slug(harness)}).json()
    plain = harness.client.post(
        "/api/keys", json={"name": "app", "models": [{"kind": "custom", "key": model["slug"]}]}
    ).json()
    refused = anonymous.post("/mcp", json=body, headers=bearer(plain["secret"]))
    assert refused.status_code == 403 and "/v1 only" in refused.json()["detail"]
    secret = management_key(harness)["secret"]
    for method in ("GET", "DELETE"):
        stream = anonymous.request(method, "/mcp", headers=bearer(secret) | {"Accept": "text/event-stream"})
        assert (stream.status_code, stream.headers["allow"]) == (405, "POST")


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_tools_follow_the_key_role_in_both_protocol_eras(harness: Harness, mode: str) -> None:
    builder = management_key(harness)["secret"]
    viewer = management_key(harness, role="viewer", name="reader")["secret"]
    assert tool_names(harness, builder, mode) == {spec.name for spec in TOOLS}
    seen = tool_names(harness, viewer, mode)
    assert seen == {spec.name for spec in TOOLS} - BUILDER_TOOLS
    assert "call_model" in seen and "deploy_version" not in seen


def test_tools_say_what_they_change(harness: Harness) -> None:
    secret = management_key(harness)["secret"]

    async def listing(mcp: Client) -> list[types.Tool]:
        return (await mcp.list_tools()).tools

    found = {tool.name: tool for tool in over_http(harness, secret, listing)}
    for name in ("deploy_version", "rollback_model", "undeploy_model"):
        hints = found[name].annotations
        assert hints is not None and hints.read_only_hint is False and hints.destructive_hint is True
    for name in ("add_model", "train_model", "try_instructions", "rescore_model"):
        assert (found[name].description or "").startswith("Costly: ")
    for name in ("list_models", "get_model", "compare_versions", "list_jobs", "call_model"):
        hints = found[name].annotations
        assert hints is not None and hints.read_only_hint is True
    assert all(tool.input_schema["type"] == "object" for tool in found.values())


def test_a_viewer_key_is_refused_what_the_api_refuses(harness: Harness) -> None:
    viewer = management_key(harness, role="viewer", name="reader")["secret"]
    before = last_event_id(harness)
    refused = call(harness, viewer, "add_model", {"name": "Triage", "dataset": dataset_slug(harness)})
    needs = "Adding a model needs a Builder key; a Builder or Admin creates one under API keys."
    assert refused.is_error and text_of(refused) == needs
    refused = call(harness, viewer, "list_datasets")
    assert refused.is_error and "Builder" in text_of(refused)
    assert not any(event.action == "model.create" for event in events_since(harness, before))


def test_bad_arguments_and_unknown_tools_are_tool_errors(harness: Harness) -> None:
    secret = management_key(harness)["secret"]
    bad = call(harness, secret, "get_model", {"model": "../keys"})
    assert bad.is_error and text_of(bad).startswith("Invalid arguments: model:")
    extra = call(harness, secret, "list_models", {"surprise": True})
    assert extra.is_error and "surprise" in text_of(extra)
    unknown = call(harness, secret, "drop_everything")
    assert unknown.is_error and text_of(unknown) == "No tool called drop_everything"
    missing = call(harness, secret, "get_model", {"model": "nothing-here"})
    assert missing.is_error and text_of(missing).startswith("404: ")


def audited(harness: Harness, secret: str, tool: str, arguments: dict[str, Any]) -> tuple[Any, list[AuditEvent]]:
    before = last_event_id(harness)
    found = answer(harness, secret, tool, arguments)
    events = [event for event in events_since(harness, before) if event.detail.get("key") == secret[:10]]
    assert events, f"{tool} left no audit event naming the key"
    assert all(event.detail["via"] == "mcp" and event.actor == ADMIN_EMAIL for event in events)
    return found, events


def test_the_core_journey_through_mcp_is_audited_under_the_key(harness: Harness) -> None:
    secret = management_key(harness)["secret"]
    called: set[str] = set()

    def change(tool: str, arguments: dict[str, Any]) -> tuple[Any, list[str]]:
        called.add(tool)
        found, events = audited(harness, secret, tool, arguments)
        return found, [event.action for event in events]

    assert answer(harness, secret, "list_datasets") == []
    slug = dataset_slug(harness)
    assert any(item["dataset"] == slug for item in answer(harness, secret, "list_datasets"))
    body = {"name": "Support Triage", "dataset": slug, "preset": "classify", "labels": list(LABELS)}
    created, actions = change("add_model", body)
    assert "model.create" in actions
    assert created["model"] == SLUG and created["versions"][0]["version"] == 0
    assert answer(harness, secret, "list_models", {"kind": "custom"})[0]["model"] == SLUG
    finish(harness, "eval", accuracy=0.5)
    model = answer(harness, secret, "get_model", {"model": SLUG})
    assert model["output"] == {"kind": "labels", "labels": list(LABELS)}
    assert model["versions"][0]["score"] == 0.5
    trained, actions = change("train_model", {"model": SLUG, "max_rows": 100})
    assert trained["version"] == 1 and trained["kind"] == "trained" and "version.create" in actions
    jobs = answer(harness, secret, "list_jobs", {"model": SLUG, "kind": "train"})
    assert jobs["jobs"][0]["status"] == "queued"
    run = jobs["jobs"][0]["job"]
    assert answer(harness, secret, "get_job", {"job": run})["kind"] == "train"
    paused, actions = change("pause_job", {"job": run})
    assert (paused["status"], actions) == ("paused", ["job.pause"])
    resumed, actions = change("resume_job", {"job": run})
    assert (resumed["status"], actions) == ("queued", ["job.resume"])
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    version = answer(harness, secret, "get_version", {"model": SLUG, "version": 1})
    assert version["score"] == 0.9 and version["held_out"]["scores"]
    assert len(version["mistakes"]) <= 5
    deployed, actions = change("deploy_version", {"model": SLUG, "version": 0})
    assert deployed["deployed"] is True and deployed["current_version"] == 0
    compared = answer(harness, secret, "compare_versions", {"model": SLUG, "version": 1})
    assert compared["against"]["version"] == 0
    assert compared["held_out_change"][compared["metric"]] == pytest.approx(0.4)
    assert compared["rows"]["better"] > 0 and compared["rows"]["worse"] == 0
    deployed, actions = change("deploy_version", {"model": SLUG, "version": 1})
    assert deployed["current_version"] == 1 and "version.promote" in actions
    reply = answer(harness, secret, "call_model", {"model": SLUG, "prompt": "I was charged twice"})
    assert reply["answer"] == "billing"
    pinned = answer(harness, secret, "call_model", {"model": f"{SLUG}@0", "prompt": "hi", "max_tokens": 8})
    assert pinned["model"] == f"{SLUG}@0"
    rolled, actions = change("rollback_model", {"model": SLUG})
    assert (rolled["current_version"], rolled["previous_version"]) == (0, 1)
    tried, actions = change("try_instructions", {"model": SLUG, "instructions": "Answer with one label."})
    assert tried["version"] == 2 and tried["kind"] == "prompt-only"
    rescored, actions = change("rescore_model", {"model": SLUG})
    assert "model.rescore" in actions and rescored["jobs"]
    undeployed, actions = change("undeploy_model", {"model": SLUG})
    assert undeployed["model"] == SLUG
    assert called == CHANGING


def test_resources_hold_model_cards_and_evaluations(harness: Harness) -> None:
    secret = management_key(harness)["secret"]
    slug = dataset_slug(harness)
    answer(harness, secret, "add_model", {"name": "Support Triage", "dataset": slug, "preset": "classify"})
    finish(harness, "eval", accuracy=0.5)

    async def reading(mcp: Client) -> tuple[list[str], list[str], str, str]:
        listed = [str(item.uri) for item in (await mcp.list_resources()).resources]
        templates = [item.uri_template for item in (await mcp.list_resource_templates()).resource_templates]
        card = (await mcp.read_resource(f"minibrain://models/{SLUG}/card")).contents[0]
        scores = (await mcp.read_resource(f"minibrain://models/{SLUG}/versions/0/evaluation")).contents[0]
        assert isinstance(card, types.TextResourceContents) and isinstance(scores, types.TextResourceContents)
        return listed, templates, card.text, scores.text

    listed, templates, card, scores = over_http(harness, secret, reading)
    assert listed == [f"minibrain://models/{SLUG}/card"]
    assert "minibrain://models/{model}/versions/{version}/evaluation" in templates
    assert "Support Triage" in card
    assert json.loads(scores)["score"] == 0.5


def test_add_model_needs_no_dataset_and_version_0_is_not_scored(harness: Harness) -> None:
    secret = management_key(harness)["secret"]
    body = {"name": "Router", "instructions": "Name the team that handles the ticket."}
    created, events = audited(harness, secret, "add_model", body)
    assert "model.create" in [event.action for event in events]
    assert created["model"] == "router" and "dataset" not in created
    [v0] = created["versions"]
    assert (v0["version"], v0["status"], v0["score"], v0["passes_rule"]) == (0, "ready", "Not scored", "Not scored")
    assert harness.claim(["eval"]) is None
    assert answer(harness, secret, "get_version", {"model": "router", "version": 0})["score"] == "Not scored"
    deployed = answer(harness, secret, "deploy_version", {"model": "router", "version": 0})
    assert deployed["deployed"] is True and deployed["current_version"] == 0
    refused = call(harness, secret, "add_model", {"name": "Sorter", "preset": "classify"})
    assert refused.is_error and text_of(refused) == (
        "409: Classify answers with labels: type at least two, or pick a dataset whose answers hold them"
    )


def test_an_unknown_resource_is_an_error(harness: Harness) -> None:
    secret = management_key(harness)["secret"]

    async def reading(mcp: Client) -> str:
        try:
            await mcp.read_resource("minibrain://keys")
        except MCPError as error:
            return error.message
        return "read"

    assert over_http(harness, secret, reading) == "404: No resource minibrain://keys"


@contextmanager
def served(harness: Harness) -> Iterator[str]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(harness.app, lifespan="off", log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


def test_minibrain_mcp_speaks_stdio_to_coordinator(harness: Harness) -> None:
    secret = management_key(harness)["secret"]
    slug = dataset_slug(harness)
    with served(harness) as url:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "minibrain.cli", "mcp", "--url", url],
            env={"MINIBRAIN_API_KEY": secret, "MINIBRAIN_HOME": os.environ["MINIBRAIN_HOME"]},
        )

        async def run() -> tuple[set[str], types.CallToolResult, types.CallToolResult]:
            async with Client(params, mode="legacy") as mcp:
                names = {tool.name for tool in (await mcp.list_tools()).tools}
                listed = await mcp.call_tool("list_datasets", {})
                made = await mcp.call_tool("add_model", {"name": "Support Triage", "dataset": slug})
                return names, listed, made

        names, listed, made = anyio.run(run)
    assert names == {spec.name for spec in TOOLS}
    assert json.loads(text_of(listed))[0]["dataset"] == slug
    assert not made.is_error, text_of(made)
    with harness.sessions() as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.action == "model.create"))
        assert event is not None and (event.detail["key"], event.detail["via"]) == (secret[:10], "mcp")


def test_minibrain_mcp_needs_a_key() -> None:
    environment = {name: value for name, value in os.environ.items() if name != "MINIBRAIN_API_KEY"}
    done = subprocess.run(
        [sys.executable, "-m", "minibrain.cli", "mcp"], env=environment, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 2 and "MINIBRAIN_API_KEY" in done.stderr and done.stdout == ""


def test_the_client_header_only_marks_mcp(harness: Harness) -> None:
    secret = management_key(harness)["secret"]
    client = TestClient(harness.app)
    dataset = dataset_slug(harness)
    headers = bearer(secret) | {CLIENT_HEADER: "something-else"}
    assert client.post("/api/models", json={"name": "Triage", "dataset": dataset}, headers=headers).status_code == 201
    with harness.sessions() as session:
        event = session.scalar(select(AuditEvent).where(AuditEvent.action == "model.create"))
        assert event is not None and event.detail["via"] == "api"
