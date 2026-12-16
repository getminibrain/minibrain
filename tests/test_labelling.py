import itertools
import json
import threading
from typing import Any

import duckdb
import pytest
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.data.feedback import training_rows
from minibrain.labelling import runs
from minibrain.labelling.job import Pace
from minibrain.labelling.queries import unanswered_sql
from minibrain.registry.models import AuditEvent, Feedback, JobKind, LabellingRun, Model
from tests.conftest import LABELS, Harness
from tests.fake_provider import Failure, FakeProvider, guessed
from tests.test_reference_models import KEY, add_reference, allow

NAME = "Ticket triage"
SLUG = "ticket-triage"
LABELLING = f"/api/models/{SLUG}/labelling"
ANSWERED = 120
BLANK = 12
UNSURE = 3


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runs, "PER_MINUTE", 60_000)


def tickets() -> bytes:
    lines = ["text,category"]
    lines += [f"ticket {index} about {LABELS[index % 4]},{LABELS[index % 4]}" for index in range(ANSWERED)]
    lines += [f"open ticket {index} about {LABELS[index % 4]}," for index in range(BLANK - UNSURE)]
    lines += [f"unsure ticket {index}," for index in range(UNSURE)]
    lines += ["open ticket 0 about billing,"]
    return ("\n".join(lines) + "\n").encode()


def model_on_tickets(harness: Harness) -> None:
    files = {"file": ("tickets.csv", tickets(), "text/csv")}
    source = harness.client.post("/api/sources", files=files).json()
    dataset = harness.client.post("/api/datasets", json={"name": NAME, "source_id": source["id"]})
    assert dataset.status_code == 201, dataset.text
    created = harness.client.post("/api/models", json={"name": NAME, "preset": "classify", "dataset": SLUG})
    assert created.status_code == 201, created.text


def wavering(fake: FakeProvider) -> None:
    turns = itertools.cycle(["bug", "billing", "bug", "account", "account", "feature"])
    lock = threading.Lock()

    def answer(text: str) -> str:
        if "unsure" not in text:
            return guessed(text)
        with lock:
            return next(turns)

    fake.answer = answer


def prepared(harness: Harness, fake: FakeProvider) -> dict[str, Any]:
    allow(harness)
    model_on_tickets(harness)
    return add_reference(harness, fake)


def start(harness: Harness, reference: dict[str, Any], samples: int = 3, **body: Any) -> Any:
    return harness.client.post(LABELLING, json={"reference_model_id": reference["id"], "samples": samples} | body)


def run_job(harness: Harness) -> bool:
    return harness.worker(kinds=[JobKind.LABEL]).run_once()


def labelling(harness: Harness) -> dict[str, Any]:
    response = harness.client.get(LABELLING)
    assert response.status_code == 200, response.text
    return response.json()


def actions(harness: Harness, action: str) -> list[AuditEvent]:
    with harness.sessions() as session:
        found = list(session.scalars(select(AuditEvent).where(AuditEvent.action == action).order_by(AuditEvent.id)))
        session.expunge_all()
        return found


def test_the_plan_counts_rows_without_answers(harness: Harness, provider: FakeProvider) -> None:
    prepared(harness, provider)
    found = labelling(harness)
    assert found["allowed"] is True
    assert found["plan"] == {
        "dataset": NAME,
        "unanswered": BLANK,
        "waiting": 0,
        "ready": BLANK,
        "most_rows": 2000,
        "samples": [1, 3],
        "output": "labels",
        "corrections": 0,
    }
    assert found["runs"] == []


def test_the_estimate_is_at_list_price_and_sends_nothing(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    body = {"reference_model_id": reference["id"], "samples": 3}
    estimate = harness.client.post(f"{LABELLING}/estimate", json=body).json()
    assert (estimate["rows"], estimate["samples"], estimate["requests"]) == (BLANK, 3, BLANK * 3)
    assert (estimate["provider_label"], estimate["host"], estimate["currency"]) == ("OpenAI", "127.0.0.1", "USD")
    expected = (estimate["prompt_tokens"] * 2.0 + estimate["completion_tokens"] * 8.0) / 1_000_000
    assert estimate["total"] == pytest.approx(expected)
    assert estimate["prompt_tokens"] > BLANK * 3 * 20
    one = harness.client.post(f"{LABELLING}/estimate", json=body | {"samples": 1, "rows": 4}).json()
    assert (one["rows"], one["requests"]) == (4, 4)
    assert harness.client.post(f"{LABELLING}/estimate", json=body | {"samples": 2}).status_code == 422
    assert harness.client.post(f"{LABELLING}/estimate", json=body | {"rows": 0}).status_code == 422
    assert provider.seen == []


def test_the_estimate_warns_when_the_providers_terms_forbid_training_on_its_answers(
    harness: Harness, provider: FakeProvider
) -> None:
    closed = prepared(harness, provider)
    open_weight = add_reference(harness, provider, "openai_compatible")
    warned = harness.client.post(f"{LABELLING}/estimate", json={"reference_model_id": closed["id"]}).json()
    assert warned["terms_warning"].startswith("OpenAI's terms forbid using its outputs to train other models")
    assert "gpt-oss-120b" in warned["terms_warning"]
    plain = harness.client.post(f"{LABELLING}/estimate", json={"reference_model_id": open_weight["id"]}).json()
    assert plain["terms_warning"] is None


def test_labelled_rows_wait_for_review_with_uncertain_rows_first(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    wavering(provider)
    queued = start(harness, reference)
    assert queued.status_code == 201, queued.text
    run = queued.json()
    assert (run["status"], run["rows"], run["samples"], run["estimate"] > 0) == ("labelling", BLANK, 3, True)
    assert start(harness, reference).status_code == 409
    assert run_job(harness)
    sent = provider.requests_to("openai")
    assert len(sent) == BLANK * 3
    assert all(item.body["temperature"] == 1.0 for item in sent)
    assert all(item.headers["authorization"] == f"Bearer {KEY}" for item in sent)
    labels = sent[0].body["response_format"]["json_schema"]["schema"]["properties"]["label"]["enum"]
    assert sorted(labels) == sorted(LABELS)
    assert sent[0].body["messages"][0]["role"] == "system"
    done = labelling(harness)
    finished = done["runs"][0]
    assert (finished["status"], finished["labelled"], finished["uncertain"], finished["failed"]) == (
        "ready",
        BLANK,
        UNSURE,
        0,
    )
    assert finished["cost"]["total"] > 0
    recent = harness.client.get("/api/labelling-runs").json()
    assert [(item["id"], item["model"], item["model_name"]) for item in recent] == [(run["id"], SLUG, NAME)]
    assert (done["plan"]["waiting"], done["plan"]["ready"]) == (BLANK, 0)
    queue = harness.client.get("/api/feedback", params={"model": SLUG}).json()
    assert queue["total"] == BLANK
    items = queue["items"]
    assert [item["signal"] for item in items[:UNSURE]] == ["conflict"] * UNSURE
    assert all(item["signal"] == "none" for item in items[UNSURE:])
    assert all(item["input"].startswith("unsure") for item in items[:UNSURE])
    assert [item["agreement"] for item in items[:UNSURE]] == sorted(item["agreement"] for item in items[:UNSURE])
    assert all(item["agreement"] < 1 for item in items[:UNSURE])
    sure = items[UNSURE]
    assert (sure["origin"], sure["rating"], sure["status"], sure["sent_by"]) == (
        "labelling",
        "up",
        "pending",
        "openai reference",
    )
    assert (sure["output"], sure["correction"]) == (None, sure["suggestion"])
    assert sure["suggestion"] in LABELS
    assert sure["comment"] == "Asked 3 times; every answer matched."
    assert "Other answers" in items[0]["comment"]
    assert start(harness, reference).status_code == 409


def test_each_run_is_audited_without_rows_or_the_key(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    start(harness, reference, samples=1)
    assert run_job(harness)
    [asked] = actions(harness, "model.label")
    assert asked.target == SLUG
    assert (asked.detail["reference"], asked.detail["rows"], asked.detail["samples"]) == ("openai reference", BLANK, 1)
    assert asked.detail["address"] == provider.url("openai")
    [sent] = actions(harness, "reference_model.send")
    assert (sent.detail["purpose"], sent.detail["rows"]) == ("label", BLANK)
    text = json.dumps([asked.detail, sent.detail])
    assert KEY not in text
    assert "open ticket" not in text
    activity = harness.client.get(f"/api/models/{SLUG}/activity").json()
    said = json.dumps(activity)
    assert "for labelling" in said


def test_one_sample_rows_are_not_marked_uncertain(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    start(harness, reference, samples=1, rows=5)
    assert run_job(harness)
    sent = provider.requests_to("openai")
    assert len(sent) == 5
    assert all("temperature" not in item.body for item in sent)
    items = harness.client.get("/api/feedback", params={"model": SLUG}).json()["items"]
    assert len(items) == 5
    assert all(item["agreement"] == 1.0 and item["comment"] is None for item in items)
    assert labelling(harness)["plan"]["ready"] == BLANK - 5


def test_labelling_is_refused_when_the_policy_is_off_or_offline(
    harness: Harness, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    reference = prepared(harness, provider)
    allow(harness, False)
    off = start(harness, reference)
    assert off.status_code == 403
    assert "Reference models are off" in off.json()["detail"]
    assert labelling(harness)["allowed"] is False
    allow(harness)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    assert start(harness, reference).status_code == 403
    body = {"reference_model_id": reference["id"], "samples": 1}
    assert harness.client.post(f"{LABELLING}/estimate", json=body).status_code == 403
    assert provider.seen == []


def test_a_run_queued_before_the_policy_turned_off_is_never_sent(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    start(harness, reference)
    allow(harness, False)
    assert run_job(harness) is False
    run = labelling(harness)["runs"][0]
    assert run["status"] == "failed"
    assert "Reference models are off" in run["error"]
    assert provider.seen == []


def test_rate_limits_are_retried_and_a_refused_key_fails_the_run(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    provider.failures = [Failure(429, retry_after="0"), Failure(500, retry_after="0")]
    start(harness, reference, samples=1, rows=3)
    assert run_job(harness)
    assert labelling(harness)["runs"][0]["labelled"] == 3
    assert len(provider.seen) == 5
    provider.always = Failure(401, "invalid key")
    start(harness, reference, samples=1, rows=3)
    run_job(harness)
    failed = labelling(harness)["runs"][0]
    assert failed["status"] == "failed"
    assert "OpenAI refused the key (401)" in failed["error"]
    assert KEY not in failed["error"]


def test_accepted_labels_join_the_training_rows(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    start(harness, reference, samples=1, rows=2)
    assert run_job(harness)
    first, second = harness.client.get("/api/feedback", params={"model": SLUG}).json()["items"]
    review = f"/api/feedback/{first['id']}/review"
    assert harness.client.post(review, json={"decision": "accept"}).status_code == 200
    fixed = f"/api/feedback/{second['id']}/review"
    assert harness.client.post(fixed, json={"decision": "accept", "label": "feature"}).status_code == 200
    with harness.sessions() as session:
        model = session.scalars(select(Model).where(Model.slug == SLUG)).one()
        rows = {row.example.input: row.example.expected for row in training_rows(session, model)}
    assert rows == {first["input"]: first["suggestion"], second["input"]: "feature"}


def test_only_builders_label_and_viewers_read_nothing(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    viewer = harness.person(Role.VIEWER)
    assert viewer.get(LABELLING).status_code == 403
    builder = harness.person(Role.BUILDER)
    response = builder.post(LABELLING, json={"reference_model_id": reference["id"], "samples": 1, "rows": 1})
    assert response.status_code == 201, response.text
    with harness.sessions() as session:
        assert session.scalars(select(LabellingRun)).one().requested_by == "builder@example.com"


def test_a_chat_dataset_has_nothing_to_label(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    add_reference(harness, provider)
    lines = [json.dumps({"messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]})]
    files = {"file": ("chats.jsonl", ("\n".join(lines * 30) + "\n").encode(), "application/x-ndjson")}
    source = harness.client.post("/api/sources", files=files).json()
    harness.client.post("/api/datasets", json={"name": NAME, "source_id": source["id"]})
    harness.client.post("/api/models", json={"name": NAME, "preset": "general", "dataset": SLUG})
    found = labelling(harness)
    assert found["plan"] is None
    assert "messages column" in found["plan_refusal"]


def test_the_pace_spaces_requests_out() -> None:
    moments = iter([0.0, 0.0, 0.0, 10.0])
    waits: list[float] = []
    pace = Pace(120, clock=lambda: next(moments), sleep=waits.append)
    for _ in range(4):
        pace.wait()
    assert waits == [0.5, 1.0]


def test_feedback_from_people_keeps_its_place_beside_labelled_rows(harness: Harness, provider: FakeProvider) -> None:
    reference = prepared(harness, provider)
    start(harness, reference, samples=1, rows=1)
    assert run_job(harness)
    with harness.sessions() as session:
        item = session.scalars(select(Feedback)).one()
        assert (item.priority, item.agreement) == (1, 1.0)


def test_corrections_go_to_the_teacher_as_examples_and_test_examples_never_do(
    harness: Harness, provider: FakeProvider
) -> None:
    reference = prepared(harness, provider)
    start(harness, reference, samples=1, rows=3)
    assert run_job(harness)
    kept, fixed, dropped = harness.client.get("/api/feedback", params={"model": SLUG}).json()["items"]
    wrong = next(label for label in LABELS if label != fixed["suggestion"])
    assert harness.client.post(f"/api/feedback/{kept['id']}/review", json={"decision": "accept"}).status_code == 200
    review = {"decision": "accept", "label": wrong}
    assert harness.client.post(f"/api/feedback/{fixed['id']}/review", json=review).status_code == 200
    assert harness.client.post(f"/api/feedback/{dropped['id']}/review", json={"decision": "reject"}).status_code == 200
    example = {"messages": [{"role": "user", "content": "secret test ticket"}], "expected": "bug", "output": "billing"}
    assert harness.client.post(f"/api/models/{SLUG}/test-examples", json=example).status_code == 201
    rated = [
        {"rating": "down", "input": "the app closes at start", "output": "billing", "correction": "bug"},
        {"rating": "up", "input": "please refund me", "output": "billing"},
    ]
    for body in rated:
        made = harness.client.post(f"/api/models/{SLUG}/feedback", json=body)
        assert made.status_code == 201, made.text
        assert harness.client.post(f"/api/feedback/{made.json()['id']}/review", json={"decision": "accept"}).is_success
    assert labelling(harness)["plan"]["corrections"] == 2
    provider.seen.clear()
    assert start(harness, reference, samples=1, rows=2).status_code == 201
    assert run_job(harness)
    sent = provider.requests_to("openai")
    assert len(sent) == 2
    for request in sent:
        messages = request.body["messages"]
        assert messages[-5:-1] == [
            {"role": "user", "content": fixed["input"]},
            {"role": "assistant", "content": wrong},
            {"role": "user", "content": "the app closes at start"},
            {"role": "assistant", "content": "bug"},
        ]
        said = json.dumps(messages)
        assert all(text not in said for text in (kept["input"], "secret test ticket", "please refund me"))
    [asked] = actions(harness, "model.label")[-1:]
    assert asked.detail["corrections"] == 2


def test_the_rows_query_survives_a_trailing_semicolon_or_comment() -> None:
    connection = duckdb.connect()
    for tail in (";", " -- the open ones"):
        sql = f"SELECT 'open ticket' AS input, NULL AS label{tail}"
        assert connection.execute(unanswered_sql(sql)).fetchall() == [("open ticket",)]


def test_nested_inputs_are_labelled_as_the_json_the_model_trains_on(harness: Harness, provider: FakeProvider) -> None:
    allow(harness)
    rows = [{"ticket": {"subject": f"about {LABELS[index % 4]}", "id": index}, "category": None} for index in range(4)]
    answered = [LABELS[index % 4] for index in range(40)]
    rows += [
        {"ticket": {"subject": f"about {label}", "id": 10 + n}, "category": label} for n, label in enumerate(answered)
    ]
    body = ("\n".join(json.dumps(row) for row in rows) + "\n").encode()
    source = harness.client.post("/api/sources", files={"file": ("nested.jsonl", body, "application/json")}).json()
    mapping = {"inputs": ["ticket"], "answers": ["category"]}
    made = harness.client.post("/api/datasets", json={"name": NAME, "source_id": source["id"], "mapping": mapping})
    assert made.status_code == 201, made.text
    created = harness.client.post("/api/models", json={"name": NAME, "preset": "classify", "dataset": SLUG})
    assert created.status_code == 201, created.text
    reference = add_reference(harness, provider)
    assert start(harness, reference, samples=1).status_code == 201
    assert run_job(harness)
    inputs = {item["input"] for item in harness.client.get("/api/feedback", params={"model": SLUG}).json()["items"]}
    assert len(inputs) == 4 and all(json.loads(text)["subject"].startswith("about ") for text in inputs)
