from typing import Any

from tests.conftest import LABELS, Harness, tickets_csv
from tests.test_flow import finish
from tests.test_golden_set import set_target, versions

ROUTER = "router"


def create_bare(harness: Harness, **extra: Any) -> dict[str, Any]:
    body = {"name": "Router", "preset": "general", "instructions": "Name the team that handles the ticket."}
    response = harness.client.post("/api/models", json=body | extra)
    assert response.status_code == 201, response.text
    return response.json()


def dataset_with_rows(harness: Harness) -> dict[str, Any]:
    files = {"file": ("tickets.csv", tickets_csv(), "text/csv")}
    source = harness.client.post("/api/sources", files=files)
    assert source.status_code == 201, source.text
    dataset = harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": source.json()["id"]})
    assert dataset.status_code == 201, dataset.text
    return dataset.json()


def test_add_model_needs_no_data_and_v0_is_not_scored(harness: Harness) -> None:
    created = create_bare(harness)
    assert (created["dataset"], created["dataset_version"], created["versions"]) == (None, None, 1)
    v0 = versions(harness, ROUTER)[0]
    assert (v0["status"], v0["score"], v0["dataset_version_id"], v0["golden_set"]) == ("ready", None, None, None)
    assert v0["headline"] is None and v0["promotion"]["passed"] is True and v0["promotion"]["scored"] is False
    assert harness.claim(["eval"]) is None
    [row] = [item for item in harness.client.get("/api/models", params={"kind": "custom"}).json()]
    assert row["score"] is None
    overview = harness.client.get(f"/api/models/{ROUTER}/overview").json()
    assert (overview["status"]["text"], overview["status"]["action"]["kind"]) == ("No data yet", "add_data")


def test_classify_with_no_data_needs_its_labels_typed(harness: Harness) -> None:
    refused = harness.client.post("/api/models", json={"name": "Sorter", "preset": "classify"})
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "Classify answers with labels: type at least two, or pick a dataset whose answers hold them"
    )
    typed = harness.client.post("/api/models", json={"name": "Sorter", "preset": "classify", "labels": list(LABELS)})
    assert typed.status_code == 201, typed.text
    assert sorted(typed.json()["contract"]["labels"]) == sorted(LABELS)
    assert versions(harness, "sorter")[0]["status"] == "ready"


def test_a_version_with_no_score_deploys_unless_the_deploy_rule_needs_a_score(harness: Harness) -> None:
    create_bare(harness)
    deployed = harness.client.post(f"/api/models/{ROUTER}/versions/0/promote")
    assert deployed.status_code == 200, deployed.text
    assert deployed.json()["current_version"] == 0
    create_bare(harness, name="Strict")
    set_target(harness, 0.8, slug="strict")
    refused = harness.client.post("/api/models/strict/versions/0/promote")
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "strict@0 does not meet the deploy rule: meets the 80% target: not scored yet. "
        "Add test examples or pick a dataset to score it."
    )
    set_target(harness, 0.8, requires=False, slug="strict")
    assert harness.client.post("/api/models/strict/versions/0/promote").status_code == 200


def test_a_dataset_picked_later_scores_v0_so_v1_has_a_baseline(harness: Harness) -> None:
    create_bare(harness)
    dataset = dataset_with_rows(harness)
    picked = harness.client.put(f"/api/models/{ROUTER}/dataset", json={"dataset": dataset["slug"]})
    assert picked.status_code == 200, picked.text
    v0 = versions(harness, ROUTER)[0]
    assert (v0["status"], v0["dataset_version_id"]) == ("evaluating", picked.json()["dataset_version"]["id"])
    finish(harness, "eval", accuracy=0.5)
    scored = versions(harness, ROUTER)[0]
    assert scored["status"] == "ready" and scored["score"] is not None and scored["promotion"]["scored"] is True
    trained = harness.client.post(f"/api/models/{ROUTER}/versions", json={"kind": "lora", "max_rows": 100})
    assert trained.status_code == 201, trained.text


def test_test_examples_added_later_score_v0(harness: Harness) -> None:
    create_bare(harness)
    example = {"messages": [{"role": "user", "content": "I was charged twice"}], "expected": "billing"}
    saved = harness.client.post(f"/api/models/{ROUTER}/test-examples", json=example)
    assert saved.status_code == 201, saved.text
    v0 = versions(harness, ROUTER)[0]
    assert (v0["status"], v0["dataset_version_id"], v0["golden_set"]) == (
        "evaluating",
        None,
        {"number": 1, "examples": 1},
    )
    claim = harness.claim(["eval"])
    assert claim is not None and claim["params"]["golden_set"] is not None
    assert claim["params"]["dataset_version"] is None
    more = harness.client.post(
        f"/api/models/{ROUTER}/test-examples/import", json={"content": "input,expected\nThe app closes,bug\n"}
    )
    assert more.status_code == 200, more.text
    assert harness.claim(["eval"]) is None
