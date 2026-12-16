import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.gateway.errors import OpenAIError
from minibrain.gateway.standalone import create_gateway_app
from minibrain.providers.chat import TIMEOUT
from minibrain.providers.sse import sse_events
from minibrain.registry.models import AuditEvent, RequestLog
from minibrain.upstream.forward import Tally, read_and_close, relayed_events
from tests.conftest import FakeBackend, Harness
from tests.fake_provider import Failure, FakeProvider
from tests.test_flow import SLUG, add_key, add_version, create_with_dataset, deploy, finish
from tests.test_reference_models import KEY, add_reference, allow

ROUTES = "/api/upstream-routes"
ROUTE = "support-gpt"
CHAT = "/v1/chat/completions"
QUESTION = {"role": "user", "content": "ticket about bug"}
TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = f"00-{TRACE}-00f067aa0ba902b7-01"


def add_route(harness: Harness, reference: dict[str, Any], name: str = ROUTE, **body: Any) -> dict[str, Any]:
    response = harness.client.post(
        ROUTES, json={"name": name, "reference_model_id": reference["id"], "request_bodies": True} | body
    )
    assert response.status_code == 201, response.text
    return response.json()


def routed(harness: Harness, fake: FakeProvider, provider: str = "openai", **body: Any) -> dict[str, Any]:
    allow(harness)
    return add_route(harness, add_reference(harness, fake, provider), **body)


def route_key(harness: Harness, name: str = ROUTE) -> dict[str, str]:
    secret = add_key(harness, ("route", name))["secret"]
    return {"Authorization": f"Bearer {secret}"}


def call(harness: Harness, headers: dict[str, str], **body: Any) -> Any:
    return harness.client.post(CHAT, headers=headers, json={"model": ROUTE, "messages": [QUESTION]} | body)


def logs(harness: Harness) -> list[RequestLog]:
    harness.flush_logs()
    with harness.sessions() as session:
        found = list(session.scalars(select(RequestLog).order_by(RequestLog.id)))
        session.expunge_all()
        return found


def actions(harness: Harness, prefix: str) -> list[AuditEvent]:
    with harness.sessions() as session:
        query = select(AuditEvent).where(AuditEvent.action.like(f"{prefix}%")).order_by(AuditEvent.id)
        found = list(session.scalars(query))
        session.expunge_all()
        return found


def test_a_route_returns_the_providers_answer_unchanged_and_logs_the_call(
    harness: Harness, provider: FakeProvider
) -> None:
    route = routed(harness, provider)
    headers = route_key(harness)
    response = call(harness, headers | {"traceparent": TRACEPARENT}, temperature=0.2, safety={"answers": True})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == "chatcmpl-fake"
    assert body["model"] == "openai-model"
    assert body["choices"][0]["message"]["content"] == "bug"
    seen = provider.requests_to("openai")[-1]
    assert seen.path == "/openai/v1/chat/completions"
    assert seen.headers["authorization"] == f"Bearer {KEY}"
    assert seen.body["model"] == "openai-model"
    assert seen.body["temperature"] == 0.2
    assert "safety" not in seen.body
    [log] = logs(harness)
    assert (log.model, log.status, log.upstream_route_id, log.model_id) == (ROUTE, 200, route["id"], None)
    assert (log.input, log.output, log.response_id, log.finish_reason) == (
        "ticket about bug",
        "bug",
        body["id"],
        "stop",
    )
    assert log.prompt_tokens > 0
    assert log.completion_tokens == 1
    assert log.key_id is not None
    assert log.trace_id == TRACE
    assert "traceparent" not in seen.headers


def test_a_stream_is_relayed_as_the_provider_sent_it_and_logged_whole(harness: Harness, provider: FakeProvider) -> None:
    routed(harness, provider)
    provider.answer = lambda _text: "a short answer"
    response = call(harness, route_key(harness), stream=True)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [line.removeprefix("data: ") for line in response.text.splitlines() if line.startswith("data: ")]
    assert events[-1] == "[DONE]"
    chunks = [json.loads(event) for event in events[:-1]]
    assert all(chunk["choices"] for chunk in chunks)
    assert "".join(chunk["choices"][0]["delta"].get("content") or "" for chunk in chunks) == "a short answer "
    assert provider.requests_to("openai")[-1].body["stream_options"] == {"include_usage": True}
    [log] = logs(harness)
    assert log.status == 200
    assert log.output == "a short answer "
    assert log.completion_tokens == 3


def test_a_stream_that_asks_for_usage_gets_the_usage_chunk(harness: Harness, provider: FakeProvider) -> None:
    routed(harness, provider)
    response = call(harness, route_key(harness), stream=True, stream_options={"include_usage": True})
    events = [line.removeprefix("data: ") for line in response.text.splitlines() if line.startswith("data: ")]
    usage = [json.loads(event) for event in events[:-1] if not json.loads(event)["choices"]]
    assert usage[0]["usage"]["completion_tokens"] == 1


@pytest.mark.parametrize(
    ("kind", "path", "usage"),
    [
        ("anthropic", "/anthropic/v1/chat/completions", True),
        ("google", "/google/v1beta/openai/chat/completions", True),
        ("openai_compatible", "/compatible/v1/chat/completions", False),
    ],
)
def test_every_provider_is_reached_through_its_openai_compatible_endpoint(
    harness: Harness, provider: FakeProvider, kind: str, path: str, usage: bool
) -> None:
    routed(harness, provider, kind)
    headers = route_key(harness)
    assert call(harness, headers).json()["choices"][0]["message"]["content"] == "bug"
    assert call(harness, headers, stream=True).text.rstrip().endswith("data: [DONE]")
    plain, streamed = provider.requests_to(kind)[-2:]
    assert plain.path == streamed.path == path
    assert plain.headers["authorization"] == f"Bearer {KEY}"
    assert ("stream_options" in streamed.body) is usage
    assert [log.status for log in logs(harness)] == [200, 200]


def test_content_is_kept_only_as_the_route_and_the_lock_allow(harness: Harness, provider: FakeProvider) -> None:
    route = routed(harness, provider, request_bodies=False)
    headers = route_key(harness)
    call(harness, headers)
    [plain] = logs(harness)
    assert (plain.input, plain.output, plain.status) == (None, None, 200)
    assert harness.client.put("/api/policies/request_bodies", json={"value": True}).status_code == 200
    assert harness.client.put("/api/policies/request_bodies_locked", json={"value": True}).status_code == 200
    listed = harness.client.get(ROUTES).json()["routes"][0]
    assert (listed["request_bodies"], listed["request_bodies_chosen"], listed["request_bodies_locked"]) == (
        True,
        False,
        True,
    )
    call(harness, headers)
    kept = logs(harness)[-1]
    assert (kept.input, kept.output) == ("ticket about bug", "bug")
    assert route["request_bodies"] is False


def test_keys_reach_a_route_exactly_as_they_reach_models(harness: Harness, provider: FakeProvider) -> None:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.4)
    deploy(harness)
    routed(harness, provider)
    model_only = {"Authorization": f"Bearer {add_key(harness, ('custom', SLUG))['secret']}"}
    route_only = route_key(harness)
    assert call(harness, model_only).status_code == 403
    assert harness.client.get("/v1/models", headers=route_only).json()["data"] == [
        {"id": ROUTE, "object": "model", "created": 0, "owned_by": "minibrain"}
    ]
    body = {"model": SLUG, "messages": [QUESTION]}
    assert harness.client.post(CHAT, headers=route_only, json=body).status_code == 403
    every = harness.client.post("/api/keys", json={"name": "all", "all_models": True}).json()["secret"]
    assert call(harness, {"Authorization": f"Bearer {every}"}).status_code == 200
    assert call(harness, {"Authorization": "Bearer mb_nope"}).status_code == 401
    statuses = [(log.model, log.status) for log in logs(harness)]
    assert statuses == [(ROUTE, 403), (SLUG, 403), (ROUTE, 200)]
    assert harness.client.post(CHAT, headers=model_only, json=body).status_code == 200


def test_keys_name_routes_and_refuse_unknown_ones(harness: Harness, provider: FakeProvider) -> None:
    routed(harness, provider)
    created = add_key(harness, ("route", ROUTE), name="app")
    assert created["models"] == [{"kind": "route", "key": ROUTE, "name": ROUTE}]
    assert created["status"] == "active"
    missing = harness.client.post("/api/keys", json={"name": "x", "models": [{"kind": "route", "key": "nope"}]})
    assert missing.status_code == 404
    again = harness.client.post("/api/keys", json={"name": "app", "models": [{"kind": "route", "key": ROUTE}]})
    assert again.status_code == 409
    assert ROUTE in again.json()["detail"]


def test_policy_off_and_offline_refuse_calls_without_sending_anything(
    harness: Harness, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    routed(harness, provider)
    headers = route_key(harness)
    allow(harness, False)
    refused = call(harness, headers)
    assert refused.status_code == 403
    error = refused.json()["error"]
    assert error["code"] == "upstream_not_allowed"
    assert "Reference models are off" in error["message"]
    allow(harness)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    offline = call(harness, headers, stream=True)
    assert offline.status_code == 403
    assert "MINIBRAIN_OFFLINE=1" in offline.json()["error"]["message"]
    assert provider.seen == []
    assert [log.status for log in logs(harness)] == [403, 403]


def test_a_blocked_address_is_refused_with_the_host_to_allow(harness: Harness, provider: FakeProvider) -> None:
    routed(harness, provider)
    headers = route_key(harness)
    assert harness.client.put("/api/policies/network", json={"value": "allowlist"}).status_code == 200
    refused = call(harness, headers)
    assert refused.status_code == 403
    assert "Allowed hosts" in refused.json()["error"]["message"]
    assert provider.seen == []


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (Failure(401, "bad key"), 502, "upstream_key_refused"),
        (Failure(404, "no such model"), 502, "upstream_not_found"),
        (Failure(429, "slow down", retry_after="7"), 429, "upstream_rate_limited"),
        (Failure(500, "oops"), 502, "upstream_unavailable"),
        (Failure(400, "messages is wrong"), 400, "upstream_refused"),
    ],
)
def test_provider_failures_come_back_as_clear_errors(
    harness: Harness, provider: FakeProvider, failure: Failure, status: int, code: str
) -> None:
    routed(harness, provider)
    headers = route_key(harness)
    provider.failures.append(failure)
    response = call(harness, headers)
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code
    assert error["message"].startswith(f"{ROUTE} forwards to openai reference: OpenAI")
    assert failure.message in error["message"]
    assert KEY not in error["message"]
    if status == 429:
        assert response.headers["retry-after"] == "7"
    assert len(provider.seen) == 1
    [log] = logs(harness)
    assert (log.status, log.output) == (status, None)


def test_an_unreachable_provider_is_named(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    reference = add_reference(harness, provider, base_url="http://127.0.0.1:9/v1")
    add_route(harness, reference)
    response = call(harness, route_key(harness))
    assert response.status_code == 502
    assert response.json()["error"]["message"].startswith("could not reach 127.0.0.1")


def test_text_completions_and_feedback_are_refused_on_a_route(harness: Harness, provider: FakeProvider) -> None:
    routed(harness, provider)
    headers = route_key(harness)
    text = harness.client.post("/v1/completions", headers=headers, json={"model": ROUTE, "prompt": "hi"})
    assert text.status_code == 400
    assert text.json()["error"]["code"] == "unsupported_model"
    rating = {"model": ROUTE, "response_id": "chatcmpl-fake", "rating": "up"}
    assert harness.client.post("/v1/feedback", headers=headers, json=rating).status_code == 422
    assert provider.seen == []


def test_routes_are_added_by_admins_named_like_models_and_audited(harness: Harness, provider: FakeProvider) -> None:
    create_with_dataset(harness)
    allow(harness)
    reference = add_reference(harness, provider)
    other = add_reference(harness, provider, "anthropic")
    body = {"name": ROUTE, "reference_model_id": reference["id"]}
    assert harness.person(Role.BUILDER).post(ROUTES, json=body).status_code == 403
    assert harness.client.post(ROUTES, json=body | {"name": SLUG}).status_code == 409
    assert harness.client.post(ROUTES, json=body | {"name": "Not A Name"}).status_code == 422
    assert harness.client.post(ROUTES, json=body | {"reference_model_id": 999}).status_code == 422
    route = add_route(harness, reference, request_bodies=None)
    assert route["request_bodies_chosen"] is False
    assert route["provider_label"] == "OpenAI"
    taken = harness.client.post("/api/models", json={"name": ROUTE, "preset": "classify", "address": ROUTE})
    assert taken.status_code in (409, 422)
    changed = harness.client.put(
        f"{ROUTES}/{route['id']}", json={"name": ROUTE, "reference_model_id": other["id"], "request_bodies": True}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["provider"] == "anthropic"
    refused = harness.client.delete(f"/api/reference-models/{other['id']}")
    assert refused.status_code == 409
    assert ROUTE in refused.json()["detail"]
    assert harness.client.delete(f"{ROUTES}/{route['id']}").status_code == 204
    assert harness.client.delete(f"/api/reference-models/{other['id']}").status_code == 204
    events = actions(harness, "upstream_route.")
    assert [event.action for event in events] == [
        "upstream_route.create",
        "upstream_route.update",
        "upstream_route.delete",
    ]
    assert events[1].detail["changed"] == ["address", "provider", "provider_model", "reference", "request_bodies"]
    assert events[0].detail["address"] == provider.url("openai")
    assert all(KEY not in json.dumps(event.detail) for event in events)


def test_routes_need_the_policy_to_be_added(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    reference = add_reference(harness, provider)
    allow(harness, False)
    response = harness.client.post(ROUTES, json={"name": ROUTE, "reference_model_id": reference["id"]})
    assert response.status_code == 403
    listed = harness.client.get(ROUTES).json()
    assert listed["allowed"] is False
    assert listed["routes"] == []


def test_routes_show_under_this_install_network(harness: Harness, provider: FakeProvider) -> None:
    routed(harness, provider)
    endpoints = harness.client.get("/api/system/install").json()["network"]["endpoints"]
    found = [item for item in endpoints if item["name"].startswith("Upstream route")]
    assert found == [
        {
            "name": f"Upstream route {ROUTE} to openai reference (OpenAI)",
            "url": provider.url("openai"),
            "allowed": True,
            "by_policy": True,
            "inside_network": False,
        }
    ]


def test_a_standalone_gateway_forwards_route_calls_through_coordinator(
    harness: Harness, provider: FakeProvider, tmp_path: Path
) -> None:
    route = routed(harness, provider)
    headers = route_key(harness)
    token = harness.settings.secret("gateway_token")
    app = create_gateway_app(
        "http://coordinator", token, tmp_path / "gw", http=harness.client, backend=FakeBackend(), background=False
    )
    assert app.state.gateway_config.poll(0)
    with TestClient(app) as gateway:
        traced = headers | {"traceparent": TRACEPARENT}
        plain = gateway.post(CHAT, headers=traced, json={"model": ROUTE, "messages": [QUESTION]})
        assert plain.status_code == 200, plain.text
        assert plain.json()["choices"][0]["message"]["content"] == "bug"
        streamed = gateway.post(CHAT, headers=headers, json={"model": ROUTE, "messages": [QUESTION], "stream": True})
        assert streamed.text.rstrip().endswith("data: [DONE]")
        allow(harness, False)
        refused = gateway.post(CHAT, headers=headers, json={"model": ROUTE, "messages": [QUESTION]})
        assert refused.status_code == 403
        assert refused.json()["error"]["code"] == "upstream_not_allowed"
        assert app.state.request_logs.entries == []
    found = logs(harness)
    assert [(log.status, log.upstream_route_id) for log in found] == [(200, route["id"])] * 2 + [(403, route["id"])]
    assert found[0].trace_id == TRACE
    assert all(log.trace_id for log in found)


class CutOff(httpx.SyncByteStream):
    def __iter__(self) -> Iterator[bytes]:
        yield b'data: {"choices": [{"delta": {"content": "bu"}}]}\n\n'
        raise httpx.RemoteProtocolError("peer closed connection")


def test_a_stream_the_provider_breaks_off_or_fails_ends_with_an_error_and_is_logged_broken() -> None:
    closed: list[bool] = []
    cut = httpx.Response(200, stream=CutOff())
    tally = Tally()
    sent = list(relayed_events(sse_events(cut.iter_lines()), tally, False, lambda: closed.append(True)))
    assert tally.broken and closed == [True]
    assert json.loads(sent[-2].removeprefix("data: "))["error"]["code"] == "upstream_broken"
    assert sent[-1] == "data: [DONE]\n\n"
    failed = Tally()
    error = 'data: {"error": {"message": "Overloaded", "type": "overloaded_error"}}'
    assert list(relayed_events(iter([error]), failed, False, lambda: None)) == [f"{error}\n\n"]
    assert failed.broken


def test_a_refused_stream_whose_body_breaks_off_is_closed_and_answers_502() -> None:
    response = httpx.Response(500, stream=CutOff())
    with pytest.raises(OpenAIError) as caught:
        read_and_close(response, "openai")
    assert caught.value.status_code == 502 and response.is_closed


def test_a_standalone_gateway_waits_for_route_calls_as_long_as_the_coordinator(tmp_path: Path) -> None:
    app = create_gateway_app("http://coordinator.test", "t", tmp_path / "gw", backend=FakeBackend(), background=False)
    waits = app.state.upstream.client.timeout
    assert waits.read is not None and TIMEOUT.read is not None and waits.read > TIMEOUT.read


def test_a_route_passes_on_every_openai_effort_and_keeps_retrieval_to_itself(
    harness: Harness, provider: FakeProvider
) -> None:
    routed(harness, provider)
    headers = route_key(harness)
    for effort in ("minimal", "xhigh"):
        response = call(harness, headers, reasoning_effort=effort, retrieval={"groups": ["hr"]})
        assert response.status_code == 200, response.text
        seen = provider.requests_to("openai")[-1].body
        assert seen["reasoning_effort"] == effort and "retrieval" not in seen
