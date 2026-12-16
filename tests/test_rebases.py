import hashlib
import json
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.jobs.queue import enqueue
from minibrain.models.hardware import GIB
from minibrain.registry.models import BaseModel, Job, JobKind, JobStatus, Model, Version, VersionStatus
from minibrain.tasks.rebasing import carried_settings, continued_refusal
from tests.conftest import LABELS, Harness, blank_dataset, fake_adapter, give_data, scored_answers
from tests.test_flow import TIMING
from tests.test_switch_base import GGUF, add_gguf
from tests.test_teardown import BASE, add_base, events
from tests.test_training_plan import register, worker_hardware

FULL = "qwen3-0.6b"
TRIAGE = "support-triage"
BILLING = "billing-router"
CHAT_TEMPLATE = (
    "{% for message in messages %}<|im_start|>{{ message['role'] }}\n{{ message['content'] }}<|im_end|>\n"
    "{% endfor %}{% if add_generation_prompt %}<|im_start|>assistant\n{% endif %}"
)
NO_SYSTEM_TEMPLATE = (
    "{% if messages[0]['role'] == 'system' %}{{ raise_exception('System role not supported') }}{% endif %}"
    + CHAT_TEMPLATE
)


def add_chat_base(harness: Harness, template: str = CHAT_TEMPLATE) -> None:
    folder = add_base(harness)
    data = json.dumps({"chat_template": template, "eos_token": "<|im_end|>"}).encode()
    (folder / "tokenizer_config.json").write_bytes(data)
    with harness.sessions() as session:
        base = session.get(BaseModel, BASE)
        assert base is not None
        entry = {"path": "tokenizer_config.json", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        base.files = [*base.files, entry]
        session.commit()


def create(harness: Harness, name: str, base: str = FULL) -> str:
    body = {"dataset": blank_dataset(harness.client), "name": name, "preset": "classify", "labels": list(LABELS)}
    created = harness.client.post("/api/models", json=body | {"base_model": base})
    assert created.status_code == 201, created.text
    slug = created.json()["slug"]
    give_data(harness, slug, name=f"{slug}.csv")
    assert harness.client.post(f"/api/models/{slug}/dataset-versions").status_code == 201
    return slug


def job_slug(harness: Harness, job_id: int) -> str:
    with harness.sessions() as session:
        job = session.get(Job, job_id)
        assert job is not None and job.model_slug is not None
        return job.model_slug


def finish(harness: Harness, kind: str, scores: dict[str, float] | None = None) -> str:
    claim = harness.claim([kind])
    assert claim is not None, f"no {kind} job queued"
    slug = job_slug(harness, claim["job_id"])
    outputs: dict[str, str] = {}
    result: dict[str, Any] = {"summary": {"epochs": 1, "rank": 8, "learning_rate": 0.0003}}
    if kind == "train":
        outputs["adapter"] = harness.upload(fake_adapter(), "adapter", "tar", "adapter")
    else:
        accuracy = (scores or {}).get(slug, 0.5)
        result = {"metrics": TIMING, "answers": scored_answers(harness, claim["job_id"], accuracy)}
    body = {"token": claim["token"], "result": result, "outputs": outputs}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    return slug


def finish_all(harness: Harness, kind: str, scores: dict[str, float] | None = None) -> list[str]:
    done: list[str] = []
    while True:
        queued = harness.client.get("/api/jobs", params={"kind": kind, "status": "queued"}).json()
        if not queued["items"]:
            return done
        done.append(finish(harness, kind, scores))


def train(harness: Harness, slug: str, accuracy: float) -> None:
    created = harness.client.post(f"/api/models/{slug}/versions", json={"kind": "lora", "max_rows": 100, "rank": 8})
    assert created.status_code == 201, created.text
    assert finish(harness, "train") == slug
    assert finish(harness, "eval", {slug: accuracy}) == slug


def promote(harness: Harness, slug: str, number: int) -> Any:
    return harness.client.post(f"/api/models/{slug}/versions/{number}/promote")


def prompted(harness: Harness, name: str, base: str = FULL) -> str:
    slug = create(harness, name, base)
    created = harness.client.post(f"/api/models/{slug}/versions", json={"kind": "prompt"})
    assert created.status_code == 201, created.text
    assert finish(harness, "eval", {slug: 0.5}) == slug
    return slug


def live_trained(harness: Harness, name: str, accuracy: float) -> str:
    slug = create(harness, name)
    train(harness, slug, accuracy)
    assert promote(harness, slug, 1).status_code == 200
    return slug


def start(harness: Harness, base: str = BASE, models: list[str] | None = None, client: Any = None) -> Any:
    body: dict[str, Any] = {"base_model": base}
    if models is not None:
        body["models"] = models
    return (client or harness.client).post("/api/rebases", json=body)


def by_model(detail: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["model"]: item for item in detail["models"]}


def read(harness: Harness, rebase_id: int) -> dict[str, dict[str, Any]]:
    response = harness.client.get(f"/api/rebases/{rebase_id}")
    assert response.status_code == 200, response.text
    return by_model(response.json())


def model_row(harness: Harness, slug: str) -> Model:
    with harness.sessions() as session:
        found = session.scalar(select(Model).where(Model.slug == slug))
        assert found is not None
        session.expunge(found)
        return found


def version_of(harness: Harness, slug: str, number: int) -> dict[str, Any]:
    found = harness.client.get(f"/api/models/{slug}/versions").json()
    return next(item for item in found if item["number"] == number)


def test_a_rebase_rebuilds_every_model_compares_it_and_promotes_only_on_request(harness: Harness) -> None:
    triage = live_trained(harness, "Support Triage", 0.9)
    billing = live_trained(harness, "Billing Router", 0.5)
    intents = prompted(harness, "Intent Sorter")
    assert promote(harness, intents, 1).status_code == 200
    add_chat_base(harness)
    preview = harness.client.get("/api/rebases/plan", params={"base": BASE})
    assert preview.status_code == 200, preview.text
    planned = by_model(preview.json())
    assert (planned[triage]["source"], planned[triage]["kind"], planned[triage]["source_live"]) == (1, "lora", True)
    assert planned[intents]["kind"] == "prompt" and planned[intents]["method_label"] == "Instructions only"
    assert all(item["skip"] is None for item in planned.values())
    started = start(harness)
    assert started.status_code == 201, started.text
    rebase = started.json()
    assert (rebase["base_model"], rebase["base_name"]) == (BASE, "Tiny")
    items = by_model(rebase)
    assert {items[slug]["state"] for slug in (triage, billing)} == {"queued"}
    assert items[intents]["state"] == "scoring"
    assert items[triage]["version"]["base_model"] == BASE and items[triage]["source"]["number"] == 1
    with harness.sessions() as session:
        rebuilt = session.scalar(select(Version).join(Model).where(Model.slug == triage, Version.number == 2))
        assert rebuilt is not None
        assert (rebuilt.base_model, rebuilt.from_version, rebuilt.kind) == (BASE, 1, "lora")
        assert rebuilt.recipe["rank"] == 8 and rebuilt.recipe["learning_rate"] == 0.0003
        assert rebuilt.note == f"Rebuilt on Tiny from v1 (rebase #{rebase['id']})"
        job = session.scalar(select(Job).where(Job.version_id == rebuilt.id))
        assert job is not None and job.params["base_model"] == BASE
    assert model_row(harness, triage).base_model == FULL
    assert sorted(finish_all(harness, "train")) == sorted([triage, billing])
    assert read(harness, rebase["id"])[triage]["state"] == "scoring"
    finish_all(harness, "eval", {triage: 0.5, billing: 0.9, intents: 0.75})
    items = read(harness, rebase["id"])
    loser, winner = items[triage], items[billing]
    assert loser["state"] == "below_rule" and "beats the live version" in (loser["reason"] or "")
    assert loser["promote_refusal"] is not None and loser["delta"] == pytest.approx(-0.4, abs=0.05)
    assert winner["state"] == "passes" and winner["promote_refusal"] is None
    assert winner["version"]["latency_p50_ms"] == 40.0 and winner["source"]["latency_p50_ms"] == 40.0
    assert winner["promotion"]["passed"] is True
    assert items[intents]["state"] == "passes"
    assert model_row(harness, billing).base_model == FULL
    assert model_row(harness, billing).current_version == 1
    refused = promote(harness, triage, 2)
    assert refused.status_code == 409 and "deploy rule" in refused.json()["detail"]
    assert version_of(harness, billing, 2)["base_refusal"] is None
    made_live = promote(harness, billing, 2)
    assert made_live.status_code == 200, made_live.text
    moved = model_row(harness, billing)
    assert (moved.base_model, moved.current_version) == (BASE, 2)
    assert model_row(harness, triage).base_model == FULL
    items = read(harness, rebase["id"])
    assert items[billing]["state"] == "live" and items[billing]["promoted_by"] == "admin@example.com"
    assert "was made on" in (version_of(harness, billing, 1)["base_refusal"] or "")
    summary = harness.client.get("/api/rebases", params={"base": BASE}).json()
    assert [item["id"] for item in summary] == [rebase["id"]]
    assert summary[0]["counts"] == {"models": 3, "rebuilding": 0, "passes": 1, "live": 1, "failed": 0, "skipped": 0}


def test_every_start_and_promotion_is_audited(harness: Harness) -> None:
    triage = live_trained(harness, "Support Triage", 0.5)
    add_chat_base(harness)
    rebase = start(harness).json()
    [started] = events(harness, "rebase.start")
    assert started.target == f"rebase:{rebase['id']}"
    assert started.detail["base"] == BASE
    assert started.detail["models"] == [{"model": triage, "from_version": 1, "version": 2}]
    created = [event for event in events(harness, "version.create") if event.target == f"{triage}@2"]
    assert created[0].detail["rebase"] == rebase["id"]
    started_text = harness.client.get(f"/api/models/{triage}/activity").json()["events"][0]["text"]
    assert started_text == f"started rebuilding v2 on Tiny (rebase #{rebase['id']})"
    finish(harness, "train")
    finish(harness, "eval", {triage: 0.9})
    assert promote(harness, triage, 2).status_code == 200
    [promoted] = events(harness, "rebase.promote")
    assert promoted.target == f"rebase:{rebase['id']}"
    assert (promoted.detail["model"], promoted.detail["version"], promoted.detail["previous"]) == (triage, 2, 1)
    [moved] = events(harness, "model.base_change")
    assert (moved.detail["from"], moved.detail["to"], moved.detail["rebase"]) == (FULL, BASE, rebase["id"])
    activity = harness.client.get(f"/api/models/{triage}/activity").json()["events"]
    texts = [event["text"] for event in activity]
    assert texts[:3] == ["deployed v2", "switched the base to Tiny", "rebuilt v2"]
    audit = harness.client.get("/api/audit", params={"action": "rebase.start"}).json()
    assert audit["events"][0]["target_ref"] == {"kind": "rebase", "key": str(rebase["id"]), "live": True}


def test_a_model_whose_new_base_fits_no_machine_is_skipped_with_the_reason(harness: Harness) -> None:
    add_chat_base(harness)
    trained = create(harness, "Support Triage", base=BASE)
    train(harness, trained, 0.6)
    prompt_only = prompted(harness, "Intent Sorter", base=BASE)
    register(harness, worker_hardware(2 * GIB, accelerator="cpu"))
    started = start(harness, FULL)
    assert started.status_code == 201, started.text
    items = by_model(started.json())
    assert items[trained]["state"] == "skipped"
    assert (items[trained]["reason"] or "").startswith("Qwen3 0.6B does not fit for training on Test CPU")
    assert items[trained]["version"] is None
    assert items[prompt_only]["state"] == "scoring"
    [event] = events(harness, "rebase.start")
    assert event.detail["skipped"][0]["model"] == trained
    nothing = start(harness, FULL, [trained])
    assert nothing.status_code == 409
    assert nothing.json()["detail"].startswith("Nothing to rebuild. Support Triage: Qwen3 0.6B does not fit")


def test_cancelling_stops_the_rebuild_and_is_audited(harness: Harness) -> None:
    triage = live_trained(harness, "Support Triage", 0.6)
    billing = live_trained(harness, "Billing Router", 0.6)
    add_chat_base(harness)
    rebase = start(harness).json()
    cancelled = harness.client.post(f"/api/rebases/{rebase['id']}/cancel", json={"models": [triage]})
    assert cancelled.status_code == 200, cancelled.text
    items = by_model(cancelled.json())
    assert items[triage]["state"] == "cancelled" and items[billing]["state"] == "queued"
    [job_event] = [event for event in events(harness, "job.cancel") if event.detail.get("reason") == "rebase"]
    assert job_event.detail["rebase"] == rebase["id"] and job_event.detail["model"] == triage
    [event] = events(harness, "rebase.cancel")
    assert event.detail["models"] == [triage]
    again = harness.client.post(f"/api/rebases/{rebase['id']}/cancel", json={"models": [triage]})
    assert again.status_code == 409
    claim = harness.claim(["train"])
    assert claim is not None
    assert harness.client.post(f"/api/rebases/{rebase['id']}/cancel").status_code == 200
    assert read(harness, rebase["id"])[billing]["state"] == "cancelling"
    unknown = harness.client.post(f"/api/rebases/{rebase['id']}/cancel", json={"models": ["nope"]})
    assert unknown.status_code == 404
    jobs = harness.client.get("/api/jobs", params={"kind": "train"}).json()["items"]
    detail = harness.client.get(f"/api/jobs/{jobs[0]['id']}").json()
    assert detail["rebase"] == rebase["id"]


def test_models_that_cannot_be_rebuilt_say_why(harness: Harness) -> None:
    add_chat_base(harness)
    triage = live_trained(harness, "Support Triage", 0.6)
    on_target = prompted(harness, "Billing Router", base=BASE)
    first = start(harness, models=[triage, on_target])
    assert first.status_code == 201, first.text
    items = by_model(first.json())
    assert items[on_target]["state"] == "skipped" and items[on_target]["reason"] == "v1 already runs on Tiny."
    busy = harness.client.get("/api/rebases/plan", params={"base": BASE, "model": [triage]}).json()
    assert busy["models"][0]["skip"] == f"v2 is still being rebuilt in rebase #{first.json()['id']}."
    missing = start(harness, "nope")
    assert missing.status_code == 409 and "not a base model on this install" in missing.json()["detail"]


def test_only_builders_start_or_cancel_and_viewers_can_read(harness: Harness) -> None:
    live_trained(harness, "Support Triage", 0.6)
    add_chat_base(harness)
    viewer = harness.person(Role.VIEWER)
    assert start(harness, client=viewer).status_code == 403
    assert viewer.get("/api/rebases/plan", params={"base": BASE}).status_code == 403
    started = start(harness, client=harness.person(Role.BUILDER))
    assert started.status_code == 201
    rebase_id = started.json()["id"]
    assert viewer.get(f"/api/rebases/{rebase_id}").status_code == 200
    assert viewer.get("/api/rebases").status_code == 200
    assert viewer.post(f"/api/rebases/{rebase_id}/cancel").status_code == 403
    assert harness.client.get("/api/rebases/999").status_code == 404


def test_the_recipe_carries_the_learning_settings_and_refuses_continued_runs() -> None:
    version = Version(number=4, kind="lora", status="ready", base_model=FULL, method="sft")
    version.recipe = {"rank": 32, "alpha": 64, "epochs": 2, "learning_rate": 1e-4, "strategy": "qlora", "seq_len": 512}
    assert carried_settings(version) == {"method": "sft", "rank": 32, "epochs": 2, "learning_rate": 1e-4}
    version.recipe = {"rank": 16, "alpha": 16}
    assert carried_settings(version)["alpha"] == 16
    assert continued_refusal(version) is None
    version.method = "dpo"
    version.recipe = {"start_version": 2}
    assert (continued_refusal(version) or "").startswith("v4 continued v2 with Preference tuning (DPO)")


def test_a_failed_rebuild_shows_the_reason_and_retries(harness: Harness) -> None:
    triage = live_trained(harness, "Support Triage", 0.6)
    add_chat_base(harness)
    rebase = start(harness).json()
    claim = harness.claim(["train"])
    assert claim is not None
    body = {"token": claim["token"], "error": "out of memory", "retryable": False}
    assert harness.internal(f"/jobs/{claim['job_id']}/fail", body).status_code == 204
    failed = read(harness, rebase["id"])[triage]
    assert (failed["state"], failed["reason"], failed["job_id"]) == ("failed", "out of memory", claim["job_id"])
    assert harness.client.get("/api/rebases").json()[0]["counts"]["failed"] == 1
    assert harness.client.post(f"/api/models/{triage}/versions/2/retry").status_code == 201
    assert read(harness, rebase["id"])[triage]["state"] == "queued"
    finish(harness, "train")
    finish(harness, "eval", {triage: 0.9})
    assert read(harness, rebase["id"])[triage]["state"] == "passes"


def test_deleted_versions_and_models_show_as_removed(harness: Harness) -> None:
    triage = live_trained(harness, "Support Triage", 0.6)
    billing = live_trained(harness, "Billing Router", 0.6)
    add_chat_base(harness)
    rebase = start(harness).json()
    finish_all(harness, "train")
    finish_all(harness, "eval", {triage: 0.9, billing: 0.9})
    assert harness.client.delete(f"/api/models/{triage}/versions/2").status_code == 204
    deleted = harness.client.delete(f"/api/models/{billing}", params={"undeploy": True})
    assert deleted.status_code == 202, deleted.text
    harness.settle()
    items = read(harness, rebase["id"])
    assert (items[triage]["state"], items[triage]["reason"]) == ("removed", "v2 was deleted.")
    assert (items[billing]["state"], items[billing]["model_deleted"]) == ("removed", True)


def test_a_serve_only_base_rebuilds_prompt_only_versions_and_skips_trained_ones(harness: Harness) -> None:
    trained = live_trained(harness, "Support Triage", 0.6)
    prompt_only = prompted(harness, "Intent Sorter")
    add_gguf(harness)
    items = by_model(start(harness, GGUF).json())
    assert items[trained]["state"] == "skipped"
    assert (items[trained]["reason"] or "").startswith("Qwen3 0.6B Q8_0 is GGUF, which serves only.")
    assert items[prompt_only]["state"] == "scoring"
    assert items[prompt_only]["version"]["kind"] == "prompt"


def test_a_base_whose_chat_template_fails_parity_rebuilds_prompt_only_versions_and_skips_trained_ones(
    harness: Harness,
) -> None:
    trained = live_trained(harness, "Support Triage", 0.6)
    prompt_only = prompted(harness, "Intent Sorter")
    add_chat_base(harness, NO_SYSTEM_TEMPLATE)
    planned = by_model(harness.client.get("/api/rebases/plan", params={"base": BASE}).json())
    reason = "Tiny's chat template fails on a conversation with instructions: System role not supported"
    assert (planned[trained]["skip"] or "").startswith(reason)
    items = by_model(start(harness).json())
    assert (items[trained]["state"], (items[trained]["reason"] or "").startswith(reason)) == ("skipped", True)
    assert items[prompt_only]["state"] == "scoring"


def test_placement_can_be_asked_for_the_rebuilt_versions_base(harness: Harness) -> None:
    triage = live_trained(harness, "Support Triage", 0.6)
    add_chat_base(harness)
    here = harness.client.get(f"/api/models/{triage}/placement").json()
    there = harness.client.get(f"/api/models/{triage}/placement", params={"base": BASE}).json()
    assert here["pools"][0]["fit"]["needed_bytes"] != there["pools"][0]["fit"]["needed_bytes"]


def test_a_rebuilt_version_is_scored_on_the_test_examples_of_the_version_it_rebuilds(harness: Harness) -> None:
    triage = live_trained(harness, "Support Triage", 0.9)
    added = harness.client.post(
        f"/api/models/{triage}/test-examples",
        json={"messages": [{"role": "user", "content": "New case"}], "expected": "billing"},
    )
    assert added.status_code == 201, added.text
    add_chat_base(harness)
    assert start(harness).status_code == 201
    with harness.sessions() as session:
        source = session.scalar(select(Version).join(Model).where(Model.slug == triage, Version.number == 1))
        rebuilt = session.scalar(select(Version).join(Model).where(Model.slug == triage, Version.number == 2))
        assert source is not None and rebuilt is not None
        assert rebuilt.golden_set_id == source.golden_set_id


def test_a_rebuild_scoring_its_sql_can_be_cancelled(harness: Harness) -> None:
    triage = live_trained(harness, "Support Triage", 0.6)
    add_chat_base(harness)
    rebase = start(harness).json()
    with harness.sessions() as session:
        [job] = session.scalars(select(Job).where(Job.kind == JobKind.TRAIN, Job.status == JobStatus.QUEUED)).all()
        version = session.get(Version, job.version_id)
        assert version is not None
        job.status = JobStatus.SUCCEEDED
        version.status = VersionStatus.EVALUATING
        sql = enqueue(session, JobKind.SQL, {}, version.model_id, version.id)
        session.commit()
        sql_id = sql.id
    assert read(harness, rebase["id"])[triage]["job_id"] == sql_id
    cancelled = harness.client.post(f"/api/rebases/{rebase['id']}/cancel", json={"models": [triage]})
    assert cancelled.status_code == 200, cancelled.text
    with harness.sessions() as session:
        stopped = session.get(Job, sql_id)
        assert stopped is not None and (stopped.status == JobStatus.CANCELLED or stopped.cancel_requested)
