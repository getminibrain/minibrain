import json
from pathlib import Path
from typing import Any

import pytest
import torch
from safetensors import safe_open

from minibrain.base_models import BaseModelSpec, trained_spec
from minibrain.data.preferences import Pair
from minibrain.ml import train
from minibrain.ml.checkpoints import PAUSED, SAVED, resume_point
from minibrain.ml.context import PAUSED_EXIT, FinalError, JobSpec
from minibrain.ml.devices import TRAIN_DEVICE_ENV
from minibrain.ml.methods import DPO, FULL, GRPO, MIN_PAIRS, SFT
from minibrain.ml.planner import Base
from minibrain.ml.runtime import Runtime
from minibrain.recipes import DEFAULT_RECIPE
from minibrain.tasks.contracts import label_set
from minibrain.tasks.examples import Example, single
from minibrain.tasks.prompting import Prompting
from tests.tiny_model import tiny_model, tiny_shape

LABELS = ("billing", "bug", "refund")
TICKETS = [
    ("my card was charged twice", "billing"),
    ("the app crashes when I open settings", "bug"),
    ("please send my money back", "refund"),
    ("I was billed for a plan I cancelled", "billing"),
]


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> BaseModelSpec:
    return tiny_model(tmp_path_factory.mktemp("tiny") / "weights")


@pytest.fixture(autouse=True)
def on_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(TRAIN_DEVICE_ENV, "cpu")


def examples(count: int) -> list[Example]:
    return [single(TICKETS[index % len(TICKETS)][0], TICKETS[index % len(TICKETS)][1]) for index in range(count)]


def use_splits(monkeypatch: pytest.MonkeyPatch, train_rows: int, held_out: int = 0) -> None:
    splits = {"train": examples(train_rows), "eval": examples(held_out), "golden": [], "shots": []}
    monkeypatch.setattr(train, "read_split", lambda _path, name: splits[name])


def plan_base() -> dict[str, Any]:
    return Base.of("tiny-qwen", None, None, 512, tiny_shape()).as_dict()


def job(tmp_path: Path, base: BaseModelSpec, method: str, **extra: Any) -> JobSpec:
    recipe = DEFAULT_RECIPE | {"method": method, "max_rows": 40, "rank": 4, "alpha": 8, "learning_rate": 1e-3}
    raw = {
        "result": str(tmp_path / "result.json"),
        "slug": "tickets",
        "number": 1,
        "base_model": base.key,
        "base_spec": base.as_dict(),
        "dataset_version": str(tmp_path / "data"),
        "recipe": recipe | dict(extra.pop("recipe", {})),
        "plan_base": plan_base(),
        "prompting": Prompting("Sort the ticket.", label_set(LABELS)).as_dict(),
        "adapter_out": str(tmp_path / "out"),
        "checkpoints": str(tmp_path / "checkpoints"),
    } | extra
    return JobSpec(raw=raw, result_path=tmp_path / "result.json")


def summary(spec: JobSpec) -> dict[str, Any]:
    return json.loads(spec.result_path.read_text())["summary"]


def test_sft_trains_a_lora_adapter(tmp_path: Path, base: BaseModelSpec, monkeypatch: pytest.MonkeyPatch) -> None:
    use_splits(monkeypatch, 8, 4)
    spec = job(tmp_path, base, SFT)
    train.main(spec)
    out = spec.path("adapter_out")
    assert (out / "adapter_config.json").is_file() and (out / "adapter_model.safetensors").is_file()
    assert summary(spec)["method"] == SFT and summary(spec)["strategy"] == "lora"


def test_a_run_whose_weights_stop_being_numbers_fails_instead_of_saving_them(
    tmp_path: Path, base: BaseModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_splits(monkeypatch, 8)
    spec = job(tmp_path, base, SFT)
    finish = train.train

    def overflow(trainer: Any, resume: str | None, stall: Any) -> Any:
        output = finish(trainer, resume, stall)
        trained = [parameter for parameter in trainer.model.parameters() if parameter.requires_grad]
        with torch.no_grad():
            trained[-1][0, 0] = float("inf")
        spec.path("checkpoints").mkdir(parents=True, exist_ok=True)
        return output

    monkeypatch.setattr(train, "train", overflow)
    with pytest.raises(FinalError, match="no longer numbers"):
        train.main(spec)
    assert not spec.path("adapter_out").exists() and not spec.path("checkpoints").exists()


def test_examples_whose_prompt_fills_the_sequence_are_left_out_and_a_run_of_only_those_stops(
    tmp_path: Path, base: BaseModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    long = [single("word " * 600, "billing")]
    monkeypatch.setattr(
        train, "read_split", lambda _path, name: {"train": long + examples(4), "eval": long}.get(name, [])
    )
    spec = job(tmp_path, base, SFT)
    train.main(spec)
    assert summary(spec)["examples"] == 4
    monkeypatch.setattr(train, "read_split", lambda _path, name: long if name == "train" else [])
    with pytest.raises(FinalError, match="token sequence length"):
        train.main(job(tmp_path / "only", base, SFT))


def test_metrics_that_are_not_numbers_are_dropped() -> None:
    assert train.rounded(float("nan")) is None and train.rounded(float("inf")) is None and train.rounded(0.5) == 0.5


def test_a_full_fine_tune_is_saved_in_its_bases_half_precision(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    half = tiny_model(tmp_path / "bf16-base", torch.bfloat16)
    use_splits(monkeypatch, 8, 0)
    spec = job(tmp_path / "run", half, FULL)
    train.main(spec)
    out = spec.path("adapter_out")
    with safe_open(str(out / "model.safetensors"), "pt") as weights:
        names = list(weights.keys())
        assert {weights.get_tensor(name).dtype for name in names} == {torch.bfloat16}
    saved = json.loads((out / "config.json").read_text())
    assert (saved.get("dtype") or saved.get("torch_dtype")) == "bfloat16"
    base_size = (Path(str(half.path)) / "model.safetensors").stat().st_size
    assert (out / "model.safetensors").stat().st_size < 1.2 * base_size


def test_full_fine_tuning_writes_full_weights_that_load_and_answer(
    tmp_path: Path, base: BaseModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_splits(monkeypatch, 8, 4)
    spec = job(tmp_path, base, FULL)
    train.main(spec)
    out = spec.path("adapter_out")
    assert (out / "model.safetensors").is_file() and (out / "config.json").is_file()
    assert (out / "tokenizer_config.json").is_file() and not (out / "adapter_config.json").exists()
    found = summary(spec)
    assert found["method"] == FULL and found["strategy"] == "full" and found["plan"]["label"].startswith("Full")
    runtime = Runtime(trained_spec(base, out, "tickets@1"), "cpu")
    answer = runtime.generate([runtime.render([{"role": "user", "content": "my card was charged twice"}])], None, 4)
    assert answer[0].completion_tokens > 0


def pairs(count: int) -> list[dict[str, Any]]:
    return [
        Pair(single(f"{text} ({index})", label), "bug" if label != "bug" else "billing").as_dict()
        for index, (text, label) in enumerate(TICKETS * (count // len(TICKETS) + 1))
    ][:count]


def test_dpo_trains_an_adapter_on_preference_pairs(
    tmp_path: Path, base: BaseModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_splits(monkeypatch, 8)
    spec = job(tmp_path, base, DPO, pairs=pairs(MIN_PAIRS))
    train.main(spec)
    out = spec.path("adapter_out")
    assert (out / "adapter_model.safetensors").is_file() and not (out / "ref").exists()
    assert summary(spec)["method"] == DPO and summary(spec)["examples"] == MIN_PAIRS


def test_dpo_continues_an_earlier_adapter(tmp_path: Path, base: BaseModelSpec, monkeypatch: pytest.MonkeyPatch) -> None:
    use_splits(monkeypatch, 8)
    first = job(tmp_path / "sft", base, SFT)
    train.main(first)
    spec = job(tmp_path / "dpo", base, DPO, pairs=pairs(MIN_PAIRS), start_adapter=str(first.path("adapter_out")))
    train.main(spec)
    out = spec.path("adapter_out")
    assert (out / "adapter_model.safetensors").is_file() and not (out / "ref").exists()


def test_grpo_trains_an_adapter_with_the_graders_as_rewards(
    tmp_path: Path, base: BaseModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_splits(monkeypatch, 4)
    graders = [{"name": "label_accuracy"}, {"name": "text_similarity"}]
    spec = job(tmp_path, base, GRPO, graders=graders, recipe={"generations": 2, "completion_tokens": 4})
    train.main(spec)
    assert (spec.path("adapter_out") / "adapter_model.safetensors").is_file()
    assert summary(spec)["method"] == GRPO and summary(spec)["generations"] == 2


def emitted(text: str, name: str) -> list[dict[str, Any]]:
    lines = (json.loads(line) for line in text.splitlines() if line.startswith("{"))
    return [line for line in lines if line.get("event") == name]


def test_a_paused_run_keeps_its_checkpoint_and_resumes_from_that_step(
    tmp_path: Path, base: BaseModelSpec, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    use_splits(monkeypatch, 16)
    spec = job(tmp_path, base, SFT, recipe={"epochs": 3})
    pause = train.PauseWatch()
    pause.asked.set()
    with pytest.raises(SystemExit) as stopped:
        train.main(spec, pause)
    assert stopped.value.code == PAUSED_EXIT
    paused = capsys.readouterr().out
    assert [line["step"] for line in emitted(paused, SAVED)] == [1]
    assert emitted(paused, PAUSED)[0]["message"] == "Paused at step 1; its checkpoint is kept"
    assert resume_point(spec.path("checkpoints")) == spec.path("checkpoints") / "checkpoint-1"
    assert not spec.path("adapter_out").exists()
    train.main(spec)
    resumed = capsys.readouterr().out
    [start] = emitted(resumed, "train.start")
    assert (start["resumed_from"], start["message"].startswith("Resuming training from step 1")) == (1, True)
    assert emitted(resumed, "train.step")[0]["step"] == 2
    assert (spec.path("adapter_out") / "adapter_model.safetensors").is_file()
