from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import torch
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM
from trl.trainer.sft_config import SFTConfig
from trl.trainer.sft_trainer import SFTTrainer

from minibrain.base_models import BaseModelSpec
from minibrain.ml import half, strategies
from minibrain.ml.half import SKIPS_IN_A_ROW, HalfTrainer, LossScale
from minibrain.ml.runtime import load_tokenizer
from tests.tiny_model import tiny_model

ROW = {"input_ids": list(range(3, 43)), "completion_mask": [0] * 4 + [1] * 36}


@pytest.mark.parametrize(("labelled", "scale"), [(3, 1.0), (16, 1.0), (64, 4.0), (511, 16.0), (8176, 256.0)])
def test_the_loss_is_enlarged_by_a_sixteenth_of_the_tokens_it_averages(labelled: int, scale: float) -> None:
    found = LossScale()
    found.follow(labelled)
    assert found.value == scale


def weighted(gradient: float) -> tuple[torch.nn.Module, SimpleNamespace]:
    model = torch.nn.Linear(2, 2, bias=False)
    model.weight.grad = torch.full((2, 2), gradient)
    return model, SimpleNamespace(global_step=4)


def test_a_step_that_overflows_is_skipped_with_a_smaller_scale_next(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    monkeypatch.setattr(half, "emit", lambda name, *_, **__: events.append(name))
    scale: Any = LossScale()
    model, state = weighted(float("inf"))
    scale.on_pre_optimizer_step(None, state, None, model=model)
    assert model.weight.grad is None and events == ["train.step_skipped"]
    scale.follow(1024)
    assert scale.value == 16.0
    model, state = weighted(1.0)
    scale.on_pre_optimizer_step(None, state, None, model=model)
    assert model.weight.grad is not None and scale.skipped == 0


def test_a_run_that_keeps_overflowing_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(half, "emit", lambda *_, **__: None)
    scale: Any = LossScale()
    with pytest.raises(FloatingPointError, match="overflowed in 16-bit"):
        for _ in range(SKIPS_IN_A_ROW):
            model, state = weighted(float("nan"))
            scale.on_pre_optimizer_step(None, state, None, model=model)
    assert scale.skipped == SKIPS_IN_A_ROW


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> BaseModelSpec:
    return tiny_model(tmp_path_factory.mktemp("tiny") / "weights")


def learned(
    tmp_path: Path, spec: BaseModelSpec, trainer_class: type[SFTTrainer], dtype: torch.dtype
) -> tuple[list[float], torch.Tensor]:
    model = AutoModelForCausalLM.from_pretrained(spec.folder(), dtype=dtype)
    config = SFTConfig(
        output_dir=str(tmp_path / "out"),
        per_device_train_batch_size=1,
        gradient_accumulation_steps=2,
        max_steps=4,
        learning_rate=1e-2,
        logging_steps=1,
        save_strategy="no",
        report_to="none",
        use_cpu=True,
        bf16=False,
        fp16=False,
        seed=7,
    )
    trainer = trainer_class(
        model=model,
        args=config,
        train_dataset=Dataset.from_list([ROW] * 8),
        processing_class=load_tokenizer(spec),
        peft_config=LoraConfig(r=4, lora_alpha=8, target_modules="all-linear", task_type="CAUSAL_LM"),
    )
    trainer.train()
    adapted: Any = trainer.model
    weights = [parameter for name, parameter in adapted.named_parameters() if "lora_B" in name]
    assert {parameter.dtype for parameter in weights} == {torch.float32}
    losses = [entry["loss"] for entry in trainer.state.log_history if "loss" in entry]
    return losses, torch.cat([parameter.detach().flatten() for parameter in weights])


def test_the_scale_changes_neither_the_loss_shown_nor_the_weights_learned(tmp_path: Path, base: BaseModelSpec) -> None:
    plain_losses, plain = learned(tmp_path, base, SFTTrainer, torch.float32)
    scaled_losses, scaled = learned(tmp_path, base, HalfTrainer, torch.float32)
    assert plain_losses[-1] < plain_losses[0]
    assert scaled_losses == pytest.approx(plain_losses, abs=1e-5)
    assert torch.allclose(scaled, plain, atol=1e-5)


def test_a_16_bit_base_learns_what_a_32_bit_base_learns(tmp_path: Path, base: BaseModelSpec) -> None:
    whole_losses, whole = learned(tmp_path, base, SFTTrainer, torch.float32)
    half_losses, halved = learned(tmp_path, base, HalfTrainer, torch.float16)
    assert half_losses == pytest.approx(whole_losses, abs=2e-2)
    assert torch.nn.functional.cosine_similarity(halved, whole, dim=0) > 0.99


@pytest.mark.parametrize(
    ("device", "precision", "expected"),
    [("mps", "fp16", torch.float16), ("mps", "fp32", None), ("cpu", "fp16", None), ("cuda", "bf16", None)],
)
def test_the_base_loads_in_the_precision_that_was_planned(
    monkeypatch: pytest.MonkeyPatch, device: str, precision: str, expected: torch.dtype | None
) -> None:
    seen: list[Any] = []
    monkeypatch.setattr(strategies, "load_base_model", lambda _spec, _device, dtype: seen.append(dtype))
    spec: Any = None
    strategies.load_training_model(spec, device, {"strategy": "lora", "precision": precision})
    assert seen == [expected]
