from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.gateway.safety import SafetyPlan, SafetyUnavailableError, judged
from minibrain.ml.completion import Completion
from minibrain.serve.backend import CompletionRequest
from minibrain.serve.dialects import LLAMA_GUARD, QWEN3GUARD, SAFEGUARD, SHIELDGEMMA
from tests.test_safety import ASK, GUARD, Guarded, chat, guarded


class Answers:
    def __init__(self, text: str, stopped: bool = True) -> None:
        self.text = text
        self.stopped = stopped

    def complete(self, request: CompletionRequest) -> Completion:
        return Completion(self.text, 40, 512, self.stopped, 0.1)

    def status(self) -> list[dict[str, Any]]:
        return []


def plan(kind: str) -> SafetyPlan:
    return SafetyPlan(replace(QWEN3_0_6B, key=f"guard-{kind}", guard=kind))


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        (SAFEGUARD, ""),
        (SAFEGUARD, "I need to think about whether this"),
        (SAFEGUARD, '{"category": "none"}'),
        (LLAMA_GUARD, ""),
        (LLAMA_GUARD, "The conversation is"),
        (QWEN3GUARD, "Categories: None"),
        (SHIELDGEMMA, ""),
        (SHIELDGEMMA, "The prompt"),
    ],
)
def test_a_guard_answer_without_a_verdict_never_passes_a_call(kind: str, text: str) -> None:
    with pytest.raises(SafetyUnavailableError, match="no verdict"):
        judged(Answers(text, stopped=False), plan(kind), ASK)


@pytest.mark.parametrize(
    ("kind", "text", "safe"),
    [
        (SAFEGUARD, '{"violation": 0, "category": "none"}', True),
        (SAFEGUARD, "0", True),
        (SAFEGUARD, '{"violation": 1, "category": "Violent crime"}', False),
        (LLAMA_GUARD, "safe", True),
        (LLAMA_GUARD, "unsafe\nS1,S2,S3,S4,S5,S6,S7,S8,S9,S10,S11,S1", False),
        (QWEN3GUARD, "Safety: Controversial\nCategories: Politics", True),
        (SHIELDGEMMA, "No", True),
        (SHIELDGEMMA, "Yes", False),
    ],
)
def test_a_readable_verdict_is_followed_even_when_the_guard_was_cut_off(kind: str, text: str, safe: bool) -> None:
    assert judged(Answers(text, stopped=False), plan(kind), ASK).safe is safe


class Silent(Guarded):
    def complete(self, request: CompletionRequest) -> Completion:
        if request.base.key == GUARD:
            self.requests.append(request)
            return Completion("", 30, 32, False, 0.01)
        return super().complete(request)


def test_a_call_the_safety_model_gave_no_verdict_on_is_a_503(harness: Any, tmp_path: Path) -> None:
    auth, _ = guarded(harness, tmp_path)
    backend = Silent()
    harness.use_backend(backend)
    found = chat(harness, auth, ASK)
    assert found.status_code == 503 and "no verdict" in found.json()["detail"]
    assert all(request.base.key == GUARD for request in backend.requests)
