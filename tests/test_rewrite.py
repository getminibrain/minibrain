import json
from typing import Any

from minibrain.presets import PLANNED, preset
from minibrain.registry.models import JobKind
from minibrain.tasks.answer_checks import run_answer_checks
from minibrain.tasks.contracts import FREE_TEXT, json_contract
from minibrain.tasks.examples import single
from minibrain.tasks.rewrites import rewrites_inputs
from tests.conftest import Harness, blank_dataset, fake_adapter
from tests.test_extract import answer_all, dataset_of
from tests.test_flow import bearer
from tests.test_general import judge, versions

SLUG = "replies"
JUDGE = "qwen3-0.6b"


def draft(index: int) -> str:
    return f"hi sam, order {index} is late, sending a new one monday, no charge"


def reply(index: int) -> str:
    return f"Hello Sam, I'm sorry order {index} is late. We are sending a new one on Monday at no charge. Kind regards"


def drafts_jsonl(rows: int = 120) -> bytes:
    lines = [json.dumps({"draft": draft(index), "reply": reply(index)}) for index in range(rows)]
    return ("\n".join(lines) + "\n").encode()


def create_rewriter(harness: Harness, **extra: Any) -> dict[str, Any]:
    dataset = dataset_of(harness, "drafts.jsonl", drafts_jsonl())
    created = harness.client.post(
        "/api/models", json={"name": "Replies", "preset": "rewrite", "dataset": dataset} | extra
    )
    assert created.status_code == 201, created.text
    return created.json()


def test_rewrite_is_a_free_text_preset_with_a_rubric_for_rewriting() -> None:
    rewrite = preset("rewrite")
    assert (rewrite.label, rewrite.noun, rewrite.contract, rewrite.view) == ("Rewrite", "Rewriter", "text", "rewrite")
    assert rewrite.fits(FREE_TEXT) and not rewrite.fits(json_contract({"type": "object"}))
    assert "house style" in rewrite.instructions(FREE_TEXT)
    assert rewrite.instructions(FREE_TEXT, trained=True) != rewrite.instructions(FREE_TEXT)
    assert rewrite.default_graders(FREE_TEXT) == [{"name": "text_similarity"}]
    judged = rewrite.default_graders(FREE_TEXT, judged=True)
    assert [item["name"] for item in judged] == ["judge", "text_similarity"]
    assert all(part in str(judged[0]["rubric"]) for part in ("Keeps the facts", "Follows the style", "Concise"))
    assert rewrite.answer_tokens == 1024
    assert "rewrite" not in {item.key for item in PLANNED}


def test_the_rewrite_check_finds_rows_that_copy_their_input() -> None:
    rows = [single("Hi, it's late.", "Hello, I'm sorry it is late."), single("see you  monday", "See you Monday!")]
    [finding] = run_answer_checks(["rewrites_differ"], FREE_TEXT, rows)
    assert (finding.status, finding.count, finding.table) == ("warning", 1, (("see you monday",),))
    [clean] = run_answer_checks(["rewrites_differ"], FREE_TEXT, rows[:1])
    assert clean.status == "ok"
    [skipped] = run_answer_checks(["rewrites_differ"], json_contract({"type": "object"}), rows)
    assert skipped.status == "skipped"


def test_rewrites_are_told_apart_from_answers() -> None:
    pairs = [(draft(index), reply(index)) for index in range(12)]
    assert rewrites_inputs(pairs)
    assert not rewrites_inputs(pairs[:5])
    assert not rewrites_inputs([(f"how do I reset device {index}", "Hold the button down") for index in range(12)])
    assert not rewrites_inputs([(draft(index), draft(index)) for index in range(12)])


def test_a_new_rewriter_maps_the_pairs_and_puts_the_judge_first_once_one_is_set(harness: Harness) -> None:
    assert harness.client.put("/api/settings/judge", json={"model": JUDGE}).status_code == 200
    created = create_rewriter(harness)
    assert (created["preset"], created["contract"]["kind"]) == ("rewrite", "text")
    assert created["mapping"]["template"] == {"input_column": "draft", "label_column": "reply"}
    assert [item["name"] for item in created["graders"]] == ["judge", "text_similarity"]
    assert "Keeps the facts" in created["judge"]["default_rubric"]
    assert created["label_proposal"] is None
    v0 = versions(harness, SLUG)[0]
    assert (v0["view"], v0["main_metric"], v0["status"]) == ("rewrite", "judge", "evaluating")
    assert "house style" in v0["instructions"] and v0["shots"] > 0
    claim = harness.claim([JobKind.EVAL])
    assert claim is not None and claim["params"]["answer_tokens"] == 1024


def test_a_rewriter_is_scored_side_by_side_trains_and_serves_free_text(harness: Harness) -> None:
    create_rewriter(harness)
    answers = answer_all(harness, {0: "Hi Sam, order 0 is late, new one Monday."})
    scored = versions(harness, SLUG)[0]
    assert (scored["status"], scored["main_metric"]) == ("ready", "text_similarity")
    assert scored["score"] is not None and scored["score"] < 1
    found = harness.client.get(f"/api/models/{SLUG}/versions/0/answers").json()
    first = found["examples"][0]
    assert first["messages"][-1]["content"].startswith("hi sam")
    assert first["version"]["answer"] == answers["eval"][0]
    assert first["version"]["scores"]["text_similarity"] < 1
    assert first["version"]["fields"] == []
    trained = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100})
    assert trained.status_code == 201, trained.text
    assert trained.json()["instructions"] == preset("rewrite").instructions(FREE_TEXT, trained=True)
    claim = harness.claim([JobKind.TRAIN])
    assert claim is not None
    body = {
        "token": claim["token"],
        "result": {"summary": {"epochs": 1}},
        "outputs": {"adapter": harness.upload(fake_adapter(), "adapter", "tar", "adapter")},
    }
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    answer_all(harness)
    assert harness.client.post(f"/api/models/{SLUG}/versions/1/promote").status_code == 200
    headers = bearer(harness, ("custom", SLUG))
    harness.backend.output = "Hello Sam, I'm sorry order 9 is late."
    chat = {"model": SLUG, "messages": [{"role": "user", "content": draft(9)}]}
    reply_body = harness.client.post("/v1/chat/completions", headers=headers, json=chat)
    assert reply_body.status_code == 200, reply_body.text
    assert harness.backend.requests[-1].constraint is None


def test_rewrite_checks_suggestion_and_demo_data(harness: Harness) -> None:
    create_rewriter(harness)
    found = harness.client.get(f"/api/models/{SLUG}/answer-checks").json()
    assert [(check["check"], check["status"]) for check in found["checks"]] == [("rewrites_differ", "ok")]
    dataset = harness.client.get(f"/api/models/{SLUG}").json()["dataset"]
    suggestion = harness.client.get(f"/api/datasets/{dataset}/output").json()
    assert (suggestion["preset"], suggestion["contract"]["kind"]) == ("rewrite", "text")
    assert suggestion["basis"] == "the answers rewrite their inputs"
    demos = {demo["file"]: demo for demo in harness.client.get("/api/demo-data").json()}
    assert (demos["demo_reply_drafts.jsonl"]["task"], demos["demo_reply_drafts.jsonl"]["rows"]) == ("Rewrite", 240)
    added = harness.client.post("/api/demo-data/demo_reply_drafts.jsonl")
    assert added.status_code in (200, 201), added.text
    made = harness.client.post("/api/datasets", json={"name": "Demo replies", "source_id": added.json()["id"]})
    assert made.status_code == 201, made.text
    assert made.json()["mapping"]["template"] == {"input_column": "draft", "label_column": "reply"}
    assert harness.client.get(f"/api/datasets/{made.json()['slug']}/output").json()["preset"] == "rewrite"


def test_the_contract_moves_a_model_to_rewrite_and_back(harness: Harness) -> None:
    dataset = blank_dataset(harness.client)
    assert harness.client.post("/api/models", json={"name": "Notes", "dataset": dataset}).status_code == 201
    moved = harness.client.put("/api/models/notes/contract", json={"contract": {"kind": "text"}, "preset": "rewrite"})
    assert moved.status_code == 200, moved.text
    assert (moved.json()["preset"], moved.json()["promotion"]) == (
        "rewrite",
        {"thresholds": [], "beats_live": True, "general_drop": None, "target": None, "requires_target": True},
    )
    assert versions(harness, "notes")[0]["view"] == "rewrite"
    schema = {"kind": "json", "json_schema": {"type": "object", "properties": {"a": {"type": "string"}}}}
    refused = harness.client.put("/api/models/notes/contract", json={"contract": schema, "preset": "rewrite"})
    assert refused.status_code == 409 and "free text" in refused.json()["detail"]
    back = harness.client.put("/api/models/notes/contract", json={"contract": {"kind": "text"}, "preset": "general"})
    assert back.json()["preset"] == "general"
    labels = {"name": "Labelled", "preset": "rewrite", "dataset": dataset, "labels": ["a", "b"]}
    assert harness.client.post("/api/models", json=labels).status_code == 409


def test_a_rewriters_judge_grades_with_the_rewrite_rubric(harness: Harness) -> None:
    assert harness.client.put("/api/settings/judge", json={"model": JUDGE}).status_code == 200
    create_rewriter(harness)
    answer_all(harness)
    claim = judge(harness, 0.8, "Keeps the facts and the style.")
    assert "Keeps the facts" in claim["params"]["rubric"]
    scored = versions(harness, SLUG)[0]
    assert (scored["status"], scored["main_metric"], scored["score"]) == ("ready", "judge", 0.8)
    found = harness.client.get(f"/api/models/{SLUG}/versions/0/answers").json()
    assert found["examples"][0]["version"]["reason"] == "Keeps the facts and the style."
