import json
from dataclasses import replace
from typing import Any

import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.ml.context import FinalError
from minibrain.ml.rewards import GraderReward, JudgeReward, completion_text, rewards_of
from minibrain.tasks.contracts import FREE_TEXT, Contract, label_set
from minibrain.tasks.examples import Message
from minibrain.tasks.graders import Judge, LabelAccuracy

LABELS = ("billing", "bug", "refund")
TURNS = [[{"role": "user", "content": "my card was charged twice"}]] * 3


def answers(*texts: str) -> list[list[dict[str, str]]]:
    return [[{"role": "assistant", "content": text}] for text in texts]


def test_a_completion_reads_as_its_last_assistant_message() -> None:
    assert completion_text(answers("billing")[0]) == "billing"
    assert completion_text("plain text") == "plain text"
    assert completion_text([]) == ""


def test_label_accuracy_rewards_the_expected_label_only() -> None:
    reward = GraderReward(LabelAccuracy(LABELS), QWEN3_0_6B)
    found = reward(completions=answers("billing", "bug", "not a label"), expected=["billing"] * 3, turns=TURNS)
    assert found == [1.0, 0.0, 0.0]
    assert reward.__name__ == "label_accuracy"


def test_thinking_is_left_out_of_what_the_grader_sees() -> None:
    thinking = replace(QWEN3_0_6B, template_kwargs={"enable_thinking": True})
    reward = GraderReward(LabelAccuracy(LABELS), thinking)
    found = reward(completions=answers("<think>hmm</think>billing"), expected=["billing"], turns=TURNS[:1])
    assert found == [1.0]


def test_the_model_graders_become_one_reward_each() -> None:
    schema = {"type": "object", "properties": {"total": {"type": "number"}, "due": {"type": "string"}}}
    configs = [{"name": "json_field_match"}, {"name": "json_valid"}, {"name": "text_similarity"}]
    contract = Contract(kind="json", schema=schema)
    rewards = rewards_of(configs, contract, QWEN3_0_6B, None)
    assert [reward.__name__ for reward in rewards] == ["json_field_match", "json_valid", "text_similarity"]
    expected = json.dumps({"total": 120, "due": "2026-12-01"})
    half = json.dumps({"total": 120, "due": "2027-01-01"})
    fields, valid, similar = (
        reward(completions=answers(expected, half, "nope"), expected=[expected] * 3, turns=TURNS) for reward in rewards
    )
    assert fields == [1.0, 0.5, 0.0]
    assert valid == [1.0, 1.0, 0.0]
    assert similar[0] == 1.0 and similar[2] == 0.0
    assert 0 < (similar[1] or 0) < 1


def test_the_judge_rewards_with_its_grade_and_skips_answers_it_cannot_read() -> None:
    asked: list[list[Message]] = []

    def verdicts(conversations: list[list[Message]]) -> list[str]:
        asked.extend(conversations)
        return ["5 Right label.", "1 Wrong.", "no idea"][: len(conversations)]

    judge = Judge("Is the label right?", "judge-model", instructions="Sort tickets.")
    reward = JudgeReward(judge, QWEN3_0_6B, verdicts)
    found = reward(completions=answers("billing", "bug", "refund"), expected=["billing"] * 3, turns=TURNS)
    assert found == [1.0, 0.0, None]
    prompt = asked[0][1]["content"]
    assert "Is the label right?" in prompt and "Sort tickets." in prompt and "billing" in prompt


def test_the_judge_reward_needs_a_judge_model() -> None:
    configs: list[dict[str, Any]] = [{"name": "judge", "rubric": "Right?", "model": "judge-model"}]
    with pytest.raises(FinalError, match="no judge model"):
        rewards_of(configs, FREE_TEXT, QWEN3_0_6B, None)
    found = rewards_of(configs, FREE_TEXT, QWEN3_0_6B, lambda conversations: ["4"] * len(conversations))
    assert found[0](completions=answers("ok"), expected=["ok"], turns=TURNS[:1]) == [0.75]


def test_a_run_without_graders_or_with_a_broken_one_stops_with_a_reason() -> None:
    with pytest.raises(FinalError, match="at least one grader"):
        rewards_of([], FREE_TEXT, QWEN3_0_6B, None)
    with pytest.raises(FinalError, match="cannot reward"):
        rewards_of([{"name": "label_accuracy"}], FREE_TEXT, QWEN3_0_6B, None)
    assert rewards_of([{"name": "label_accuracy"}], label_set(LABELS), QWEN3_0_6B, None)
