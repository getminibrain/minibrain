import json
from dataclasses import replace
from pathlib import Path

import pytest

from minibrain import check
from minibrain.models.graphics import GraphicsChip
from minibrain.models.hardware import GIB, Gpu, NodeReport

JSON_KEYS = {"system", "device", "torch", "disk", "access", "serving", "training", "ready", "blockers", "warnings"}


def node(accelerator: str, name: str, gpus: list[Gpu], usable: int | None, ram: int = 64 * GIB) -> NodeReport:
    return NodeReport("host", "linux", "x86_64", 8, ram, accelerator, name, usable, gpus)


NVIDIA_24 = node("cuda", "NVIDIA RTX 4090 (compute 8.9)", [Gpu("NVIDIA RTX 4090", 24 * GIB)], 24 * GIB)
MAC_16 = node("mps", "Apple GPU (arm64)", [Gpu("Apple GPU (arm64)", 11 * GIB)], 11 * GIB, 16 * GIB)
CPU_ONLY = node("cpu", "x86_64, 8 cores", [], 16 * GIB, 16 * GIB)


class Machine:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self.monkeypatch = monkeypatch
        self.reached: list[str] = []
        self.hardware(NVIDIA_24)
        self.build("CUDA 13.2")
        self.disk(200 * GIB)
        self.python((3, 12, 4))
        self.network(True)
        self.graphics([])
        monkeypatch.setattr(check.sys, "platform", "linux")
        monkeypatch.setattr(check.platform, "machine", lambda: "x86_64")
        monkeypatch.setenv("MINIBRAIN_HOME", str(tmp_path / "home"))
        monkeypatch.delenv("MINIBRAIN_OFFLINE", raising=False)

    def hardware(self, found: NodeReport) -> None:
        self.monkeypatch.setattr(check, "hardware_report", lambda: found)

    def graphics(self, chips: list[GraphicsChip]) -> None:
        self.monkeypatch.setattr(check, "unused_graphics", lambda: chips)

    def build(self, build: str) -> None:
        self.monkeypatch.setattr(check, "torch_info", lambda: check.TorchInfo("2.9.0", build))

    def disk(self, free: int) -> None:
        self.monkeypatch.setattr(check, "free_bytes", lambda path: free)

    def python(self, version: tuple[int, int, int]) -> None:
        self.monkeypatch.setattr(check, "python_version", lambda: version)

    def network(self, up: bool) -> None:
        def answers(url: str) -> bool:
            self.reached.append(url)
            return up

        self.monkeypatch.setattr(check, "answers", answers)


@pytest.fixture
def machine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Machine:
    return Machine(monkeypatch, tmp_path)


def test_an_nvidia_24_gb_card_serves_8b_and_the_machine_is_ready(machine: Machine) -> None:
    result = check.run_check()
    assert result.serving["largest_billions"] == 8
    assert result.serving["per_gpu"] is True
    text = check.render(result, styled=False)
    assert "cuda: NVIDIA RTX 4090, 24.0 GB" in text
    assert "up to 8B on one GPU" in text
    assert "CUDA 13.2" in text
    assert text.rstrip().endswith("Ready")
    assert check.check_command(False) == 0


def test_a_mac_with_16_gb_unified_memory_serves_a_smaller_model_because_16_bit_weights_count_twice(
    machine: Machine,
) -> None:
    machine.hardware(MAC_16)
    machine.build("MPS")
    result = check.run_check()
    assert result.serving["largest_billions"] == 1.7
    assert result.serving["half_precision_doubled"] is True
    text = check.render(result, styled=False)
    assert "unified memory" in text
    assert "up to 1.7B on this machine" in text


def test_a_cpu_with_bf16_loads_16_bit_weights_as_they_are(machine: Machine) -> None:
    machine.hardware(replace(CPU_ONLY, cpu_bf16=True))
    machine.build("CPU")
    result = check.run_check()
    assert result.serving["half_precision_doubled"] is False
    assert result.serving["largest_billions"] == 4
    assert "16-bit weights load in bf16 here" in check.render(result, styled=False)


def test_a_cpu_only_machine_is_ready_with_a_warning_and_its_ram(machine: Machine) -> None:
    machine.hardware(CPU_ONLY)
    machine.build("CPU")
    result = check.run_check()
    text = check.render(result, styled=False)
    assert result.ready
    assert "16.0 GB RAM" in text
    assert "No GPU found" in text
    assert result.serving["largest_billions"] == 1.7


def test_a_gpu_pytorch_cannot_use_is_named_with_the_reason_instead_of_no_gpu_found(machine: Machine) -> None:
    machine.hardware(CPU_ONLY)
    machine.build("CPU")
    machine.graphics(
        [GraphicsChip("AMD", "AMD Phoenix1", True), GraphicsChip("NVIDIA", "NVIDIA GeForce RTX 4090", False)]
    )
    result = check.run_check()
    text = check.render(result, styled=False)
    assert "No GPU found" not in text
    assert "AMD Phoenix1 (integrated), not used" in text
    assert "AMD Phoenix1 is an integrated GPU: minibrain runs models on the CPU here" in text
    assert "NVIDIA GeForce RTX 4090 found, but PyTorch cannot use it: install the NVIDIA driver" in text
    assert [gpu["integrated"] for gpu in result.device["unused_gpus"]] == [True, False]


def test_offline_skips_the_network_and_says_why(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    result = check.run_check()
    assert machine.reached == []
    assert "off (MINIBRAIN_OFFLINE=1)" in check.render(result, styled=False)
    assert result.access == {"offline": True, "services": {}}


def test_a_service_that_does_not_answer_is_a_warning_not_a_blocker(machine: Machine) -> None:
    machine.network(False)
    result = check.run_check()
    assert result.ready
    assert any("Hugging Face does not answer" in warning for warning in result.warnings)
    assert len(machine.reached) == 2


def test_low_disk_warns_and_still_exits_zero(machine: Machine) -> None:
    machine.disk(12 * GIB)
    result = check.run_check()
    assert result.disk["low"] is True
    assert any("12.0 GB free" in warning for warning in result.warnings)
    assert check.check_command(False) == 0


def test_too_little_disk_to_install_blocks(machine: Machine) -> None:
    machine.disk(3 * GIB)
    result = check.run_check()
    assert any("3.0 GB free" in blocker for blocker in result.blockers)
    assert check.check_command(False) == 1


def test_an_unsupported_python_blocks_and_exits_one(machine: Machine, capsys: pytest.CaptureFixture[str]) -> None:
    machine.python((3, 11, 9))
    assert check.check_command(False) == 1
    out = capsys.readouterr().out
    assert "Blocked: Python 3.11 is not supported: use 3.12 or 3.13" in out
    assert "Ready" not in out


def test_an_unsupported_system_blocks(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check.sys, "platform", "darwin")
    result = check.run_check()
    assert not result.ready
    assert "Intel" in result.blockers[0]


def test_the_check_needs_no_home_folder_and_creates_none(machine: Machine, tmp_path: Path) -> None:
    check.run_check()
    assert not (tmp_path / "home").exists()


def test_json_has_one_stable_shape(machine: Machine, capsys: pytest.CaptureFixture[str]) -> None:
    assert check.check_command(True) == 0
    data = json.loads(capsys.readouterr().out)
    assert set(data) == JSON_KEYS
    assert data["ready"] is True
    assert data["blockers"] == []
    assert data["torch"] == {"version": "2.9.0", "build": "CUDA 13.2"}
    assert data["device"]["gpus"] == [{"name": "NVIDIA RTX 4090", "memory_bytes": 24 * GIB}]
    assert data["serving"]["largest_billions"] == 8
    assert data["disk"]["free_bytes"] == 200 * GIB
    assert data["training"] == "see Discover for each model"


def test_the_check_command_is_listed_and_parsed() -> None:
    from minibrain import cli

    args = cli.build_parser().parse_args(["check", "--json"])
    assert args.command == "check" and args.json is True
