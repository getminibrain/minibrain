import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from minibrain.auth.roles import Role
from minibrain.model_file.client import FAILED, MET, MISSED, REFUSED, Run
from minibrain.model_file.spec import ModelFileError, ModelFileSpec, parse, render
from minibrain.registry.models import ApiKey, Job, Model, Version
from tests.conftest import LABELS, Harness, fake_adapter, listed_dataset, scored_answers, tickets_csv
from tests.test_flow import TIMING
from tests.test_mcp import bearer, management_key, served

SLUG = "support-triage"
QUERY = "SELECT text AS input, category AS label FROM tickets\n"


def model_text(**changes: Any) -> str:
    data: dict[str, Any] = {
        "name": "Support triage",
        "task": "classify",
        "labels": list(LABELS),
        "source": {"sql": QUERY},
        "target": {"min_score": 0.85},
    }
    data |= changes
    return json.dumps({key: value for key, value in data.items() if value is not None})


def write(folder: Path, text: str) -> Path:
    path = folder / "minibrain.yaml"
    path.write_text(text)
    return path


def upload_tickets(harness: Harness) -> str:
    files = {"file": ("tickets.csv", tickets_csv(), "text/csv")}
    response = harness.client.post("/api/sources", files=files)
    assert response.status_code in (200, 201), response.text
    return response.json()["table"]


def version_of(harness: Harness, job_id: int) -> int:
    with harness.sessions() as session:
        job = session.get(Job, job_id)
        assert job is not None and job.version is not None
        return job.version.number


def complete(harness: Harness, claim: dict[str, Any], kind: str, accuracy: float) -> None:
    outputs: dict[str, str] = {}
    result: dict[str, Any] = {"summary": {"epochs": 1, "device": "cpu"}}
    if kind == "train":
        outputs["adapter"] = harness.upload(fake_adapter(), "adapter", "tar", "adapter")
    else:
        result = {"metrics": TIMING, "answers": scored_answers(harness, claim["job_id"], accuracy)}
    body = {"token": claim["token"], "result": result, "outputs": outputs}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204


def fail(harness: Harness, claim: dict[str, Any]) -> None:
    body = {"token": claim["token"], "error": "out of memory", "retryable": False}
    assert harness.internal(f"/jobs/{claim['job_id']}/fail", body).status_code == 204


def worker(harness: Harness, scores: dict[int, float], failing: set[int] | None = None) -> Callable[[float], None]:
    def work(_seconds: float) -> None:
        for kind in ("train", "eval"):
            claim = harness.claim([kind])
            if claim is None:
                continue
            number = version_of(harness, claim["job_id"])
            if failing and number in failing:
                fail(harness, claim)
            else:
                complete(harness, claim, kind, scores.get(number, 0.5))

    return work


def builder_client(harness: Harness) -> TestClient:
    with harness.sessions() as session:
        made = int(session.scalar(select(func.count()).select_from(ApiKey)) or 0)
    return TestClient(harness.app, headers=bearer(management_key(harness, name=f"ci-{made}")["secret"]))


def runner(harness: Harness, said: list[str], scores: dict[int, float], **options: Any) -> Run:
    client = builder_client(harness)
    failing = options.pop("failing", None)
    return Run(client, said.append, wait=worker(harness, scores, failing), poll=0, **options)


def versions(harness: Harness) -> list[dict[str, Any]]:
    response = harness.client.get(f"/api/models/{SLUG}/versions")
    assert response.status_code == 200, response.text
    return sorted(response.json(), key=lambda item: item["number"])


def exported_recipe(harness: Harness) -> dict[str, Any] | None:
    found = parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text).recipe
    return found.model_dump(exclude_none=True, exclude_defaults=True) if found is not None else None


def job_count(harness: Harness) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.count()).select_from(Job)) or 0)


def test_a_full_file_parses_and_renders_back_to_the_same_file() -> None:
    text = """
name: Support triage
api_name: triage
description: Routes tickets to a team
tags: [team:support]
task: classify
base: qwen3-0.6b
labels: [billing, bug, account, feature]
instructions: |
  Pick the team for the ticket.
  Answer with the label only.
source:
  dataset: tickets
  tables: [tickets]
  input: text
  label: category
  skip_empty: true
steps:
  personal_data: mask
  max_tokens: 2000
graders:
  - name: label_accuracy
judge: qwen3-8b
recipe:
  epochs: 2
  rank: 32
target:
  min_score: 0.85
  thresholds: ["macro_f1 >= 0.8"]
test_examples:
  - input: I was charged twice
    expected: billing
  - messages:
      - {role: user, content: Hi}
      - {role: assistant, content: "Hello, what is wrong?"}
      - {role: user, content: The app crashes}
    expected: bug
"""
    found = parse(text)
    assert (found.address, found.dataset_slug, found.task) == ("triage", "tickets", "classify")
    assert found.source.template() == {"input_column": "text", "label_column": "category"}
    assert found.steps is not None and found.steps.max_tokens == 2000
    assert found.recipe is not None and (found.recipe.epochs, found.recipe.rank) == (2, 32)
    assert found.test_examples is not None and found.test_examples[1].turns()[-1]["content"] == "The app crashes"
    rendered = render(found)
    assert "instructions: |" in rendered and "teacher" not in rendered
    assert parse(rendered) == found


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (model_text(teacher="large-local"), "teacher: labelling by a teacher model is not built yet"),
        (model_text(golden="golden.jsonl"), "golden: list the test set under test_examples"),
        (model_text(task="text-to-sql"), "task: Text-to-SQL is written task: sql"),
        (model_text(task="answer"), "task: a model file cannot hold an Answer model and its index yet"),
        (model_text(task="sql", labels=None), "a Text-to-SQL model queries a database: name it under database"),
        (model_text(task="sql", labels=None, database={"demo": "shop", "connection": "a"}), "name one database"),
        (model_text(database={"demo": "shop"}), "database is for the sql task, not classify"),
        (model_text(steps=["strip_html"]), "steps: strip_html is not built yet"),
        (model_text(steps=["pii_scrub"]), "pii_scrub is written personal_data: mask"),
        (model_text(colour="blue"), "colour is not a field of a model file"),
        (model_text(task="general"), "labels are for the classify and custom tasks, not general"),
        (model_text(steps={"personal_data": "mask"}), "with sql, write them into the query"),
        (model_text(recipe="fast"), "saved recipes are not built yet"),
        (model_text(recipe={"start_version": 2}), "start_version names a version on one install"),
        (model_text(recipe={"rank": 0}), "recipe.rank: Input should be greater than or equal to 1"),
        (model_text(target={"metric": "label_accuracy"}), "give min_score too"),
        (model_text(target={"thresholds": ["fast please"]}), "is not a threshold"),
        (model_text(source={"input": "text", "label": "category"}), "name the source tables"),
        (model_text(source={"tables": ["tickets"], "input": "text"}), "name input and label"),
        (json.dumps({"policy": {"network": "offline"}}), "this looks like the install's settings file"),
        ("name: [unclosed", "not valid YAML"),
        ("- just a list", "a model file is a mapping"),
    ],
)
def test_a_file_is_refused_with_a_clear_reason(text: str, message: str) -> None:
    with pytest.raises(ModelFileError) as caught:
        parse(text)
    assert message in str(caught.value)


def test_test_examples_and_the_default_recipe_load_from_beside_the_file(tmp_path: Path) -> None:
    lines = [{"input": "I was charged twice", "expected": "billing"}, {"input": "It crashes", "expected": "bug"}]
    (tmp_path / "tests.jsonl").write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    found = parse(model_text(test_examples="tests.jsonl", recipe="default"), tmp_path)
    assert found.test_examples is not None and [item.expected for item in found.test_examples] == ["billing", "bug"]
    assert found.recipe is not None and found.recipe.model_dump(exclude_none=True) == {"method": "sft"}
    with pytest.raises(ModelFileError, match=r"no file missing\.jsonl"):
        parse(model_text(test_examples="missing.jsonl"), tmp_path)


def test_run_creates_the_model_trains_when_v0_misses_and_exits_zero_on_the_target(
    harness: Harness, tmp_path: Path
) -> None:
    table = upload_tickets(harness)
    path = write(tmp_path, model_text(source={"sql": f"SELECT text AS input, category AS label FROM {table}\n"}))
    said: list[str] = []
    assert runner(harness, said, {0: 0.5, 1: 0.9}).file(path) == MET
    assert said[0].startswith(f"{SLUG}: created {SLUG}")
    assert said[-1] == f"{SLUG}: v1 meets the target: label_accuracy is 0.9"
    found = versions(harness)
    assert [(item["number"], item["kind"], item["score"]) for item in found] == [(0, "prompt", 0.5), (1, "lora", 0.9)]
    assert found[1]["note"] == "minibrain run: v0 missed the target label_accuracy >= 0.85"
    detail = harness.client.get(f"/api/models/{SLUG}").json()
    assert detail["promotion"]["target"] == 0.85 and detail["promotion"]["thresholds"] == []
    jobs = job_count(harness)
    again: list[str] = []
    assert runner(harness, again, {}).file(path) == MET
    assert again == [f"{SLUG}: no changes", f"{SLUG}: v1 meets the target: label_accuracy is 0.9"]
    assert len(versions(harness)) == 2
    assert job_count(harness) == jobs


def test_run_stops_at_v0_when_it_already_meets_the_target(harness: Harness, tmp_path: Path) -> None:
    upload_tickets(harness)
    said: list[str] = []
    assert runner(harness, said, {0: 0.9}).file(write(tmp_path, model_text())) == MET
    assert said[-1] == f"{SLUG}: v0 meets the target: label_accuracy is 0.9"
    assert [item["kind"] for item in versions(harness)] == ["prompt"]


def test_test_examples_in_a_new_file_are_held_out_for_v0(harness: Harness, tmp_path: Path) -> None:
    upload_tickets(harness)
    examples = [{"input": "I was charged twice", "expected": "billing"}]
    said: list[str] = []
    assert runner(harness, said, {0: 0.9}).file(write(tmp_path, model_text(test_examples=examples))) == MET
    assert "test examples: 1 added, 0 removed" in said[0]
    assert [item["number"] for item in versions(harness)] == [0]
    assert versions(harness)[0]["dataset_version_rows"] == 200
    assert versions(harness)[0]["golden_set"] == {"number": 1, "examples": 1}


def test_run_without_a_target_scores_v0_and_stops(harness: Harness, tmp_path: Path) -> None:
    upload_tickets(harness)
    said: list[str] = []
    assert runner(harness, said, {0: 0.4}).file(write(tmp_path, model_text(target=None))) == MET
    assert said[-1] == f"{SLUG}: v0 is scored; the file sets no target"
    assert len(versions(harness)) == 1


def test_a_missed_target_exits_one_and_a_rerun_does_not_train_again(harness: Harness, tmp_path: Path) -> None:
    upload_tickets(harness)
    path = write(tmp_path, model_text(recipe={"epochs": 2}))
    said: list[str] = []
    assert runner(harness, said, {0: 0.5, 1: 0.6}).file(path) == MISSED
    assert said[-1] == f"{SLUG}: v1 misses the target: label_accuracy is 0.6"
    assert exported_recipe(harness) == {"epochs": 2.0}
    again: list[str] = []
    assert runner(harness, again, {}).file(path) == MISSED
    assert len(versions(harness)) == 2
    changed = write(tmp_path, model_text(recipe={"epochs": 3}))
    assert runner(harness, [], {2: 0.95}).file(changed) == MET
    assert [item["number"] for item in versions(harness)] == [0, 1, 2]
    assert exported_recipe(harness) == {"epochs": 3.0}


def test_a_failed_training_run_exits_three_and_a_rerun_trains_again(harness: Harness, tmp_path: Path) -> None:
    upload_tickets(harness)
    path = write(tmp_path, model_text())
    said: list[str] = []
    assert runner(harness, said, {0: 0.5}, failing={1}).file(path) == FAILED
    assert "out of memory" in said[-1]
    assert runner(harness, [], {2: 0.9}).file(path) == MET
    assert [item["status"] for item in versions(harness)] == ["ready", "failed", "ready"]


def test_refusals_exit_two(harness: Harness, tmp_path: Path) -> None:
    upload_tickets(harness)
    said: list[str] = []
    bad = write(tmp_path, model_text(teacher="large-local"))
    assert runner(harness, said, {}).file(bad) == REFUSED
    assert said == [f"{bad}: teacher: labelling by a teacher model is not built yet, so a model file cannot name one"]
    missing = write(tmp_path, model_text(source={"sql": "SELECT text AS input, category AS label FROM nowhere"}))
    said.clear()
    assert runner(harness, said, {}).file(missing) == REFUSED
    assert said[0].startswith(f"{SLUG}: the coordinator refused it (422)")
    viewer = TestClient(harness.app, headers=bearer(management_key(harness, "viewer", "watcher")["secret"]))
    said.clear()
    assert Run(viewer, said.append, poll=0).file(write(tmp_path, model_text())) == REFUSED
    assert said == [f"{SLUG}: the coordinator refused it (403): This needs the Builder role"]
    latency = write(tmp_path, model_text(target={"min_score": 0.85, "thresholds": ["latency_p95_ms <= 300"]}))
    said.clear()
    assert runner(harness, said, {}).file(latency) == REFUSED
    assert said == [
        f"{SLUG}: the coordinator refused it (409): target: latency_p95_ms is not a metric this model's graders "
        f"produce, so no "
        "version could meet it; pick one of label_accuracy, macro_f1"
    ]
    assert harness.client.get(f"/api/models/{SLUG}").status_code == 404


def test_the_timeout_gives_up_with_exit_three(harness: Harness, tmp_path: Path) -> None:
    upload_tickets(harness)
    said: list[str] = []
    found = runner(harness, said, {}, timeout=0)
    found.wait = lambda _seconds: None
    assert found.file(write(tmp_path, model_text())) == FAILED
    assert said[-1] == f"{SLUG}: gave up waiting after 0 seconds; the jobs keep running"


def ui_model(harness: Harness) -> dict[str, Any]:
    table = upload_tickets(harness)
    body = {"name": "Tickets", "sql": f"SELECT text AS input, category AS label FROM {table}"}
    dataset = harness.client.post("/api/datasets", json=body)
    assert dataset.status_code == 201, dataset.text
    created = harness.client.post(
        "/api/models",
        json={
            "name": "Support triage",
            "preset": "classify",
            "dataset": dataset.json()["slug"],
            "instructions": "Pick one team.",
            "promotion": {"target": 0.8, "beats_live": False},
        },
    )
    assert created.status_code == 201, created.text
    example = {"messages": [{"role": "user", "content": "Refund please"}], "expected": "billing"}
    assert harness.client.post(f"/api/models/{SLUG}/test-examples", json=example).status_code == 201
    return created.json()


def test_a_model_made_in_the_ui_exports_and_runs_back_with_no_changes(harness: Harness, tmp_path: Path) -> None:
    ui_model(harness)
    download = harness.client.get(f"/api/models/{SLUG}/minibrain.yaml")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/yaml")
    assert download.headers["content-disposition"] == 'attachment; filename="minibrain.yaml"'
    exported = parse(download.text)
    assert exported == ModelFileSpec.model_validate(harness.client.get(f"/api/models/{SLUG}/file").json())
    assert exported.source.dataset == "tickets" and exported.source.sql is not None
    assert exported.target is not None and exported.target.min_score == 0.8 and exported.target.beats_live is False
    assert exported.test_examples is not None and exported.test_examples[0].input == "Refund please"
    assert exported.labels == sorted(LABELS)
    body = exported.model_dump(mode="json", by_alias=True)
    applied = harness.client.put(f"/api/models/{SLUG}/file", json=body)
    assert applied.status_code == 200, applied.text
    assert applied.json()["changes"] == []
    assert parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text) == exported


def test_changes_in_the_file_reach_the_model(harness: Harness, tmp_path: Path) -> None:
    ui_model(harness)
    exported = parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text)
    examples = [{"input": "It crashes", "expected": "bug"}]
    changed = exported.model_copy(
        update={
            "description": "Routes tickets",
            "instructions": "Pick the team.",
            "test_examples": parse(model_text(test_examples=examples)).test_examples,
            "target": parse(model_text(target={"min_score": 0.9})).target,
        }
    )
    applied = harness.client.put(f"/api/models/{SLUG}/file", json=changed.model_dump(mode="json", by_alias=True))
    assert applied.status_code == 200, applied.text
    assert applied.json()["changes"] == [
        "description",
        "instructions",
        "test examples: 1 added, 1 removed",
        "target: label_accuracy >= 0.9",
    ]
    now = parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text)
    assert now.test_examples == changed.test_examples and now.instructions == "Pick the team."
    kept = changed.model_copy(update={"test_examples": None})
    applied = harness.client.put(f"/api/models/{SLUG}/file", json=kept.model_dump(mode="json", by_alias=True))
    assert applied.json()["changes"] == []
    assert len(harness.client.get(f"/api/models/{SLUG}/test-examples").json()) == 1


def test_columns_and_steps_round_trip(harness: Harness, tmp_path: Path) -> None:
    table = upload_tickets(harness)
    source = {"dataset": "tickets", "tables": [table], "input": "text", "label": "category", "skip_empty": True}
    path = write(tmp_path, model_text(source=source, steps={"personal_data": "mask", "per_label": 40}))
    assert runner(harness, [], {0: 0.9}).file(path) == MET
    dataset = listed_dataset(harness.client, "tickets")
    assert dataset["mode"] == "columns" and dataset["mapping"]["cleanup"]["per_label"] == 40
    exported = parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text)
    assert exported.source == parse(path.read_text()).source
    assert exported.steps is not None and exported.steps.model_dump(exclude_none=True) == {
        "personal_data": "mask",
        "per_label": 40,
    }
    said: list[str] = []
    assert runner(harness, said, {}).file(path) == MET
    assert said[0] == f"{SLUG}: no changes"


def test_a_new_query_saves_a_new_dataset_version(harness: Harness, tmp_path: Path) -> None:
    table = upload_tickets(harness)
    path = write(tmp_path, model_text(source={"sql": f"SELECT text AS input, category AS label FROM {table}"}))
    assert runner(harness, [], {0: 0.9}).file(path) == MET
    narrower = f"SELECT text AS input, category AS label FROM {table} WHERE category <> 'feature'"
    said: list[str] = []
    narrowed = write(tmp_path, model_text(labels=["account", "billing", "bug"], source={"sql": narrower}))
    assert runner(harness, said, {1: 0.9}).file(narrowed) == MET
    assert said[0] == f"{SLUG}: answers; data: dataset version v2"
    assert [item["dataset_version_number"] for item in versions(harness)] == [1, 2]


def test_the_file_names_its_model(harness: Harness) -> None:
    upload_tickets(harness)
    body = parse(model_text()).model_dump(mode="json", by_alias=True)
    refused = harness.client.put("/api/models/other/file", json=body)
    assert refused.status_code == 409 and refused.json()["detail"] == f"the file is for {SLUG}, not other"
    viewer = harness.person(Role.VIEWER)
    assert viewer.get(f"/api/models/{SLUG}/minibrain.yaml").status_code in (403, 404)


def test_a_model_never_switches_base_or_dataset_from_a_file(harness: Harness, tmp_path: Path) -> None:
    ui_model(harness)
    exported = parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text)
    moved = exported.model_copy(update={"base": "another-base"})
    refused = harness.client.put(f"/api/models/{SLUG}/file", json=moved.model_dump(mode="json", by_alias=True))
    assert refused.status_code == 409 and "not another-base" in refused.json()["detail"]
    other = exported.source.model_copy(update={"dataset": "elsewhere"})
    switched = exported.model_copy(update={"source": other})
    refused = harness.client.put(f"/api/models/{SLUG}/file", json=switched.model_dump(mode="json", by_alias=True))
    assert refused.status_code == 409 and "never switches dataset" in refused.json()["detail"]
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        assert session.scalar(select(func.count()).select_from(Version).where(Version.model_id == model.id)) == 1


def run_command(folder: Path, url: str, secret: str) -> subprocess.Popen[str]:
    environment = os.environ | {"MINIBRAIN_API_KEY": secret, "MINIBRAIN_URL": url}
    return subprocess.Popen(
        [sys.executable, "-m", "minibrain.cli", "run", "minibrain.yaml", "--poll", "0.2"],
        cwd=folder,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def test_minibrain_run_works_from_the_command_line_as_in_ci(harness: Harness, tmp_path: Path) -> None:
    upload_tickets(harness)
    write(tmp_path, model_text())
    secret = management_key(harness, name="ci-pipeline")["secret"]
    work = worker(harness, {0: 0.5, 1: 0.6})
    with served(harness) as url:
        process = run_command(tmp_path, url, secret)
        deadline = time.monotonic() + 90
        while process.poll() is None and time.monotonic() < deadline:
            work(0)
            time.sleep(0.1)
        out, err = process.communicate(timeout=30)
    assert process.returncode == MISSED, err
    lines = out.splitlines()
    trace = lines[0].removeprefix(f"{SLUG}: trace ")
    assert len(trace) == 32
    assert lines[1].startswith(f"{SLUG}: created {SLUG}")
    assert lines[-1] == f"{SLUG}: v1 misses the target: label_accuracy is 0.6"
    with harness.sessions() as session:
        started = (
            select(Job.kind, Job.version_number, Job.trace_id)
            .where(Job.model_slug == SLUG, Job.kind.in_(["eval", "train"]))
            .order_by(Job.id)
        )
        jobs = [tuple(row) for row in session.execute(started)]
    assert jobs[:2] == [("eval", 0, trace), ("train", 1, trace)]


def test_minibrain_run_needs_a_key(tmp_path: Path) -> None:
    environment = {name: value for name, value in os.environ.items() if name != "MINIBRAIN_API_KEY"}
    write(tmp_path, model_text())
    done = subprocess.run(
        [sys.executable, "-m", "minibrain.cli", "run", "minibrain.yaml"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == REFUSED and "MINIBRAIN_API_KEY" in done.stderr and done.stdout == ""


def test_the_file_target_is_the_model_target_and_keeps_the_rest_of_the_deploy_rule(harness: Harness) -> None:
    ui_model(harness)
    rule = {"target": 0.8, "requires_target": False, "beats_live": False, "general_drop": 0.02}
    assert harness.client.put(f"/api/models/{SLUG}/promotion", json=rule).status_code == 200
    exported = parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text)
    assert exported.target is not None
    assert (exported.target.min_score, exported.target.required, exported.target.general_drop) == (0.8, False, 0.02)
    applied = harness.client.put(f"/api/models/{SLUG}/file", json=exported.model_dump(mode="json", by_alias=True))
    assert applied.json()["changes"] == []
    target = parse(model_text(target={"min_score": 0.7, "metric": "macro_f1"})).target
    other = exported.model_copy(update={"target": target})
    applied = harness.client.put(f"/api/models/{SLUG}/file", json=other.model_dump(mode="json", by_alias=True))
    assert applied.json()["changes"] == ["target: macro_f1 >= 0.7"]
    promotion = harness.client.get(f"/api/models/{SLUG}").json()["promotion"]
    assert promotion["target"] is None
    assert promotion["thresholds"] == [{"metric": "macro_f1", "op": ">=", "value": 0.7}]
