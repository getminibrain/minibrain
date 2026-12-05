import argparse
import re
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from minibrain import cli, cli_output
from minibrain import worker as worker_module
from minibrain.cli import GpuChoice, choose_devices, chosen_devices_found, gpu_choice, stopped_text
from minibrain.models import hardware
from minibrain.models.hardware import GIB, Gpu, NodeReport
from minibrain.serve.host import serving_text
from minibrain.settings import load_settings
from minibrain.worker import (
    PAUSED,
    CoordinatorClient,
    Worker,
    WorkerConfig,
    WorkerStoppedError,
    ended_text,
    engines_text,
    gpus_text,
    started_text,
)
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_flow import SLUG
from tests.test_worker import FAKE, Outage, queued_training, train_job

CUDA = replace(RACK, gpus=[Gpu("NVIDIA H100 80GB HBM3", 80 * GIB)] * 2, visible_devices=["2", "3"], engines=["vllm"])
MAC = NodeReport(
    host="studio",
    system="darwin",
    arch="arm64",
    cpu_count=12,
    ram_bytes=64 * GIB,
    accelerator="mps",
    accelerator_name="Apple GPU (arm64)",
    usable_bytes=48 * GIB,
    gpus=[Gpu("Apple GPU (arm64)", 48 * GIB)],
    engines=["mlx", "transformers", "llamacpp"],
)
CPU = replace(MAC, accelerator="cpu", accelerator_name="arm, 12 cores", gpus=[], engines=["transformers"])
UNREACHABLE = (
    "Waiting for the coordinator: cannot reach the coordinator at http://testserver (the coordinator is restarting); "
    "check that the coordinator is running and that --coordinator is its address"
)


class RealHttpx:
    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        found = self.inner.request(method, url, **kwargs)
        headers = {"content-type": found.headers.get("content-type", "application/json")}
        request = httpx.Request(method, f"http://testserver{url}")
        return httpx.Response(found.status_code, headers=headers, content=found.content, request=request)

    def stream(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.stream(*args, **kwargs)


def rack_config(harness: Harness, report: NodeReport = CUDA, token: str | None = None) -> WorkerConfig:
    config = harness.worker_config()
    config.pool, config.host, config.hardware = "rack", report.host, report.as_dict()
    config.token = token or harness.join_token("rack")
    return config


def started(harness: Harness, monkeypatch: pytest.MonkeyPatch, config: WorkerConfig, http: Any = None) -> list[str]:
    monkeypatch.setattr(worker_module, "configure_logging", lambda: None)
    lines: list[str] = []
    client = CoordinatorClient(config, http=http or harness.client)
    worker = Worker(config, client=client, say=lines.append, on_join=lambda: lines.append("<engines start>"))
    stop = threading.Event()

    def run_once(wait: float = 0.0) -> bool:
        stop.set()
        return False

    monkeypatch.setattr(worker, "run_once", run_once)
    monkeypatch.setattr(worker, "prune_copies", lambda: None)
    monkeypatch.setattr(worker, "prune_leftovers", lambda: None)
    worker.run_forever(stop)
    return lines


def test_a_worker_says_each_step_as_it_joins(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    assert started(harness, monkeypatch, rack_config(harness)) == [
        "Joined pool rack as host gpu-01",
        "GPUs 2, 3 (CUDA_VISIBLE_DEVICES): 2 x NVIDIA H100 80GB HBM3, 80 GB each",
        "Engines: vLLM",
        "<engines start>",
        "Ready and waiting for jobs",
    ]


@pytest.mark.parametrize(
    ("report", "gpus", "engines"),
    [
        (MAC, "GPU: Apple GPU (arm64), 48 GB of unified memory", "Engines: MLX, Transformers, llama.cpp"),
        (CPU, "No GPU found: jobs run on the CPU, 64 GB RAM", "Engines: Transformers"),
        (replace(RACK, gpus=[Gpu("NVIDIA L4", 24 * GIB)]), "GPU 0: NVIDIA L4, 24 GB", "Engines: SGLang, Transformers"),
        (
            replace(RACK, gpus=[Gpu("NVIDIA H100 80GB HBM3", 80 * GIB), Gpu("NVIDIA L4", 24 * GIB)], engines=[]),
            "GPUs 0, 1: NVIDIA H100 80GB HBM3, 80 GB; NVIDIA L4, 24 GB",
            "Engines: none installed",
        ),
    ],
)
def test_the_gpu_and_engine_lines_name_what_the_machine_has(report: NodeReport, gpus: str, engines: str) -> None:
    assert (gpus_text(report), engines_text(report)) == (gpus, engines)


def test_a_worker_that_cannot_reach_coordinator_says_so_once_and_joins_when_it_answers(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker_module, "MAX_BACKOFF_SECONDS", 0.2)
    outage = Outage(harness.client, after_claim=False)
    outage.down.set()
    outage.come_back_after(1.5)
    lines = started(harness, monkeypatch, rack_config(harness), outage)
    assert outage.refused > 1
    assert lines[:2] == [UNREACHABLE, "Joined pool rack as host gpu-01"]
    assert lines[-1] == "Ready and waiting for jobs"


def test_a_refused_join_token_stops_the_worker_and_says_what_to_check(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(cli.JOIN_KEY_ENV, "mbj_wrong")
    with pytest.raises(httpx.HTTPStatusError) as refused:
        started(harness, monkeypatch, rack_config(harness, token="mbj_wrong"), RealHttpx(harness.client))
    assert stopped_text(refused.value, "http://testserver", approved=False) == (
        "the coordinator refused this machine: invalid worker token; check MINIBRAIN_JOIN_TOKEN: copy the "
        "pool's join token "
        "again, or rotate it in Infrastructure, Machines"
    )


def test_a_withdrawn_approval_says_to_ask_again() -> None:
    request = httpx.Request("POST", "http://gpu-main/internal/worker/register")
    response = httpx.Response(401, request=request, json={"detail": "this approval was revoked"})
    error = httpx.HTTPStatusError("refused", request=request, response=response)
    assert stopped_text(error, "http://gpu-main", approved=True) == (
        "the coordinator refused this machine: this approval was revoked; this machine's approval is forgotten: "
        "run minibrain worker again to ask for a new one"
    )


def test_an_address_that_is_not_coordinator_says_to_check_coordinator() -> None:
    request = httpx.Request("POST", "http://intranet/internal/worker/register")
    response = httpx.Response(404, request=request, json={"detail": "Not Found"})
    error = httpx.HTTPStatusError("not found", request=request, response=response)
    assert stopped_text(error, "http://intranet", approved=False) == (
        "the coordinator at http://intranet answered 404 to POST /internal/worker/register: Not Found; "
        "check that --coordinator is the coordinator's address"
    )


def worker_args(*extra: str) -> argparse.Namespace:
    return cli.build_parser().parse_args(["worker", "--coordinator", "http://testserver", *extra])


@pytest.fixture
def cli_worker(harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / "worker-home"
    monkeypatch.setenv("MINIBRAIN_HOME", str(home))
    monkeypatch.setattr(cli.signal, "signal", lambda *_args: None)
    monkeypatch.setattr(cli_output, "running", lambda: "0.1.2")
    monkeypatch.setattr(worker_module, "configure_logging", lambda: None)
    monkeypatch.setattr(
        worker_module, "CoordinatorClient", lambda config: CoordinatorClient(config, http=RealHttpx(harness.client))
    )
    monkeypatch.setattr(hardware, "report", lambda: CUDA)

    def stop(self: Worker, wait: float = 0.0) -> bool:
        raise WorkerStoppedError("test over")

    monkeypatch.setattr(Worker, "run_once", stop)
    return home


def test_minibrain_worker_prints_every_step_on_stderr(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], cli_worker: Path
) -> None:
    monkeypatch.setenv(cli.JOIN_KEY_ENV, harness.join_token("rack"))
    monkeypatch.setenv(hardware.VISIBLE_DEVICES, "unset")
    monkeypatch.delenv(hardware.VISIBLE_DEVICES)
    cli.worker(worker_args("--pool", "rack", "--no-serve", "--gpus", "device=2,3"))
    assert hardware.visible_list(dict(cli.os.environ)) == ["2", "3"]
    assert capsys.readouterr().err.splitlines() == [
        f"minibrain v0.1.2 · worker · home {cli_worker}",
        "Connecting to the coordinator at http://testserver…",
        "Joined pool rack as host gpu-01",
        "GPUs 2, 3 (CUDA_VISIBLE_DEVICES): 2 x NVIDIA H100 80GB HBM3, 80 GB each",
        "Engines: vLLM",
        "Ready and waiting for jobs",
    ]


def test_a_worker_coordinator_starts_prints_nothing(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], cli_worker: Path
) -> None:
    monkeypatch.setenv(cli.JOIN_KEY_ENV, harness.token)
    cli.worker(worker_args("--parent", str(cli.os.getppid())))
    assert capsys.readouterr().err == ""


def test_minibrain_worker_exits_with_the_refusal(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], cli_worker: Path
) -> None:
    monkeypatch.setenv(cli.JOIN_KEY_ENV, "mbj_wrong")
    with pytest.raises(SystemExit) as stopped:
        cli.worker(worker_args("--pool", "rack", "--no-serve"))
    assert str(stopped.value).startswith(
        "minibrain worker: the coordinator refused this machine: invalid worker token; check"
    )
    assert capsys.readouterr().err.splitlines()[1:] == ["Connecting to the coordinator at http://testserver…"]


def test_approval_without_coordinator_says_coordinator_cannot_be_reached(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MINIBRAIN_HOME", str(tmp_path / "home"))
    monkeypatch.delenv(cli.JOIN_KEY_ENV, raising=False)
    monkeypatch.setattr(hardware, "report", lambda: CUDA)
    args = cli.build_parser().parse_args(["worker", "--coordinator", "http://127.0.0.1:9", "--pool", "rack"])
    with pytest.raises(SystemExit) as stopped:
        cli.credentials(args, load_settings(), threading.Event())
    assert str(stopped.value).startswith("minibrain worker: cannot reach the coordinator at http://127.0.0.1:9 (")
    assert str(stopped.value).endswith("); check that the coordinator is running and that --coordinator is its address")


def test_gpus_takes_a_number_of_jobs_or_a_device_list() -> None:
    assert gpu_choice("2") == GpuChoice(jobs=2)
    assert gpu_choice("device=0, 2") == GpuChoice(devices=("0", "2"))
    for wrong in ("device=", "two", "-1"):
        with pytest.raises(argparse.ArgumentTypeError):
            gpu_choice(wrong)


def test_gpus_devices_must_agree_with_cuda_visible_devices_and_exist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(hardware.VISIBLE_DEVICES, "4,5")
    with pytest.raises(SystemExit, match="CUDA_VISIBLE_DEVICES=4,5 already picks this worker's GPUs"):
        choose_devices(GpuChoice(devices=("0", "1")))
    choose_devices(GpuChoice(devices=("4", "5")))
    with pytest.raises(SystemExit, match=r"found 0 of 2 NVIDIA GPUs on this machine \(Apple GPU \(arm64\)\)"):
        chosen_devices_found(GpuChoice(devices=("4", "5")), MAC)
    with pytest.raises(SystemExit, match="found 2 of 3 NVIDIA GPUs"):
        chosen_devices_found(GpuChoice(devices=("2", "3", "9")), CUDA)
    chosen_devices_found(GpuChoice(devices=("2", "3")), CUDA)
    chosen_devices_found(GpuChoice(), MAC)


def test_a_worker_says_when_each_job_starts_and_ends(harness: Harness) -> None:
    queued_training(harness)
    config = harness.worker_config(["train"])
    lines: list[str] = []
    assert Worker(
        config, client=CoordinatorClient(config, http=harness.client), modules=FAKE, say=lines.append
    ).run_once()
    job = train_job(harness)
    assert lines[0] == f"Job {job['id']} started: train, model {SLUG} v1"
    assert re.fullmatch(rf"Job {job['id']} finished after \d+ s", lines[1])


def test_job_and_engine_lines_read_plainly() -> None:
    assert ended_text(12, 75, None) == "Job 12 finished after 1 min 15 s"
    assert ended_text(12, 3, PAUSED) == "Job 12 paused after 3 s"
    assert ended_text(12, 3700, "exited with code 1") == "Job 12 failed after 1 h 1 min: exited with code 1"
    assert started_text({"job_id": 4, "kind": "download", "params": {"base_model_id": "qwen3-8b"}}) == (
        "Job 4 started: download, model qwen3-8b"
    )
    assert serving_text("gpu-01", "10.0.0.5", True) == "Serving engines at gpu-01, listening on 10.0.0.5; engine TLS on"
    assert serving_text("127.0.0.1", "127.0.0.1", True) == (
        "Serving engines at 127.0.0.1; engine TLS off, as only this machine reaches a loopback address"
    )
