from dataclasses import replace

import pytest

from minibrain.ml.methods import DPO, FULL, GRPO, LEARNING_RATES, SFT
from minibrain.ml.planner import (
    GIB,
    LORA,
    QLORA,
    Machine,
    PlanError,
    Settings,
    estimate,
    plan,
    settings_of,
    train_minutes,
)
from minibrain.ml.rewards import grpo_batches
from tests.test_training_plan import A100, BNB, M1_PRO, RTX_4090, XEON, base

QWEN_8B = base("qwen3-8b")
QWEN_06B = base("qwen3-0.6b")
H100 = Machine("H100", "cuda", 80 * GIB, 256 * GIB, BNB)
MAC_32 = Machine("Apple GPU (arm64)", "mps", 24 * GIB, 32 * GIB, frozenset())


def test_full_fine_tuning_counts_gradients_and_optimiser_states_for_every_weight() -> None:
    full = estimate(QWEN_8B, A100, FULL, True, 1, 512, 16, Settings(method=FULL))
    lora = estimate(QWEN_8B, A100, LORA, True, 1, 512, 16)
    params = QWEN_8B.params
    assert full.parts["gradients"] == int(params * 2)
    assert full.parts["optimizer"] == int(params * 2)
    assert "adapter" not in full.parts and lora.parts["adapter"] < full.parts["gradients"] / 20
    assert full.peak_bytes > 2.5 * lora.peak_bytes
    assert full.label == "Full weights bf16 with checkpointing"


def test_full_fine_tuning_on_the_cpu_keeps_fp32_adam_states() -> None:
    found = estimate(QWEN_06B, XEON, FULL, False, 1, 256, 16, Settings(method=FULL))
    assert found.parts["optimizer"] == int(QWEN_06B.params * 8)
    assert found.parts["gradients"] == int(QWEN_06B.params * 4)


def test_full_fine_tuning_refuses_with_lora_as_the_way_out_when_it_does_not_fit() -> None:
    found = plan(QWEN_8B, [RTX_4090], Settings(method=FULL), 160, 3000)
    assert found.chosen is None
    assert found.refusal is not None and "with Full fine-tuning" in found.refusal
    assert "Train with LoRA instead (Supervised fine-tuning)" in found.refusal
    assert plan(QWEN_8B, [RTX_4090], Settings(), 160, 3000).chosen is not None


def test_full_fine_tuning_that_fits_says_it_writes_a_full_copy_of_the_weights() -> None:
    found = plan(QWEN_06B, [H100], Settings(method=FULL), 160, 3000)
    assert found.chosen is not None and found.chosen.strategy == FULL
    assert found.note is not None and "writes a new copy of every weight" in found.note
    assert found.recipe()["method"] == FULL and found.recipe()["strategy"] == FULL


def test_full_fine_tuning_on_a_mac_runs_when_it_fits_and_says_what_does_not() -> None:
    small = plan(QWEN_06B, [MAC_32], Settings(method=FULL), 160, 3000)
    assert small.chosen is not None and small.chosen.precision == "fp32"
    large = plan(QWEN_06B, [M1_PRO], Settings(method=FULL), 160, 3000)
    assert large.chosen is None and large.refusal is not None and "GPU-usable unified memory" in large.refusal


def test_dpo_holds_two_answers_per_row_and_a_reference_copy_of_the_adapter() -> None:
    sft = estimate(QWEN_8B, A100, LORA, False, 2, 512, 16, Settings())
    dpo = estimate(QWEN_8B, A100, LORA, False, 2, 512, 16, Settings(method=DPO))
    assert dpo.parts["logits"] == pytest.approx(2 * sft.parts["logits"], rel=1e-6)
    assert dpo.parts["activations"] > 1.9 * sft.parts["activations"]
    assert dpo.parts["reference"] > 0 and dpo.parts["weights"] == sft.parts["weights"]


def test_grpo_adds_the_generation_cache_and_the_judge_it_loads() -> None:
    plain = estimate(QWEN_8B, A100, LORA, True, 1, 512, 16, Settings(method=GRPO))
    judged = estimate(QWEN_8B, A100, LORA, True, 1, 512, 16, Settings(method=GRPO, judge_params=4e9))
    assert plain.parts["generation"] > 0 and "judge" not in plain.parts
    assert judged.parts["judge"] == int(4e9 * 2)
    assert judged.peak_bytes - plain.peak_bytes == judged.parts["judge"]


def test_each_method_costs_its_own_time() -> None:
    option = estimate(QWEN_8B, A100, LORA, True, 1, 512, 16)
    minutes = {
        method: train_minutes(QWEN_8B, option, 1000, 1, 16, 512, 0, None, Settings(method=method))
        for method in (SFT, DPO, GRPO)
    }
    assert minutes[SFT] < minutes[DPO] < minutes[GRPO]
    four = train_minutes(QWEN_8B, option, 1000, 1, 16, 512, 0, None, Settings(method=GRPO, generations=4))
    eight = train_minutes(QWEN_8B, option, 1000, 1, 16, 512, 0, None, Settings(method=GRPO, generations=8))
    assert eight > four


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        (Settings(method="ppo"), "Unknown method ppo"),
        (Settings(method=FULL, strategy=QLORA), "takes no LoRA or QLoRA strategy"),
        (Settings(method=DPO, strategy=FULL), "pick Full fine-tuning"),
        (Settings(method=GRPO, generations=3), "not 3"),
    ],
)
def test_a_method_refuses_settings_that_do_not_belong_to_it(settings: Settings, message: str) -> None:
    with pytest.raises(PlanError, match=message):
        plan(QWEN_06B, [A100], settings, 160, 100)


def test_the_method_and_its_default_learning_rate_are_not_overrides() -> None:
    settings = Settings(method=DPO, learning_rate=LEARNING_RATES[DPO])
    assert settings.overrides() == []
    assert replace(settings, learning_rate=1e-4).overrides() == ["learning_rate"]


def test_the_worker_plans_again_with_the_stored_method() -> None:
    recipe = plan(QWEN_06B, [A100], Settings(method=GRPO, generations=8), 160, 100).recipe()
    restored = settings_of(recipe, ())
    assert (restored.method, restored.generations) == (GRPO, 8)


@pytest.mark.parametrize(
    ("batch", "accumulate", "rows", "generations", "expected"),
    [
        (4, 4, 100, 4, (4, 4)),
        (4, 4, 4, 2, (4, 2)),
        (1, 16, 7, 4, (1, 16)),
        (8, 2, 1, 16, (8, 2)),
        (4, 4, 1, 8, (4, 2)),
        (4, 1, 1, 8, (8, 1)),
    ],
)
def test_grpo_fits_one_generation_batch_inside_the_prompts(
    batch: int, accumulate: int, rows: int, generations: int, expected: tuple[int, int]
) -> None:
    found = grpo_batches(batch, accumulate, rows, generations)
    assert found == expected
    assert (found[0] * found[1]) % generations == 0
