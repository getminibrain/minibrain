import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.providers.chat import ATTEMPTS, ChatRequest, Endpoint, ProviderError, with_retries
from minibrain.providers.clients import client_for
from minibrain.registry.models import AuditEvent, Job, JobKind, JobStatus, ReferenceModel, ReferenceRun
from minibrain.tasks.contracts import label_set
from tests.conftest import LABELS, Harness
from tests.fake_provider import Failure, FakeProvider, fake_provider
from tests.test_flow import SLUG, TIMING, create_model, create_on_data, deploy, finish
from tests.test_general import JUDGE, attach, chat_jsonl, create_assistant, judge
from tests.test_general import SLUG as ASSISTANT

REFERENCES = "/api/reference-models"
RUNS = f"/api/models/{SLUG}/reference-runs"
KEY = "sk-test-0123456789abcdef"
PROVIDERS = ("openai", "anthropic", "google", "openai_compatible")
SYSTEM = {"role": "system", "content": "Sort the ticket."}
QUESTION = {"role": "user", "content": "ticket about bug"}
SHOT = ({"role": "user", "content": "ticket about billing"}, {"role": "assistant", "content": "billing"})
SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "minLength": 3},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary"],
}


@pytest.fixture
def provider() -> Any:
    with fake_provider() as fake:
        yield fake


def allow(harness: Harness, value: bool = True) -> None:
    response = harness.client.put("/api/policies/reference_models", json={"value": value})
    assert response.status_code == 200, response.text


def reference_body(fake: FakeProvider, provider: str = "openai", **body: Any) -> dict[str, Any]:
    return {
        "name": f"{provider} reference",
        "provider": provider,
        "base_url": fake.url(provider),
        "model": f"{provider}-model",
        "input_price": 2.0,
        "output_price": 8.0,
        "key": KEY,
    } | body


def add_reference(harness: Harness, fake: FakeProvider, provider: str = "openai", **body: Any) -> dict[str, Any]:
    response = harness.client.post(REFERENCES, json=reference_body(fake, provider, **body))
    assert response.status_code == 201, response.text
    return response.json()


def score(harness: Harness, *ids: int, slug: str = SLUG) -> list[dict[str, Any]]:
    response = harness.client.post(f"/api/models/{slug}/reference-runs", json={"reference_model_ids": list(ids)})
    assert response.status_code == 201, response.text
    return response.json()


def run_job(harness: Harness) -> bool:
    return harness.worker(kinds=[JobKind.REFERENCE]).run_once()


def runs(harness: Harness, slug: str = SLUG) -> dict[str, Any]:
    response = harness.client.get(f"/api/models/{slug}/reference-runs")
    assert response.status_code == 200, response.text
    return response.json()


def scored_reference(harness: Harness, fake: FakeProvider, provider: str = "openai") -> dict[str, Any]:
    allow(harness)
    create_on_data(harness)
    reference = add_reference(harness, fake, provider)
    score(harness, reference["id"])
    assert run_job(harness)
    return runs(harness)["runs"][0]


def endpoint(fake: FakeProvider, provider: str, model: str = "the-model") -> Endpoint:
    return Endpoint(provider=provider, base_url=fake.url(provider), model=model, key=KEY)


def chat(fake: FakeProvider, provider: str, schema: dict[str, Any] | None = None, model: str = "the-model") -> Any:
    client = client_for(endpoint(fake, provider, model))
    try:
        return client.chat(ChatRequest(messages=(SYSTEM, *SHOT, QUESTION), max_tokens=64, schema=schema))
    finally:
        client.close()


def actions(harness: Harness, prefix: str) -> list[AuditEvent]:
    with harness.sessions() as session:
        query = select(AuditEvent).where(AuditEvent.action.like(f"{prefix}%")).order_by(AuditEvent.id)
        found = list(session.scalars(query))
        session.expunge_all()
        return found


def no_sleep(_: float) -> None:
    return


def test_openai_gets_chat_completions_with_a_strict_schema(provider: FakeProvider) -> None:
    labels = label_set(["billing", "bug"]).schema
    answer = chat(provider, "openai", labels)
    seen = provider.requests_to("openai")[-1]
    assert seen.path == "/openai/v1/chat/completions"
    assert seen.headers["authorization"] == f"Bearer {KEY}"
    assert seen.body["model"] == "the-model"
    assert seen.body["messages"] == [SYSTEM, *SHOT, QUESTION]
    assert seen.body["max_completion_tokens"] == 64 and "temperature" not in seen.body
    formatted = seen.body["response_format"]
    assert formatted["type"] == "json_schema"
    assert formatted["json_schema"] == {"name": "answer", "schema": labels, "strict": True}
    assert json.loads(answer.text) == {"label": "bug"}
    assert answer.prompt_tokens > 0 and answer.completion_tokens == 2 and not answer.truncated


def test_an_open_schema_is_sent_to_openai_without_strict(provider: FakeProvider) -> None:
    chat(provider, "openai", SCHEMA)
    assert provider.requests_to("openai")[-1].body["response_format"]["json_schema"]["strict"] is False


def test_openai_compatible_servers_get_max_tokens_and_greedy_decoding(provider: FakeProvider) -> None:
    chat(provider, "openai_compatible")
    seen = provider.requests_to("openai_compatible")[-1]
    assert seen.path == "/compatible/v1/chat/completions"
    assert (seen.body["max_tokens"], seen.body["temperature"]) == (64, 0)
    assert "max_completion_tokens" not in seen.body and "response_format" not in seen.body


def test_anthropic_gets_messages_with_the_system_prompt_apart_and_a_closed_schema(provider: FakeProvider) -> None:
    answer = chat(provider, "anthropic", SCHEMA)
    seen = provider.requests_to("anthropic")[-1]
    assert seen.path == "/anthropic/v1/messages"
    assert seen.headers["x-api-key"] == KEY and seen.headers["anthropic-version"] == "2026-10-21"
    assert "authorization" not in seen.headers
    assert seen.body["system"] == SYSTEM["content"]
    assert seen.body["messages"] == [*SHOT, QUESTION]
    assert seen.body["max_tokens"] == 64 and "temperature" not in seen.body
    sent = seen.body["output_config"]["format"]
    assert sent["type"] == "json_schema"
    assert sent["schema"]["additionalProperties"] is False
    assert "minLength" not in sent["schema"]["properties"]["summary"]
    assert SCHEMA["properties"]["summary"]["minLength"] == 3
    assert json.loads(answer.text) == {"label": "bug"}


def test_google_gets_generate_content_with_a_json_schema(provider: FakeProvider) -> None:
    answer = chat(provider, "google", SCHEMA, model="models/gemini-test")
    seen = provider.requests_to("google")[-1]
    assert seen.path == "/google/v1beta/models/gemini-test:generateContent"
    assert seen.headers["x-goog-api-key"] == KEY and "key=" not in seen.path
    assert seen.body["systemInstruction"] == {"parts": [{"text": SYSTEM["content"]}]}
    assert [turn["role"] for turn in seen.body["contents"]] == ["user", "model", "user"]
    assert seen.body["contents"][-1]["parts"] == [{"text": QUESTION["content"]}]
    config = seen.body["generationConfig"]
    assert config == {"maxOutputTokens": 64, "responseMimeType": "application/json", "responseJsonSchema": SCHEMA}
    assert answer.completion_tokens == 3


@pytest.mark.parametrize("name", PROVIDERS)
def test_free_text_is_asked_for_without_a_schema(provider: FakeProvider, name: str) -> None:
    answer = chat(provider, name)
    body = provider.requests_to(name)[-1].body
    assert not {"response_format", "output_config"} & set(body)
    assert "responseJsonSchema" not in body.get("generationConfig", {})
    assert answer.text == "bug"


def test_rate_limits_and_overloads_are_retried_after_the_wait_they_ask_for(provider: FakeProvider) -> None:
    provider.failures = [Failure(429, retry_after="2"), Failure(529, retry_after="0")]
    waits: list[float] = []
    client = client_for(endpoint(provider, "anthropic"))
    request = ChatRequest(messages=(QUESTION,), max_tokens=8)
    answer = with_retries(lambda: client.chat(request), sleep=waits.append)
    assert answer.text == "bug" and waits == [2.0, 0.0]
    assert len(provider.requests_to("anthropic")) == 3


def test_server_errors_back_off_exponentially_then_give_up(provider: FakeProvider) -> None:
    provider.always = Failure(500, retry_after=None)
    waits: list[float] = []
    client = client_for(endpoint(provider, "openai"))
    request = ChatRequest(messages=(QUESTION,), max_tokens=8)
    with pytest.raises(ProviderError) as raised:
        with_retries(lambda: client.chat(request), sleep=waits.append, jitter=lambda: 1.0)
    assert raised.value.retry and "OpenAI had a problem (500)" in str(raised.value)
    assert waits == [1.0, 2.0, 4.0, 8.0, 16.0] and len(provider.seen) == ATTEMPTS


@pytest.mark.parametrize(
    ("name", "failure", "said", "fatal"),
    [
        ("openai", Failure(401, f"Incorrect API key provided: {KEY}"), "OpenAI refused the key (401)", True),
        ("anthropic", Failure(404, "model: nope"), "Anthropic does not know this model or address (404)", True),
        ("openai", Failure(429, "You exceeded your quota", code="insufficient_quota"), "out of credit", True),
        ("google", Failure(400, "API key not valid", code="API_KEY_INVALID"), "Google refused the key (401)", True),
        ("openai_compatible", Failure(400, "bad prompt"), "OpenAI-compatible refused this request (400)", False),
    ],
)
def test_provider_errors_say_what_went_wrong(
    provider: FakeProvider, name: str, failure: Failure, said: str, fatal: bool
) -> None:
    provider.always = failure
    with pytest.raises(ProviderError) as raised:
        with_retries(lambda: chat(provider, name), sleep=no_sleep)
    assert said in str(raised.value) and KEY not in str(raised.value)
    assert (raised.value.fatal, raised.value.retry) == (fatal, False)
    assert len(provider.seen) == 1


def test_an_unreachable_provider_is_retried(provider: FakeProvider) -> None:
    client = client_for(Endpoint("openai", "http://127.0.0.1:9/v1", "m", KEY))
    with pytest.raises(ProviderError) as raised:
        with_retries(lambda: client.chat(ChatRequest(messages=(QUESTION,), max_tokens=8)), attempts=2, sleep=no_sleep)
    assert raised.value.retry and "could not reach 127.0.0.1" in str(raised.value)


def test_reference_models_are_off_by_default(harness: Harness, provider: FakeProvider) -> None:
    policy = next(item for item in harness.client.get("/api/policies").json() if item["name"] == "reference_models")
    assert (policy["value"], policy["locked"]) == (False, False)
    listed = harness.client.get(REFERENCES).json()
    assert listed["allowed"] is False and "Settings, Security, Reference models" in listed["refusal"]
    refused = harness.client.post(REFERENCES, json=reference_body(provider))
    assert refused.status_code == 403 and "off" in refused.json()["detail"]
    assert harness.client.post(f"{REFERENCES}/test", json=reference_body(provider)).json()["ok"] is False
    assert provider.seen == []


def test_scoring_is_refused_once_the_policy_is_off(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    create_on_data(harness)
    reference = add_reference(harness, provider)
    allow(harness, False)
    refused = harness.client.post(RUNS, json={"reference_model_ids": [reference["id"]]})
    assert refused.status_code == 403
    assert runs(harness)["allowed"] is False and runs(harness)["runs"] == []
    assert harness.client.get(REFERENCES).json()["models"][0]["problem"].startswith("Reference models are off")


def test_a_run_queued_before_the_policy_turned_off_is_never_sent(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    create_on_data(harness)
    score(harness, add_reference(harness, provider)["id"])
    allow(harness, False)
    assert run_job(harness) is False
    run = runs(harness)["runs"][0]
    assert run["status"] == "failed" and run["error"].startswith("Reference models are off")
    assert provider.seen == [] and actions(harness, "reference_model.send") == []
    with harness.sessions() as session:
        job = session.get(Job, run["job_id"])
        assert job is not None and job.status == JobStatus.FAILED and job.attempt == 1


def test_the_policy_is_locked_by_the_environment(
    harness: Harness, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIBRAIN_POLICY_REFERENCE_MODELS", "false")
    policy = next(item for item in harness.client.get("/api/policies").json() if item["name"] == "reference_models")
    assert (policy["value"], policy["locked"], policy["source"]) == (False, True, "environment")
    assert harness.client.put("/api/policies/reference_models", json={"value": True}).status_code == 409
    assert harness.client.get(REFERENCES).json()["refusal"] == "Reference models are off, set by configuration"
    monkeypatch.setenv("MINIBRAIN_POLICY_REFERENCE_MODELS", "true")
    assert harness.client.get(REFERENCES).json()["allowed"] is True
    add_reference(harness, provider)


def test_the_policy_is_locked_by_the_settings_file(
    harness: Harness, provider: FakeProvider, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "minibrain.yaml"
    config.write_text("policy:\n  reference_models: true\n")
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(config))
    policy = next(item for item in harness.client.get("/api/policies").json() if item["name"] == "reference_models")
    assert (policy["value"], policy["locked"], policy["source"]) == (True, True, "config file")
    assert harness.client.put("/api/policies/reference_models", json={"value": False}).status_code == 409
    add_reference(harness, provider)


def test_offline_turns_reference_models_off_whatever_the_policy(
    harness: Harness, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    allow(harness)
    add_reference(harness, provider)
    monkeypatch.setenv("MINIBRAIN_POLICY_REFERENCE_MODELS", "true")
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    policy = next(item for item in harness.client.get("/api/policies").json() if item["name"] == "reference_models")
    assert (policy["value"], policy["locked"]) == (False, True)
    listed = harness.client.get(REFERENCES).json()
    assert listed["allowed"] is False and "MINIBRAIN_OFFLINE=1" in listed["refusal"]
    assert harness.client.post(REFERENCES, json=reference_body(provider, name="Another")).status_code == 403
    network = harness.client.get("/api/system/install").json()["network"]
    shown = next(item for item in network["endpoints"] if item["name"].startswith("Reference model"))
    assert shown == {
        "name": "Reference model openai reference (OpenAI)",
        "url": provider.url("openai"),
        "allowed": False,
        "by_policy": True,
        "inside_network": False,
    }


def test_reference_destinations_follow_the_network_policy(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    add_reference(harness, provider, "anthropic")

    def shown() -> dict[str, Any]:
        network = harness.client.get("/api/system/install").json()["network"]
        return next(item for item in network["endpoints"] if item["name"].startswith("Reference model"))

    assert shown()["allowed"] is True
    harness.client.put("/api/policies/network", json={"value": "allowlist"})
    assert shown()["allowed"] is False
    problem = harness.client.get(REFERENCES).json()["models"][0]["problem"]
    assert "127.0.0.1 is not on it" in problem and "Allowed hosts" in problem
    harness.client.put("/api/policies/allowed_hosts", json={"value": ["127.0.0.1"]})
    assert shown()["allowed"] is True


def test_the_key_is_write_only_and_encrypted(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    created = add_reference(harness, provider)
    assert created["key_set"] is True and created["problem"] is None
    assert created["provider_label"] == "OpenAI" and created["base_url"] == provider.url("openai")
    listed = harness.client.get(REFERENCES).json()
    changed = harness.client.put(
        f"{REFERENCES}/{created['id']}", json=reference_body(provider, key=None, name="Renamed")
    )
    assert changed.status_code == 200 and changed.json()["key_set"] is True
    for shown in (created, listed, changed.json()):
        assert KEY not in json.dumps(shown)
    with harness.sessions() as session:
        row = session.get(ReferenceModel, created["id"])
        assert row is not None and row.secret is not None and KEY not in row.secret
    events = actions(harness, "reference_model.")
    assert [event.action for event in events] == ["reference_model.create", "reference_model.update"]
    assert events[1].detail["changed"] == ["name"] and events[1].detail["key"] == "kept"
    assert all(KEY not in json.dumps(event.detail) for event in events)


def test_a_new_address_needs_the_key_again(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    created = add_reference(harness, provider)
    moved = reference_body(provider, key=None, base_url="https://llm.example.com/v1")
    refused = harness.client.put(f"{REFERENCES}/{created['id']}", json=moved)
    assert refused.status_code == 422 and "the saved key goes only to" in refused.json()["detail"]
    given = harness.client.put(f"{REFERENCES}/{created['id']}", json=moved | {"key": "sk-new"})
    assert given.status_code == 200
    assert actions(harness, "reference_model.update")[-1].detail["key"] == "replaced"


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"name": " "}, "give the reference model a name"),
        ({"model": "gpt 5"}, "model ID"),
        ({"provider": "openai_compatible", "base_url": ""}, "needs its base URL"),
        ({"base_url": "ftp://host"}, "starts with https://"),
        ({"base_url": "https://user:pass@host/v1"}, "user name or password"),
        ({"input_price": -1}, "zero or more"),
        ({"key": ""}, "give the API key"),
    ],
)
def test_reference_models_are_checked_before_they_are_saved(
    harness: Harness, provider: FakeProvider, change: dict[str, Any], said: str
) -> None:
    allow(harness)
    response = harness.client.post(REFERENCES, json=reference_body(provider, **change))
    assert response.status_code == 422 and said in response.json()["detail"]


def test_the_provider_s_own_address_is_the_default(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    created = add_reference(harness, provider, "anthropic", base_url=None)
    assert created["base_url"] == "https://api.anthropic.com/v1"
    taken = harness.client.post(REFERENCES, json=reference_body(provider, "anthropic"))
    assert taken.status_code == 409


def test_admins_manage_reference_models_and_builders_pick_them(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    create_on_data(harness)
    reference = add_reference(harness, provider)
    builder, viewer = harness.person(Role.BUILDER), harness.person(Role.VIEWER)
    assert builder.get(REFERENCES).status_code == 200
    assert builder.post(REFERENCES, json=reference_body(provider, name="Mine")).status_code == 403
    assert builder.delete(f"{REFERENCES}/{reference['id']}").status_code == 403
    assert viewer.get(REFERENCES).status_code == 403
    assert viewer.post(RUNS, json={"reference_model_ids": [reference["id"]]}).status_code == 403
    assert builder.post(RUNS, json={"reference_model_ids": [reference["id"]]}).status_code == 201
    assert viewer.get(RUNS).json()["runs"][0]["requested_by"] == "builder@example.com"


def test_test_reaches_the_provider_and_is_audited(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    draft = harness.client.post(f"{REFERENCES}/test", json=reference_body(provider, "google"))
    assert draft.json()["ok"] is True and "google-model answered" in draft.json()["message"]
    created = add_reference(harness, provider, "google")
    provider.always = Failure(401, "API key not valid", code="API_KEY_INVALID")
    saved = harness.client.post(f"{REFERENCES}/{created['id']}/test").json()
    assert saved["ok"] is False and "Google refused the key" in saved["message"]
    with_saved = harness.client.post(
        f"{REFERENCES}/test", json=reference_body(provider, "google", key=None, id=created["id"])
    )
    assert with_saved.json()["ok"] is False
    elsewhere = reference_body(provider, "google", key=None, id=created["id"], base_url="https://elsewhere.example")
    assert "the saved key goes only to" in harness.client.post(f"{REFERENCES}/test", json=elsewhere).json()["message"]
    tests = actions(harness, "reference_model.test")
    assert [event.detail["ok"] for event in tests] == [True, False, False, False]
    assert [event.detail["saved_key"] for event in tests] == [False, True, True, True]


def test_reference_scores_sit_beside_the_versions(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    create_on_data(harness)
    finish(harness, "eval", accuracy=0.5)
    deploy(harness, 0)
    reference = add_reference(harness, provider)
    plan = runs(harness)["plan"]
    assert plan == {
        "baseline": 0,
        "dataset_version_number": 1,
        "test_rows": 20,
        "held_out_rows": 30,
        "rows": 50,
        "examples": 4,
    }
    queued = score(harness, reference["id"])
    assert queued[0]["status"] == "scoring" and queued[0]["rows"] == 50
    assert score(harness, reference["id"])[0]["id"] == queued[0]["id"]
    assert run_job(harness)
    run = runs(harness)["runs"][0]
    assert (run["status"], run["baseline"], run["main_metric"], run["score"]) == ("ready", 0, "label_accuracy", 1.0)
    assert run["held_out"]["examples"] == 30 and run["golden"]["examples"] == 20 and run["failed_rows"] == 0
    cost = run["cost"]
    assert (cost["source"], cost["currency"], cost["requests"]) == ("list_price", "USD", 50)
    expected = (cost["prompt_tokens"] * 2.0 + cost["completion_tokens"] * 8.0) / 1_000_000
    assert cost["total"] == pytest.approx(expected)
    assert cost["per_1m"] == pytest.approx(expected / (cost["prompt_tokens"] + cost["completion_tokens"]) * 1_000_000)
    assert run["latency_p50_ms"] is not None
    sent = provider.requests_to("openai")
    assert len(sent) == 50
    first = sent[0].body
    with harness.sessions() as session:
        instructions = session.scalars(select(ReferenceRun)).one().instructions
    assert first["messages"][0] == {"role": "system", "content": instructions}
    assert len(first["messages"]) == 1 + 2 * 4 + 1
    enum = first["response_format"]["json_schema"]["schema"]["properties"]["label"]["enum"]
    assert sorted(enum) == sorted(LABELS)
    assert first["max_completion_tokens"] == 4096
    listed = harness.client.get(f"/api/models/{SLUG}/versions").json()
    assert [item["number"] for item in listed] == [0]
    model = harness.client.get(f"/api/models/{SLUG}").json()
    assert model["current_version"] == 0


def test_every_run_is_audited(harness: Harness, provider: FakeProvider) -> None:
    run = scored_reference(harness, provider)
    asked = actions(harness, "model.reference_score")
    assert len(asked) == 1
    event = asked[0]
    assert (event.actor, event.target) == ("admin@example.com", SLUG)
    assert event.detail["reference"] == "openai reference" and event.detail["rows"] == 50
    assert event.detail["address"] == provider.url("openai") and event.detail["job"] == run["job_id"]
    sends = actions(harness, "reference_model.send")
    assert len(sends) == 1
    assert (sends[0].actor, sends[0].detail["job"], sends[0].detail["attempt"]) == ("system", run["job_id"], 1)
    activity = harness.client.get(f"/api/models/{SLUG}/activity").json()["events"]
    assert any(item["text"] == "sent 50 rows to openai reference to compare with v0" for item in activity)


def test_no_key_prompt_or_answer_reaches_the_job_s_record(harness: Harness, provider: FakeProvider) -> None:
    run = scored_reference(harness, provider)
    with harness.sessions() as session:
        job = session.get(Job, run["job_id"])
        assert job is not None
        assert KEY not in json.dumps(job.params) and KEY not in json.dumps(job.result)
    events = harness.client.get(f"/api/jobs/{run['job_id']}/events").text
    assert KEY not in events and "ticket 1 about" not in events


@pytest.mark.parametrize("name", PROVIDERS)
def test_each_provider_scores_the_held_out_rows(harness: Harness, provider: FakeProvider, name: str) -> None:
    run = scored_reference(harness, provider, name)
    assert (run["status"], run["score"], run["provider"]) == ("ready", 1.0, name)
    assert len(provider.requests_to(name)) == 50


def test_rows_the_provider_refuses_count_as_wrong(harness: Harness, provider: FakeProvider) -> None:
    provider.failures = [Failure(400, "this prompt is not allowed")] * 2
    run = scored_reference(harness, provider)
    assert run["status"] == "ready" and run["failed_rows"] == 2
    assert run["cost"]["requests"] == 48


def test_too_many_refused_rows_fail_the_run(harness: Harness, provider: FakeProvider) -> None:
    provider.always = Failure(400, "unsupported parameter")
    allow(harness)
    create_on_data(harness)
    score(harness, add_reference(harness, provider)["id"])
    assert run_job(harness)
    run = runs(harness)["runs"][0]
    assert run["status"] == "failed" and "rows failed, more than 5" in run["error"]
    assert "unsupported parameter" in run["error"]


def test_a_refused_key_fails_the_run_once_with_the_reason(harness: Harness, provider: FakeProvider) -> None:
    provider.always = Failure(401, f"Incorrect API key provided: {KEY}")
    allow(harness)
    create_on_data(harness)
    score(harness, add_reference(harness, provider)["id"])
    assert run_job(harness)
    run = runs(harness)["runs"][0]
    assert run["status"] == "failed" and "OpenAI refused the key (401)" in run["error"] and KEY not in run["error"]
    with harness.sessions() as session:
        job = session.get(Job, run["job_id"])
        assert job is not None and job.status == JobStatus.FAILED and job.attempt == 1
    assert len(provider.seen) <= 4


def test_a_reference_changed_after_queueing_is_not_sent(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    create_on_data(harness)
    reference = add_reference(harness, provider)
    score(harness, reference["id"])
    moved = reference_body(provider, "openai_compatible", key="sk-other")
    assert harness.client.put(f"{REFERENCES}/{reference['id']}", json=moved).status_code == 200
    assert run_job(harness) is False
    run = runs(harness)["runs"][0]
    assert run["status"] == "failed" and "changed after this run was queued" in run["error"]
    assert provider.seen == []


def test_retrying_a_failed_run_sends_it_again(harness: Harness, provider: FakeProvider) -> None:
    provider.always = Failure(401, "nope")
    allow(harness)
    create_on_data(harness)
    score(harness, add_reference(harness, provider)["id"])
    run_job(harness)
    failed = runs(harness)["runs"][0]
    provider.always = None
    retried = harness.client.post(f"/api/jobs/{failed['job_id']}/retry")
    assert retried.status_code == 201, retried.text
    assert runs(harness)["runs"][0]["status"] == "scoring"
    assert run_job(harness)
    again = runs(harness)["runs"][0]
    assert (again["status"], again["score"], again["error"]) == ("ready", 1.0, None)
    assert again["job_id"] == retried.json()["id"]


def test_rescoring_regrades_reference_answers_without_calling_the_provider(
    harness: Harness, provider: FakeProvider
) -> None:
    scored_reference(harness, provider)
    calls = len(provider.seen)
    harness.client.put(f"/api/models/{SLUG}/graders", json={"graders": [{"name": "exact_match"}]})
    assert harness.client.post(f"/api/models/{SLUG}/rescore").status_code == 200
    run = runs(harness)["runs"][0]
    assert (run["status"], run["main_metric"], run["score"]) == ("ready", "exact_match", 1.0)
    assert len(provider.seen) == calls


def test_the_judge_scores_reference_answers_on_free_text(harness: Harness, provider: FakeProvider) -> None:
    harness.client.put("/api/settings/judge", json={"model": JUDGE})
    allow(harness)
    create_assistant(harness)
    attach(harness, ASSISTANT, "support.jsonl", chat_jsonl())
    assert harness.client.post(f"/api/models/{ASSISTANT}/versions", json={"kind": "prompt"}).status_code == 201
    reference = add_reference(harness, provider, "anthropic")
    plan = runs(harness, ASSISTANT)["plan"]
    assert plan["baseline"] == 1
    score(harness, reference["id"], slug=ASSISTANT)
    assert run_job(harness)
    assert runs(harness, ASSISTANT)["runs"][0]["status"] == "judging"
    verdict = judge(harness, 0.5, "Half right.")
    assert verdict["params"]["reference_run"] == runs(harness, ASSISTANT)["runs"][0]["id"]
    assert "output_config" not in provider.requests_to("anthropic")[0].body
    run = runs(harness, ASSISTANT)["runs"][0]
    assert (run["status"], run["main_metric"], run["score"]) == ("ready", "judge", 0.5)
    versions = harness.client.get(f"/api/models/{ASSISTANT}/versions").json()
    assert [item["number"] for item in versions] == [1, 0]


def test_a_model_without_held_out_rows_cannot_be_compared(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    create_model(harness)
    reference = add_reference(harness, provider)
    found = runs(harness)
    assert found["plan"] is None and "no held-out rows yet" in found["plan_refusal"]
    refused = harness.client.post(RUNS, json={"reference_model_ids": [reference["id"]]})
    assert refused.status_code == 409


def test_runs_are_removed_alone_and_outlive_their_reference_model(harness: Harness, provider: FakeProvider) -> None:
    run = scored_reference(harness, provider)
    second = add_reference(harness, provider, "google")
    score(harness, second["id"])
    assert run_job(harness)
    assert harness.client.delete(f"{REFERENCES}/{run['reference_model_id']}").status_code == 204
    kept = {item["name"]: item for item in runs(harness)["runs"]}
    assert kept["openai reference"]["reference_model_id"] is None and kept["openai reference"]["score"] == 1.0
    assert harness.client.delete(f"{RUNS}/{kept['google reference']['id']}").status_code == 204
    assert [item["name"] for item in runs(harness)["runs"]] == ["openai reference"]
    assert harness.client.delete(f"{RUNS}/999").status_code == 404
    removed = actions(harness, "model.reference_remove")
    assert len(removed) == 1 and removed[0].detail["reference"] == "google reference"
    assert actions(harness, "reference_model.delete")[0].detail["runs"] == 1


def test_a_run_being_scored_cannot_be_removed(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    create_on_data(harness)
    queued = score(harness, add_reference(harness, provider)["id"])[0]
    refused = harness.client.delete(f"{RUNS}/{queued['id']}")
    assert refused.status_code == 409 and "still being scored" in refused.json()["detail"]


def test_deleting_the_model_deletes_its_reference_scores(harness: Harness, provider: FakeProvider) -> None:
    scored_reference(harness, provider)
    deleted = harness.client.delete(f"/api/models/{SLUG}", params={"cancel_jobs": True})
    assert deleted.status_code == 202, deleted.text
    harness.settle()
    with harness.sessions() as session:
        assert session.scalars(select(ReferenceRun)).all() == []
        assert len(session.scalars(select(ReferenceModel)).all()) == 1


def test_the_eval_timing_of_versions_is_untouched(harness: Harness, provider: FakeProvider) -> None:
    scored_reference(harness, provider)
    finish(harness, "eval", accuracy=0.5)
    v0 = harness.client.get(f"/api/models/{SLUG}/versions").json()[0]
    assert v0["latency_p50_ms"] == TIMING["latency"]["p50_ms"] and v0["score"] == 0.5
