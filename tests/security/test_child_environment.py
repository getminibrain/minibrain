import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, ClassVar

import pytest

from minibrain import runners
from minibrain.child_env import DENIED, only_runtime, without_credentials
from minibrain.coordinator_link import GATEWAY_KEY_ENV
from minibrain.gateway.front_door import FRONT_DOOR_KEY_ENV
from minibrain.models import machine_metrics
from minibrain.retrieval import reader_process
from minibrain.serve.host import ENGINE_KEY_ENV, EngineHost
from minibrain.serve.sglang_backend import SglangBackend
from minibrain.serve.vllm_backend import VllmBackend
from minibrain.worker import CoordinatorClient
from tests.conftest import Harness
from tests.test_flow import add_version, create_with_dataset

EXTRA_DENIED = ("MINIBRAIN_CONNECTION_WAREHOUSE", "VAULT_TOKEN", "VAULT_ADDR")
CANARY = "canary-"


def canaries(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    names = sorted({*DENIED, *EXTRA_DENIED})
    for name in names:
        monkeypatch.setenv(name, f"{CANARY}{name}")
    return names


def leaked(environment: dict[str, str], keep: frozenset[str] = frozenset()) -> list[str]:
    return sorted(name for name, value in environment.items() if value.startswith(CANARY) and name not in keep)


def test_every_credential_minibrain_reads_from_the_environment_is_denied() -> None:
    for name in ("MINIBRAIN_JOIN_TOKEN", GATEWAY_KEY_ENV, FRONT_DOOR_KEY_ENV, ENGINE_KEY_ENV):
        assert name in DENIED


def test_a_job_child_sees_no_credential_of_its_worker(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    canaries(monkeypatch)
    seen = tmp_path / "seen.json"
    monkeypatch.setenv("PROBE_OUT", str(seen))
    create_with_dataset(harness)
    add_version(harness, "lora")
    worker = harness.worker(kinds=["train"], modules={"train": "tests.security.test_child_environment"})
    worker.run_once()
    found = json.loads(seen.read_text())
    assert leaked(found) == []
    assert found["HF_HUB_OFFLINE"] == "1" and found["USE_HUB_KERNELS"] == "NO"


def test_a_job_child_keeps_the_one_secret_its_claim_gives_it(monkeypatch: pytest.MonkeyPatch) -> None:
    canaries(monkeypatch)
    given = {"MINIBRAIN_REFERENCE_KEY": "the provider key for this job"}
    found = without_credentials(given)
    assert leaked(found) == [] and found["MINIBRAIN_REFERENCE_KEY"] == "the provider key for this job"


class Recorded:
    environments: ClassVar[list[dict[str, str]]] = []

    def __init__(self, name: str, command: list[str], env: dict[str, str], runs: Any = None) -> None:
        Recorded.environments.append(env)

    def start(self) -> None:
        return


def test_an_engine_process_sees_only_its_own_token(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    canaries(monkeypatch)
    monkeypatch.setattr(runners, "Supervisor", Recorded)
    config = harness.worker_config()
    engines = EngineHost(config, CoordinatorClient(config, http=harness.client), "127.0.0.1", ports=range(18440, 18450))
    monkeypatch.setattr(engines, "socket_path", lambda: str(tmp_path / "engine.sock"))
    Recorded.environments = []
    engines.start("tiny", "engine.t1.local.secret", {})
    (found,) = Recorded.environments
    assert leaked(found) == []
    assert found[ENGINE_KEY_ENV] == "engine.t1.local.secret" and found["HF_HUB_OFFLINE"] == "1"


def test_engine_servers_get_only_runtime_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    canaries(monkeypatch)
    monkeypatch.setenv("HF_TOKEN", f"{CANARY}hub")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", f"{CANARY}aws")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "1")
    for backend in (VllmBackend(lambda artifact: Path()), SglangBackend(lambda artifact: Path())):
        found = backend.environment()
        assert leaked(found) == []
        assert found["CUDA_VISIBLE_DEVICES"] == "1" and found["HF_HUB_OFFLINE"] == "1"
        assert "PATH" in found


def test_the_document_reader_and_machine_tools_get_only_runtime_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    canaries(monkeypatch)
    monkeypatch.setenv("HF_TOKEN", f"{CANARY}hub")
    captured: list[dict[str, str]] = []

    def popen(*_args: object, **options: Any) -> Any:
        captured.append(options["env"])
        raise OSError("not started in this test")

    monkeypatch.setattr(reader_process.subprocess, "Popen", popen)
    with pytest.raises(OSError):
        reader_process.Reader().started()
    monkeypatch.setattr(machine_metrics.shutil, "which", lambda name: f"/usr/bin/{name}")

    def run(*_args: object, **options: Any) -> subprocess.CompletedProcess[str]:
        captured.append(options["env"])
        return subprocess.CompletedProcess([], 1, "", "")

    monkeypatch.setattr(machine_metrics.subprocess, "run", run)
    machine_metrics.run_tool(["nvidia-smi"])
    assert len(captured) == 2
    for found in captured:
        assert leaked(found) == [] and "PATH" in found


def test_only_runtime_keeps_paths_locale_python_and_gpu_settings() -> None:
    parent = {"PATH": "/bin", "LC_ALL": "C", "PYTHONPATH": "/x", "ROCR_VISIBLE_DEVICES": "0", "SECRET": "x"}
    assert only_runtime({"OWN": "1"}, parent) == {
        "PATH": "/bin",
        "LC_ALL": "C",
        "PYTHONPATH": "/x",
        "ROCR_VISIBLE_DEVICES": "0",
        "HF_HUB_OFFLINE": "1",
        "USE_HUB_KERNELS": "NO",
        "OWN": "1",
    }


def test_jobs_and_engines_never_fetch_kernels_from_the_offline_hub() -> None:
    probe = "from transformers.integrations.hub_kernels import _kernels_enabled; print(_kernels_enabled())"
    for environment in (without_credentials({}), only_runtime({})):
        done = subprocess.run([sys.executable, "-c", probe], env=environment, capture_output=True, text=True)
        assert (done.returncode, done.stdout.strip()) == (0, "False")


if __name__ == "__main__":
    Path(os.environ["PROBE_OUT"]).write_text(json.dumps(dict(os.environ)))
    sys.exit(1)
