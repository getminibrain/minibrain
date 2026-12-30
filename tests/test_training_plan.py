import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import torch

from minibrain.api.training_plan import base_train_fit
from minibrain.ml.examples import Encoded
from minibrain.ml.methods import DPO, FULL, GRPO
from minibrain.ml.planner import (
    EVAL_ROWS,
    GIB,
    HEADROOM,
    LORA,
    QLORA,
    Base,
    Machine,
    PlanError,
    Settings,
    estimate,
    estimated_tokens,
    eval_checks,
    loss_rows,
    plan,
    scheduler_type,
    train_minutes,
    train_steps,
    warmup_steps,
)
from minibrain.models.hardware import Gpu, NodeReport
from minibrain.tasks.contracts import label_set
from minibrain.tasks.examples import single
from minibrain.tasks.prompting import Prompting
from tests.conftest import Harness
from tests.test_flow import SLUG, create_with_dataset

CATALOG = Path(__file__).resolve().parent.parent / "minibrain" / "catalog" / "catalog.json"
ENTRIES = {entry["id"]: entry for entry in json.loads(CATALOG.read_text())["entries"]}
BNB = frozenset({"bitsandbytes"})
RTX_4090 = Machine("RTX 4090", "cuda", 24 * GIB, 64 * GIB, BNB)
L4_PLAIN = Machine("L4", "cuda", 24 * GIB, 64 * GIB, frozenset())
RTX_5090 = Machine("RTX 5090", "cuda", 32 * GIB, 64 * GIB, BNB)
A100 = Machine("A100 80GB", "cuda", 80 * GIB, 256 * GIB, BNB)
MI300X = Machine("MI300X", "rocm", 192 * GIB, 512 * GIB, BNB)
M1_PRO = Machine("Apple GPU (arm64)", "mps", int(10.7 * GIB), 16 * GIB, frozenset())
XEON = Machine("Xeon", "cpu", None, 64 * GIB, BNB)


def base(identifier: str) -> Base:
    entry = ENTRIES[identifier]
    variant = entry["variants"][0]
    return Base.of(
        entry["name"],
        entry["params_b"],
        variant["weights_bytes"],
        entry["context_tokens"],
        entry["shape"],
        entry["moe"],
    )


def chosen(identifier: str, machine: Machine, settings: Settings | None = None) -> tuple[str, bool, int]:
    found = plan(base(identifier), [machine], settings or Settings(), 160, 3000)
    assert found.chosen is not None, found.refusal
    assert found.chosen.peak_bytes <= (machine.available_bytes or 0) * HEADROOM
    return found.chosen.strategy, found.chosen.checkpointing, found.chosen.micro_batch


@pytest.mark.parametrize(
    ("identifier", "machine", "expected"),
    [
        ("qwen3-0.6b", RTX_4090, (LORA, False, 8)),
        ("qwen3-8b", RTX_4090, (LORA, True, 8)),
        ("qwen3-14b", RTX_4090, (QLORA, True, 8)),
        ("qwen3-32b", RTX_5090, (QLORA, True, 8)),
        ("qwen3-32b", A100, (LORA, True, 8)),
        ("llama-3.3-70b-instruct", A100, (QLORA, True, 8)),
        ("llama-3.3-70b-instruct", MI300X, (LORA, True, 8)),
        ("qwen3-0.6b", M1_PRO, (LORA, False, 1)),
        ("qwen3-4b", XEON, (LORA, False, 8)),
    ],
)
def test_the_fastest_strategy_that_fits_with_headroom_is_chosen(
    identifier: str, machine: Machine, expected: tuple[str, bool, int]
) -> None:
    assert chosen(identifier, machine) == expected


def test_basis_names_the_strategy_and_the_memory() -> None:
    found = plan(base("qwen3-14b"), [RTX_4090], Settings(), 160, 3000)
    assert found.basis == "QLoRA 4-bit with checkpointing · fits in 14 GB of 24 GB"
    recipe = found.recipe()
    assert (recipe["strategy"], recipe["checkpointing"], recipe["micro_batch"], recipe["grad_accum"]) == (
        QLORA,
        True,
        8,
        2,
    )
    assert (recipe["optimizer"], recipe["precision"], recipe["seq_len"]) == ("paged_adamw_8bit", "bf16", 160)
    assert recipe["plan"]["label"] == "QLoRA 4-bit with checkpointing"


def test_rocm_quantizes_with_bitsandbytes_without_paged_optimisers() -> None:
    found = plan(base("llama-3.3-70b-instruct"), [Machine("MI250", "rocm", 64 * GIB, 256 * GIB, BNB)], Settings(), 160)
    assert found.chosen is not None
    assert (found.chosen.strategy, found.chosen.optimizer) == (QLORA, "adamw_8bit")


def test_nothing_fits_refuses_with_the_smallest_plan_and_the_memory() -> None:
    found = plan(base("qwen3-14b"), [L4_PLAIN], Settings(), 160, 3000)
    assert found.chosen is None
    assert found.refusal == (
        "Qwen3 14B does not fit for training on L4: the smallest plan, LoRA bf16 with checkpointing at 1 row of 160 "
        "tokens, needs about 30 GB, and L4 has 24 GB of GPU memory (20 GB after 15% headroom). QLoRA 4-bit with "
        "checkpointing would fit in 14 GB, but QLoRA needs bitsandbytes on the worker (minibrain[qlora]). Use a "
        "smaller base, shorter examples, or a machine with more memory."
    )


def test_apple_silicon_says_qlora_needs_an_nvidia_gpu() -> None:
    found = plan(base("qwen3-4b"), [M1_PRO], Settings(), 160, 3000)
    assert found.chosen is None
    assert found.refusal is not None
    assert "QLoRA needs an NVIDIA GPU" in found.refusal
    assert [option.supported for option in found.options] == [True, True, False, False]


QWEN_2B_SHAPE = {
    "hidden": 2048,
    "layers": 24,
    "vocab": 248320,
    "heads": 8,
    "kv_heads": 2,
    "head_dim": 256,
    "intermediate": 6144,
    "tied": True,
}
MAC_16 = replace(M1_PRO, gpu_bytes=12_713_115_648)
MEASURED_ON_A_MAC = [
    ("0.6b", 112, "fp32", False, 3.37),
    ("0.6b", 112, "fp16", False, 2.14),
    ("0.6b", 512, "fp32", False, 5.23),
    ("0.6b", 1024, "fp16", False, 7.18),
    ("0.6b", 2048, "fp32", True, 4.79),
    ("0.6b", 2048, "fp16", True, 3.60),
    ("0.6b", 4096, "fp16", True, 9.29),
    ("2b", 112, "fp16", False, 7.47),
    ("2b", 512, "fp16", False, 8.54),
    ("2b", 768, "fp16", False, 10.43),
    ("2b", 512, "fp16", True, 7.47),
    ("2b", 2048, "fp16", True, 7.47),
    ("2b", 2048, "fp32", True, 10.23),
]


def mac_base(size: str) -> Base:
    if size == "0.6b":
        return base("qwen3-0.6b")
    return Base.of("Qwen3.5 2B", 2.27, 4_548_221_488, 262_144, QWEN_2B_SHAPE)


@pytest.mark.parametrize(("size", "seq", "precision", "checkpointing", "measured"), MEASURED_ON_A_MAC)
def test_a_mac_plan_covers_the_memory_measured_on_an_m1_pro(
    size: str, seq: int, precision: str, checkpointing: bool, measured: float
) -> None:
    option = estimate(mac_base(size), MAC_16, LORA, checkpointing, 1, seq, 16, None, 1, precision)
    assert measured <= option.peak_bytes / GIB <= measured + 3.2


@pytest.mark.parametrize(
    ("size", "seq", "precision"),
    [("0.6b", 112, "fp32"), ("0.6b", 2048, "fp32"), ("0.6b", 4096, "fp16"), ("2b", 112, "fp16"), ("2b", 2048, "fp16")],
)
def test_a_mac_trains_in_16_bit_only_where_32_bit_does_not_fit(size: str, seq: int, precision: str) -> None:
    found = plan(mac_base(size), [MAC_16], Settings(), seq, 1000)
    assert found.chosen is not None and found.chosen.precision == precision
    assert found.recipe()["precision"] == precision
    assert found.chosen.label.startswith(f"LoRA {precision}")


@pytest.mark.parametrize("method", [DPO, GRPO, FULL])
def test_only_supervised_lora_trains_in_16_bit_on_a_mac(method: str) -> None:
    found = plan(mac_base("2b"), [MAC_16], Settings.defaults_for(method), 2048, 1000)
    assert {option.precision for option in found.options} == {"fp32"}


def test_a_base_with_encoders_stays_in_32_bit_on_a_mac() -> None:
    whole = mac_base("2b")
    found = plan(replace(whole, shape=replace(whole.shape, encoders=True)), [MAC_16], Settings(), 2048, 1000)
    assert found.chosen is None and {option.precision for option in found.options} == {"fp32"}


def test_overriding_to_qlora_on_a_mac_is_refused() -> None:
    found = plan(base("qwen3-0.6b"), [M1_PRO], Settings(strategy=QLORA), 160, 3000)
    assert found.chosen is None
    assert found.refusal == (
        "Qwen3 0.6B cannot train on Apple GPU (arm64): QLoRA 4-bit would fit in 2.2 GB, but QLoRA needs an NVIDIA GPU."
    )


def test_the_faster_machine_wins_and_unknown_memory_plans_nothing() -> None:
    found = plan(base("qwen3-1.7b"), [XEON, RTX_4090], Settings(), 160, 3000)
    assert found.machine == RTX_4090
    unknown = plan(base("qwen3-1.7b"), [Machine("worker", "cuda", None, None)], Settings(), 160, 3000)
    assert (unknown.chosen, unknown.refusal, unknown.machine) == (None, None, None)
    assert "plans on its own" in unknown.basis


def test_overrides_pin_the_plan_and_are_recorded() -> None:
    settings = Settings(strategy=QLORA, checkpointing=False, micro_batch=2, seq_len=512, rank=32, learning_rate=1e-4)
    found = plan(base("qwen3-0.6b"), [RTX_4090], settings, 160, 3000)
    assert found.chosen is not None
    assert (found.chosen.strategy, found.chosen.checkpointing, found.chosen.micro_batch) == (QLORA, False, 2)
    recipe = found.recipe()
    assert (recipe["seq_len"], recipe["rank"], recipe["alpha"], recipe["learning_rate"]) == (512, 32, 64, 1e-4)
    assert recipe["overrides"] == ["strategy", "checkpointing", "micro_batch", "seq_len", "rank", "learning_rate"]


def test_sequence_length_fits_the_data_and_the_context() -> None:
    assert plan(base("qwen3-0.6b"), [RTX_4090], Settings(), 150, 3000).seq_len == 160
    assert plan(base("olmo-2-1b-instruct"), [A100], Settings(), 9000, 3000).seq_len == 4096
    with pytest.raises(PlanError, match="past OLMo 2 1B Instruct's context of 4,096"):
        plan(base("olmo-2-1b-instruct"), [A100], Settings(seq_len=8192), 100, 3000)
    assert estimated_tokens(400) == 148


def test_quantized_weights_cannot_be_planned() -> None:
    quantized = Base("Qwen3 8B FP8", 8e9, 40960, base("qwen3-8b").shape, quantized="fp8")
    with pytest.raises(PlanError, match="FP8 weights, which can be served but not fine-tuned"):
        plan(quantized, [A100], Settings(), 100)


def test_larger_micro_batches_are_never_planned_past_the_rows() -> None:
    found = plan(base("qwen3-0.6b"), [RTX_4090], Settings(), 160, 3)
    assert found.chosen is not None
    assert found.chosen.micro_batch == 2


def worker_hardware(memory: int | None, accelerator: str = "cuda", libraries: tuple[str, ...] = ()) -> dict[str, Any]:
    gpus = [Gpu("Test GPU", memory)] if memory and accelerator != "cpu" else []
    report = NodeReport(
        host="gpu-box",
        system="linux",
        arch="x86_64",
        cpu_count=16,
        ram_bytes=64 * GIB if accelerator != "cpu" else memory,
        accelerator=accelerator,
        accelerator_name="Test GPU" if accelerator != "cpu" else "Test CPU",
        usable_bytes=memory,
        gpus=gpus,
        versions={name: "1.0" for name in libraries},
    )
    return report.as_dict()


def register(harness: Harness, hardware: dict[str, Any], host: str = "gpu-box", pool: str = "local") -> None:
    body = {
        "id": f"worker-{host}",
        "host": host,
        "kinds": ["train", "eval"],
        "gpus": 1,
        "pool": pool,
        "hardware": hardware,
    }
    assert harness.internal("/register", body).status_code == 200


def test_training_plan_reads_the_data_and_the_worker(harness: Harness) -> None:
    create_with_dataset(harness)
    unknown = harness.client.get(f"/api/models/{SLUG}/training-plan").json()
    assert (unknown["level"], unknown["chosen"], unknown["machine"]) == ("unknown", None, None)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    found = harness.client.get(f"/api/models/{SLUG}/training-plan").json()
    assert (found["level"], found["machine"], found["rows"], found["general_rows"]) == ("fits", "Test GPU", 162, 16)
    assert found["chosen"]["label"] == "LoRA bf16"
    assert found["basis"].startswith("LoRA bf16 · fits in ")
    assert [option["label"] for option in found["options"]] == [
        "LoRA bf16",
        "LoRA bf16 with checkpointing",
        "QLoRA 4-bit",
        "QLoRA 4-bit with checkpointing",
    ]
    assert found["defaults"] == found["defaults"] | {"strategy": "lora", "rank": 16, "max_rows": 3000}
    pinned = harness.client.get(f"/api/models/{SLUG}/training-plan?strategy=qlora&micro_batch=2").json()
    assert pinned["chosen"]["strategy"] == "qlora"
    assert pinned["chosen"]["micro_batch"] == 2
    assert pinned["overrides"] == ["strategy", "micro_batch"]
    assert pinned["defaults"]["strategy"] == "lora"


def test_overrides_are_validated(harness: Harness) -> None:
    create_with_dataset(harness)
    url = f"/api/models/{SLUG}/versions"
    invalid = (
        {"micro_batch": 0},
        {"learning_rate": 1},
        {"strategy": "dora"},
        {"rank": 512},
        {"seq_len": 8},
        {"warmup": -0.01},
        {"warmup": 0.51},
        {"scheduler": "step"},
        {"dropout": -0.01},
        {"dropout": 0.31},
        {"weight_decay": -0.01},
        {"weight_decay": 0.21},
    )
    for body in invalid:
        assert harness.client.post(url, json={"kind": "lora", **body}).status_code == 422, body
    response = harness.client.post(url, json={"kind": "lora", "seq_len": 50_000})
    assert response.status_code == 409
    assert "past Qwen3 0.6B's context of 40,960" in response.json()["detail"]


def test_a_version_that_cannot_fit_is_refused_up_front(harness: Harness) -> None:
    create_with_dataset(harness)
    register(harness, worker_hardware(2 * GIB, accelerator="cpu"))
    response = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora"})
    assert response.status_code == 409
    assert response.json()["detail"].startswith("Qwen3 0.6B does not fit for training on Test CPU in pool local")
    assert harness.claim(["train"]) is None


def test_the_chosen_settings_reach_the_training_job(harness: Harness) -> None:
    create_with_dataset(harness)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    body = {"kind": "lora", "strategy": "qlora", "rank": 8, "epochs": 2, "max_rows": 100, "seq_len": 128}
    version = harness.client.post(f"/api/models/{SLUG}/versions", json=body)
    assert version.status_code == 201, version.text
    stored = version.json()["recipe"]
    assert (stored["strategy"], stored["rank"], stored["alpha"], stored["seq_len"]) == ("qlora", 8, 16, 128)
    claim = harness.claim(["train"])
    assert claim is not None
    recipe = claim["params"]["recipe"]
    assert recipe | stored == recipe
    assert recipe["optimizer"] == "paged_adamw_8bit"
    assert set(recipe["overrides"]) == {"strategy", "rank", "epochs", "max_rows", "seq_len"}
    assert claim["params"]["plan_base"]["shape"]["hidden"] == 1024


def test_catalogue_variants_carry_the_memory_to_train(harness: Harness) -> None:
    catalogue = harness.client.get("/api/catalog").json()
    entries = {entry["id"]: entry for entry in catalogue["entries"]}
    small = entries["qwen3-0.6b"]["variants"][0]["train_fit"]
    assert (small["level"], small["available_bytes"]) == ("unknown", None)
    assert 1 * GIB < small["needed_bytes"] < 4 * GIB
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    entries = {entry["id"]: entry for entry in harness.client.get("/api/catalog").json()["entries"]}
    variants = {variant["format"] + variant["precision"]: variant for variant in entries["qwen3-8b"]["variants"]}
    assert variants["safetensorsbf16"]["train_fit"]["level"] == "fits"
    assert variants["safetensorsfp8"]["train_fit"]["level"] == "unsupported"
    assert variants["ggufq8_0"]["train_fit"]["needed_bytes"] is None
    assert entries["llama-3.3-70b-instruct"]["variants"][0]["train_fit"]["level"] == "insufficient"


def train_fits(harness: Harness) -> dict[str, dict[str, Any]]:
    entries = harness.client.get("/api/catalog").json()["entries"]
    return {entry["id"]: entry["variants"][0]["train_fit"] for entry in entries}


def test_the_memory_to_train_is_lora_on_a_mac_and_qlora_once_an_nvidia_gpu_trains(harness: Harness) -> None:
    reference = train_fits(harness)["qwen3-0.6b"]
    assert (reference["level"], reference["strategy"], reference["reference"]) == ("unknown", "qlora", True)
    assert "on an NVIDIA GPU" in reference["basis"]
    register(harness, worker_hardware(int(10.7 * GIB), accelerator="mps"), host="mac")
    mac = train_fits(harness)
    small, large = mac["qwen3-0.6b"], mac["qwen3-4b"]
    assert (small["level"], small["strategy"], small["reference"]) == ("fits", "lora", False)
    assert small["needed_bytes"] > reference["needed_bytes"]
    assert small["needed_bytes"] <= small["available_bytes"] * HEADROOM
    assert (large["level"], large["strategy"]) == ("insufficient", "lora")
    assert large["needed_bytes"] > large["available_bytes"] * HEADROOM
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    nvidia = train_fits(harness)["qwen3-0.6b"]
    assert (nvidia["level"], nvidia["strategy"], nvidia["reference"]) == ("fits", "qlora", False)
    assert nvidia["needed_bytes"] == reference["needed_bytes"]


@pytest.mark.parametrize("machine", [M1_PRO, XEON, L4_PLAIN, RTX_4090], ids=lambda machine: machine.name)
@pytest.mark.parametrize("identifier", ["qwen3-0.6b", "qwen3-8b", "qwen3-32b"])
def test_the_memory_to_train_never_disagrees_with_whether_it_trains(identifier: str, machine: Machine) -> None:
    found = base_train_fit(base(identifier), [machine])
    assert found.needed_bytes is not None and not found.reference
    assert found.strategy == (QLORA if machine.quantizes else LORA)
    assert (found.level == "fits") == (found.needed_bytes <= (machine.available_bytes or 0) * HEADROOM)


def encoded(lengths: list[int]) -> list[Encoded]:
    return [Encoded(list(range(length)), length // 2) for length in lengths]


def test_the_worker_keeps_the_stored_plan_when_it_fits_and_replans_when_not() -> None:
    from minibrain.ml.strategies import fit_here

    stored = plan(base("qwen3-8b"), [A100], Settings(), 160, 3000).recipe()
    kept, replanned = fit_here(base("qwen3-8b"), A100, stored, encoded([100, 150]))
    assert not replanned
    assert kept.chosen is not None
    assert (kept.chosen.strategy, kept.chosen.micro_batch, kept.seq_len) == (stored["strategy"], 8, 160)
    moved, replanned = fit_here(base("qwen3-8b"), RTX_4090, stored, encoded([100, 150]))
    assert replanned
    assert moved.chosen is not None
    assert moved.chosen.peak_bytes <= 24 * GIB * HEADROOM


def test_an_override_that_no_longer_fits_on_the_worker_fails() -> None:
    from minibrain.ml.strategies import fit_here

    stored = plan(base("qwen3-8b"), [A100], Settings(strategy=LORA, checkpointing=False), 160, 3000).recipe()
    found, _ = fit_here(base("qwen3-8b"), M1_PRO, stored, encoded([100]))
    assert found.chosen is None
    assert found.refusal is not None
    assert found.refusal.endswith(
        "Change the settings back to the defaults, or use a smaller base or a machine with more memory."
    )


def test_the_chosen_settings_reach_the_trainer_config(tmp_path: Path) -> None:
    from minibrain.ml import train
    from minibrain.ml.strategies import quantization_config

    recipe = plan(base("qwen3-14b"), [RTX_4090], Settings(), 160, 3000).recipe()
    config = train.sft_config(tmp_path, recipe, "cpu", 3000)
    assert (config.num_train_epochs, config.learning_rate, config.max_length) == (1.0, 2e-4, 160)
    assert (config.per_device_train_batch_size, config.gradient_accumulation_steps) == (8, 2)
    assert (config.gradient_checkpointing, config.gradient_checkpointing_kwargs) == (True, {"use_reentrant": False})
    assert getattr(config.optim, "value", config.optim) == "paged_adamw_8bit"
    lora = train.lora_config(recipe | {"rank": 8, "alpha": 16}, torch.nn.Linear(2, 2))
    assert (lora.r, lora.lora_alpha, lora.lora_dropout, lora.target_modules) == (8, 16, 0.05, "all-linear")
    quantized = quantization_config(recipe, "cpu")
    assert quantized is not None
    assert (quantized.load_in_4bit, quantized.bnb_4bit_quant_type, quantized.bnb_4bit_use_double_quant) == (
        True,
        "nf4",
        True,
    )
    assert quantization_config(recipe | {"strategy": LORA}, "cuda") is None


def test_examples_are_measured_on_the_tokens_training_uses() -> None:
    from minibrain.ml.examples import encode, longest, truncated

    class Tokenizer:
        def apply_chat_template(self, messages: list[dict[str, str]], **options: Any) -> str:
            text = "".join(f"<{m['role']}>{m['content']}" for m in messages)
            return text + ("<assistant>" if options.get("add_generation_prompt") else "")

        def __call__(self, text: str, add_special_tokens: bool) -> dict[str, list[int]]:
            return {"input_ids": [ord(character) for character in text]}

    prompting = Prompting(
        "Classify the input. Answer with the label only.", label_set(["billing", "bug"]), trained=True
    )
    [found] = encode(Tokenizer(), prompting, single("hi", "billing"), {})
    prompt = len("<system>Classify the input. Answer with the label only.<user>hi<assistant>")
    assert found.offset == prompt
    assert len(found.tokens) == prompt + len("billing")
    assert longest([found]) == len(found.tokens)
    assert truncated([found], 10) == 1


def test_time_grows_with_the_work_and_slows_with_qlora_and_checkpointing() -> None:
    eight = base("qwen3-8b")
    lora = estimate(eight, A100, LORA, False, 8, 512, 16)
    minutes = train_minutes(eight, lora, 3000, 1, 16, 512, 300)
    assert 20 < minutes < 30
    assert train_minutes(eight, lora, 6000, 1, 16, 512, 300) > minutes
    assert train_minutes(eight, lora, 3000, 2, 16, 512, 300) > minutes
    assert train_minutes(eight, lora, 3000, 1, 32, 512, 300) > minutes
    assert train_minutes(eight, lora, 3000, 1, 16, 1024, 300) > minutes
    assert train_minutes(eight, estimate(eight, A100, QLORA, False, 8, 512, 16), 3000, 1, 16, 512, 300) > minutes
    assert train_minutes(eight, estimate(eight, A100, LORA, True, 8, 512, 16), 3000, 1, 16, 512, 300) > minutes
    assert train_minutes(eight, estimate(eight, XEON, LORA, False, 8, 512, 16), 3000, 1, 16, 512, 300) > minutes
    assert train_minutes(eight, lora, 3000, 1, 16, 512, 300, 5) > train_minutes(eight, lora, 3000, 1, 16, 512, 300, 100)
    assert train_minutes(eight, lora, 3000, 1, 16, 512, 0) < minutes
    assert train_steps(3000, 1, 8, 2) == 188
    assert train_steps(3000, 2.5, 4, 4) == 469
    assert (eval_checks(188, 50), eval_checks(188, None), eval_checks(5, None), eval_checks(1, 10)) == (4, 9, 5, 1)


def test_every_trainer_machine_is_planned_and_one_can_be_pinned() -> None:
    eight = base("qwen3-8b")
    silent = Machine("worker", "cuda", None, None)
    found = plan(eight, [M1_PRO, A100, silent], Settings(), 160, 3000)
    assert found.machine == A100
    assert [item.machine for item in found.machines] == [M1_PRO, A100, silent]
    mac, a100, unknown = found.machines
    assert mac.chosen is None
    assert mac.refusal is not None
    assert mac.refusal.startswith("Qwen3 8B does not fit for training on Apple GPU (arm64)")
    assert mac.smallest is not None
    assert mac.smallest.peak_bytes > (M1_PRO.available_bytes or 0) * HEADROOM
    assert a100.chosen is not None
    assert a100.steps == train_steps(3333, 1, a100.chosen.micro_batch, a100.chosen.grad_accum)
    assert (a100.minutes(100) or 0) > 2
    assert (unknown.chosen, unknown.refusal, unknown.minutes(100)) == (None, None, None)
    pinned = plan(eight, [M1_PRO, A100, silent], Settings(), 160, 3000, "Apple GPU (arm64)")
    assert (pinned.machine, pinned.chosen, pinned.refusal) == (M1_PRO, None, mac.refusal)
    assert len(pinned.machines) == 3
    with pytest.raises(PlanError, match="No training machine called H100"):
        plan(eight, [A100], Settings(), 160, 3000, "H100")


def test_a_pool_limits_the_machines_the_plan_chooses_from() -> None:
    eight = base("qwen3-8b")
    mac = replace(M1_PRO, pool="desk")
    a100 = replace(A100, pool="gpu-pool")
    found = plan(eight, [mac, a100], Settings(), 160, 3000, pool="desk")
    assert (found.machine, found.chosen) == (mac, None)
    assert [item.machine for item in found.machines] == [mac, a100]
    assert plan(eight, [mac, a100], Settings(), 160, 3000, pool="gpu-pool").machine == a100
    with pytest.raises(PlanError, match="No training machine called A100 80GB in the desk pool"):
        plan(eight, [mac, a100], Settings(), 160, 3000, "A100 80GB", "desk")
    with pytest.raises(PlanError, match="No training machine in the cloud pool"):
        plan(eight, [mac, a100], Settings(), 160, 3000, pool="cloud")


def test_alpha_accumulation_scoring_and_seed_reach_the_recipe() -> None:
    plain = plan(base("qwen3-0.6b"), [RTX_4090], Settings(rank=8), 160, 3000).recipe()
    assert (plain["alpha"], plain["seed"], plain["grad_accum"]) == (16, 7, 2)
    assert "eval_every" not in plain
    settings = Settings(alpha=24, grad_accum=4, eval_every=25, seed=11)
    found = plan(base("qwen3-0.6b"), [RTX_4090], settings, 160, 3000)
    assert found.chosen is not None
    assert found.chosen.grad_accum == 4
    recipe = found.recipe()
    assert (recipe["alpha"], recipe["grad_accum"], recipe["eval_every"], recipe["seed"]) == (24, 4, 25, 11)
    assert recipe["overrides"] == ["alpha", "grad_accum", "eval_every", "seed"]


def test_the_worker_keeps_alpha_seed_and_scoring_when_it_replans() -> None:
    from minibrain.ml.strategies import fit_here

    settings = Settings(alpha=8, grad_accum=4, eval_every=30, seed=3)
    stored = plan(base("qwen3-8b"), [A100], settings, 160, 3000).recipe()
    moved, replanned = fit_here(base("qwen3-8b"), RTX_4090, stored, encoded([100, 150]))
    assert replanned
    recipe = moved.recipe()
    assert (recipe["alpha"], recipe["grad_accum"], recipe["eval_every"], recipe["seed"]) == (8, 4, 30, 3)


def test_seed_and_scoring_steps_reach_the_trainer_config(tmp_path: Path) -> None:
    from minibrain.ml import train

    recipe = plan(base("qwen3-0.6b"), [RTX_4090], Settings(), 160, 3000).recipe()
    plain = train.sft_config(tmp_path, recipe, "cpu", 3000, evaluate=True)
    assert (plain.seed, plain.eval_steps) == (7, 0.1)
    chosen = train.sft_config(tmp_path, recipe | {"seed": 11, "eval_every": 25}, "cpu", 3000, evaluate=True)
    assert (chosen.seed, chosen.eval_steps) == (11, 25)
    assert train.sft_config(tmp_path, recipe | {"eval_every": 25}, "cpu", 3000).eval_steps is None


def test_training_plan_lists_every_machine_the_time_and_the_queue(harness: Harness) -> None:
    create_with_dataset(harness)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    register(harness, worker_hardware(2 * GIB, accelerator="cpu"), host="cpu-box")
    url = f"/api/models/{SLUG}/training-plan"
    found = harness.client.get(url).json()
    assert (found["level"], found["machine"]) == ("fits", "Test GPU")
    assert found["minutes"] > 2
    assert found["steps"] >= 1
    assert found["grad_accum"] == found["chosen"]["grad_accum"]
    assert found["held_out_rows"] > 0
    assert found["queue"] == {"ahead": 0, "running": 0, "jobs": []}
    assert found["defaults"] | {"alpha": 32, "seed": 7, "eval_every": None} == found["defaults"]
    machines = {item["name"]: item for item in found["machines"]}
    assert set(machines) == {"Test GPU", "Test CPU"}
    gpu, cpu = machines["Test GPU"], machines["Test CPU"]
    assert (gpu["fits"], gpu["picked"], gpu["pool"], gpu["kind"], gpu["reason"]) == (True, True, "local", "cuda", None)
    assert gpu["minutes"] == found["minutes"]
    assert (cpu["fits"], cpu["picked"], cpu["chosen"], cpu["minutes"]) == (False, False, None, None)
    assert cpu["reason"].startswith("Qwen3 0.6B does not fit for training on Test CPU in pool local")
    assert cpu["smallest"]["peak_bytes"] > cpu["available_bytes"] * HEADROOM
    pinned = harness.client.get(url, params={"machine": "Test CPU"}).json()
    assert (pinned["level"], pinned["machine"], pinned["minutes"]) == ("insufficient", "Test CPU", None)
    assert len(pinned["machines"]) == 2
    missing = harness.client.get(url, params={"machine": "H100"})
    assert missing.status_code == 409
    assert missing.json()["detail"] == "No training machine called H100"
    refused = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "machine": "Test CPU"})
    assert refused.status_code == 409
    body = {"kind": "lora", "machine": "Test GPU", "alpha": 12, "grad_accum": 4, "eval_every": 20, "seed": 5}
    version = harness.client.post(f"/api/models/{SLUG}/versions", json=body)
    assert version.status_code == 201, version.text
    stored = version.json()["recipe"]
    assert (stored["alpha"], stored["grad_accum"], stored["eval_every"], stored["seed"]) == (12, 4, 20, 5)
    queued = harness.client.get(url).json()["queue"]
    assert (queued["ahead"], queued["running"]) == (1, 0)
    assert (
        queued["jobs"][0] | {"model": SLUG, "version": version.json()["number"], "status": "queued"}
        == (queued["jobs"][0])
    )
    claim = harness.claim(["train"])
    assert claim is not None
    assert claim["params"]["recipe"]["seed"] == 5


def test_a_pool_reaches_the_job_and_only_its_workers_claim_it(harness: Harness) -> None:
    create_with_dataset(harness)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    register(harness, worker_hardware(48 * GIB, libraries=("bitsandbytes",)), host="gpu-a10-1", pool="gpu-pool")
    url = f"/api/models/{SLUG}/training-plan"
    local = harness.client.get(url, params={"pool": "local"}).json()
    assert (local["level"], local["machine"]) == ("fits", "Test GPU on gpu-box")
    pooled = harness.client.get(url, params={"pool": "gpu-pool"}).json()
    assert pooled["machine"] == "Test GPU on gpu-a10-1"
    labels = {item["pool"]: item["pool_label"] for item in pooled["machines"]}
    assert labels == {"local": "This machine", "gpu-pool": "gpu-pool"}
    missing = harness.client.get(url, params={"pool": "cloud"})
    assert (missing.status_code, missing.json()["detail"]) == (409, "No training machine in the cloud pool")
    version = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "pool": "gpu-pool"})
    assert version.status_code == 201, version.text
    assert harness.claim(["train"]) is None
    claim = harness.claim(["train"], worker_id="worker-gpu-a10-1", pool="gpu-pool")
    assert claim is not None
    assert claim["job_id"] == version.json()["job"]["id"]


def test_a_pinned_machine_holds_the_job_to_its_pool(harness: Harness) -> None:
    create_with_dataset(harness)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    register(harness, worker_hardware(48 * GIB, libraries=("bitsandbytes",)), host="gpu-a10-1", pool="gpu-pool")
    body = {"kind": "lora", "machine": "Test GPU on gpu-a10-1"}
    version = harness.client.post(f"/api/models/{SLUG}/versions", json=body)
    assert version.status_code == 201, version.text
    assert harness.claim(["train"]) is None
    assert harness.claim(["train"], worker_id="worker-gpu-a10-1", pool="gpu-pool") is not None


def test_warmup_steps_are_a_rounded_share_of_the_steps_and_zero_turns_it_off() -> None:
    assert warmup_steps(0.05, 300) == 15
    assert warmup_steps(0.05, 50) == 3
    assert warmup_steps(0.1, 25) == 3
    assert warmup_steps(0.05, 10) == 1
    assert warmup_steps(0.01, 1) == 1
    assert warmup_steps(0.5, 7) == 4
    assert warmup_steps(0, 300) == 0


def test_warmup_defaults_to_five_percent_and_reaches_the_recipe() -> None:
    plain = plan(base("qwen3-0.6b"), [RTX_4090], Settings(general_share=0), 160, 3000)
    assert plain.recipe()["warmup"] == 0.05
    assert plain.steps == 188
    assert plain.warmup_steps == 9
    assert "warmup" not in plain.recipe()["overrides"]
    off = plan(base("qwen3-0.6b"), [RTX_4090], Settings(warmup=0), 160, 3000)
    assert (off.recipe()["warmup"], off.warmup_steps, off.recipe()["overrides"]) == (0, 0, ["warmup"])


def test_the_worker_keeps_the_warmup_when_it_replans() -> None:
    from minibrain.ml.strategies import fit_here

    stored = plan(base("qwen3-8b"), [A100], Settings(warmup=0.2), 160, 3000).recipe()
    moved, replanned = fit_here(base("qwen3-8b"), RTX_4090, stored, encoded([100, 150]))
    assert replanned
    assert moved.recipe()["warmup"] == 0.2


def test_warmup_steps_reach_the_trainer_config(tmp_path: Path) -> None:
    from minibrain.ml import train

    recipe = plan(base("qwen3-0.6b"), [RTX_4090], Settings(), 160, 3000).recipe()
    assert (recipe["micro_batch"], recipe["grad_accum"]) == (8, 2)
    config = train.sft_config(tmp_path, recipe, "cpu", 3000)
    assert (config.lr_scheduler_type, config.warmup_steps) == ("cosine", 9)
    assert train.sft_config(tmp_path, recipe | {"warmup": 0.1}, "cpu", 3000).warmup_steps == 19
    assert train.sft_config(tmp_path, recipe | {"warmup": 0}, "cpu", 3000).warmup_steps == 0
    assert train.sft_config(tmp_path, recipe | {"warmup": 0.05}, "cpu", 40).warmup_steps == 1


def test_warmup_is_planned_validated_and_stored_on_the_version(harness: Harness) -> None:
    create_with_dataset(harness)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    url = f"/api/models/{SLUG}/training-plan"
    plain = harness.client.get(url).json()
    assert (plain["defaults"]["warmup"], plain["overrides"]) == (0.05, [])
    assert plain["warmup_steps"] == warmup_steps(0.05, plain["steps"])
    off = harness.client.get(f"{url}?warmup=0").json()
    assert (off["warmup_steps"], off["overrides"]) == (0, ["warmup"])
    assert harness.client.get(f"{url}?warmup=0.6").status_code == 422
    version = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "warmup": 0.2})
    assert version.status_code == 201, version.text
    assert version.json()["recipe"]["warmup"] == 0.2
    claim = harness.claim(["train"])
    assert claim is not None
    assert claim["params"]["recipe"]["warmup"] == 0.2


def test_schedule_dropout_and_weight_decay_default_to_todays_run_and_reach_the_recipe() -> None:
    plain = plan(base("qwen3-0.6b"), [RTX_4090], Settings(), 160, 3000).recipe()
    assert (plain["scheduler"], plain["dropout"], plain["weight_decay"], plain["overrides"]) == (
        "cosine",
        0.05,
        0.0,
        [],
    )
    tuned = Settings(scheduler="linear", dropout=0.1, weight_decay=0.01)
    found = plan(base("qwen3-0.6b"), [RTX_4090], tuned, 160, 3000).recipe()
    assert (found["scheduler"], found["dropout"], found["weight_decay"]) == ("linear", 0.1, 0.01)
    assert found["overrides"] == ["scheduler", "dropout", "weight_decay"]


def test_the_worker_keeps_schedule_dropout_and_weight_decay_when_it_replans() -> None:
    from minibrain.ml.strategies import fit_here

    tuned = Settings(scheduler="constant", dropout=0.2, weight_decay=0.05)
    stored = plan(base("qwen3-8b"), [A100], tuned, 160, 3000).recipe()
    moved, replanned = fit_here(base("qwen3-8b"), RTX_4090, stored, encoded([100, 150]))
    assert replanned
    found = moved.recipe()
    assert (found["scheduler"], found["dropout"], found["weight_decay"]) == ("constant", 0.2, 0.05)


def test_a_constant_schedule_still_warms_up() -> None:
    assert scheduler_type("cosine", 9) == "cosine"
    assert scheduler_type("linear", 0) == "linear"
    assert scheduler_type("constant", 9) == "constant_with_warmup"
    assert scheduler_type("constant", 0) == "constant"


def test_schedule_dropout_and_weight_decay_reach_the_trainer_config(tmp_path: Path) -> None:
    from minibrain.ml import train

    recipe = plan(base("qwen3-0.6b"), [RTX_4090], Settings(), 160, 3000).recipe()
    plain = train.sft_config(tmp_path, recipe, "cpu", 3000)
    assert (plain.lr_scheduler_type, plain.weight_decay) == ("cosine", 0.0)
    linear = train.sft_config(tmp_path, recipe | {"scheduler": "linear", "weight_decay": 0.01}, "cpu", 3000)
    assert (linear.lr_scheduler_type, linear.weight_decay) == ("linear", 0.01)
    constant = train.sft_config(tmp_path, recipe | {"scheduler": "constant"}, "cpu", 3000)
    assert (constant.lr_scheduler_type, constant.warmup_steps) == ("constant_with_warmup", 9)
    flat = train.sft_config(tmp_path, recipe | {"scheduler": "constant", "warmup": 0}, "cpu", 3000)
    assert (flat.lr_scheduler_type, flat.warmup_steps) == ("constant", 0)
    assert train.lora_config(recipe | {"dropout": 0.15}, torch.nn.Linear(2, 2)).lora_dropout == 0.15
    old = {key: value for key, value in recipe.items() if key not in ("scheduler", "weight_decay")}
    legacy = train.sft_config(tmp_path, old, "cpu", 3000)
    assert (legacy.lr_scheduler_type, legacy.weight_decay) == ("cosine", 0.0)


def test_schedule_dropout_and_weight_decay_are_planned_and_stored_on_the_version(harness: Harness) -> None:
    create_with_dataset(harness)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    url = f"/api/models/{SLUG}/training-plan"
    defaults = harness.client.get(url).json()["defaults"]
    assert (defaults["scheduler"], defaults["dropout"], defaults["weight_decay"]) == ("cosine", 0.05, 0.0)
    tuned = harness.client.get(url, params={"scheduler": "linear", "dropout": 0.1, "weight_decay": 0.01}).json()
    assert tuned["overrides"] == ["scheduler", "dropout", "weight_decay"]
    body = {"kind": "lora", "scheduler": "constant", "dropout": 0.2, "weight_decay": 0.05}
    version = harness.client.post(f"/api/models/{SLUG}/versions", json=body)
    assert version.status_code == 201, version.text
    recipe = version.json()["recipe"]
    assert (recipe["scheduler"], recipe["dropout"], recipe["weight_decay"]) == ("constant", 0.2, 0.05)
    claim = harness.claim(["train"])
    assert claim is not None
    sent = claim["params"]["recipe"]
    assert (sent["scheduler"], sent["dropout"], sent["weight_decay"]) == ("constant", 0.2, 0.05)
    training = harness.client.get(f"/api/jobs/{claim['job_id']}").json()["setup"]["training"]
    assert (training["scheduler"], training["warmup"]) == ("constant", 0.05)


def test_held_out_loss_is_measured_on_the_first_rows_of_the_split(harness: Harness) -> None:
    assert (loss_rows(500), loss_rows(EVAL_ROWS), loss_rows(20), loss_rows(0)) == (EVAL_ROWS, EVAL_ROWS, 20, 0)
    create_with_dataset(harness)
    register(harness, worker_hardware(24 * GIB, libraries=("bitsandbytes",)))
    found = harness.client.get(f"/api/models/{SLUG}/training-plan").json()
    assert found["loss_rows"] == loss_rows(found["held_out_rows"])
    version = harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora"})
    assert version.status_code == 201, version.text
    claim = harness.claim(["train"])
    assert claim is not None
    training = harness.client.get(f"/api/jobs/{claim['job_id']}").json()["setup"]["training"]
    assert training["loss_rows"] == found["loss_rows"]
