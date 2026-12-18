from pathlib import Path
from typing import Any, cast

import pytest

from minibrain.base_models import DEFAULT_BASE_MODEL
from scripts import gpu_day
from scripts.gpu_day import (
    CheckError,
    Day,
    Gpu,
    Sampler,
    arguments,
    custom_model,
    parse_gpus,
    plan_check,
    plan_of,
    ratio,
    serves,
    step_name,
    tp_processes,
    v0,
    weights_loaded,
)
from scripts.release_smoke import MODEL, Api, SmokeError
from tests.conftest import Harness


def test_nvidia_smi_lines_read_as_gpus() -> None:
    found = parse_gpus("0, 74166, 81920, 97\n1, 4, 81920, 0\n")

    assert found == [Gpu(0, 74166, 81920, 97), Gpu(1, 4, 81920, 0)]


def test_the_sampler_keeps_peaks_and_busy_gpus_until_reset() -> None:
    sampler = Sampler(read=list)
    sampler.take([Gpu(0, 60000, 81920, 90), Gpu(1, 3, 81920, 0)])
    sampler.take([Gpu(0, 1000, 81920, 0), Gpu(1, 3, 81920, 0)])

    assert sampler.peaks == {0: 60000, 1: 3}
    assert sampler.busy == {0}
    assert sampler.free([0, 1])
    sampler.reset()
    assert sampler.peaks == {} and sampler.busy == set()


def test_a_gpu_still_holding_memory_is_not_free() -> None:
    sampler = Sampler(read=list)
    sampler.take([Gpu(0, 30000, 81920, 0)])

    assert not sampler.free([0])


def test_tensor_parallel_engines_are_found_by_their_flags() -> None:
    listing = "python -m sglang.launch_server --model-path /m --tp-size 2 --port 1\npython -m vllm serve x\n"

    assert len(tp_processes(listing, 2)) == 1
    assert tp_processes(listing, 4) == []
    assert tp_processes("vllm serve /m --tensor-parallel-size=2", 2)


def test_weight_memory_is_read_from_sglang_and_vllm_logs() -> None:
    lines = [
        "Load weight end. type=Qwen3ForCausalLM, avail mem=40.12 GB, mem usage=30.75 GB.",
        "Model loading took 30.6 GiB memory and 12.3 seconds",
        "Capture cuda graph end.",
    ]

    assert weights_loaded(lines) == [30.75, 30.6]


def test_a_model_holds_the_gpus_of_its_own_engines_and_its_versions_engines() -> None:
    assert serves("support-triage@3", "support-triage")
    assert serves("qwen3-0.6b", "qwen3-0.6b")
    assert not serves("qwen3-0.6b-instruct", "qwen3-0.6b")


def test_measured_memory_is_compared_with_the_plan() -> None:
    assert ratio(40960, 40 * 2**30) == 1.0
    assert ratio(40960, None) is None


class ScoringApi:
    def __init__(self) -> None:
        self.states = iter(["running", "succeeded"])
        self.paths: list[str] = []

    def call(self, method: str, path: str, body: Any = None) -> Any:
        self.paths.append(path)
        if path.endswith("/usage"):
            raise SmokeError(f"GET {path} answered 404: Job 10 is not a training run")
        if path.startswith("/api/jobs?"):
            return {"items": [{"id": 10, "kind": "eval", "version": 0, "status": "queued"}]}
        if path == "/api/jobs/10":
            return {"id": 10, "kind": "eval", "status": next(self.states)}
        return [{"number": 0, "status": "ready", "score": 0.97}]


def test_scoring_v0_reads_its_gpus_from_the_machine_not_the_training_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gpu_day.time, "sleep", lambda _seconds: None)
    api = ScoringApi()
    sampler = Sampler(read=list)
    day = Day(cast(Api, api), "http://test", sampler, tmp_path / "results.jsonl", "local")
    original = sampler.reset

    def reset() -> None:
        original()
        sampler.take([Gpu(0, 3, 81920, 0), Gpu(1, 40000, 81920, 88)])

    monkeypatch.setattr(sampler, "reset", reset)
    facts = v0(day, "gpu-day", 60)

    assert facts == {"v0_score": 0.97, "v0_gpus": [1], "v0_peak_mib": {"1": 40000}}
    assert not any(path.endswith("/usage") for path in api.paths)


def test_each_check_takes_its_own_arguments() -> None:
    serve = arguments(["serve", "qwen3-32b:bf16:safetensors", "--gpus", "2"])
    train = arguments(["train", "qwen3-14b:bf16:safetensors", "--method", "full", "--gpus", "2", "--cancel"])
    mix = arguments(["train", "qwen3-4b-instruct-2507:bf16:safetensors", "--general-share", "0"])

    assert (serve.check, serve.gpus, serve.replicas) == ("serve", 2, 1)
    assert (train.method, train.gpus, train.cancel, train.at) == ("full", 2, True, 0.3)
    pinned = arguments(["train", "mixtral-8x7b:bf16:safetensors", "--strategy", "lora", "--gpus", "2"])
    assert step_name(pinned) == "train mixtral-8x7b:bf16:safetensors gpus=2 method=sft strategy=lora"
    assert step_name(mix) == "train qwen3-4b-instruct-2507:bf16:safetensors method=sft general_share=0.0"
    assert arguments(["setup", "--sharing", "on"]).sharing is True
    assert step_name(arguments(["undeploy", "gpu-day-qwen3-14b"])) == "undeploy gpu-day-qwen3-14b"


def test_the_plan_reads_discover_and_says_why_the_planner_refuses(harness: Harness, tmp_path: Path) -> None:
    day = Day(Api(harness.client), "http://test", Sampler(read=list), tmp_path / "results.jsonl", "local")
    variant = harness.client.get("/api/catalog").json()
    wanted = next(e for e in variant["entries"] if e["id"] == DEFAULT_BASE_MODEL)["variants"][0]["id"]

    facts = plan_check(day, arguments(["plan", wanted]))
    harness.client.post("/api/demo-data", json={})
    slug = custom_model(day, DEFAULT_BASE_MODEL, MODEL["dataset"], "GPU day plan")

    assert set(facts[wanted]) == {"serve", "train"}
    assert custom_model(day, DEFAULT_BASE_MODEL, MODEL["dataset"], "GPU day plan") == slug
    with pytest.raises(CheckError, match="No machine that trains has reported its memory"):
        plan_of(day, slug, {"method": "sft"})
