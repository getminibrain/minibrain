from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.jobs.effects import DomainEffects
from minibrain.models.hardware import GIB
from minibrain.registry.models import AuditEvent, Job, JobKind
from minibrain.storage import Space
from tests.conftest import Harness, tickets_csv

DEMO_SETS = [
    "Demo Banking77",
    "Demo CLINC150",
    "Demo card payments",
    "Demo invoice fields",
    "Demo reply drafts",
    "Demo shop questions",
]
DOCUMENTS = "demo_hr_policies.jsonl"
CARD_PAYMENTS = "demo-card-payments"
CARD_LABELS = [
    "charged_twice",
    "extra_charge",
    "payment_declined",
    "payment_fee_charged",
    "payment_not_recognised",
    "payment_pending",
    "payment_reverted",
    "refund_missing",
    "refund_request",
    "wrong_exchange_rate",
]


def names(client: TestClient, path: str) -> list[str]:
    return sorted(item["name"] for item in client.get(path).json())


def add(client: TestClient, **body: Any) -> dict[str, Any]:
    added = client.post("/api/demo-data", json=body)
    assert added.status_code == 201, added.text
    return added.json()


def audited(harness: Harness, action: str) -> list[dict[str, Any]]:
    with harness.sessions() as session:
        return [event.detail for event in session.scalars(select(AuditEvent).where(AuditEvent.action == action))]


@pytest.fixture
def room(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("minibrain.api.catalog.cached_fully", lambda _variant: True)
    monkeypatch.setattr("minibrain.storage.disk_space", lambda _path: Space(free=100 * GIB, total=200 * GIB))


def test_a_fresh_install_starts_with_no_demo_data(harness: Harness) -> None:
    assert harness.client.get("/api/datasets").json() == []
    assert harness.client.get("/api/sources").json() == []
    assert harness.client.get("/api/dataset-folders").json() == []
    assert harness.client.get("/api/models", params={"kind": "custom"}).json() == []


def test_add_demo_data_adds_the_sets_once_in_a_demo_folder(harness: Harness) -> None:
    body = add(harness.client)
    assert (sorted(body["datasets"]), body["model"]) == (DEMO_SETS, None)
    assert DOCUMENTS in body["sources"] and len(body["sources"]) == len(DEMO_SETS) + 1
    folders = harness.client.get("/api/dataset-folders").json()
    assert [(folder["name"], folder["demo"]) for folder in folders] == [("Demo", True)]
    datasets = harness.client.get("/api/datasets").json()
    for dataset in datasets:
        assert (dataset["demo"], dataset["folder_id"], dataset["tags"]) == (True, folders[0]["id"], ["minibrain:demo"])
        assert dataset["dataset_version"]["number"] == 1
    sources = harness.client.get("/api/sources").json()
    assert all(source["demo"] and source["kind"] == "upload" for source in sources)
    documents = next(source for source in sources if source["name"] == DOCUMENTS)
    assert (documents["rows"], documents["datasets"]) == (5, [])
    again = add(harness.client)
    assert sorted(again["datasets"]) == DEMO_SETS
    assert names(harness.client, "/api/datasets") == DEMO_SETS
    assert len(harness.client.get("/api/sources").json()) == len(DEMO_SETS) + 1
    assert [len(item["datasets"]) for item in audited(harness, "demo_data.add")] == [6, 6]


def test_add_demo_data_leaves_out_a_set_over_the_row_limit(harness: Harness) -> None:
    assert harness.client.put("/api/settings/data", json={"row_limit": 20_000}).status_code == 200
    body = add(harness.client)
    assert sorted(body["datasets"]) == [name for name in DEMO_SETS if name != "Demo CLINC150"]


def test_the_demo_model_is_a_classifier_so_no_label_suggestion_shows(harness: Harness, room: None) -> None:
    body = add(harness.client, datasets=False, model=True, accept_license=True)
    model = body["model"]
    assert (model["name"], model["preset"], model["dataset_name"]) == (
        "Demo card payments",
        "classify",
        "Demo card payments",
    )
    assert model["contract"]["labels"] == CARD_LABELS
    assert model["label_proposal"] is None
    assert body["datasets"] == [] and names(harness.client, "/api/datasets") == ["Demo card payments"]
    assert add(harness.client, datasets=False, model=True)["model"]["name"] == "Demo card payments 2"
    assert audited(harness, "demo_data.add")[0]["model"] == "Demo card payments"


def test_a_free_text_demo_dataset_stays_free_text(harness: Harness) -> None:
    add(harness.client)
    suggestion = harness.client.get("/api/datasets/demo-reply-drafts/output").json()
    assert (suggestion["preset"], suggestion["contract"]["kind"]) == ("rewrite", "text")


def test_only_an_admin_adds_the_demo_model_while_its_base_must_download(harness: Harness, hub: Any) -> None:
    builder = harness.person(Role.BUILDER)
    refused = builder.post("/api/demo-data", json={"model": True, "accept_license": True})
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "The demo needs Qwen3 0.6B, which is not on this install. Ask an admin to add it from Discover first."
    )
    assert harness.client.get("/api/datasets").json() == []
    unaccepted = harness.client.post("/api/demo-data", json={"model": True})
    assert unaccepted.status_code == 409
    assert unaccepted.json()["detail"] == (
        "The demo needs Qwen3 0.6B, which is not on this install. "
        "Review and accept the Apache 2.0 before downloading Qwen3 0.6B"
    )
    assert harness.client.get("/api/models", params={"kind": "custom"}).json() == []
    assert builder.post("/api/demo-data", json={}).status_code == 201


def test_the_demo_badge_follows_the_dataset_to_its_model(harness: Harness) -> None:
    add(harness.client)
    client = harness.client
    created = client.post("/api/models", json={"name": "Card support", "preset": "classify", "dataset": CARD_PAYMENTS})
    assert created.status_code == 201, created.text
    assert (created.json()["dataset_name"], created.json()["dataset_demo"]) == ("Demo card payments", True)
    row = next(item for item in client.get("/api/models").json() if item["key"] == "card-support")
    assert (row["dataset"]["name"], row["dataset"]["demo"]) == ("Demo card payments", True)
    source = client.post("/api/sources", files={"file": ("tickets.csv", tickets_csv(), "text/csv")}).json()
    own = client.post("/api/datasets", json={"name": "Tickets", "source_id": source["id"]}).json()
    assert (source["demo"], own["demo"]) == (False, False)


def test_the_demo_folder_deletes_like_any_folder(harness: Harness) -> None:
    add(harness.client)
    [folder] = harness.client.get("/api/dataset-folders").json()
    deleted = harness.client.delete(f"/api/dataset-folders/{folder['id']}")
    assert deleted.status_code == 204, deleted.text
    assert harness.client.get("/api/datasets").json() == []
    assert harness.client.get("/api/dataset-folders").json() == []
    assert harness.client.get("/api/demo-data/removal").status_code in (404, 405)
    assert harness.client.delete("/api/demo-data").status_code == 405


def jobs_of(harness: Harness) -> list[tuple[str, str]]:
    with harness.sessions() as session:
        return [(job.kind, job.status) for job in session.scalars(select(Job).order_by(Job.id))]


def test_the_demo_model_scores_v0_only_after_its_base_finishes_downloading(harness: Harness, room: None) -> None:
    add(harness.client, datasets=False, model=True, accept_license=True)
    versions = f"/api/models/{CARD_PAYMENTS}/versions"
    assert jobs_of(harness) == [("download", "queued")]
    assert harness.client.get(versions).json()[0]["status"] == "ready"
    assert harness.client.get(f"/api/models/{CARD_PAYMENTS}").json()["active_jobs"] == 1
    with harness.sessions() as session:
        download = session.scalars(select(Job).where(Job.kind == JobKind.DOWNLOAD)).one()
        DomainEffects(harness.settings).transferred(session, download)
        session.commit()
    assert jobs_of(harness) == [("download", "queued"), ("eval", "queued")]
    assert harness.client.get(versions).json()[0]["status"] == "evaluating"
