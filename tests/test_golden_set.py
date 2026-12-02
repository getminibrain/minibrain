import json
import re
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.data.golden import version_splits
from minibrain.data.golden_import import parse_examples
from minibrain.data.splits import read_split
from minibrain.registry.files import dataset_version_location, store_for
from minibrain.registry.models import AuditEvent, DatasetVersion, GoldenSet, Model, Version
from minibrain.tasks.headline import compared
from tests.conftest import LABELS, Harness
from tests.fake_provider import FakeProvider
from tests.test_flow import SLUG, add_version, create_on_data, create_with_dataset, deploy, finish
from tests.test_reference_models import add_reference, allow, provider, run_job, score

EXAMPLES = f"/api/models/{SLUG}/test-examples"
GOLDEN = f"/api/models/{SLUG}/golden-set"
EVAL_FIRST = "returns"
USED_FIXTURES = (provider,)


def golden_rows(count: int) -> list[dict[str, str]]:
    return [
        {"input": f"golden ticket {index} about {LABELS[index % 4]}", "expected": LABELS[index % 4]}
        for index in range(count)
    ]


def create_eval_first(harness: Harness, count: int = 10, **extra: Any) -> dict[str, Any]:
    body = {
        "name": "Returns",
        "preset": "classify",
        "instructions": "Sort the ticket into a team.",
        "test_examples": golden_rows(count),
    }
    response = harness.client.post("/api/models", json=body | extra)
    assert response.status_code == 201, response.text
    return response.json()


def versions(harness: Harness, slug: str = SLUG) -> dict[int, dict[str, Any]]:
    return {item["number"]: item for item in harness.client.get(f"/api/models/{slug}/versions").json()}


def set_target(harness: Harness, target: float | None, requires: bool = True, slug: str = SLUG) -> dict[str, Any]:
    response = harness.client.put(f"/api/models/{slug}/target", json={"target": target, "requires_target": requires})
    assert response.status_code == 200, response.text
    return response.json()


def status_of(harness: Harness, slug: str) -> dict[str, Any]:
    response = harness.client.get(f"/api/models/{slug}/overview")
    assert response.status_code == 200, response.text
    return response.json()["status"]


def stored(harness: Harness, slug: str, number: int) -> Version:
    with harness.sessions() as session:
        found = session.scalar(select(Version).join(Model).where(Model.slug == slug, Version.number == number))
        assert found is not None
        session.expunge(found)
        return found


def test_files_and_pasted_text_become_test_examples() -> None:
    lines = "\n".join(
        [
            json.dumps({"input": "Charged twice", "expected": "billing"}),
            json.dumps({"question": "App closes", "answer": "bug"}),
            json.dumps({"messages": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]}),
            json.dumps({"input": "No answer"}),
            "not json",
        ]
    )
    parsed = parse_examples(lines)
    assert [(example.input, example.expected) for example in parsed.examples] == [
        ("Charged twice", "billing"),
        ("App closes", "bug"),
        ("Hi", "Hello"),
    ]
    assert parsed.skipped == 2 and parsed.problems[0].startswith("line 4: no expected answer")
    table = parse_examples("prompt\tlabel\nReset my password\taccount\n")
    assert [(example.input, example.expected) for example in table.examples] == [("Reset my password", "account")]
    listed = parse_examples(json.dumps([{"text": "Dark mode please", "label": "feature"}, "nope"]))
    assert len(listed.examples) == 1 and listed.problems == ["example 2: not an object"]
    assert parse_examples("  ").problems == ["the file: it is empty"]


def test_the_golden_set_is_written_imported_picked_and_removed(harness: Harness) -> None:
    create_with_dataset(harness)
    assert harness.client.get(GOLDEN).json() == {
        "examples": 0,
        "latest": None,
        "changed": False,
        "stale": [],
        "scoring": [],
    }
    one = {"messages": [{"role": "user", "content": "Charged twice"}], "expected": "billing"}
    assert harness.client.post(EXAMPLES, json=one).status_code == 201
    content = "input,expected\nCharged twice,billing\nThe app closes,bug\n,feature\n"
    imported = harness.client.post(f"{EXAMPLES}/import", json={"content": content})
    assert imported.status_code == 200, imported.text
    assert imported.json() == {
        "added": 1,
        "duplicates": 1,
        "skipped": 1,
        "problems": ["row 4: no input: name it input, question or prompt"],
    }
    assert harness.person(Role.VIEWER).post(f"{EXAMPLES}/import", json={"content": content}).status_code == 403
    page = harness.client.get(f"{GOLDEN}/candidates", params={"q": "ticket 7 about"}).json()
    assert page["total"] == 1 and page["rows"][0]["input"] == "ticket 7 about feature"
    assert page["rows"][0]["in_golden_set"] is False
    picked = harness.client.post(
        f"{EXAMPLES}/from-dataset",
        json={"dataset_version_id": page["dataset_version_id"], "rows": [page["rows"][0]["row"]]},
    )
    assert picked.json() == {"added": 1, "duplicates": 0, "skipped": 0, "problems": []}
    again = harness.client.get(f"{GOLDEN}/candidates", params={"q": "ticket 7 about"}).json()
    assert again["rows"][0]["in_golden_set"] is True
    listed = harness.client.get(EXAMPLES).json()
    assert sorted(item["input"] for item in listed) == ["Charged twice", "The app closes", "ticket 7 about feature"]
    assert {item["origin"] for item in listed} == {"playground", "import", "dataset"}
    removed = next(item for item in listed if item["input"] == "The app closes")
    assert harness.client.delete(f"{EXAMPLES}/{removed['id']}").status_code == 204
    assert harness.client.get(GOLDEN).json()["examples"] == 2
    with harness.sessions() as session:
        imports = session.scalars(select(AuditEvent).where(AuditEvent.action == "feedback.example_import")).all()
    assert [(event.detail["origin"], event.detail["added"]) for event in imports] == [("import", 1), ("dataset", 1)]


def test_rows_from_another_dataset_are_refused(harness: Harness) -> None:
    create_with_dataset(harness)
    with harness.sessions() as session:
        other = DatasetVersion(
            hash="x", artifact_id=session.scalars(select(DatasetVersion.artifact_id)).first(), counts={}, labels=[]
        )
        session.add(other)
        session.commit()
        other_id = other.id
    refused = harness.client.post(f"{EXAMPLES}/from-dataset", json={"dataset_version_id": other_id, "rows": [0]})
    assert refused.status_code == 409


def test_golden_inputs_are_never_trained_on_or_shown_as_examples(harness: Harness) -> None:
    before = create_on_data(harness)["dataset_version"]
    finish(harness, "eval")
    with harness.sessions() as session:
        data = session.get(DatasetVersion, before["id"])
        assert data is not None
        location = dataset_version_location(session, store_for(harness.settings), data)
    trained = read_split(location, "train")
    shot = read_split(location, "shots")[0]
    golden = [
        {"input": trained[0].input, "expected": trained[0].expected},
        {"input": shot.input, "expected": shot.expected},
    ]
    lines = "\n".join(json.dumps(row) for row in golden)
    assert harness.client.post(f"{EXAMPLES}/import", json={"content": lines}).json()["added"] == 2
    prompt = add_version(harness, "prompt")
    assert prompt["golden_set"] == {"number": 1, "examples": 2}
    assert shot.input not in [
        stored(harness, SLUG, prompt["number"]).shots[i]["messages"][0]["content"] for i in range(prompt["shots"])
    ]
    lora = add_version(harness, "lora")
    with harness.sessions() as session:
        copy = session.get(DatasetVersion, lora["dataset_version_id"])
        assert copy is not None and copy.base_id == before["id"] and copy.feedback_rows == 0
        copied = dataset_version_location(session, store_for(harness.settings), copy)
        version = session.scalar(select(Version).where(Version.id == stored(harness, SLUG, lora["number"]).id))
        assert version is not None
        splits = version_splits(session, store_for(harness.settings), version)
    taken = {example.input for name in ("train", "shots", "golden", "eval") for example in read_split(copied, name)}
    assert trained[0].input not in taken and shot.input not in taken
    assert [example.input for example in splits["eval"][-2:]] == sorted(row["input"] for row in golden)


def test_a_model_starts_from_a_golden_set_alone_and_v0_is_scored_on_it(harness: Harness) -> None:
    created = create_eval_first(harness)
    assert created["dataset"] is None and sorted(created["contract"]["labels"]) == sorted(LABELS)
    [v0] = versions(harness, EVAL_FIRST).values()
    assert (v0["status"], v0["dataset_version_id"], v0["golden_set"]) == (
        "evaluating",
        None,
        {"number": 1, "examples": 10},
    )
    claim = harness.claim(["eval"])
    assert claim is not None
    assert claim["params"]["dataset_version"] is None and claim["params"]["golden_set"] is not None
    body = {
        "token": claim["token"],
        "result": {"metrics": {"device": "cpu"}, "answers": {"golden": [], "eval": ["bug"] * 10}},
    }
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    scored = versions(harness, EVAL_FIRST)[0]
    assert scored["held_out"]["examples"] == 10 and scored["score"] == pytest.approx(0.3)
    assert status_of(harness, EVAL_FIRST)["text"] == "No data yet"
    set_target(harness, 0.85, slug=EVAL_FIRST)
    found = status_of(harness, EVAL_FIRST)
    assert found["text"] == "v0 is 55.0 pts short of the 85% target: add data to train"
    assert found["action"]["kind"] == "add_data"
    headline = versions(harness, EVAL_FIRST)[0]["headline"]
    assert headline["text"] == "v0 30.0%, 55.0 pts short of the 85% target"
    assert headline["meets_target"] is False and headline["no_training_needed"] is False


def test_a_model_starts_from_a_pasted_golden_set(harness: Harness) -> None:
    text = "input,expected\n" + "\n".join(f"{row['input']},{row['expected']}" for row in golden_rows(8))
    body = {"name": "Pasted", "preset": "general", "test_examples_text": text}
    created = harness.client.post("/api/models", json=body)
    assert created.status_code == 201, created.text
    assert versions(harness, "pasted")[0]["golden_set"] == {"number": 1, "examples": 8}
    broken = body | {"name": "Broken", "test_examples_text": "input\nno answer"}
    refused = harness.client.post("/api/models", json=broken)
    assert refused.status_code == 409 and "row 2: no expected answer" in refused.json()["detail"]


def test_pasted_examples_are_read_and_suggest_the_output_before_a_model_exists(harness: Harness) -> None:
    text = "\n".join(json.dumps(row) for row in golden_rows(8)) + "\nnot json"
    read = harness.client.post("/api/test-examples/read", json={"content": text})
    assert read.status_code == 200, read.text
    found = read.json()
    assert (found["examples"], found["skipped"], found["output"]["preset"]) == (8, 1, "classify")
    assert sorted(found["output"]["contract"]["labels"]) == sorted(LABELS)
    assert found["output"]["basis"] == "4 distinct answers in the test examples"
    free = harness.client.post("/api/test-examples/read", json={"content": '{"input": "Hi", "expected": "Hello"}'})
    assert free.json()["output"]["preset"] == "general"
    viewer = harness.person(Role.VIEWER).post("/api/test-examples/read", json={"content": text})
    assert viewer.status_code == 403


def test_a_model_needs_two_labels_from_its_golden_set_to_classify(harness: Harness) -> None:
    body = {"name": "Odd", "preset": "classify", "test_examples": [{"input": "a", "expected": "billing"}]}
    refused = harness.client.post("/api/models", json=body)
    assert refused.status_code == 409 and "at least two different" in refused.json()["detail"]
    bad = body | {"test_examples": [{"expected": "billing"}]}
    assert "Test example 1" in harness.client.post("/api/models", json=bad).json()["detail"]


def test_version_0_meeting_the_target_needs_no_training(harness: Harness) -> None:
    create_eval_first(harness)
    set_target(harness, 0.8, slug=EVAL_FIRST)
    finish(harness, "eval", accuracy=0.9)
    found = status_of(harness, EVAL_FIRST)
    assert found["text"] == "No training needed: v0 meets the 80% target"
    assert found["action"] == found["action"] | {"kind": "promote", "version": 0}
    following = harness.client.get(f"/api/models/{EVAL_FIRST}/overview").json()["next"]
    assert following == following | {"kind": "promote", "version": 0, "note": "no training needed"}
    headline = versions(harness, EVAL_FIRST)[0]["headline"]
    assert headline["text"] == "v0 90.0%, meets the 80% target: no training needed"
    assert headline["no_training_needed"] is True
    card = harness.client.get(f"/api/models/{EVAL_FIRST}/versions/0/card").json()["card"]
    target = card["evaluation"]["target"]
    assert target["no_training_needed"] is True and target["met"] is True
    assert target["text"] == (
        "v0 scores 90.0% on label_accuracy on 10 golden examples, which meets the 80% target without training: "
        "no training is needed."
    )
    assert card["evaluation"]["golden_set"] == {"number": 1, "examples": 10}
    assert card["evaluation"]["headline"]["text"] == headline["text"]
    markdown = harness.client.get(f"/api/models/{EVAL_FIRST}/versions/0/card.md").text
    assert "**v0 90.0%, meets the 80% target: no training needed**" in markdown
    assert "no training is needed" in markdown
    deployed = harness.client.post(f"/api/models/{EVAL_FIRST}/versions/0/promote")
    assert deployed.status_code == 200, deployed.text


def test_the_headline_compares_with_the_target_live_and_a_reference_model(
    harness: Harness, provider: FakeProvider
) -> None:
    allow(harness)
    create_on_data(harness)
    set_target(harness, 0.85)
    finish(harness, "eval", accuracy=0.5)
    reference = add_reference(harness, provider)
    score(harness, reference["id"])
    assert run_job(harness)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    found = versions(harness)[1]["headline"]
    assert found["baseline"]["name"] == "v0" and found["live"] is None
    assert found["reference"]["name"] == "openai reference"
    assert found["reference"]["currency"] == "USD" and found["reference"]["per_1m"] > 0
    assert found["text"].startswith(
        "v1 90.0%, meets the 85% target; +40.0 pts vs v0; \u221210.0 pts vs openai reference ("
    )
    assert re.search(r" USD per 1M tokens\), p50 40 ms against \d+ ms$", found["text"])
    assert versions(harness)[0]["headline"]["text"].startswith("v0 50.0%, 35.0 pts short of the 85% target; \u221250.0")
    set_target(harness, 0.85, requires=False)
    deploy(harness, 0)
    live = versions(harness)[1]["headline"]
    assert live["live"]["name"] == "v0"
    assert live["text"].startswith("v1 90.0%, meets the 85% target; +40.0 pts vs live v0; ")


def test_cost_ratios_read_as_fractions_shares_or_multiples() -> None:
    assert compared(40.0, 1.0, "its cost") == "1/40 of its cost"
    assert compared(2.0, 1.0, "its cost") == "50% of its cost"
    assert compared(1.0, 1.0, "its cost") == "about its cost"
    assert compared(1.0, 3.0, "its cost") == "3\u00d7 its cost"


def test_the_deploy_rule_can_require_the_target(harness: Harness) -> None:
    create_on_data(harness)
    finish(harness, "eval", accuracy=0.5)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.7)
    set_target(harness, 0.8)
    refused = harness.client.post(f"/api/models/{SLUG}/versions/1/promote")
    assert refused.status_code == 409 and "meets the 80% target: label_accuracy is 0.7" in refused.json()["detail"]
    detail = set_target(harness, 0.8, requires=False)
    assert detail["promotion"]["target"] == 0.8 and detail["promotion"]["requires_target"] is False
    deploy(harness, 1)
    assert harness.client.put(f"/api/models/{SLUG}/target", json={"target": 1.5}).status_code == 422
    with harness.sessions() as session:
        event = session.scalars(select(AuditEvent).where(AuditEvent.action == "model.target")).all()[-1]
    assert event.detail["to"] == {"target": 0.8, "requires_target": False}


def test_a_changed_golden_set_scores_every_version_again(harness: Harness) -> None:
    create_on_data(harness)
    finish(harness, "eval")
    assert versions(harness)[0]["golden_set"] is None
    assert (
        harness.client.post(f"{EXAMPLES}/import", json={"content": json.dumps(golden_rows(1)[0])}).json()["added"] == 1
    )
    info = harness.client.get(GOLDEN).json()
    assert (info["examples"], info["changed"], info["stale"]) == (1, True, [0])
    queued = harness.client.post(f"{GOLDEN}/score").json()
    assert queued["versions"] == [0] and len(queued["jobs"]) == 1
    assert harness.client.get(GOLDEN).json()["scoring"] == [0]
    finish(harness, "eval", accuracy=1.0)
    found = versions(harness)[0]
    assert found["golden_set"] == {"number": 1, "examples": 1} and found["status"] == "ready"
    assert found["held_out"]["examples"] == 31
    info = harness.client.get(GOLDEN).json()
    assert (info["changed"], info["stale"], info["latest"]) == (False, [], {"number": 1, "examples": 1})
    assert harness.client.post(f"{GOLDEN}/score").json()["versions"] == []
    with harness.sessions() as session:
        assert len(session.scalars(select(GoldenSet)).all()) == 1
        event = session.scalars(select(AuditEvent).where(AuditEvent.action == "model.golden_score")).all()[0]
    assert event.detail["versions"] == [0] and event.detail["golden_set"] == 1
