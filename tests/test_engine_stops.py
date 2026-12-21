import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psutil
import pytest
from fastapi.testclient import TestClient

from minibrain.base_models import QWEN3_0_6B, BaseModelSpec
from minibrain.models.gpus import ALWAYS_ON, ON_DEMAND, Grant
from minibrain.models.hardware import GIB
from minibrain.serve import engine as engine_module
from minibrain.serve.backend import EngineStoppingError, EngineUnavailableError
from minibrain.serve.engine import create_engine_app, load_backend
from minibrain.serve.gpu_turns import GpuTurns
from minibrain.serve.host import EngineHost
from minibrain.serve.sglang_backend import SglangBackend
from minibrain.supervise import OWNER_ENV, SLOT_ENV, Supervisor, reap
from minibrain.worker import CoordinatorClient, WorkerConfig
from tests.conftest import ENGINE_CALL_TOKEN, ENGINE_CALLS
from tests.test_engines import CPU, LINUX_GPU, with_engines

SLEEPER = [sys.executable, "-c", "import time; time.sleep(120)"]
LEAVES_A_CHILD = """
import signal, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
open(sys.argv[1], "w").write(str(child.pid))
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
time.sleep(120)
"""


def wait_until(check: Callable[[], bool], seconds: float = 10.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return False


def gone(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


@pytest.fixture
def sleepers() -> Iterator[list[subprocess.Popen[bytes]]]:
    started: list[subprocess.Popen[bytes]] = []
    yield started
    for process in started:
        process.kill()
        process.wait()


def test_an_engine_stopped_while_its_server_starts_ends_that_server(tmp_path: Path) -> None:
    backend = SglangBackend(lambda _artifact: tmp_path, command=lambda _spec, _port: SLEEPER, startup_seconds=60)
    failed: list[BaseException] = []

    def load() -> None:
        try:
            backend.load(QWEN3_0_6B)
        except BaseException as error:
            failed.append(error)

    loading = threading.Thread(target=load)
    loading.start()
    assert wait_until(lambda: bool(backend.servers) and backend.servers[QWEN3_0_6B.key][1].process is not None)
    process = backend.servers[QWEN3_0_6B.key][1].process
    assert process is not None
    backend.close()
    loading.join(10)
    assert not loading.is_alive() and isinstance(failed[0], EngineUnavailableError)
    assert process.poll() is not None
    with pytest.raises(EngineUnavailableError, match="stopping"):
        backend.load(QWEN3_0_6B)


def test_an_engine_told_to_stop_while_it_loads_closes_the_server_it_was_starting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loading = threading.Event()
    closed = threading.Event()

    class Starting:
        def load(self, spec: BaseModelSpec) -> None:
            loading.set()
            closed.wait(10)
            raise EngineUnavailableError("stopped before it became healthy")

        def status(self) -> list[dict[str, Any]]:
            return []

        def close(self) -> None:
            closed.set()

    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: Starting())
    app = create_engine_app(
        QWEN3_0_6B,
        "http://coordinator",
        "t",
        tmp_path / "engine",
        node=with_engines(CPU, "transformers"),
        call_token=ENGINE_CALL_TOKEN,
    )
    with TestClient(app, headers=ENGINE_CALLS) as engine:
        assert loading.wait(10)
        assert engine.get("/health").status_code == 503
    assert closed.is_set()


def test_a_stopped_engine_ends_what_it_started_in_its_own_session(tmp_path: Path) -> None:
    marker = tmp_path / "child.pid"
    supervisor = Supervisor("engine x", [sys.executable, "-c", LEAVES_A_CHILD, str(marker)], dict(os.environ))
    supervisor.start()
    assert wait_until(lambda: marker.exists() and marker.read_text().strip().isdigit())
    child = int(marker.read_text())
    assert not gone(child)
    supervisor.shutdown()
    assert wait_until(lambda: gone(child))


def test_leftover_engine_processes_of_this_worker_end_and_others_stay(
    tmp_path: Path, sleepers: list[subprocess.Popen[bytes]]
) -> None:
    owner = str(tmp_path)

    def marked(env: dict[str, str]) -> subprocess.Popen[bytes]:
        process = subprocess.Popen(SLEEPER, env=dict(os.environ) | env)
        sleepers.append(process)
        return process

    stray = marked({OWNER_ENV: owner, SLOT_ENV: "qwen3-0.6b"})
    running = marked({OWNER_ENV: owner, SLOT_ENV: "qwen3-8b"})
    other = marked({OWNER_ENV: str(tmp_path / "elsewhere"), SLOT_ENV: "qwen3-0.6b"})
    plain = marked({})
    assert wait_until(lambda: all(psutil.Process(p.pid).environ().get(OWNER_ENV) for p in (stray, running, other)))
    assert reap(owner, {"qwen3-8b"}, grace=5) == {"qwen3-0.6b": 1}
    assert stray.wait(5) is not None
    assert all(process.poll() is None for process in (running, other, plain))


class Child:
    def __init__(self, started: list[str], key: str) -> None:
        self.started = started
        self.key = key
        started.append(key)

    def shutdown(self) -> None:
        self.started.remove(self.key)


def host_with(tmp_path: Path) -> tuple[EngineHost, list[str], list[str]]:
    config = WorkerConfig(api_url="http://coordinator:8000", token="t", home=tmp_path, pool="local", host="gpu-01")
    started: list[str] = []
    launched: list[str] = []

    def launch(key: str, _token: str, _env: dict[str, str]) -> Child:
        launched.append(key)
        return Child(started, key)

    return EngineHost(config, CoordinatorClient(config), launch=launch), started, launched


def placed(**grants: Grant) -> dict[str, Any]:
    engines = [{"model": key, "slot": key, "gpu": grant.as_dict()} for key, grant in grants.items()]
    return {"engines": engines, "engine_token": "token"}


def test_a_class_change_keeps_the_engine_and_only_new_launch_arguments_restart_it(tmp_path: Path) -> None:
    host, started, launched = host_with(tmp_path)
    whole = Grant(0, 72 * GIB, 80 * GIB, gpu_class=ALWAYS_ON)
    other = Grant(1, 72 * GIB, 80 * GIB, gpu_class=ALWAYS_ON)
    host.apply(placed(small=whole, large=other))
    assert sorted(started) == ["large", "small"] and len(launched) == 2
    host.apply(placed(small=Grant(0, 72 * GIB, 80 * GIB, gpu_class=ON_DEMAND), large=other))
    assert len(launched) == 2
    assert host.config.engine_gpus["small"]["gpu_class"] == ON_DEMAND
    host.apply(placed(small=Grant(0, 72 * GIB, 80 * GIB, 8 * GIB, gpu_class=ON_DEMAND), large=other))
    assert len(launched) == 2
    host.apply(placed(small=Grant(0, 30 * GIB, 80 * GIB, gpu_class=ON_DEMAND), large=other))
    assert launched == ["large", "small", "small"] and sorted(started) == ["large", "small"]


def test_a_stop_during_start_ends_the_load_quietly_and_never_falls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    backend = SglangBackend(
        lambda _artifact: tmp_path, command=lambda _spec, _port: SLEEPER, startup_seconds=60, turns=GpuTurns(tmp_path)
    )
    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: backend)
    fallen: list[str] = []
    monkeypatch.setattr(engine_module.TransformersBackend, "load", lambda _self, spec: fallen.append(spec.key))
    failed: list[BaseException] = []

    def load() -> None:
        try:
            load_backend(QWEN3_0_6B, with_engines(LINUX_GPU, "sglang", "transformers"), None, lambda _a: tmp_path)
        except BaseException as error:
            failed.append(error)

    loading = threading.Thread(target=load)
    with caplog.at_level(logging.INFO):
        loading.start()
        assert wait_until(lambda: bool(backend.servers) and backend.servers[QWEN3_0_6B.key][1].process is not None)
        backend.close()
        loading.join(10)
    assert not loading.is_alive() and isinstance(failed[0], EngineStoppingError) and fallen == []
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING or record.exc_info]
