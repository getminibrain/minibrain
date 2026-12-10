import os
import subprocess
import sys
from pathlib import Path

from minibrain.cli import CLI
from minibrain.serve.host import engine_command
from tests.test_engine_socket import worker_config

PLANTED = "raise SystemExit('ran the minibrain folder in the working directory')\n"


def test_a_child_runs_the_installed_minibrain_not_a_minibrain_folder_in_its_working_directory(tmp_path: Path) -> None:
    planted = tmp_path / "minibrain"
    planted.mkdir()
    (planted / "__init__.py").write_text(PLANTED)
    env = os.environ | {"MINIBRAIN_HOME": str(tmp_path / "home"), "MINIBRAIN_TELEMETRY": "0"}

    found = subprocess.run([*CLI, "--help"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)

    assert found.returncode == 0, found.stderr
    assert "Own your intelligence." in found.stdout


def test_coordinator_gateway_worker_and_engines_start_without_the_working_directory_on_the_path(
    tmp_path: Path,
) -> None:
    engine = engine_command(worker_config(tmp_path), "qwen", 8301, "gpu-01", "10.0.0.5", "/run/e.sock", "vllm")

    assert CLI[:3] == [sys.executable, "-P", "-m"]
    assert engine[: len(CLI) + 1] == [*CLI, "engine"]
