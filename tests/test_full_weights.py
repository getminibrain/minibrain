from pathlib import Path
from typing import Any, cast

import pytest

from minibrain.base_models import QWEN3_0_6B, BaseModelSpec, trained_spec
from minibrain.ml.completion import Completion
from minibrain.ml.context import JobSpec
from minibrain.ml.evaluate import scored_spec
from minibrain.serve.backend import AdapterNotSupportedError, AdapterRef, CompletionRequest, TransformersBackend
from minibrain.serve.sglang_backend import SglangBackend
from minibrain.serve.vllm_backend import VllmBackend

WEIGHTS = {"id": "a" * 64, "packing": "tar", "name": "trained_weights"}


class FakeRuntime:
    def __init__(self, spec: BaseModelSpec) -> None:
        self.spec = spec
        self.device = "cpu"
        self.adapters: set[str] = set()
        self.prompts: list[str] = []
        self.tokenizer = type("Tokenizer", (), {"bos_token": None})()

    def render(self, messages: list[dict[str, Any]], tools: Any = None, kwargs: Any = None) -> str:
        return messages[-1]["content"]

    def ensure_adapter(self, name: str, path: Path) -> None:
        self.adapters.add(name)

    def drop_adapter(self, name: str) -> None:
        self.adapters.discard(name)

    def generate(self, prompts: list[str], adapter: str | None, *_: Any) -> list[Completion]:
        self.prompts += prompts
        text = f"{self.spec.key}:{adapter}"
        return [Completion(text=text, prompt_tokens=1, completion_tokens=1, stopped=True, seconds=0.0)]


def backend(tmp_path: Path, made: list[FakeRuntime], max_full: int = 2) -> TransformersBackend:
    def make(spec: BaseModelSpec) -> FakeRuntime:
        runtime = FakeRuntime(spec)
        made.append(runtime)
        return runtime

    return TransformersBackend(
        lambda artifact: tmp_path / artifact["id"][:8], make_runtime=cast(Any, make), max_full=max_full
    )


def request(adapter: AdapterRef | None) -> CompletionRequest:
    return CompletionRequest(QWEN3_0_6B, [{"role": "user", "content": "hi"}], adapter, 8)


def test_a_full_fine_tuned_version_answers_from_its_own_weights_not_an_adapter(tmp_path: Path) -> None:
    made: list[FakeRuntime] = []
    serving = backend(tmp_path, made)
    answer = serving.complete(request(AdapterRef("tickets-v3", WEIGHTS, full=True)))
    assert answer.text == "tickets-v3:None"
    full = made[0]
    assert full.spec.key == "tickets-v3" and full.spec.path == str(tmp_path / "aaaaaaaa")
    assert full.spec.content_hash is None and full.spec.template_kwargs == QWEN3_0_6B.template_kwargs
    assert serving.complete(request(AdapterRef("tickets-v2", WEIGHTS))).text == f"{QWEN3_0_6B.key}:tickets-v2"
    assert made[1].adapters == {"tickets-v2"} and full.adapters == set()
    status = serving.status()
    assert status == [{"base_model": QWEN3_0_6B.key, "device": "cpu", "adapters": ["tickets-v2", "tickets-v3"]}]


def test_full_weights_stay_loaded_until_unloaded_and_the_oldest_makes_room(tmp_path: Path) -> None:
    made: list[FakeRuntime] = []
    serving = backend(tmp_path, made, max_full=1)
    serving.complete(request(AdapterRef("tickets-v3", WEIGHTS, full=True)))
    serving.complete(request(AdapterRef("tickets-v3", WEIGHTS, full=True)))
    assert len(made) == 1
    serving.complete(request(AdapterRef("tickets-v4", WEIGHTS, full=True)))
    assert list(serving.full) == ["tickets-v4"]
    serving.unload_adapter("tickets-v4")
    assert serving.full == {}


@pytest.mark.parametrize("engine", [SglangBackend, VllmBackend])
def test_engines_that_serve_adapters_only_say_so_before_starting(engine: Any, tmp_path: Path) -> None:
    started: list[Any] = []
    serving = engine(lambda artifact: tmp_path, command=lambda spec, port: started.append(spec) or ["false"])
    with pytest.raises(AdapterNotSupportedError, match="full fine-tuned version"):
        serving.complete(request(AdapterRef("tickets-v3", WEIGHTS, full=True)))
    assert started == []


def test_scoring_a_full_version_loads_its_weights_and_a_lora_version_the_base(tmp_path: Path) -> None:
    raw = {"base_spec": QWEN3_0_6B.as_dict(), "adapter": str(tmp_path), "version_kind": "full"}
    full = scored_spec(JobSpec(raw=raw, result_path=tmp_path / "result.json"))
    assert full == trained_spec(QWEN3_0_6B, tmp_path)
    lora = scored_spec(JobSpec(raw=raw | {"version_kind": "lora"}, result_path=tmp_path / "result.json"))
    assert lora == QWEN3_0_6B
