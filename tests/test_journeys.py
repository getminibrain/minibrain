import json
import threading
import time
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from minibrain import worker as worker_module
from minibrain.auth.roles import Role
from minibrain.notifications.pressure import MainPressure
from minibrain.registry.models import JobKind
from minibrain.tasks.sources import Source, with_sources
from tests.conftest import LABELS, Harness, tickets_csv
from tests.fake_documents import pdf_bytes
from tests.fake_embedder import FakeEmbedder, fake_embedder
from tests.test_extract import answer_all
from tests.test_feedback import played, review
from tests.test_flow import SLUG, add_key, create_with_dataset, finish
from tests.test_index_files import LEAVE_PAGES
from tests.test_job_waits import line_of, wait_of
from tests.test_notifications import of_kind, serve_current, sync
from tests.test_own_rag import SLUG as HANDBOOK
from tests.test_own_rag import TOPICS, answer_eval, create_handbook, expected_answers, layout, splits_of
from tests.test_retrieval import create_answerer
from tests.test_retrieval import sync as sync_index
from tests.test_schema_changes import tickets, upload
from tests.test_worker import FAKE, train_job

TRAINER = "bea@example.com"
RETURNS = "returns"
GOLDEN_EXAMPLES = 20
HELD_OUT_ROWS = 30
CHARGED_TWICE = "I was charged twice for one order"
EXPENSES = "# Expenses\n\nClaim travel expenses within 30 days in the finance portal. Keep every receipt."


@pytest.fixture
def embedder() -> Iterator[FakeEmbedder]:
    with fake_embedder() as found:
        yield found


def model_page(client: TestClient, slug: str = SLUG) -> dict[str, Any]:
    found = client.get(f"/api/models/{slug}/overview")
    assert found.status_code == 200, found.text
    return found.json()


def versions(client: TestClient, slug: str = SLUG) -> dict[int, dict[str, Any]]:
    found = client.get(f"/api/models/{slug}/versions")
    assert found.status_code == 200, found.text
    return {item["number"]: item for item in found.json()}


def train(client: TestClient, slug: str = SLUG) -> dict[str, Any]:
    started = client.post(f"/api/models/{slug}/versions", json={"kind": "lora", "max_rows": 100})
    assert started.status_code == 201, started.text
    return started.json()


def promote(client: TestClient, number: int, slug: str = SLUG) -> Any:
    return client.post(f"/api/models/{slug}/versions/{number}/promote")


def key_for(client: TestClient, name: str, *slugs: str) -> dict[str, str]:
    body = {"name": name, "models": [{"kind": "custom", "key": slug} for slug in slugs]}
    made = client.post("/api/keys", json=body)
    assert made.status_code == 201, made.text
    return {"Authorization": f"Bearer {made.json()['secret']}"}


def wait_until_running(harness: Harness) -> None:
    deadline = time.monotonic() + 30
    while train_job(harness)["status"] != "running":
        assert time.monotonic() < deadline, "the training run never started"
        time.sleep(0.1)


def ask(harness: Harness, headers: dict[str, str], model: str, text: str) -> Any:
    body = {"model": model, "messages": [{"role": "user", "content": text}]}
    return harness.client.post("/v1/chat/completions", headers=headers, json=body)


@pytest.mark.both_stores
def test_core_journey_from_a_csv_to_a_live_model_that_learns_from_feedback(
    harness: Harness, pressure: MainPressure
) -> None:
    bea = harness.person(Role.BUILDER, TRAINER)

    uploaded = bea.post("/api/sources", files={"file": ("tickets.csv", tickets_csv(), "text/csv")})
    assert uploaded.status_code == 201, uploaded.text
    source = uploaded.json()
    assert (source["name"], source["rows"]) == ("tickets.csv", 200)

    mapping = {"inputs": ["text"], "answers": ["category"]}
    made = bea.post("/api/datasets", json={"name": "Support tickets", "source_id": source["id"], "mapping": mapping})
    assert made.status_code == 201, made.text
    dataset = made.json()
    assert (dataset["dataset_version"]["number"], dataset["dataset_version"]["rows"]) == (1, 200)

    created = bea.post("/api/models", json={"name": "Support Triage", "preset": "classify", "dataset": dataset["slug"]})
    assert created.status_code == 201, created.text
    assert created.json()["slug"] == SLUG
    assert versions(bea)[0]["status"] == "evaluating"

    finish(harness, JobKind.EVAL, accuracy=0.5)
    baseline = versions(bea)[0]
    assert (baseline["status"], baseline["score"], baseline["main_metric"]) == ("ready", 0.5, "label_accuracy")
    assert model_page(bea)["next"]["label"] == "Train v1"

    assert train(bea)["number"] == 1
    finish(harness, JobKind.TRAIN)
    assert versions(bea)[1]["status"] == "evaluating"
    finish(harness, JobKind.EVAL, accuracy=0.9)
    trained = versions(bea)[1]
    assert (trained["status"], trained["score"], trained["promotion"]["passed"]) == ("ready", 0.9, True)

    sync(harness)
    [finished] = of_kind(bea, "training_finished")
    assert (finished["text"], finished["action"], finished["href"]) == (
        "Support Triage v1: 90.0%",
        "Deploy v1",
        f"/models/{SLUG}/versions/1",
    )
    assert of_kind(harness.client, "training_finished") == []

    assert promote(bea, 1).status_code == 200
    detail = bea.get(f"/api/models/{SLUG}").json()
    assert (detail["current_version"], detail["deployed"]) == (1, True)

    app = key_for(bea, "helpdesk", SLUG)
    reply = ask(harness, app, SLUG, CHARGED_TWICE)
    assert reply.status_code == 200, reply.text
    assert reply.json()["choices"][0]["message"]["content"] == "billing"
    assert harness.backend.requests[-1].adapter is not None

    feedback = {"model": SLUG, "response_id": reply.json()["id"], "rating": "down", "correction": "account"}
    sent = harness.client.post("/v1/feedback", headers=app, json=feedback | {"input": CHARGED_TWICE})
    assert sent.status_code == 201, sent.text

    queue = bea.get("/api/feedback", params={"model": SLUG, "status": "pending"}).json()
    [waiting] = queue["items"]
    assert (waiting["input"], waiting["correction"], waiting["origin"]) == (CHARGED_TWICE, "account", "api")
    sync(harness)
    [asked] = of_kind(bea, "review_waiting")
    assert (asked["text"], asked["action"]) == ("1 answer waits for review for Support Triage", "Review")

    assert review(harness, waiting, "accept").status_code == 200
    assert model_page(bea)["next"]["label"] == "Train v2 with 1 new answer"


def test_test_examples_added_later_set_the_bar_and_a_version_that_meets_its_target_goes_live(
    harness: Harness, pressure: MainPressure
) -> None:
    bea = harness.person(Role.BUILDER, TRAINER)
    body = {"name": "Returns", "preset": "classify", "labels": list(LABELS), "instructions": "Name the team."}
    created = bea.post("/api/models", json=body)
    assert created.status_code == 201, created.text
    assert (created.json()["dataset"], sorted(created.json()["contract"]["labels"])) == (None, sorted(LABELS))
    first = versions(bea, RETURNS)[0]
    assert (first["status"], first["score"], first["golden_set"]) == ("ready", None, None)
    assert harness.claim([JobKind.EVAL]) is None

    golden = [
        json.dumps({"input": f"golden ticket {index} about {LABELS[index % 4]}", "expected": LABELS[index % 4]})
        for index in range(GOLDEN_EXAMPLES)
    ]
    imported = bea.post(f"/api/models/{RETURNS}/test-examples/import", json={"content": "\n".join(golden)})
    assert imported.status_code == 200, imported.text
    first = versions(bea, RETURNS)[0]
    assert (first["status"], first["golden_set"]) == ("evaluating", {"number": 1, "examples": GOLDEN_EXAMPLES})

    finish(harness, JobKind.EVAL, accuracy=0.6)
    targeted = bea.put(f"/api/models/{RETURNS}/target", json={"target": 0.85})
    assert targeted.status_code == 200, targeted.text
    page = model_page(bea, RETURNS)
    assert page["status"]["text"] == "v0 is 25.0 pts short of the 85% target: add data to train"
    assert page["next"]["kind"] == "add_data"
    assert versions(bea, RETURNS)[0]["headline"]["text"] == "v0 60.0%, 25.0 pts short of the 85% target"
    refused = promote(bea, 0, RETURNS)
    assert refused.status_code == 409 and "meets the 85% target" in refused.json()["detail"]

    uploaded = bea.post("/api/sources", files={"file": ("returns.csv", tickets_csv(), "text/csv")})
    assert uploaded.status_code == 201, uploaded.text
    mapping = {"inputs": ["text"], "answers": ["category"]}
    made = bea.post("/api/datasets", json={"name": "Returns", "source_id": uploaded.json()["id"], "mapping": mapping})
    assert made.status_code == 201, made.text
    given = bea.put(f"/api/models/{RETURNS}/dataset", json={"dataset": made.json()["slug"]})
    assert given.status_code == 200, given.text
    assert model_page(bea, RETURNS)["next"]["label"] == "Train v1"

    assert train(bea, RETURNS)["number"] == 1
    finish(harness, JobKind.TRAIN)
    finish(harness, JobKind.EVAL, accuracy=0.9)
    trained = versions(bea, RETURNS)[1]
    assert trained["golden_set"] == {"number": 1, "examples": GOLDEN_EXAMPLES}
    assert trained["held_out"]["examples"] == HELD_OUT_ROWS + GOLDEN_EXAMPLES
    assert trained["headline"]["text"] == "v1 90.0%, meets the 85% target; +30.0 pts vs v0"
    assert trained["promotion"]["passed"] is True

    sync(harness)
    [finished] = of_kind(bea, "training_finished")
    assert (finished["text"], finished["action"]) == ("Returns v1: 90.0%, target 85% met", "Deploy v1")

    assert promote(bea, 1, RETURNS).status_code == 200
    reply = ask(harness, key_for(bea, "returns desk", RETURNS), RETURNS, "My parcel came back damaged")
    assert reply.status_code == 200, reply.text
    assert harness.backend.requests[-1].adapter is not None


def test_answers_cite_the_page_of_an_indexed_pdf_and_scoring_checks_the_citations(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    created = create_answerer(harness)
    assert created["preset"] == "answer"
    index = harness.client.get(f"/api/models/{HANDBOOK}/index").json()
    assert (index["retrieval"], index["documents"], index["synced_at"]) == ("on", 0, None)

    files = {"Leave policy.pdf": pdf_bytes(LEAVE_PAGES, title="Leave policy"), "expenses.md": EXPENSES.encode()}
    sent = [("files", (name, raw, "application/octet-stream")) for name, raw in files.items()]
    added = harness.client.post(f"/api/models/{HANDBOOK}/index/files", files=sent, data={"labels": ""})
    assert added.status_code == 201, added.text

    status = sync_index(harness)
    assert (status["documents"], status["problems"], status["sync_error"]) == (2, [], None)
    assert status["job"]["status"] == "succeeded"
    documents = harness.client.get(f"/api/models/{HANDBOOK}/index/documents").json()["items"]
    assert {item["location"]: item["pages"] for item in documents} == {"Leave policy.pdf": 3, "expenses.md": None}

    found = harness.client.post(f"/api/models/{HANDBOOK}/index/search", json={"query": "annual leave days carry over"})
    assert found.status_code == 200, found.text
    top = found.json()["hits"][0]
    assert (top["location"], top["page"]) == ("Leave policy.pdf", 3)

    answer_all(harness)
    baseline = versions(harness.client, HANDBOOK)[0]
    assert baseline["status"] == "ready"
    scores = {item["metric"]: item["value"] for item in baseline["held_out"]["scores"]}
    assert scores["cited"] == 1.0 and 0.0 <= scores["citation_support"] <= 1.0
    shown = harness.client.get(f"/api/models/{HANDBOOK}/versions/0/answers").json()["examples"][0]["version"]
    assert shown["sources"] and "citation_support" in shown["scores"]

    assert promote(harness.client, 0, HANDBOOK).status_code == 200
    harness.backend.output = "Staff get 25 days of paid annual leave each year [1]."
    reply = ask(harness, key_for(harness.client, "intranet", HANDBOOK), HANDBOOK, "How many days of annual leave?")
    assert reply.status_code == 200, reply.text
    first = reply.json()["citations"][0]
    assert (first["index"], first["title"], first["document"], first["page"], first["cited"]) == (
        1,
        "Leave policy",
        "Leave policy.pdf",
        3,
        True,
    )


def test_answers_with_citations_from_your_own_passages(harness: Harness) -> None:
    created = create_handbook(harness)
    assert created["preset"] == "answer"
    _, splits = splits_of(harness, 0)
    answer_eval(harness, expected_answers(splits))
    assert versions(harness.client, HANDBOOK)[0]["status"] == "ready"

    assert train(harness.client, HANDBOOK)["number"] == 1
    shown = layout(harness, 1)
    assert shown["passages"] is True
    assert shown["message"] == "<question>\n\nSources:\n\n[1] <title 1>\n<passage 1>\n\n[2] <title 2>\n<passage 2>"
    assert shown["request"]["model"] == f"{HANDBOOK}@1"
    finish(harness, JobKind.TRAIN)
    _, splits = splits_of(harness, 1)
    answer_eval(harness, expected_answers(splits))
    trained = versions(harness.client, HANDBOOK)[1]
    assert trained["status"] == "ready"
    scores = {item["metric"]: item["value"] for item in trained["held_out"]["scores"]}
    assert scores["citation_support"] == scores["cited"] == 1.0
    assert promote(harness.client, 1, HANDBOOK).status_code == 200

    passages = [Source(1, "Leave policy", "", 0, TOPICS[0][2]), Source(2, "Sick pay", "", 0, TOPICS[2][2])]
    harness.backend.output = "Staff get 25 days of paid annual leave each year [1]."
    app = key_for(harness.client, "intranet", HANDBOOK)
    reply = ask(harness, app, HANDBOOK, with_sources("How much leave do staff get?", passages))
    assert reply.status_code == 200, reply.text
    assert [(item["index"], item["title"], item["cited"]) for item in reply.json()["citations"]] == [
        (1, "Leave policy", True),
        (2, "Sick pay", False),
    ]
    assert harness.backend.requests[-1].adapter is not None


def test_a_renamed_source_column_blocks_new_versions_until_it_is_remapped(harness: Harness) -> None:
    bea = harness.person(Role.BUILDER, TRAINER)
    source = upload(harness, tickets())
    mapping = {"inputs": ["text"], "answers": ["category"]}
    made = bea.post("/api/datasets", json={"name": "Tickets", "source_id": source["id"], "mapping": mapping})
    assert made.status_code == 201, made.text
    created = bea.post("/api/models", json={"name": "Support Triage", "preset": "classify", "dataset": "tickets"})
    assert created.status_code == 201, created.text
    finish(harness, JobKind.EVAL, accuracy=0.5)
    train(bea)
    finish(harness, JobKind.TRAIN)
    finish(harness, JobKind.EVAL, accuracy=0.8)
    assert versions(bea)[1]["dataset_version_number"] == 1
    assert promote(bea, 1).status_code == 200
    assert model_page(bea)["next"] is None

    upload(harness, tickets(rows=160, text="body"), replace=True)
    note = bea.get("/api/datasets/tickets").json()["schema_change"]
    assert (note["title"], note["tone"], note["blocking"]) == ("The source changed since v1", "destructive", True)
    assert note["message"].startswith("text is gone and body is new. Use body as the input?")

    refused = bea.post("/api/datasets/tickets/versions")
    assert refused.status_code == 409
    assert "Use body as the input, or put text back in tickets." in refused.json()["detail"]
    assert [item["number"] for item in bea.get("/api/datasets/tickets/versions").json()] == [1]

    swapped = bea.post("/api/datasets/tickets/schema/swap", json={"column": "text", "replacement": "body"})
    assert swapped.status_code == 200, swapped.text
    assert swapped.json()["schema_change"] is None
    saved = bea.post("/api/datasets/tickets/versions")
    assert saved.status_code == 201, saved.text
    assert saved.json()["number"] == 2
    assert model_page(bea)["next"]["label"] == "Train v2 on new data"

    retrained = train(bea)
    assert (retrained["number"], retrained["dataset_version_number"]) == (2, 2)
    finish(harness, JobKind.TRAIN)
    finish(harness, JobKind.EVAL, accuracy=0.9)
    retrained = versions(bea)[2]
    assert retrained["status"] == "ready" and retrained["score"] > versions(bea)[1]["score"]
    assert promote(bea, 2).status_code == 200


def test_a_training_run_waits_in_line_pauses_resumes_and_finishes(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harness.queue, "delay", lambda _attempt: timedelta(0))
    bea = harness.person(Role.BUILDER, TRAINER)
    create_with_dataset(harness)
    train(bea)
    job = train_job(harness)
    assert job["status"] == "queued"
    assert line_of(wait_of(harness, job["id"])) == "No worker online in pool local"

    monkeypatch.setenv("FAKE_JOB_SECONDS", "60")
    monkeypatch.setenv("FAKE_JOB_CHECKPOINT", "4")
    monkeypatch.setattr(worker_module, "HEARTBEAT_SECONDS", 0.3)
    worker = harness.worker(kinds=["train"], modules=FAKE)
    runner = threading.Thread(target=worker.run_once)
    runner.start()
    wait_until_running(harness)
    asked = bea.post(f"/api/jobs/{job['id']}/pause")
    assert asked.status_code == 200 and asked.json()["pause_requested"]
    runner.join(timeout=30)
    assert not runner.is_alive()
    monkeypatch.delenv("FAKE_JOB_SECONDS")
    monkeypatch.delenv("FAKE_JOB_CHECKPOINT")

    paused = train_job(harness)
    assert (paused["status"], paused["checkpoint_host"]) == ("paused", worker.config.host)
    assert versions(bea)[1]["status"] == "training"
    resumed = bea.post(f"/api/jobs/{job['id']}/resume")
    assert (resumed.status_code, resumed.json()["status"]) == (200, "queued")

    assert worker.run_once()
    done = train_job(harness)
    assert (done["status"], done["resumed_from"]) == ("succeeded", 4)
    finish(harness, JobKind.EVAL, accuracy=0.9)
    assert (versions(bea)[1]["status"], versions(bea)[1]["score"]) == ("ready", 0.9)


def test_deploy_rules_refuse_a_worse_version_and_a_rollback_is_reported(
    harness: Harness, pressure: MainPressure
) -> None:
    bea = harness.person(Role.BUILDER, TRAINER)
    create_with_dataset(harness)
    bea.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt", "max_rows": 100})
    finish(harness, JobKind.EVAL, accuracy=0.8)
    assert promote(bea, 1).status_code == 200

    train(bea)
    finish(harness, JobKind.TRAIN)
    finish(harness, JobKind.EVAL, accuracy=0.4)
    assert versions(bea)[2]["promotion"]["passed"] is False
    refused = promote(bea, 2)
    assert refused.status_code == 409
    assert "label_accuracy 0.4 against 0.8 for v1" in refused.json()["detail"]
    assert bea.get(f"/api/models/{SLUG}").json()["current_version"] == 1

    train(bea)
    finish(harness, JobKind.TRAIN)
    finish(harness, JobKind.EVAL, accuracy=0.9)
    assert promote(bea, 3).status_code == 200
    serve_current(harness, pressure.node)
    sync(harness)
    [live] = of_kind(bea, "deployed")
    assert live["text"] == "Support Triage v3 is live"

    assert promote(bea, 1).status_code == 200
    serve_current(harness, pressure.node)
    sync(harness)
    [back] = of_kind(bea, "rolled_back")
    assert (back["text"], back["action"]) == ("Support Triage is rolled back to v1", "Open model")
    assert bea.get(f"/api/models/{SLUG}").json()["current_version"] == 1
    assert of_kind(harness.client, "rolled_back") == of_kind(harness.client, "deployed") == []


def test_each_role_sees_and_does_only_what_it_allows(harness: Harness, pressure: MainPressure) -> None:
    admin = harness.client
    bea = harness.person(Role.BUILDER, TRAINER)
    vic = harness.person(Role.VIEWER, "vic@example.com")
    create_with_dataset(harness)
    bea.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt", "max_rows": 100})
    finish(harness, JobKind.EVAL, accuracy=0.8)
    assert promote(bea, 1).status_code == 200
    other = bea.post("/api/models", json={"name": "Other Triage", "preset": "classify", "dataset": SLUG})
    assert other.status_code == 201, other.text

    assert {row["key"] for row in vic.get("/api/models").json() if row["kind"] == "custom"} == {SLUG, "other-triage"}
    assert versions(vic)[1]["score"] == 0.8
    for path in ("/api/sources", f"/api/models/{SLUG}/preview", "/api/keys", "/api/feedback"):
        assert vic.get(path).status_code == 403, path
    blocked = vic.post(f"/api/models/{SLUG}/versions/1/promote")
    assert (blocked.status_code, blocked.json()["detail"]) == (403, "This needs the Builder role")

    played(harness, "where is my refund", "down", output="billing", version=1)
    sync(harness)
    assert of_kind(bea, "review_waiting") != []
    assert of_kind(vic, "review_waiting") == []

    theirs = add_key(harness, ("custom", "other-triage"), name="admins")
    assert bea.get("/api/sources").status_code == 200
    app = key_for(bea, "helpdesk", SLUG)
    assert [key["name"] for key in bea.get("/api/keys").json()] == ["helpdesk"]
    assert bea.delete(f"/api/keys/{theirs['id']}").status_code == 404
    everything = bea.post("/api/keys", json={"name": "everything", "all_models": True})
    assert everything.status_code == 403
    for path, body in (("/api/policies/request_bodies", {"value": True}), ("/api/settings/data", {"row_limit": 10})):
        refused = bea.put(path, json=body)
        assert (refused.status_code, refused.json()["detail"]) == (403, "This needs the Admin role")
    assert bea.get("/api/accounts").status_code == bea.get("/api/audit").status_code == 403

    assert ask(harness, app, SLUG, CHARGED_TWICE).status_code == 200
    assert ask(harness, app, "other-triage", CHARGED_TWICE).status_code in (403, 404)
    listed = [model["id"] for model in harness.client.get("/v1/models", headers=app).json()["data"]]
    assert listed and all(name.partition("@")[0] == SLUG for name in listed)

    assert admin.get("/api/accounts").status_code == admin.get("/api/audit").status_code == 200
    assert admin.put("/api/policies/request_bodies", json={"value": True}).status_code == 200
    assert {key["name"] for key in admin.get("/api/keys").json()} == {"helpdesk", "admins"}
