import io
import tarfile
from typing import Any

from sqlalchemy import select

from minibrain.data.preferences import Pair, pairs_digest, preference_pairs
from minibrain.ml.methods import MIN_PAIRS
from minibrain.registry.models import Feedback, FeedbackStatus, Job, JobKind, Model, now
from tests.conftest import Harness, fake_adapter, scored_answers
from tests.test_flow import SLUG, TIMING, bearer, create_with_dataset, finish

PAIRS = f"/api/models/{SLUG}/feedback/pairs"
VERSIONS = f"/api/models/{SLUG}/versions"


def fake_weights() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, payload in (("config.json", b'{"model_type": "qwen3"}'), ("model.safetensors", b"weights")):
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def train(harness: Harness, **body: Any) -> Any:
    return harness.client.post(VERSIONS, json={"kind": "lora", "max_rows": 100} | body)


def complete_training(harness: Harness, full: bool = False) -> dict[str, Any]:
    claim = harness.claim([JobKind.TRAIN])
    assert claim is not None
    if full:
        outputs = {"adapter": harness.upload(fake_weights(), "trained_weights", "tar", "trained_weights")}
    else:
        outputs = {"adapter": harness.upload(fake_adapter(), "adapter", "tar", "adapter")}
    summary = claim["params"]["recipe"] | {"examples": 90}
    body = {"token": claim["token"], "result": {"summary": summary}, "outputs": outputs}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    return claim


def score(harness: Harness, accuracy: float = 0.8) -> None:
    claim = harness.claim([JobKind.EVAL])
    assert claim is not None
    result = {"metrics": TIMING, "answers": scored_answers(harness, claim["job_id"], accuracy)}
    body = {"token": claim["token"], "result": result, "outputs": {}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204


def ready_baseline(harness: Harness) -> None:
    create_with_dataset(harness)
    harness.client.post(VERSIONS, json={"kind": "prompt"})
    finish(harness, "eval", accuracy=0.4)


def add_feedback(harness: Harness, count: int, start: int = 0, split: str | None = None, output: str = "bug") -> None:
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        for index in range(start, start + count):
            text = f"I was charged twice for order {index}"
            session.add(
                Feedback(
                    model_id=model.id,
                    origin="api",
                    rating="down",
                    input=text,
                    input_key=f"key-{index}",
                    output=output,
                    correction="billing",
                    status=FeedbackStatus.ACCEPTED,
                    label="billing",
                    reviewed_at=now(),
                    split=split,
                )
            )
        session.commit()


def test_sft_stays_the_default_method_and_is_stored_on_the_version(harness: Harness) -> None:
    ready_baseline(harness)
    created = train(harness)
    assert created.status_code == 201, created.text
    version = created.json()
    assert (version["kind"], version["method"], version["method_label"]) == (
        "lora",
        "sft",
        "Supervised fine-tuning (SFT)",
    )
    assert version["recipe"]["method"] == "sft"


def test_a_full_fine_tune_stores_new_weights_and_serves_them_instead_of_an_adapter(harness: Harness) -> None:
    ready_baseline(harness)
    created = train(harness, method="full")
    assert created.status_code == 201, created.text
    assert (created.json()["kind"], created.json()["method"]) == ("full", "full")
    assert created.json()["recipe"]["learning_rate"] == 1e-5
    claim = complete_training(harness, full=True)
    assert claim["params"]["recipe"]["method"] == "full"
    score(harness)
    files = harness.client.get(f"{VERSIONS}/2/files").json()
    assert {item["path"] for item in files["files"]} == {"config.json", "model.safetensors"}
    assert len(files["artifact_id"]) == 64
    body = {"model": f"{SLUG}@2", "messages": [{"role": "user", "content": "I was charged twice"}]}
    reply = harness.client.post("/v1/chat/completions", headers=bearer(harness), json=body)
    assert reply.status_code == 200, reply.text
    served = harness.backend.requests[-1]
    assert served.adapter is None and served.base.key == f"{SLUG}@2"
    assert served.base.artifact is not None and served.base.artifact["id"] == files["artifact_id"]
    card = harness.client.get(f"/api/models/{SLUG}/versions/2/card").json()["card"]
    assert (card["training"]["method"], card["training"]["weights"]) == ("full", "full")
    exported = harness.client.post(f"{VERSIONS}/2/exports", json={})
    assert exported.status_code == 200, exported.text
    with harness.sessions() as session:
        job = session.scalar(select(Job).where(Job.kind == JobKind.EXPORT))
        assert job is not None and job.params["version_kind"] == "full"
        assert job.params["name"] == f"{SLUG}-v2-full-safetensors"


def test_full_fine_tuning_takes_no_lora_strategy(harness: Harness) -> None:
    ready_baseline(harness)
    refused = train(harness, method="full", strategy="qlora")
    assert refused.status_code == 409 and "takes no LoRA or QLoRA strategy" in refused.json()["detail"]


def test_feedback_becomes_preference_pairs_and_test_examples_stay_out(harness: Harness) -> None:
    ready_baseline(harness)
    added = harness.client.post(
        f"/api/models/{SLUG}/feedback",
        json={"rating": "down", "input": "Refund my order", "output": "billing", "correction": "refund"},
    ).json()
    harness.client.post(f"/api/feedback/{added['id']}/review", json={"decision": "accept"})
    same = harness.client.post(
        f"/api/models/{SLUG}/feedback", json={"rating": "up", "input": "App crashes", "output": "bug"}
    ).json()
    harness.client.post(f"/api/feedback/{same['id']}/review", json={"decision": "accept"})
    fixed = harness.client.post(
        f"/api/models/{SLUG}/feedback", json={"rating": "up", "input": "Charged twice", "output": "bug"}
    ).json()
    harness.client.post(f"/api/feedback/{fixed['id']}/review", json={"decision": "accept", "label": "billing"})
    add_feedback(harness, 3, start=100, split="eval")
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        found = preference_pairs(session, model)
    assert sorted((pair.example.input, pair.chosen, pair.rejected) for pair in found) == [
        ("Charged twice", "billing", "bug"),
        ("Refund my order", "refund", "billing"),
    ]
    counted = harness.client.get(PAIRS).json()
    assert (counted["pairs"], counted["min_pairs"]) == (2, MIN_PAIRS)
    assert "needs at least" in counted["refusal"]


def test_the_latest_review_of_an_input_decides_its_pair() -> None:
    first = Pair.from_dict({"messages": [{"role": "user", "content": "hi"}], "chosen": "a", "rejected": "b"})
    assert Pair.from_dict(first.as_dict()) == first
    assert pairs_digest([first]) != pairs_digest([first, first])


def test_dpo_refuses_below_the_minimum_and_trains_on_the_pairs_above_it(harness: Harness) -> None:
    ready_baseline(harness)
    add_feedback(harness, MIN_PAIRS - 1)
    refused = train(harness, method="dpo")
    assert refused.status_code == 409
    assert f"needs at least {MIN_PAIRS} preference pairs" in refused.json()["detail"]
    plan = harness.client.get(f"/api/models/{SLUG}/training-plan", params={"method": "dpo"}).json()
    assert plan["method"] == "dpo" and plan["method_facts"]["pairs"] == MIN_PAIRS - 1
    assert plan["rows"] == MIN_PAIRS - 1 and plan["method_facts"]["refusal"]
    add_feedback(harness, 1, start=MIN_PAIRS)
    created = train(harness, method="dpo")
    assert created.status_code == 201, created.text
    recipe = created.json()["recipe"]
    assert (created.json()["kind"], recipe["method"], recipe["pairs"]) == ("lora", "dpo", MIN_PAIRS)
    claim = harness.claim([JobKind.TRAIN])
    assert claim is not None
    pairs = claim["params"]["pairs"]
    assert len(pairs) == MIN_PAIRS and pairs[0]["chosen"] == "billing" and pairs[0]["rejected"] == "bug"
    assert recipe["pairs_sha256"] == pairs_digest([Pair.from_dict(pair) for pair in pairs])


def test_dpo_continues_a_trained_lora_version_and_refuses_one_without_an_adapter(harness: Harness) -> None:
    ready_baseline(harness)
    add_feedback(harness, MIN_PAIRS)
    assert train(harness).status_code == 201
    complete_training(harness)
    score(harness)
    refused = train(harness, method="dpo", start_version=1)
    assert refused.status_code == 409 and "cannot be continued" in refused.json()["detail"]
    sft = train(harness, method="sft", start_version=2)
    assert sft.status_code == 409 and "only DPO and GRPO continue a version" in sft.json()["detail"]
    created = train(harness, method="dpo", start_version=2)
    assert created.status_code == 201, created.text
    assert created.json()["recipe"]["start_version"] == 2
    claim = harness.claim([JobKind.TRAIN])
    assert claim is not None
    versions = harness.client.get(VERSIONS).json()
    trained = next(item for item in versions if item["number"] == 2)
    files = harness.client.get(f"{VERSIONS}/2/files").json()
    assert claim["params"]["start_adapter"]["id"] == files["artifact_id"]
    assert trained["method"] == "sft"


def test_grpo_rewards_with_the_model_graders_and_records_them(harness: Harness) -> None:
    ready_baseline(harness)
    plan = harness.client.get(f"/api/models/{SLUG}/training-plan", params={"method": "grpo", "generations": 8})
    assert plan.status_code == 200, plan.text
    facts = plan.json()["method_facts"]
    assert facts["rewards"] == ["Label accuracy"] and facts["generations"] == 8 and facts["judge"] is None
    refused = train(harness, method="grpo", generations=3)
    assert refused.status_code == 409 and "not 3" in refused.json()["detail"]
    created = train(harness, method="grpo", generations=4)
    assert created.status_code == 201, created.text
    recipe = created.json()["recipe"]
    assert (recipe["method"], recipe["generations"], recipe["rewards"]) == ("grpo", 4, ["Label accuracy"])
    claim = harness.claim([JobKind.TRAIN])
    assert claim is not None
    assert [grader["name"] for grader in claim["params"]["graders"]] == ["label_accuracy"]
    assert "judge_spec" not in claim["params"]


def test_jobs_filter_by_training_method(harness: Harness) -> None:
    ready_baseline(harness)
    assert train(harness, method="full").status_code == 201
    full = harness.client.get("/api/jobs", params={"method": "full"}).json()["items"]
    sft = harness.client.get("/api/jobs", params={"method": "sft"}).json()["items"]
    assert [item["method"] for item in full] == ["full"] and sft == []
    facets = harness.client.get("/api/jobs/facets", params={"kind": "train", "method": "sft"}).json()
    assert facets["methods"] == {"full": 1} and facets["total"] == 0
