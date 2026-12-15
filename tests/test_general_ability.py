import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.ml import general as general_job
from minibrain.ml.context import FinalError, JobSpec
from minibrain.registry.models import AuditEvent, Job, JobKind, JobStatus
from minibrain.tasks import instruction_checks
from minibrain.tasks.general_ability import (
    DROP_WARNING,
    SUITES,
    dropped,
    graded,
    letter_in,
    messages_of,
    number_in,
    right,
    suite_digest,
    suite_rows,
)
from minibrain.tasks.promotion import General, Rule, decide
from minibrain.worker import GENERAL_ANSWERS
from tests.conftest import Harness
from tests.test_flow import SLUG, add_version, create_with_dataset, finish
from tests.test_ram import VM_8

LICENCES = {"instructions": ("IFEval", "Apache-2.0"), "maths": ("GSM8K", "MIT"), "knowledge": ("MMLU", "MIT")}


def perfect(key: str) -> list[str]:
    rows = suite_rows(key)
    if key == "maths":
        return [f"Working it out.\nAnswer: {row['answer']}" for row in rows]
    if key == "knowledge":
        return [row["answer"] for row in rows]
    return ["" for _ in rows]


def answers_scoring(maths: int, knowledge: int) -> dict[str, list[str]]:
    found = {key: perfect(key) for key in ("instructions", "maths", "knowledge")}
    found["maths"] = [answer if index < maths else "Answer: -1" for index, answer in enumerate(found["maths"])]
    found["knowledge"] = [
        answer if index < knowledge else ("A" if answer != "A" else "B")
        for index, answer in enumerate(found["knowledge"])
    ]
    return found


def complete_general(harness: Harness, maths: int, knowledge: int) -> dict[str, Any]:
    claim = harness.claim([JobKind.GENERAL])
    assert claim is not None, "no general job queued"
    result = {"answers": answers_scoring(maths, knowledge), "suite": suite_digest(), "device": "cpu"}
    body = {"token": claim["token"], "result": result, "outputs": {}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    return claim


def versions(harness: Harness) -> dict[int, dict[str, Any]]:
    return {item["number"]: item for item in harness.client.get(f"/api/models/{SLUG}/versions").json()}


def trained(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)


def test_the_general_set_ships_three_suites_of_two_hundred_rows_with_their_sources() -> None:
    assert [suite.key for suite in SUITES] == ["instructions", "maths", "knowledge"]
    for suite in SUITES:
        assert len(suite_rows(suite.key)) == 200
        assert (suite.source, suite.licence) == LICENCES[suite.key]
        assert len({row["id"] for row in suite_rows(suite.key)}) == 200
    assert len(suite_digest()) == 64
    notices = (Path(__file__).resolve().parent.parent / "scripts" / "third_party_notices_head.md").read_text()
    assert all(name in notices for name in ("IFEval", "GSM8K", "MMLU"))


def test_every_instruction_in_the_set_has_a_check() -> None:
    used = {check["id"] for row in suite_rows("instructions") for check in row["checks"]}
    assert used <= set(instruction_checks.CHECKS)
    for row in suite_rows("instructions"):
        for check in row["checks"]:
            instruction_checks.followed("Some answer.", check)


@pytest.mark.parametrize(
    ("check", "text", "expected"),
    [
        ({"id": "punctuation:no_comma"}, "no commas here", True),
        ({"id": "punctuation:no_comma"}, "one, two", False),
        ({"id": "length_constraints:number_words", "kwargs": {"relation": "less than", "num_words": 3}}, "a b", True),
        ({"id": "length_constraints:number_words", "kwargs": {"relation": "at least", "num_words": 3}}, "a b", False),
        ({"id": "change_case:english_lowercase"}, "all lower", True),
        ({"id": "change_case:english_capital"}, "ALL CAPS", True),
        ({"id": "detectable_format:title"}, "<<A title>>\nBody", True),
        ({"id": "detectable_format:json_format"}, '```json\n{"a": 1}\n```', True),
        ({"id": "detectable_format:json_format"}, "not json", False),
        ({"id": "detectable_format:number_bullet_lists", "kwargs": {"num_bullets": 2}}, "* one\n* two", True),
        ({"id": "detectable_format:number_highlighted_sections", "kwargs": {"num_highlights": 2}}, "*a* **b**", True),
        ({"id": "detectable_content:postscript", "kwargs": {"postscript_marker": "P.S."}}, "Hi\nP.S. bye", True),
        ({"id": "startend:quotation"}, '"quoted"', True),
        (
            {"id": "startend:end_checker", "kwargs": {"end_phrase": "Is there anything else?"}},
            "Ok. Is there anything else?",
            True,
        ),
        ({"id": "combination:two_responses"}, "first\n******\nsecond", True),
        ({"id": "combination:two_responses"}, "same\n******\nsame", False),
        ({"id": "length_constraints:number_paragraphs", "kwargs": {"num_paragraphs": 2}}, "one\n***\ntwo", True),
        (
            {
                "id": "keywords:letter_frequency",
                "kwargs": {"letter": "z", "let_relation": "at least", "let_frequency": 2},
            },
            "zz",
            True,
        ),
        ({"id": "keywords:forbidden_words", "kwargs": {"forbidden_words": ["bad"]}}, "this is badly", True),
        ({"id": "keywords:forbidden_words", "kwargs": {"forbidden_words": ["bad"]}}, "this is bad", False),
        (
            {"id": "length_constraints:number_sentences", "kwargs": {"relation": "less than", "num_sentences": 3}},
            "One. Two.",
            True,
        ),
        ({"id": "detectable_format:constrained_response"}, "My answer is yes.", True),
        (
            {
                "id": "length_constraints:nth_paragraph_first_word",
                "kwargs": {"num_paragraphs": 2, "nth_paragraph": 2, "first_word": "then"},
            },
            "First part.\n\nThen, more.",
            True,
        ),
    ],
)
def test_instruction_checks_follow_ifeval(check: dict[str, Any], text: str, expected: bool) -> None:
    assert instruction_checks.followed(text, check) is expected


def test_maths_and_knowledge_answers_are_read_like_their_benchmarks() -> None:
    assert number_in("So 3 + 4 = 7.\nAnswer: 1,200") == 1200
    assert number_in("It costs $18 in the end") == 18
    assert number_in("no number") is None
    assert (letter_in("B"), letter_in("B. Paris"), letter_in("The answer is C"), letter_in("none")) == (
        "B",
        "B",
        "C",
        None,
    )
    maths = suite_rows("maths")[0]
    assert right("maths", maths, f"Answer: {maths['answer']}")
    knowledge = suite_rows("knowledge")[0]
    assert right("knowledge", knowledge, knowledge["answer"])
    prompt = messages_of("knowledge", knowledge)[0]["content"]
    assert "A. " in prompt and "D. " in prompt and prompt.endswith("Answer:")


def test_general_ability_is_the_mean_of_the_three_suites() -> None:
    result = graded(answers_scoring(maths=100, knowledge=200))
    suites = result["suites"]
    assert (suites["maths"]["score"], suites["knowledge"]["score"]) == (0.5, 1.0)
    assert suites["maths"]["right"] == 100
    assert result["score"] == pytest.approx((suites["instructions"]["score"] + 0.5 + 1.0) / 3)
    assert 0 <= suites["instructions"]["instructions"] <= 1
    assert result["suite"] == suite_digest()


def test_a_drop_past_the_allowed_points_fails_the_deploy_rule() -> None:
    rule = Rule(beats_live=False, general_drop=0.02)
    [check] = decide(rule, {}, None, None, General(0.69, 0.71)).checks
    assert (check.passed, check.metric, check.name) == (
        True,
        "general_ability",
        "general ability at most 2 points below v0",
    )
    [check] = decide(rule, {}, None, None, General(0.68, 0.71)).checks
    assert (check.passed, check.detail) == (False, "general ability 68 against 71 for v0")
    assert not decide(rule, {}, None, None, General(None, 0.71)).passed
    assert not decide(rule, {}, None, None, General(0.7, None)).passed
    assert decide(Rule(beats_live=False), {}, None, None, None).passed
    assert Rule.from_dict(rule.as_dict()) == rule


def test_a_drop_within_chance_does_not_warn() -> None:
    assert not dropped(0.41, 0.44, DROP_WARNING)
    assert dropped(0.38, 0.44, DROP_WARNING)


def test_a_trained_version_and_its_base_each_get_a_general_job_once_scored(harness: Harness) -> None:
    trained(harness)
    with harness.sessions() as session:
        jobs = list(session.scalars(select(Job).where(Job.kind == JobKind.GENERAL).order_by(Job.id)))
        assert [(job.version_number, job.params.get("base_run", False)) for job in jobs] == [(0, True), (1, False)]
        assert all(job.params["suite"] == suite_digest() for job in jobs)
    found = versions(harness)
    assert found[1]["general"]["state"] == "queued"
    assert found[0]["general"]["state"] == "queued"
    with harness.sessions() as session:
        assert session.scalar(select(Job).where(Job.kind == JobKind.GENERAL, Job.version_id.is_(None))) is None


def test_the_version_page_shows_the_change_against_the_base_and_warns_on_a_drop(harness: Harness) -> None:
    trained(harness)
    complete_general(harness, maths=180, knowledge=180)
    complete_general(harness, maths=150, knowledge=150)
    found = versions(harness)
    v0, v1 = found[0]["general"], found[1]["general"]
    assert (v0["state"], v1["state"]) == ("scored", "scored")
    assert v0["score"] == v0["base_score"] and v0["change"] == 0 and v0["warning"] is False
    assert v1["base_score"] == v0["score"]
    assert v1["change"] == pytest.approx(v1["score"] - v0["score"]) and v1["change"] < -0.05
    assert (v1["warning"], v1["threshold"]) == (True, 0.05)
    maths = next(item for item in v1["suites"] if item["key"] == "maths")
    assert (maths["score"], maths["base_score"], maths["rows"], maths["source"]) == (0.75, 0.9, 200, "GSM8K")
    card = harness.client.get(f"/api/models/{SLUG}/versions/1/card").json()
    assert card["card"]["evaluation"]["general"]["warning"] is True
    markdown = harness.client.get(f"/api/models/{SLUG}/versions/1/card.md").text
    assert "### General ability" in markdown and "GSM8K (MIT), 200 rows" in markdown


def test_the_deploy_rule_can_require_general_ability(harness: Harness) -> None:
    trained(harness)
    rule = {"thresholds": [], "beats_live": False, "general_drop": 0.05}
    saved = harness.client.put(f"/api/models/{SLUG}/promotion", json=rule)
    assert saved.status_code == 200, saved.text
    assert saved.json()["promotion"]["general_drop"] == 0.05
    waiting = versions(harness)[1]["promotion"]
    assert (waiting["passed"], waiting["checks"][0]["detail"]) == (False, "general ability not scored yet")
    complete_general(harness, maths=180, knowledge=180)
    complete_general(harness, maths=150, knowledge=150)
    found = versions(harness)[1]
    assert found["promotion"]["passed"] is False
    assert (found["general"]["threshold"], found["general"]["warning"]) == (0.05, True)
    refused = harness.client.post(f"/api/models/{SLUG}/versions/1/promote")
    assert refused.status_code == 409
    assert "general ability" in refused.text
    harness.client.put(f"/api/models/{SLUG}/promotion", json=rule | {"general_drop": 0.2})
    assert versions(harness)[1]["promotion"]["passed"] is True
    assert harness.client.put(f"/api/models/{SLUG}/promotion", json=rule | {"general_drop": 2}).status_code == 422


def test_a_base_is_scored_once_and_shared_with_other_prompt_versions(harness: Harness) -> None:
    trained(harness)
    complete_general(harness, maths=180, knowledge=180)
    complete_general(harness, maths=150, knowledge=150)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.9)
    found = versions(harness)[2]["general"]
    assert (found["state"], found["score"]) == ("scored", versions(harness)[0]["general"]["score"])
    assert harness.claim([JobKind.GENERAL]) is None


def test_an_older_version_is_scored_on_request_and_audited(harness: Harness) -> None:
    trained(harness)
    with harness.sessions() as session:
        for job in session.scalars(select(Job).where(Job.kind == JobKind.GENERAL)):
            job.status = JobStatus.CANCELLED
        session.commit()
    assert versions(harness)[1]["general"]["state"] == "failed"
    scored = harness.client.post(f"/api/models/{SLUG}/versions/1/general")
    assert scored.status_code == 200, scored.text
    assert scored.json()["general"]["state"] == "queued"
    with harness.sessions() as session:
        event = session.scalars(select(AuditEvent).where(AuditEvent.action == "version.general")).one()
        assert event.target == f"{SLUG}@1"
    viewer = harness.person(role=None)
    assert viewer.post(f"/api/models/{SLUG}/versions/1/general").status_code in (401, 403)


def test_the_worker_hands_the_job_its_adapter_and_suite(harness: Harness) -> None:
    trained(harness)
    worker = harness.worker()
    base = harness.claim([JobKind.GENERAL])
    claim = harness.claim([JobKind.GENERAL], worker_id="second-worker")
    assert base is not None and claim is not None
    assert worker.spec(base, harness.settings.home, harness.settings.home)["version_kind"] == "prompt"
    spec = worker.spec(claim, harness.settings.home, harness.settings.home)
    assert (spec["version_kind"], spec["suite"]) == ("lora", suite_digest())
    assert spec["answers"] == str(harness.settings.home / GENERAL_ANSWERS)
    assert spec["adapter"] is not None and Path(spec["adapter"]).exists()


@dataclass
class FakeCompletion:
    text: str


class FakeRuntime:
    def __init__(self, spec: Any) -> None:
        self.spec = spec
        self.device = "cpu"
        self.calls: list[tuple[int, tuple[str, ...]]] = []

    def render(self, messages: list[dict[str, str]]) -> str:
        return messages[-1]["content"]

    def ensure_adapter(self, name: str, path: Path) -> None:
        return None

    def generate(self, prompts: list[str], adapter: str | None, tokens: int, choices: tuple[str, ...]) -> list[Any]:
        self.calls.append((tokens, choices))
        return [FakeCompletion("B" if choices else "Answer: 4") for _ in prompts]


def run_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suite: str, saved: Path | None = None) -> dict[str, Any]:
    made: list[FakeRuntime] = []

    def runtime(spec: Any) -> FakeRuntime:
        made.append(FakeRuntime(spec))
        return made[-1]

    monkeypatch.setattr(general_job, "Runtime", runtime)
    monkeypatch.setattr(general_job, "scored_spec", lambda spec: "base")
    monkeypatch.setattr(general_job, "answer_text", lambda spec, text, constrained=False: text)
    result = tmp_path / "result.json"
    raw = {"suite": suite, "version_kind": "prompt", "slug": SLUG, "number": 0, "result": str(result)}
    general_job.main(JobSpec(raw=raw | ({"answers": str(saved)} if saved else {}), result_path=result))
    assert {choices for _, choices in made[0].calls} == {(), ("A", "B", "C", "D")}
    found = json.loads(result.read_text())
    found["calls"] = len(made[0].calls)
    return found


def test_the_general_job_answers_every_suite_and_refuses_another_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = run_job(tmp_path, monkeypatch, suite_digest())
    assert {key: len(rows) for key, rows in found["answers"].items()} == {
        "instructions": 200,
        "maths": 200,
        "knowledge": 200,
    }
    assert graded(found["answers"])["suites"]["knowledge"]["score"] > 0
    with pytest.raises(FinalError):
        general_job.main(JobSpec(raw={"suite": "other"}, result_path=tmp_path / "other.json"))


def test_a_general_job_stopped_part_way_carries_on_from_its_saved_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = tmp_path / GENERAL_ANSWERS
    done = {"instructions": ["kept"] * 200, "maths": ["kept"] * 16}
    saved.write_text(json.dumps({"suite": suite_digest(), "answers": done}))
    found = run_job(tmp_path, monkeypatch, suite_digest(), saved)
    assert found["calls"] == (200 - 16) // 8 + 200 // 8
    assert found["answers"]["maths"][:16] == ["kept"] * 16
    assert found["answers"]["maths"][16] == "Answer: 4"
    assert json.loads(saved.read_text())["answers"] == found["answers"]
    saved.write_text(json.dumps({"suite": "another release", "answers": done}))
    assert run_job(tmp_path, monkeypatch, suite_digest(), saved)["calls"] == 3 * 200 // 8


def test_a_copied_version_keeps_its_general_ability(harness: Harness) -> None:
    trained(harness)
    complete_general(harness, maths=180, knowledge=180)
    complete_general(harness, maths=150, knowledge=150)
    copied = harness.client.post(f"/api/models/{SLUG}/duplicate", json={"name": "Support Triage copy"})
    assert copied.status_code == 201, copied.text
    found = {
        item["number"]: item for item in harness.client.get(f"/api/models/{copied.json()['slug']}/versions").json()
    }
    general = [item["general"] for item in found.values() if item["kind"] == "lora"]
    assert [(item["state"], item["score"]) for item in general] == [
        ("scored", versions(harness)[1]["general"]["score"])
    ]


QWEN3_SMALL_CONFIG = {
    "hidden_size": 1024,
    "num_hidden_layers": 28,
    "vocab_size": 151936,
    "num_attention_heads": 16,
    "num_key_value_heads": 8,
    "head_dim": 128,
    "intermediate_size": 3072,
}


@pytest.mark.parametrize(("free_gib", "rows"), [(70, 64), (4, 16), (0.5, 8)])
def test_general_runs_answer_as_many_rows_at_once_as_half_the_free_gpu_memory_holds(
    monkeypatch: pytest.MonkeyPatch, free_gib: float, rows: int
) -> None:
    monkeypatch.setattr(general_job, "free_bytes", lambda: int(free_gib * 1024**3))
    assert general_job.rows_at_once(QWEN3_SMALL_CONFIG, 640) == rows


def test_on_machines_with_no_gpu_general_ability_waits_to_be_asked_and_says_it_is_slow(harness: Harness) -> None:
    worker = {"id": "w-vm", "host": "vm-8", "kinds": ["download"], "gpus": 0, "pool": "local", "serves": False}
    harness.internal("/check-in", {"worker": worker | {"hardware": VM_8.as_dict()}, "job": True})
    trained(harness)
    with harness.sessions() as session:
        assert session.scalar(select(Job).where(Job.kind == JobKind.GENERAL)) is None
    found = versions(harness)[1]["general"]
    assert (found["state"], found["slow_here"]) == ("none", True)
    scored = harness.client.post(f"/api/models/{SLUG}/versions/1/general")
    assert scored.status_code == 200, scored.text
    assert scored.json()["general"]["state"] == "queued"
