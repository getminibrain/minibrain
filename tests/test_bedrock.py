import json
from typing import Any

import httpx
import pytest
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials
from sqlalchemy import select

from minibrain.known_secrets import known_secrets
from minibrain.providers.bedrock import AwsKeys
from minibrain.providers.chat import ChatRequest, Endpoint, ProviderError, scrubbed, secrets_of
from minibrain.providers.clients import client_for
from minibrain.providers.translate import StreamTranslation, messages_body
from minibrain.registry.models import AuditEvent, JobKind, ReferenceModel
from tests.conftest import Harness
from tests.fake_provider import Failure, FakeProvider, Seen
from tests.test_flow import create_on_data
from tests.test_labelling import model_on_tickets
from tests.test_reference_models import KEY, QUESTION, REFERENCES, SCHEMA, SHOT, SYSTEM, allow, runs, score
from tests.test_upstream_routes import ROUTE, add_route, call, logs, route_key

MODEL = "anthropic.claude-opus-5-5"
REGION = "us-east-1"
ACCESS = AwsKeys("AKIDEXAMPLE", "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", "FwoGZXIvYXdzEXAMPLETOKEN")
SERVICE = "bedrock-mantle"
VPC = "https://vpce-0abc123-xyz.bedrock-mantle.us-east-1.vpce.amazonaws.com"
TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_order",
        "description": "Find an order by its number.",
        "parameters": {"type": "object", "properties": {"order": {"type": "string"}}, "required": ["order"]},
    },
}
CALL = {"name": "lookup_order", "input": {"order": "A-1001"}}


def endpoint(fake: FakeProvider, key: str = KEY, model: str = MODEL, region: str = REGION) -> Endpoint:
    return Endpoint(provider="bedrock", base_url=fake.url("bedrock"), model=model, key=key, region=region)


def chat(fake: FakeProvider, key: str = KEY, model: str = MODEL, **request: Any) -> Any:
    client = client_for(endpoint(fake, key, model))
    try:
        asked = (
            ChatRequest(messages=(SYSTEM, *SHOT, QUESTION), max_tokens=64) if not request else ChatRequest(**request)
        )
        return client.chat(asked)
    finally:
        client.close()


def body(fake: FakeProvider, **fields: Any) -> dict[str, Any]:
    return {
        "name": "Claude on Bedrock",
        "provider": "bedrock",
        "base_url": fake.url("bedrock"),
        "model": MODEL,
        "region": REGION,
        "input_price": 4.0,
        "output_price": 20.0,
        "key": KEY,
    } | fields


def add(harness: Harness, fake: FakeProvider, **fields: Any) -> dict[str, Any]:
    response = harness.client.post(REFERENCES, json=body(fake, **fields))
    assert response.status_code == 201, response.text
    return response.json()


def signed_names(seen: Seen) -> list[str]:
    return seen.headers["authorization"].split("SignedHeaders=", 1)[1].split(",", 1)[0].split(";")


def expected_signature(seen: Seen, url: str, keys: AwsKeys, region: str) -> str:
    headers = {name: seen.headers[name] for name in signed_names(seen) if name != "host"}
    request = AWSRequest(method="POST", url=url, data=seen.raw, headers=headers)
    request.context["timestamp"] = seen.headers["x-amz-date"]
    signer = SigV4Auth(Credentials(keys.access_key_id, keys.secret_access_key, keys.session_token), SERVICE, region)
    return str(signer.signature(signer.string_to_sign(request, signer.canonical_request(request)), request))


def events_of(text: str) -> list[dict[str, Any]]:
    found = [line.removeprefix("data: ") for line in text.splitlines() if line.startswith("data: ")]
    assert found[-1] == "[DONE]"
    return [json.loads(item) for item in found[:-1]]


def routed(harness: Harness, fake: FakeProvider, **fields: Any) -> dict[str, Any]:
    allow(harness)
    return add_route(harness, add(harness, fake, **fields))


def test_bedrock_gets_the_messages_api_with_a_bearer_key(provider: FakeProvider) -> None:
    answer = chat(provider, messages=(SYSTEM, *SHOT, QUESTION), max_tokens=64, schema=SCHEMA, temperature=1.0)
    seen = provider.requests_to("bedrock")[-1]
    assert seen.path == "/bedrock/anthropic/v1/messages"
    assert seen.headers["authorization"] == f"Bearer {KEY}"
    assert seen.headers["anthropic-version"] == "2026-10-21"
    assert "x-api-key" not in seen.headers and "x-amz-date" not in seen.headers
    assert seen.body["model"] == MODEL
    assert seen.body["system"] == SYSTEM["content"]
    assert seen.body["messages"] == [*SHOT, QUESTION]
    assert seen.body["max_tokens"] == 64 and "temperature" not in seen.body
    assert seen.body["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert json.loads(answer.text) == {"label": "bug"}
    assert answer.prompt_tokens > 0 and answer.completion_tokens == 2


def test_models_before_claude_4_7_keep_the_first_api_version(provider: FakeProvider) -> None:
    chat(provider, model="anthropic.claude-haiku-4-5")
    chat(provider, model="global.anthropic.claude-sonnet-5-5")
    older, current = provider.requests_to("bedrock")[-2:]
    assert older.headers["anthropic-version"] == "2023-06-01"
    assert current.headers["anthropic-version"] == "2026-10-21"


def test_access_keys_sign_each_request_with_sigv4_through_botocore(provider: FakeProvider) -> None:
    chat(provider, key=ACCESS.sealed())
    seen = provider.requests_to("bedrock")[-1]
    authorization = seen.headers["authorization"]
    day = seen.headers["x-amz-date"][:8]
    assert authorization.startswith(
        f"AWS4-HMAC-SHA256 Credential={ACCESS.access_key_id}/{day}/{REGION}/{SERVICE}/aws4_request, "
    )
    assert seen.headers["x-amz-security-token"] == ACCESS.session_token
    assert {"host", "content-type", "x-amz-date", "anthropic-version", "x-amz-security-token"} <= set(
        signed_names(seen)
    )
    signature = authorization.rsplit("Signature=", 1)[1]
    assert signature == expected_signature(seen, provider.root + seen.path, ACCESS, REGION)
    assert ACCESS.secret_access_key not in json.dumps(seen.headers)


def test_a_custom_endpoint_is_called_and_signed_for_its_own_host(provider: FakeProvider) -> None:
    keys = AwsKeys(ACCESS.access_key_id, ACCESS.secret_access_key)
    client = client_for(endpoint(provider, keys.sealed(), region="eu-central-1"))
    try:
        client.chat(ChatRequest(messages=(QUESTION,), max_tokens=16))
    finally:
        client.close()
    seen = provider.requests_to("bedrock")[-1]
    assert seen.headers["host"] == f"127.0.0.1:{provider.port}"
    assert "/eu-central-1/bedrock-mantle/aws4_request" in seen.headers["authorization"]
    assert "x-amz-security-token" not in seen.headers
    assert seen.headers["authorization"].rsplit("Signature=", 1)[1] == expected_signature(
        seen, provider.root + seen.path, keys, "eu-central-1"
    )


@pytest.mark.parametrize(
    ("failure", "said", "retry", "fatal"),
    [
        (Failure(403, "bad token", retry_after=None), "Amazon Bedrock refused the key (403): bad token", False, True),
        (Failure(404, "no model"), "Amazon Bedrock does not know this model or address (404)", False, True),
        (Failure(429, "slow down"), "Amazon Bedrock is rate limiting this key (429)", True, False),
        (Failure(500, "oops"), "Amazon Bedrock had a problem (500)", True, False),
        (Failure(400, "bad prompt"), "Amazon Bedrock refused this request (400)", False, False),
    ],
)
def test_bedrock_errors_read_like_every_provider_s(
    provider: FakeProvider, failure: Failure, said: str, retry: bool, fatal: bool
) -> None:
    provider.always = failure
    with pytest.raises(ProviderError) as raised:
        chat(provider)
    assert str(raised.value).startswith(said)
    assert (raised.value.retry, raised.value.fatal) == (retry, fatal)


def test_aws_shaped_errors_are_read_and_keep_every_secret_out(provider: FakeProvider) -> None:
    client = client_for(endpoint(provider, ACCESS.sealed()))
    denied = httpx.Response(
        403,
        json={"Message": f"The security token {ACCESS.session_token} is invalid."},
        headers={"x-amzn-errortype": "UnrecognizedClientException:http://internal.amazon.com/"},
    )
    refused = client.problem(denied)
    assert str(refused) == "Amazon Bedrock refused the key (403): The security token *** is invalid."
    quota = client.problem(
        httpx.Response(
            400,
            json={"message": f"over quota for {ACCESS.secret_access_key}"},
            headers={"x-amzn-errortype": "ServiceQuotaExceededException"},
        )
    )
    assert quota.fatal and "out of credit or over its limit" in str(quota)
    assert ACCESS.secret_access_key not in str(quota)
    client.close()
    sealed = ACCESS.sealed()
    assert {ACCESS.secret_access_key, ACCESS.session_token, ACCESS.access_key_id} <= set(secrets_of(sealed))
    assert scrubbed(f"key {ACCESS.secret_access_key}", sealed) == "key ***"


def test_a_bedrock_reference_defaults_to_the_regional_endpoint(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    created = add(harness, provider, base_url=None, region="eu-west-1")
    assert created["base_url"] == "https://bedrock-mantle.eu-west-1.api.aws"
    assert (created["provider_label"], created["region"], created["auth"]) == ("Amazon Bedrock", "eu-west-1", "api_key")
    vpc = add(harness, provider, name="Claude in our VPC", base_url=f"{VPC}/", inside_network=True)
    assert vpc["base_url"] == VPC and vpc["inside_network"] is True
    network = harness.client.get("/api/system/install").json()["network"]["endpoints"]
    shown = {item["url"]: item for item in network if item["name"].startswith("Reference model")}
    assert shown[VPC]["inside_network"] is True
    assert shown["https://bedrock-mantle.eu-west-1.api.aws"]["inside_network"] is False
    assert shown[VPC]["name"] == "Reference model Claude in our VPC (Amazon Bedrock)"


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        ({"region": None}, "give the AWS region, such as us-east-1"),
        ({"region": "Virginia"}, "virginia is not an AWS region name"),
        ({"key": None}, "give the API key"),
        ({"auth": "access_key", "key": None, "access_key_id": "AKID"}, "give both the access key ID"),
        ({"auth": "access_key", "key": None}, "give the access key ID and secret access key"),
        (
            {"provider": "openai", "auth": "access_key", "access_key_id": "A", "secret_access_key": "B"},
            "takes an API key",
        ),
        ({"provider": "anthropic", "base_url": None, "inside_network": True}, "Anthropic's own API is not inside"),
    ],
)
def test_bedrock_settings_are_checked_before_they_are_saved(
    harness: Harness, provider: FakeProvider, fields: dict[str, Any], said: str
) -> None:
    allow(harness)
    response = harness.client.post(REFERENCES, json=body(provider, **fields))
    assert response.status_code == 422, response.text
    assert said in response.json()["detail"]


def test_access_keys_are_write_only_and_switching_needs_new_ones(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    fields = {"key": None, "auth": "access_key", "access_key_id": ACCESS.access_key_id}
    fields |= {"secret_access_key": ACCESS.secret_access_key, "session_token": ACCESS.session_token}
    created = add(harness, provider, **fields)
    assert (created["auth"], created["key_set"]) == ("access_key", True)
    listed = harness.client.get(REFERENCES).json()
    path = f"{REFERENCES}/{created['id']}"
    kept = harness.client.put(path, json=body(provider, key=None, auth="access_key", name="Renamed"))
    assert kept.status_code == 200, kept.text
    switched = harness.client.put(path, json=body(provider, key=None))
    assert switched.status_code == 422
    assert "the saved credentials are an access key; give the API key to switch" in switched.json()["detail"]
    assert harness.client.put(path, json=body(provider)).json()["auth"] == "api_key"
    shown = json.dumps([created, listed, kept.json()])
    events = json.dumps([event.detail for event in audit(harness)])
    for secret in (ACCESS.access_key_id, ACCESS.secret_access_key, ACCESS.session_token):
        assert secret not in shown and secret not in events
    with harness.sessions() as session:
        row = session.scalars(select(ReferenceModel)).one()
        assert row.secret is not None and ACCESS.secret_access_key not in row.secret
        assert KEY in known_secrets(session, harness.settings)


def audit(harness: Harness) -> list[AuditEvent]:
    with harness.sessions() as session:
        query = select(AuditEvent).where(AuditEvent.action.like("reference_model.%")).order_by(AuditEvent.id)
        found = list(session.scalars(query))
        session.expunge_all()
        return found


def test_known_secrets_hold_every_part_of_saved_access_keys(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    fields = {"key": None, "auth": "access_key", "access_key_id": ACCESS.access_key_id}
    add(harness, provider, **fields | {"secret_access_key": ACCESS.secret_access_key})
    with harness.sessions() as session:
        found = known_secrets(session, harness.settings)
    assert ACCESS.secret_access_key in found and ACCESS.access_key_id in found


def test_test_signs_unsaved_access_keys(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    fields = {"key": None, "auth": "access_key", "access_key_id": ACCESS.access_key_id}
    fields |= {"secret_access_key": ACCESS.secret_access_key}
    checked = harness.client.post(f"{REFERENCES}/test", json=body(provider, **fields)).json()
    assert checked["ok"] is True, checked
    assert checked["message"].startswith(f"{MODEL} answered in ")
    seen = provider.requests_to("bedrock")[-1]
    assert seen.headers["authorization"].startswith(f"AWS4-HMAC-SHA256 Credential={ACCESS.access_key_id}/")
    [tested] = audit(harness)
    assert (tested.detail["region"], tested.detail["auth"]) == (REGION, "access_key")


def test_offline_and_the_allowlist_refuse_bedrock_before_anything_is_sent(
    harness: Harness, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow(harness)
    harness.client.put("/api/policies/network", json={"value": "allowlist"})
    regional = body(provider, base_url=None)
    refused = harness.client.post(REFERENCES, json=regional)
    assert refused.status_code == 403
    assert "bedrock-mantle.us-east-1.api.aws is not on it" in refused.json()["detail"]
    harness.client.put("/api/policies/allowed_hosts", json={"value": ["bedrock-mantle.us-east-1.api.aws"]})
    assert harness.client.post(REFERENCES, json=regional).status_code == 201
    harness.client.put("/api/policies/allowed_hosts", json={"value": ["bedrock-mantle.us-east-1.api.aws", "127.0.0.1"]})
    local = add(harness, provider, name="Local Bedrock")
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    listed = harness.client.get(REFERENCES).json()
    assert listed["allowed"] is False and "MINIBRAIN_OFFLINE=1" in listed["refusal"]
    tried = harness.client.post(f"{REFERENCES}/{local['id']}/test").json()
    assert tried["ok"] is False and "MINIBRAIN_OFFLINE=1" in tried["message"]
    assert provider.seen == []


def test_bedrock_scores_held_out_rows_and_costs_its_tokens_at_list_price(
    harness: Harness, provider: FakeProvider
) -> None:
    allow(harness)
    create_on_data(harness)
    fields = {"key": None, "auth": "access_key", "access_key_id": ACCESS.access_key_id}
    reference = add(harness, provider, **fields | {"secret_access_key": ACCESS.secret_access_key})
    score(harness, reference["id"])
    assert harness.worker(kinds=[JobKind.REFERENCE]).run_once()
    run = runs(harness)["runs"][0]
    assert (run["status"], run["provider"], run["provider_label"], run["score"]) == (
        "ready",
        "bedrock",
        "Amazon Bedrock",
        1.0,
    )
    cost = run["cost"]
    assert cost["requests"] == 50 and cost["prompt_tokens"] > 0 and cost["completion_tokens"] > 0
    expected = (cost["prompt_tokens"] * 4.0 + cost["completion_tokens"] * 20.0) / 1_000_000
    assert cost["total"] == pytest.approx(expected)
    assert cost["per_1m"] == pytest.approx(expected / (cost["prompt_tokens"] + cost["completion_tokens"]) * 1_000_000)
    sent = provider.requests_to("bedrock")
    assert len(sent) == 50
    assert all(f"/{REGION}/{SERVICE}/aws4_request" in item.headers["authorization"] for item in sent)
    assert all(item.path == "/bedrock/anthropic/v1/messages" for item in sent)
    assert run["inside_network"] is False


def test_rows_sent_to_an_endpoint_inside_the_network_say_so(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    create_on_data(harness)
    reference = add(harness, provider, inside_network=True)
    assert reference["inside_network"] is True
    score(harness, reference["id"])
    assert harness.worker(kinds=[JobKind.REFERENCE]).run_once()
    run = runs(harness)["runs"][0]
    assert (run["status"], run["inside_network"]) == ("ready", True)
    asked = next(event for event in all_events(harness) if event.action == "model.reference_score")
    assert asked.detail["inside_network"] is True


def all_events(harness: Harness) -> list[AuditEvent]:
    with harness.sessions() as session:
        found = list(session.scalars(select(AuditEvent).order_by(AuditEvent.id)))
        session.expunge_all()
        return found


def test_bedrock_labels_rows_as_a_teacher_inside_the_network(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    model_on_tickets(harness)
    reference = add(harness, provider, inside_network=True)
    path = "/api/models/ticket-triage/labelling"
    request = {"reference_model_id": reference["id"], "samples": 3, "rows": 4}
    estimate = harness.client.post(f"{path}/estimate", json=request).json()
    assert (estimate["provider_label"], estimate["host"], estimate["inside_network"]) == (
        "Amazon Bedrock",
        "127.0.0.1",
        True,
    )
    assert harness.client.post(path, json=request).status_code == 201
    assert harness.worker(kinds=[JobKind.LABEL]).run_once()
    run = harness.client.get(path).json()["runs"][0]
    assert (run["status"], run["labelled"], run["inside_network"]) == ("ready", 4, True)
    sent = provider.requests_to("bedrock")
    assert len(sent) == 12 and all("temperature" not in item.body for item in sent)


def test_a_route_to_bedrock_answers_in_the_openai_shape_and_logs_the_call(
    harness: Harness, provider: FakeProvider
) -> None:
    route = routed(harness, provider)
    assert route["provider"] == "bedrock" and route["inside_network"] is False
    response = call(harness, route_key(harness), temperature=0.2, max_tokens=300, stop="END")
    assert response.status_code == 200, response.text
    answer = response.json()
    assert (answer["id"], answer["object"], answer["model"]) == ("msg_fake", "chat.completion", MODEL)
    assert answer["choices"][0]["message"] == {"role": "assistant", "content": "bug"}
    assert answer["choices"][0]["finish_reason"] == "stop"
    assert answer["usage"]["completion_tokens"] == 1 and answer["usage"]["prompt_tokens"] > 0
    seen = provider.requests_to("bedrock")[-1]
    assert seen.path == "/bedrock/anthropic/v1/messages"
    assert seen.headers["authorization"] == f"Bearer {KEY}"
    assert seen.body == {
        "model": MODEL,
        "max_tokens": 300,
        "messages": [{"role": "user", "content": [{"type": "text", "text": QUESTION["content"]}]}],
        "stop_sequences": ["END"],
    }
    [log] = logs(harness)
    assert (log.status, log.upstream_route_id, log.output, log.finish_reason) == (200, route["id"], "bug", "stop")
    assert log.completion_tokens == 1 and log.prompt_tokens > 0


def test_a_stream_from_bedrock_is_relayed_as_openai_chunks(harness: Harness, provider: FakeProvider) -> None:
    routed(harness, provider)
    provider.answer = lambda _text: "a short answer"
    headers = route_key(harness)
    plain = call(harness, headers, stream=True)
    assert plain.headers["content-type"].startswith("text/event-stream")
    chunks = events_of(plain.text)
    assert all(chunk["choices"] for chunk in chunks)
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant", "content": ""}
    assert {chunk["id"] for chunk in chunks} == {"msg_fake"}
    assert "".join(chunk["choices"][0]["delta"].get("content") or "" for chunk in chunks) == "a short answer "
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    asked = call(harness, headers, stream=True, stream_options={"include_usage": True})
    usage = events_of(asked.text)[-1]
    assert usage["choices"] == [] and usage["usage"]["completion_tokens"] == 3
    sent = provider.requests_to("bedrock")[-1].body
    assert sent["stream"] is True and "stream_options" not in sent
    first, second = logs(harness)
    assert (first.output, first.completion_tokens, first.finish_reason) == ("a short answer ", 3, "stop")
    assert first.prompt_tokens > 0 and second.completion_tokens == 3


def test_tool_calls_go_to_bedrock_as_tool_use_and_come_back_as_tool_calls(
    harness: Harness, provider: FakeProvider
) -> None:
    routed(harness, provider)
    provider.tool_call = CALL
    earlier = {"id": "call_1", "type": "function", "function": {"name": "lookup_order", "arguments": '{"order":"A-9"}'}}
    messages = [
        {"role": "system", "content": "Answer from the order system."},
        {"role": "user", "content": "Where is A-9?"},
        {"role": "assistant", "content": None, "tool_calls": [earlier]},
        {"role": "tool", "tool_call_id": "call_1", "content": "Shipped."},
        {"role": "user", "content": "And A-1001?"},
    ]
    headers = route_key(harness)
    response = call(harness, headers, messages=messages, tools=[TOOL], tool_choice="auto", parallel_tool_calls=False)
    assert response.status_code == 200, response.text
    choice = response.json()["choices"][0]
    assert choice["finish_reason"] == "tool_calls"
    [made] = choice["message"]["tool_calls"]
    assert (made["id"], made["type"], made["function"]["name"]) == ("toolu_fake", "function", "lookup_order")
    assert json.loads(made["function"]["arguments"]) == CALL["input"]
    sent = provider.requests_to("bedrock")[-1].body
    assert sent["system"] == "Answer from the order system."
    assert sent["tools"] == [
        {
            "name": "lookup_order",
            "input_schema": TOOL["function"]["parameters"],
            "description": "Find an order by its number.",
        }
    ]
    assert sent["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
    assert [turn["role"] for turn in sent["messages"]] == ["user", "assistant", "user"]
    assert sent["messages"][1]["content"] == [
        {"type": "tool_use", "id": "call_1", "name": "lookup_order", "input": {"order": "A-9"}}
    ]
    assert sent["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "call_1", "content": "Shipped."},
        {"type": "text", "text": "And A-1001?"},
    ]
    streamed = events_of(call(harness, headers, messages=messages, tools=[TOOL], stream=True).text)
    calls = [
        chunk["choices"][0]["delta"]["tool_calls"][0]
        for chunk in streamed
        if "tool_calls" in chunk["choices"][0]["delta"]
    ]
    assert calls[0]["id"] == "toolu_fake" and calls[0]["function"]["name"] == "lookup_order"
    assert json.loads("".join(item["function"]["arguments"] for item in calls)) == CALL["input"]
    assert {item["index"] for item in calls} == {0}
    assert streamed[-1]["choices"][0]["finish_reason"] == "tool_calls"


def test_openai_settings_map_to_their_messages_api_equivalents() -> None:
    picture = {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}
    body = {
        "messages": [
            {"role": "developer", "content": "Be brief."},
            {"role": "user", "content": [{"type": "text", "text": "What is this?"}, picture]},
        ],
        "max_completion_tokens": 900,
        "tools": [TOOL],
        "tool_choice": {"type": "function", "function": {"name": "lookup_order"}},
        "response_format": {"type": "json_schema", "json_schema": {"name": "a", "schema": SCHEMA}},
        "reasoning_effort": "minimal",
        "temperature": 0.3,
        "n": 2,
    }
    sent = messages_body(body, MODEL)
    assert sent["system"] == "Be brief." and sent["max_tokens"] == 900
    assert sent["messages"][0]["content"][1] == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="},
    }
    assert sent["tool_choice"] == {"type": "tool", "name": "lookup_order"}
    assert sent["output_config"]["effort"] == "low"
    assert sent["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert not {"temperature", "n", "stream"} & set(sent)
    assert messages_body({"messages": [], "tools": [TOOL], "tool_choice": "required"}, MODEL)["tool_choice"] == {
        "type": "any"
    }
    assert "tool_choice" not in messages_body({"messages": [], "tool_choice": "none"}, MODEL)


def test_a_route_to_bedrock_maps_its_errors(harness: Harness, provider: FakeProvider) -> None:
    routed(harness, provider)
    headers = route_key(harness)
    provider.failures = [Failure(403, "no access"), Failure(429, "slow down", retry_after="7")]
    denied = call(harness, headers)
    assert denied.status_code == 502 and denied.json()["error"]["code"] == "upstream_key_refused"
    assert "Amazon Bedrock refused the key (403): no access" in denied.json()["error"]["message"]
    limited = call(harness, headers, stream=True)
    assert limited.status_code == 429 and limited.headers["retry-after"] == "7"
    assert KEY not in denied.text + limited.text


def test_a_route_to_bedrock_is_refused_offline(
    harness: Harness, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    routed(harness, provider)
    headers = route_key(harness)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    refused = call(harness, headers)
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "upstream_not_allowed"
    assert provider.seen == []
    assert ROUTE in refused.json()["error"]["message"]


def test_a_streamed_tool_call_without_arguments_gets_an_empty_object() -> None:
    translation = StreamTranslation(MODEL, False)
    events = [
        {"type": "message_start", "message": {"id": "msg_1", "usage": {"input_tokens": 3}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "t1", "name": "now"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": ""}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 2}},
        {"type": "message_stop"},
    ]
    lines = translation.events(f"data: {json.dumps(item)}" for item in events)
    chunks = [json.loads(line.removeprefix("data: ")) for line in lines if line.strip() != "data: [DONE]"]
    deltas = [chunk["choices"][0]["delta"] for chunk in chunks if chunk["choices"]]
    calls = [delta["tool_calls"][0] for delta in deltas if "tool_calls" in delta]
    assert json.loads("".join(call["function"].get("arguments", "") for call in calls)) == {}
