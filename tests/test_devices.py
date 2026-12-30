import fcntl
import os
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import torch
from transformers import AutoModelForCausalLM, TrainerControl, TrainerState, TrainingArguments
from trl.trainer import utils as trl_utils

from minibrain import cli
from minibrain.ml import devices, metal, train
from minibrain.models import hardware
from tests.tiny_model import tiny_model

KERNEL = "_ChunkedLogProbFunction"


def fake_torch(cuda: bool = False, hip: str | None = None, xpu: bool | None = None, mps: bool = False, bf16=True):
    found: dict[str, Any] = {
        "cuda": SimpleNamespace(is_available=lambda: cuda, is_bf16_supported=lambda: bf16),
        "version": SimpleNamespace(hip=hip),
        "backends": SimpleNamespace(mps=SimpleNamespace(is_available=lambda: mps)),
        "bfloat16": torch.bfloat16,
        "float16": torch.float16,
        "float32": torch.float32,
    }
    if xpu is not None:
        found["xpu"] = SimpleNamespace(is_available=lambda: xpu, is_bf16_supported=lambda: bf16)
    return SimpleNamespace(**found)


@pytest.mark.parametrize(
    ("hardware", "expected"),
    [
        ({"cuda": True, "xpu": True, "mps": True}, "cuda"),
        ({"cuda": True, "hip": "7.2"}, "cuda"),
        ({"xpu": True, "mps": True}, "xpu"),
        ({"xpu": False, "mps": True}, "mps"),
        ({"mps": True}, "mps"),
        ({}, "cpu"),
    ],
)
def test_the_best_device_comes_first(monkeypatch: pytest.MonkeyPatch, hardware: dict[str, Any], expected: str):
    monkeypatch.setattr(devices, "torch", fake_torch(**hardware))
    monkeypatch.delenv(devices.TRAIN_DEVICE_ENV, raising=False)
    assert (devices.pick_device(), devices.training_device()) == (expected, expected)


def test_the_environment_forces_the_training_device(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(devices, "torch", fake_torch(cuda=True))
    monkeypatch.setenv(devices.TRAIN_DEVICE_ENV, "cpu")
    found = (devices.pick_device(), devices.training_device(), devices.forced_training_device())
    assert found == ("cuda", "cpu", "cpu")


@pytest.mark.parametrize(
    ("device", "bf16", "expected"),
    [
        ("cuda", True, torch.bfloat16),
        ("cuda:1", False, torch.float16),
        ("xpu", True, torch.bfloat16),
        ("xpu", False, torch.float16),
        ("mps", True, torch.float32),
        ("cpu", True, torch.float32),
    ],
)
def test_half_precision_only_where_the_device_supports_it(
    monkeypatch: pytest.MonkeyPatch, device: str, bf16: bool, expected: torch.dtype
):
    monkeypatch.setattr(devices, "torch", fake_torch(cuda=True, xpu=True, bf16=bf16))
    assert devices.weights_dtype(device) == expected


def test_mps_and_cpu_train_without_mixed_precision(tmp_path: Path):
    recipe = train.DEFAULT_RECIPE | {"micro_batch": 4, "grad_accum": 2, "seq_len": 128}
    found = {device: train.sft_config(tmp_path, recipe, device, 100) for device in ("mps", "cpu")}
    assert {device: (config.bf16, config.fp16, config.use_cpu) for device, config in found.items()} == {
        "mps": (False, False, False),
        "cpu": (False, False, True),
    }
    batches = {
        device: (config.per_device_train_batch_size, config.gradient_accumulation_steps)
        for device, config in found.items()
    }
    assert batches == {"mps": (1, 8), "cpu": (4, 2)}


def hooks(tmp_path: Path) -> tuple[TrainingArguments, TrainerState, TrainerControl]:
    return TrainingArguments(output_dir=str(tmp_path), use_cpu=True, report_to="none"), TrainerState(), TrainerControl()


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_a_stall_is_judged_against_the_slowest_step(tmp_path: Path):
    clock = Clock()
    stall = train.StallWatch(clock)
    assert not stall.stalled()
    stall.on_train_begin(*hooks(tmp_path))
    clock.now = train.FIRST_STEP_SECONDS
    assert not stall.stalled()
    clock.now += 1
    assert stall.stalled()
    stall.on_step_end(*hooks(tmp_path))
    assert stall.limit() == train.STALL_FACTOR * (train.FIRST_STEP_SECONDS + 1)
    stall.longest = 1.0
    assert stall.limit() == train.STALL_SECONDS
    clock.now += train.STALL_SECONDS + 1
    assert stall.stalled()


def test_the_watch_reports_a_stall_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(train, "WATCH_SECONDS", 0.01)
    clock = Clock()
    stall = train.StallWatch(clock)
    stall.on_train_begin(*hooks(tmp_path))
    clock.now = train.FIRST_STEP_SECONDS + 1
    reasons: list[str] = []
    train.watch(stall, reasons.append, train.threading.Event())
    assert reasons == [f"no training step finished on the Metal GPU in {train.FIRST_STEP_SECONDS:.0f} s"]


def test_only_job_processes_take_a_metal_turn(tmp_path: Path):
    metal.HELD.clear()
    assert not metal.take_metal_turn("mps", tmp_path / "turn.lock")
    assert metal.HELD == []


def test_metal_jobs_take_turns(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch):
    job = threading.Event()
    job.set()
    monkeypatch.setattr(metal, "JOB_PROCESS", job)
    lock = tmp_path / "turn.lock"
    other = lock.open("a")
    fcntl.flock(other, fcntl.LOCK_EX)
    released = threading.Timer(0.2, lambda: fcntl.flock(other, fcntl.LOCK_UN))
    released.start()
    held: list[Any] = []
    metal.HELD.clear()
    try:
        assert metal.take_metal_turn("mps", lock)
        held.extend(metal.HELD)
    finally:
        released.join()
        other.close()
    out = capsys.readouterr().out
    assert "Waiting for another job to finish on the Metal GPU" in out
    assert "The Metal GPU is free" in out
    assert not metal.take_metal_turn("mps", lock)
    for handle in held:
        handle.close()
    metal.HELD.clear()


def test_only_metal_jobs_take_a_turn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    job = threading.Event()
    job.set()
    monkeypatch.setattr(metal, "JOB_PROCESS", job)
    metal.HELD.clear()
    assert not metal.take_metal_turn("cpu", tmp_path / "turn.lock")
    assert not metal.take_metal_turn("cuda:0", tmp_path / "turn.lock")
    assert metal.HELD == []


def tiles_of_a_loss(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, device: str) -> int:
    monkeypatch.setattr(trl_utils, "_CHUNKED_LOGPROB_CHUNK_SIZE", 32768)
    metal.narrow_vocabulary_tiles(device)
    seen: list[int] = []
    score = vars(trl_utils)[KERNEL].apply

    def spy(*inputs: Any) -> Any:
        seen.append(inputs[5])
        return score(*inputs)

    monkeypatch.setattr(trl_utils, KERNEL, SimpleNamespace(apply=spy))
    model = AutoModelForCausalLM.from_pretrained(tiny_model(tmp_path / device).folder())
    trl_utils.add_fused_lm_head(model)
    tokens = torch.arange(3, 11).unsqueeze(0)
    model(input_ids=tokens, labels=tokens, fused_lm_head=True).loss.backward()
    return seen[0]


def test_the_loss_on_an_apple_gpu_never_multiplies_by_the_32768_columns_that_hang_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    assert tiles_of_a_loss(tmp_path, monkeypatch, "mps") == metal.VOCABULARY_TILE < 32768
    assert tiles_of_a_loss(tmp_path, monkeypatch, "cpu") == 32768


@pytest.mark.parametrize(("system", "expected"), [("darwin", "1"), ("linux", None)])
def test_only_a_mac_loads_weights_without_threads(monkeypatch: pytest.MonkeyPatch, system: str, expected: str | None):
    monkeypatch.setattr(cli.sys, "platform", system)
    for name in (cli.PLAIN_LOAD_ENV, cli.MPS_FALLBACK_ENV):
        monkeypatch.setenv(name, "unset")
        monkeypatch.delenv(name)
    cli.prepare_mac()
    assert os.environ.get(cli.PLAIN_LOAD_ENV) == expected


def mps_machine(monkeypatch: pytest.MonkeyPatch, forced: str | None = None) -> None:
    monkeypatch.setattr(devices, "torch", fake_torch(mps=True))
    if forced:
        monkeypatch.setenv(devices.TRAIN_DEVICE_ENV, forced)
    else:
        monkeypatch.delenv(devices.TRAIN_DEVICE_ENV, raising=False)


def test_a_job_that_failed_on_the_metal_gpu_stays_on_the_cpu(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    mps_machine(monkeypatch)
    mark, checkpoints = tmp_path / train.DEVICE_MARK, tmp_path / "checkpoints"
    assert train.chosen_device(mark, checkpoints) == "mps"
    (checkpoints / "checkpoint-50").mkdir(parents=True)
    assert train.chosen_device(mark, checkpoints) == "cpu"
    assert not checkpoints.exists()
    (checkpoints / "checkpoint-50").mkdir(parents=True)
    assert train.chosen_device(mark, checkpoints) == "cpu"
    assert (checkpoints / "checkpoint-50").is_dir()


def test_a_forced_device_never_falls_back(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    mps_machine(monkeypatch, forced="mps")
    mark = tmp_path / train.DEVICE_MARK
    assert [train.chosen_device(mark, tmp_path / "checkpoints") for _ in range(2)] == ["mps", "mps"]
    assert not mark.exists()


class Restarted(Exception):
    pass


def test_an_error_on_the_metal_gpu_restarts_on_the_cpu(monkeypatch: pytest.MonkeyPatch):
    reasons: list[str] = []

    def restart(reason: str):
        reasons.append(reason)
        raise Restarted

    class Failing:
        def train(self, resume_from_checkpoint: str | None):
            raise RuntimeError("command buffer error")

    monkeypatch.setattr(train, "restart_on_cpu", restart)
    with pytest.raises(Restarted):
        train.train(Failing(), None, train.StallWatch())
    assert reasons == ["the Metal GPU failed: RuntimeError: command buffer error"]
    with pytest.raises(RuntimeError):
        train.train(Failing(), None, None)


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ("flags\t\t: fpu sse avx2 avx512f avx512_bf16", torch.bfloat16),
        ("flags\t\t: fpu sse avx2 amx_bf16 amx_tile", torch.bfloat16),
        ("Features\t: fp asimd bf16 i8mm", torch.bfloat16),
        ("flags\t\t: fpu sse avx2 avx512f", torch.float32),
    ],
)
def test_a_cpu_loads_models_in_bf16_only_when_it_supports_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flags: str, expected: torch.dtype
):
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text(f"processor\t: 0\n{flags}\n")
    monkeypatch.setattr(hardware, "CPUINFO", cpuinfo)
    monkeypatch.setattr(devices, "cpu_has_bf16", lambda: hardware.cpu_has_bf16(cpuinfo))
    assert devices.inference_dtype("cpu") == expected
    assert devices.weights_dtype("cpu") == torch.float32


def test_a_machine_without_cpuinfo_loads_in_32_bit(tmp_path: Path):
    assert hardware.cpu_has_bf16(tmp_path / "missing") is False
