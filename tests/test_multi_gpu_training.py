import io
import json
import signal
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.ml.arguments import shared_arguments
from minibrain.ml.context import PAUSED_EXIT, JobSpec, emit, fail_with, write_result
from minibrain.ml.methods import FULL, GRPO
from minibrain.ml.planner import GIB, QUANTIZER, SHARDED_BETA, Machine, Settings, estimate, plan, smallest_need
from minibrain.ml.ranks import Ranks, outcome, rank_env
from minibrain.registry.models import Job
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_flow import add_version, create_with_dataset
from tests.test_gpu_sharing import claim_on
from tests.test_method_plans import QWEN_8B
from tests.test_training_plan import base

LLAMA_70B = replace(base("qwen3-8b"), name="70B", params=70e9)
QWEN_14B = base("qwen3-14b")
MIXTRAL = base("mixtral-8x7b-instruct-v0.1")
EIGHT = Machine("H100", "cuda", 80 * GIB, 1024 * GIB, frozenset(), gpus=8)
ONE = replace(EIGHT, gpus=1)
A100S = Machine("A100", "cuda", int(79.25 * GIB), 235 * 10**9, frozenset({QUANTIZER}), gpus=2)
MEASURED_14B_FULL = 79.14 * GIB
MEASURED_MIXTRAL_LORA = 56.8 * GIB


def test_a_base_larger_than_one_gpu_trains_sharded_on_the_fewest_gpus_that_hold_it() -> None:
    found = plan(LLAMA_70B, [EIGHT], Settings(), 512, 3000)
    chosen = found.chosen
    assert chosen is not None and chosen.devices == 4 and chosen.strategy == "lora"
    assert chosen.label.endswith("across 4 GPUs") and "on each GPU" in found.basis and SHARDED_BETA in found.basis
    assert chosen.parts["weights"] == -(-int(70e9 * 2) // 4) and "sharding" in chosen.parts
    assert chosen.micro_batch * chosen.grad_accum * chosen.devices <= 16
    recipe = found.recipe()
    assert recipe["devices"] == 4 and recipe["plan"]["devices"] == 4
    assert {option.devices for option in found.options} == {4}
    need = smallest_need(LLAMA_70B, EIGHT, Settings(), 512)
    assert need is not None and need.devices == 4


def test_a_sharded_run_keeps_plain_adamw_when_bitsandbytes_is_installed() -> None:
    quantizing = replace(EIGHT, libraries=frozenset({QUANTIZER}))
    found = plan(LLAMA_70B, [quantizing], Settings(strategy="lora"), 512, 3000)
    chosen = found.chosen
    assert chosen is not None and chosen.devices == 4
    assert chosen.optimizer == "adamw_torch" and found.recipe()["optimizer"] == "adamw_torch"
    alone = plan(QWEN_8B, [quantizing], Settings(), 512, 3000).chosen
    assert alone is not None and alone.devices == 1 and alone.optimizer == "paged_adamw_8bit"


def test_a_base_that_fits_one_gpu_never_takes_more() -> None:
    found = plan(QWEN_8B, [EIGHT], Settings(), 512, 3000)
    assert found.chosen is not None and found.chosen.devices == 1 and found.recipe()["devices"] == 1


def test_full_fine_tuning_shards_fp32_master_weights_gradients_and_optimiser_states() -> None:
    larger = replace(QWEN_8B, name="14B", params=14e9)
    assert plan(larger, [ONE], Settings(method=FULL), 512, 3000).chosen is None
    found = plan(larger, [EIGHT], Settings(method=FULL), 512, 3000)
    chosen = found.chosen
    assert chosen is not None and chosen.strategy == FULL and chosen.devices == 4
    assert chosen.parts["weights"] == -(-int(larger.params * 4) // chosen.devices)
    assert chosen.parts["gradients"] == -(-int(larger.params * 4) // chosen.devices)
    assert chosen.parts["optimizer"] == -(-int(larger.params * 8) // chosen.devices)


def test_a_14b_full_fine_tune_that_ran_out_of_memory_on_two_a100s_is_refused_there() -> None:
    found = plan(QWEN_14B, [A100S], Settings(method=FULL), 80, 750)
    assert found.chosen is None and found.refusal is not None
    assert all(option.peak_bytes > MEASURED_14B_FULL for option in found.options if option.devices == 2)
    four = plan(QWEN_14B, [replace(A100S, gpus=4)], Settings(method=FULL), 80, 750).chosen
    assert four is not None and four.devices == 4 and four.fits


def test_a_refusal_on_two_gpus_names_the_memory_of_each_and_what_the_split_plan_needs_on_each() -> None:
    found = plan(QWEN_14B, [A100S], Settings(method=FULL), 96, 648)
    assert found.refusal is not None
    assert "needs about 84 GB, and A100 has 79 GB of GPU memory on each of its 2 GPUs (67 GB" in found.refusal
    assert "headroom). Split over 2 GPUs, it needs about 118 GB on each. Train with LoRA" in found.refusal
    single = plan(QWEN_14B, [replace(A100S, gpus=1)], Settings(method=FULL), 96, 648).refusal
    assert single is not None and "A100 has 79 GB of GPU memory (67 GB" in single and "Split" not in single


def test_sharded_plans_count_the_gathered_layers_and_buffers_measured_on_a100s() -> None:
    measured = estimate(MIXTRAL, A100S, "lora", True, 1, 80, 16, Settings(dropout=0.0), 2)
    assert abs(measured.peak_bytes - MEASURED_MIXTRAL_LORA) < 0.05 * MEASURED_MIXTRAL_LORA
    layer = MIXTRAL.params / MIXTRAL.shape.layers * 2
    assert measured.parts["sharding"] >= 4 * layer + 2 * MIXTRAL.shape.vocab * MIXTRAL.shape.hidden * 2


def test_without_enough_gpus_the_refusal_names_the_need_on_each_gpu() -> None:
    found = plan(LLAMA_70B, [replace(EIGHT, gpus=2)], Settings(), 512, 3000)
    assert found.chosen is None and found.refusal is not None
    assert "on each of 2 GPUs" in found.refusal and "has 80 GB of GPU memory on each of its 2 GPUs" in found.refusal
    alone = plan(LLAMA_70B, [ONE], Settings(), 512, 3000)
    assert alone.refusal is not None and "on each of" not in alone.refusal


def test_reinforcement_fine_tuning_and_other_accelerators_stay_on_one_gpu() -> None:
    grpo = plan(LLAMA_70B, [EIGHT], Settings(method=GRPO), 512, 3000)
    assert grpo.chosen is None
    rocm = plan(LLAMA_70B, [replace(EIGHT, kind="rocm")], Settings(), 512, 3000)
    assert rocm.chosen is None


def test_machines_report_their_gpu_count_for_planning() -> None:
    assert Machine.from_report(RACK).gpus == 4
    assert Machine.from_report(replace(RACK, accelerator="mps")).gpus == 1


def test_a_sharded_run_trains_with_fsdp_and_counts_steps_over_every_gpu(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    recipe = {
        "epochs": 1,
        "micro_batch": 2,
        "grad_accum": 2,
        "learning_rate": 2e-4,
        "seq_len": 256,
        "checkpointing": True,
        "devices": 4,
        "warmup": 0.5,
    }
    monkeypatch.delenv("WORLD_SIZE", raising=False)
    alone = shared_arguments(tmp_path, recipe, "cuda", 64)
    assert "fsdp" not in alone and alone["gradient_checkpointing"] is True
    assert alone["warmup_steps"] == 2
    monkeypatch.setenv("WORLD_SIZE", "4")
    sharded = shared_arguments(tmp_path, recipe, "cuda:1", 64)
    assert sharded["fsdp"] is True and sharded["gradient_checkpointing"] is False
    config = sharded["fsdp_config"]
    assert (config["auto_wrap_policy"], config["state_dict_type"]) == ("TRANSFORMER_BASED_WRAP", "FULL_STATE_DICT")
    assert config["activation_checkpointing"] is True and config["cpu_ram_efficient_loading"] is True


def test_only_the_first_rank_reports_and_writes_the_result(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    spec = JobSpec(raw={}, result_path=tmp_path / "result.json")
    monkeypatch.setenv("RANK", "1")
    printed = io.StringIO()
    with redirect_stdout(printed):
        emit("train.step", "Step 1")
        fail_with("out of memory", True)
    write_result(spec, {"summary": {}})
    lines = [json.loads(line) for line in printed.getvalue().splitlines()]
    assert [line["event"] for line in lines] == ["job.error"] and not spec.result_path.exists()
    monkeypatch.setenv("RANK", "0")
    write_result(spec, {"summary": {}})
    assert spec.result_path.exists()


class FakeRank:
    def __init__(self, codes: list[int | None]) -> None:
        self.codes = codes
        self.signals: list[int] = []
        self.terminated = False

    def poll(self) -> int | None:
        return self.codes.pop(0) if len(self.codes) > 1 else self.codes[0]

    def send_signal(self, sig: int, /) -> None:
        self.signals.append(sig)

    def terminate(self) -> None:
        self.terminated = True
        self.codes = [-15]

    def wait(self, timeout: float | None = None) -> int:
        return self.codes[0] or 0

    def kill(self) -> None:
        self.codes = [-9]


def launched(codes: list[list[int | None]]) -> tuple[Ranks, list[FakeRank], list[dict[str, str]]]:
    ranks: list[FakeRank] = [FakeRank(found) for found in codes]
    envs: list[dict[str, str]] = []

    def start(command: list[str], env: dict[str, str]) -> Any:
        envs.append(env)
        return ranks[len(envs) - 1]

    return Ranks("minibrain.ml.train", ["spec.json"], len(codes), start), ranks, envs


def test_ranks_start_one_process_per_gpu_and_stop_together(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("minibrain.ml.ranks.POLL_SECONDS", 0.0)
    monkeypatch.setattr(signal, "signal", lambda *_: None)
    group, children, envs = launched([[None, 0], [None, None, 0]])
    assert group.run({"PATH": "/bin"}) == 0
    assert [(env["RANK"], env["LOCAL_RANK"], env["WORLD_SIZE"]) for env in envs] == [("0", "0", "2"), ("1", "1", "2")]
    assert envs[0]["MASTER_PORT"] == envs[1]["MASTER_PORT"] and envs[0]["PATH"] == "/bin"
    assert group.command[-3:] == ["-m", "minibrain.ml.train", "spec.json"]
    failing, children, _ = launched([[None, None, None, None], [None, 1]])
    assert failing.run({}) == 1 and children[0].terminated
    running, alive, _ = launched([[None], [None]])
    running.children = [alive[0], alive[1]]
    running.forward(signal.SIGUSR1, None)
    assert [child.signals for child in alive] == [[signal.SIGUSR1], [signal.SIGUSR1]]
    assert outcome([PAUSED_EXIT, PAUSED_EXIT]) == PAUSED_EXIT and outcome([0, PAUSED_EXIT]) == PAUSED_EXIT
    assert rank_env(1, 2, 5000)["ACCELERATE_USE_FSDP"] == "true"


def test_a_training_job_that_needs_four_gpus_is_given_four(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    with harness.sessions() as session:
        job = session.scalar(select(Job).where(Job.kind == "train"))
        assert job is not None
        job.params = dict(job.params) | {"plan_base": LLAMA_70B.as_dict()}
        session.commit()
    claim = claim_on(harness, RACK)
    assert claim is not None and claim["gpu"]["devices"] == [0, 1, 2, 3]
