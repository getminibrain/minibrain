import sys
import tomllib
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.version import Version

from minibrain.base_models import QWEN3_0_6B, BaseModelSpec
from minibrain.serve import select, sglang_backend, vllm_backend
from minibrain.serve.select import EngineTooOldError

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"
FLOORS = {"torch": "2.6.0", "transformers": "5.0.0", "peft": "0.21.0", "trl": "1.0.0", "accelerate": "1.0.0"}
Launch = Callable[[BaseModelSpec, int], list[str]]


def reporting(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, version: str | None) -> BaseModelSpec:
    monkeypatch.setattr(select, "installed_version", lambda python, package: version)
    (tmp_path / "config.json").write_text("{}")
    return replace(QWEN3_0_6B, path=str(tmp_path))


@pytest.mark.parametrize(
    ("launch", "version", "minimum"),
    [
        (vllm_backend.started_command, "0.11.0", "0.11.1"),
        (vllm_backend.started_command, "0.6.3", "0.11.1"),
        (sglang_backend.started_command, "0.5.9", "1.0.0"),
    ],
)
def test_an_engine_server_older_than_the_minimum_is_never_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, launch: Launch, version: str, minimum: str
) -> None:
    spec = reporting(monkeypatch, tmp_path, version)
    with pytest.raises(EngineTooOldError, match=f"{version} is older than {minimum}"):
        launch(spec, 18452)


@pytest.mark.parametrize("version", [None, "not-a-version"])
def test_an_engine_server_without_a_readable_version_is_never_started(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, version: str | None
) -> None:
    spec = reporting(monkeypatch, tmp_path, version)
    with pytest.raises(EngineTooOldError, match=r"0\.11\.1 or later"):
        vllm_backend.started_command(spec, tmp_path / "vllm.sock")


def test_current_engine_servers_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    spec = reporting(monkeypatch, tmp_path, "1.0.0")
    assert "vllm.entrypoints.openai.api_server" in vllm_backend.started_command(spec, tmp_path / "vllm.sock")
    assert "sglang.launch_server" in sglang_backend.started_command(spec, 18453)


def test_the_version_comes_from_the_engines_own_python() -> None:
    select.installed_version.cache_clear()
    assert select.installed_version(sys.executable, "packaging") is not None
    assert select.installed_version(sys.executable, "no-such-package-minibrain") is None


def test_the_libraries_that_load_weights_have_floors() -> None:
    listed = tomllib.loads(PYPROJECT.read_text())["project"]["dependencies"]
    found = {Requirement(item).name: Requirement(item).specifier for item in listed}
    for name, floor in FLOORS.items():
        lower = [Version(spec.version) for spec in found[name] if spec.operator == ">="]
        assert lower and max(lower) >= Version(floor), f"{name} needs a lower bound of at least {floor}"


def test_the_engine_servers_minibrain_starts_check_their_version() -> None:
    assert vllm_backend.VllmBackend(lambda artifact: Path()).command is vllm_backend.started_command
    assert sglang_backend.SglangBackend(lambda artifact: Path()).command is sglang_backend.started_command
