import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from minibrain.base_models import ExpertLayout
from minibrain.ml.planner import (
    HALF,
    LORA,
    QLORA,
    REFERENCE_MACHINE,
    REFERENCE_SEQ,
    Base,
    Machine,
    Settings,
    estimate,
    reference_minimum,
)
from minibrain.models.catalog import bundled
from minibrain.models.hardware import needed_bytes
from minibrain.models.offload import gpu_need, ram_need

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build_catalog.py"
MAC = Machine("A Mac", "mps", None, None)
RANK = Settings().rank


def build() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_catalog", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def entry(identifier: str) -> dict[str, Any]:
    return next(found for found in bundled()["entries"] if found["id"] == identifier)


def variant(identifier: str) -> tuple[dict[str, Any], dict[str, Any]]:
    found = entry(identifier.split(":", 1)[0])
    return found, next(item for item in found["variants"] if item["id"] == identifier)


def base_of(found: dict[str, Any], item: dict[str, Any]) -> Base:
    return Base.of(
        found["name"], found["params_b"], item["weights_bytes"], found["context_tokens"], found["shape"], found["moe"]
    )


def smallest(base: Base, machine: Machine, strategy: str, precision: str | None = None) -> int:
    return estimate(base, machine, strategy, True, 1, REFERENCE_SEQ, RANK, None, 1, precision).peak_bytes


@pytest.mark.parametrize("identifier", ["qwen3-0.6b:bf16:safetensors", "llama-3.1-8b-instruct:bf16:safetensors"])
def test_a_16_bit_variant_carries_the_planners_memory_to_run_and_train(identifier: str) -> None:
    found, item = variant(identifier)
    base = base_of(found, item)
    weights = item["weights_bytes"]
    assert item["memory"] == {
        "run_bytes": needed_bytes(weights),
        "run_mac_bytes": needed_bytes(2 * weights),
        "experts_in_ram": None,
        "lora_bytes": smallest(base, REFERENCE_MACHINE, LORA),
        "qlora_bytes": reference_minimum(base).peak_bytes,
        "lora_mac_bytes": smallest(base, MAC, LORA, HALF),
    }
    assert reference_minimum(base).strategy == QLORA
    assert item["memory"]["qlora_bytes"] < item["memory"]["lora_bytes"] < item["memory"]["lora_mac_bytes"]


def test_quantized_variants_run_but_do_not_train_and_fp8_needs_an_nvidia_gpu() -> None:
    _, fp8 = variant("qwen3-8b:fp8:safetensors")
    assert fp8["memory"]["run_bytes"] == needed_bytes(fp8["weights_bytes"])
    assert fp8["memory"]["run_mac_bytes"] is None
    _, gguf = variant("qwen3-8b:q8_0:gguf")
    assert gguf["memory"]["run_mac_bytes"] == gguf["memory"]["run_bytes"] == needed_bytes(gguf["weights_bytes"])
    for item in (fp8, gguf):
        assert item["memory"]["lora_bytes"] is item["memory"]["qlora_bytes"] is item["memory"]["lora_mac_bytes"] is None


def test_a_mixture_of_experts_gguf_names_the_least_gpu_and_the_ram_for_its_experts() -> None:
    _, item = variant("qwen3-coder-30b-a3b-instruct:ud-q4_k_xl:gguf")
    layout = ExpertLayout.of(item["files"])
    assert layout is not None
    assert item["memory"]["experts_in_ram"] == {
        "gpu_bytes": gpu_need(layout, layout.layers),
        "ram_bytes": ram_need(layout, layout.layers),
    }
    assert item["memory"]["experts_in_ram"]["gpu_bytes"] < item["memory"]["run_bytes"]


def test_deepseek_v3_trains_as_a_mixture_of_experts_with_every_parameter() -> None:
    found, item = variant("deepseek-v3:bf16:safetensors")
    assert found["moe"] is True
    assert base_of(found, item).params == found["params_b"] * 1e9
    assert item["memory"]["lora_bytes"] > item["weights_bytes"]


def test_embedding_models_have_no_memory_to_train() -> None:
    memory = entry("granite-embedding-30m-english")["variants"][0]["memory"]
    assert memory["run_bytes"] is not None
    assert memory["lora_bytes"] is memory["qlora_bytes"] is None


def test_every_bundled_estimate_matches_the_planner_today() -> None:
    script = build()
    catalogue = bundled()
    assert catalogue["memory"] == script.MEMORY_BASIS
    for found in catalogue["entries"]:
        assert [item["memory"] for item in found["variants"]] == script.memory_of(found), found["id"]
