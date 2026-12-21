import os
import signal
import sys
import textwrap
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.auth.engine_calls import call_headers
from minibrain.base_models import QWEN3_0_6B, BaseModelSpec
from minibrain.models.copies import DiskFullError
from minibrain.models.hardware import LOCAL_POOL, VISIBLE_DEVICES
from minibrain.registry.models import AuditEvent, EngineReplica
from minibrain.serve import engine as engine_module
from minibrain.serve.backend import EngineStoppingError, EngineUnavailableError, ServerStartError
from minibrain.serve.engine import create_engine_app
from minibrain.serve.engine_output import (
    SILENT_SECONDS,
    Ended,
    EngineRun,
    OutputLog,
    Pulse,
    Reporter,
    beat_forever,
    engine_runs,
    exit_failure,
    exits_of,
    older,
    read_log,
    read_tail,
)
from minibrain.serve.engine_output import FailureReport as Report
from minibrain.serve.gpu_turns import GpuTurns
from minibrain.serve.sglang_backend import SglangBackend
from minibrain.serve.vllm_backend import VllmBackend
from minibrain.storage import GIB, Space
from minibrain.supervise import Supervisor
from tests.conftest import ENGINE_CALL_TOKEN, ENGINE_CALLS, FakeBackend, FrozenClock, Harness
from tests.test_compute import RACK, announce
from tests.test_deploy_pools import deploy, deployment, host, join
from tests.test_engines import CPU, wait_until, with_engines
from tests.test_flow import create_model

BASE = QWEN3_0_6B.key
LONGEST_WAIT = 30.0
OUT_OF_MEMORY = "torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB"
CRASH = textwrap.dedent(
    f"""
    import sys
    print("loading {BASE}", flush=True)
    print("Traceback (most recent call last):", file=sys.stderr, flush=True)
    print('  File "load.py", line 1, in <module>', file=sys.stderr, flush=True)
    print("{OUT_OF_MEMORY}", file=sys.stderr, flush=True)
    sys.exit(1)
    """
)


FROZEN = textwrap.dedent(
    f"""
    import time
    print("loading {BASE}", flush=True)
    time.sleep(600)
    """
)


def crash_once(
    folder: Path,
    reporter: Reporter,
    pool: str = "rack",
    where: str = RACK.host,
    script: str = CRASH,
    silence: float = SILENT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    started: Callable[[], None] = lambda: None,
) -> Report:
    reported: list[Report] = []
    done = threading.Event()

    def record(failure: Report) -> None:
        supervisor.stop.set()
        reported.append(failure)
        reporter(failure)
        done.set()

    runs = engine_runs(folder, exits_of(BASE, pool, where, f"http://{where}:9000", record), silence, clock)
    supervisor = Supervisor("engine", [sys.executable, "-c", script], dict(os.environ), runs=runs)
    supervisor.start()
    try:
        started()
        assert done.wait(LONGEST_WAIT)
    finally:
        supervisor.shutdown()
    assert len(reported) == 1
    return reported[0]


def logged(folder: Path, line: str) -> Callable[[], bool]:
    return lambda: any(line in (read_log(path) or "") for path in folder.glob("*.log"))


def soon(check: Callable[[], bool]) -> bool:
    deadline = time.monotonic() + LONGEST_WAIT
    while not check():
        if time.monotonic() > deadline:
            return False
        threading.Event().wait(0.05)
    return True


@pytest.fixture(autouse=True)
def roomy_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("minibrain.api.system.disk_space", lambda _path: Space(free=100 * GIB, total=200 * GIB))


def problems(harness: Harness) -> list[dict[str, Any]]:
    return harness.client.get("/api/problems").json()


def test_an_engine_that_crashes_says_why_keeps_its_log_and_shows_on_the_model(
    harness: Harness, tmp_path: Path, clock: FrozenClock
) -> None:
    body = join(harness, "rack")
    create_model(harness)
    assert deploy(harness, "rack").status_code == 200
    engines, _ = host(harness, body)
    failure = crash_once(tmp_path, engines.report)
    assert (failure.reason, failure.exit_code) == ("no_memory", 1)
    assert failure.error == f"The engine for {BASE} in pool rack (gpu-01) exited with code 1: {OUT_OF_MEMORY}."
    assert failure.tail[0] == f"loading {BASE}" and failure.tail[-1] == OUT_OF_MEMORY

    found = deployment(harness)
    assert found["state"] == "unhealthy"
    info = found["failure"]
    assert (info["engine_id"], info["reason"], info["label"]) == (failure.id, "no_memory", "Out of memory")
    assert (info["exit_code"], info["host"], info["pool"]) == (1, "gpu-01", "rack")
    assert info["text"] == failure.error and not info["restartable"]
    assert [line["message"] for line in info["tail"]] == [f"loading {BASE}", OUT_OF_MEMORY]

    log = harness.client.get(f"/api/compute/engines/{failure.id}/log").json()
    assert log["complete"] and log["lines"][0]["message"] == f"loading {BASE}"
    error = log["lines"][-1]
    assert error["level"] == "error" and error["message"] == OUT_OF_MEMORY and "load.py" in error["detail"]

    [problem] = problems(harness)
    assert problem["kind"] == "model_down" and problem["failure"]["engine_id"] == failure.id
    assert problem["text"] == "Support Triage is down: out of memory"
    assert problem["machine"] == "rack/gpu-01"

    clock.advance(seconds=1)
    announce(harness, id="e-2", url="http://gpu-01:9001")
    assert deployment(harness)["failure"] is None and problems(harness) == []


@pytest.mark.usefixtures("clock")
def test_an_engine_that_stops_responding_is_stopped_and_says_why(harness: Harness, tmp_path: Path) -> None:
    body = join(harness, "rack")
    create_model(harness)
    assert deploy(harness, "rack").status_code == 200
    engines, _ = host(harness, body)
    moment = [0.0]

    def silent_once_loading() -> None:
        assert soon(logged(tmp_path, f"loading {BASE}"))
        moment[0] = 2.0

    failure = crash_once(
        tmp_path, engines.report, script=FROZEN, silence=1.0, clock=lambda: moment[0], started=silent_once_loading
    )
    assert (failure.reason, failure.exit_code) == ("unresponsive", -signal.SIGKILL)
    where = f"The engine for {BASE} in pool rack (gpu-01)"
    assert failure.error == f"{where} did not respond for 1 s, so minibrain stopped it."
    assert failure.tail == [f"loading {BASE}"] and list(tmp_path.glob("*.alive")) == []

    info = deployment(harness)["failure"]
    assert (info["reason"], info["label"]) == ("unresponsive", "Stopped responding")
    assert "starts it again by itself" in info["advice"]
    [problem] = problems(harness)
    assert problem["text"] == "Support Triage is down: stopped responding"


def test_an_engine_counts_as_silent_only_once_its_beats_stop(tmp_path: Path) -> None:
    moment = [0.0]
    beat = tmp_path / "engine.alive"
    pulse = Pulse(beat, 120.0, clock=lambda: moment[0])
    moment[0] = 119.0
    assert not pulse.silent()
    beat.touch()
    os.utime(beat, ns=(1, 1))
    moment[0] = 130.0
    assert not pulse.silent()
    os.utime(beat, ns=(2, 2))
    moment[0] = 249.0
    assert not pulse.silent()
    moment[0] = 370.0
    assert pulse.silent()


def test_an_engine_beats_until_it_is_told_to_stop(tmp_path: Path) -> None:
    beat, stop = tmp_path / "engine-logs" / "engine.alive", threading.Event()
    thread = threading.Thread(target=beat_forever, args=(beat, stop, 0.01), daemon=True)
    thread.start()
    assert wait_until(beat.exists)
    stop.set()
    thread.join(5)
    assert not thread.is_alive()


def test_a_worker_reports_only_engines_on_its_own_machine(harness: Harness) -> None:
    body = join(harness, "rack")
    failure = Report("e-9", BASE, "rack", "other-host", "http://other-host:9000", "crashed", "it stopped")
    response = harness.client.post(
        "/internal/worker/engines/failed",
        json={"worker": body, "failure": failure.__dict__},
        headers={"Authorization": f"Bearer {harness.join_token('rack')}"},
    )
    assert response.status_code == 403
    with harness.sessions() as session:
        assert session.get(EngineReplica, "e-9") is None


class OutOfMemory:
    def load(self, spec: BaseModelSpec) -> None:
        raise RuntimeError("MPS backend out of memory (MPS allocated: 9.10 GB, max allowed: 9.07 GB)")


def written(path: Path, *lines: str) -> Path:
    output = OutputLog(path)
    for line in lines:
        output.write(line)
    return path


def engine_on_coordinator(harness: Harness, tmp_path: Path, log_file: Path, restarted: threading.Event) -> Any:
    return create_engine_app(
        QWEN3_0_6B,
        "http://testserver",
        harness.settings.secret("gateway_token"),
        tmp_path / "engine",
        http=harness.client,
        url="http://127.0.0.1:9",
        node=with_engines(CPU, "transformers"),
        call_token=ENGINE_CALL_TOKEN,
        identity="e-oom",
        restart=restarted.set,
        log_file=log_file,
    )


def failed_row(harness: Harness) -> EngineReplica | None:
    with harness.sessions() as session:
        found = session.get(EngineReplica, "e-oom")
        return found if found is not None and found.failed_at is not None and found.tail else None


def test_an_engine_that_cannot_load_sends_its_last_lines_and_log_and_restarts_when_asked(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_module, "ANNOUNCE_SECONDS", 0.05)
    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: OutOfMemory())
    log_file = written(tmp_path / "e-oom.log", "Loading checkpoint shards: 100%", "RuntimeError: out of memory")
    restarted = threading.Event()
    calls = call_headers(harness.settings.secret("gateway_token"), LOCAL_POOL)
    with TestClient(engine_on_coordinator(harness, tmp_path, log_file, restarted), headers=calls) as engine:
        assert wait_until(lambda: failed_row(harness) is not None)
        assert engine.get("/health").status_code == 500
        replica = failed_row(harness)
        assert replica is not None and replica.reason == "no_memory" and replica.log_artifact_id is not None
        assert replica.tail == ["Loading checkpoint shards: 100%", "RuntimeError: out of memory"]
        assert replica.error is not None and replica.error.startswith(f"Ran out of memory loading {BASE}")

        log = harness.client.get("/api/compute/engines/e-oom/log").json()
        assert log["complete"] and [line["message"] for line in log["lines"]] == replica.tail
        assert log["failure"]["restartable"] and log["failure"]["label"] == "Out of memory"

        viewer = harness.person(None)
        assert viewer.post("/api/compute/engines/e-oom/restart").status_code in (401, 403)
        assert harness.client.post("/api/compute/engines/e-oom/restart").status_code == 202
        assert restarted.wait(10)
    with harness.sessions() as session:
        [event] = session.scalars(select(AuditEvent).where(AuditEvent.action == "engine.restart"))
        assert event.target == "e-oom" and event.detail["reason"] == "no_memory"
        replica = session.get(EngineReplica, "e-oom")
        assert replica is not None and not replica.restart_requested


def test_an_engine_that_runs_has_nothing_to_restart(harness: Harness) -> None:
    announce(harness)
    refused = harness.client.post("/api/compute/engines/e-1/restart")
    assert refused.status_code == 409 and "not waiting in a failed state" in refused.json()["detail"]
    assert harness.client.get("/api/compute/engines/nope/log").status_code == 404


def test_an_engine_that_loads_too_slowly_fails_then_recovers_when_it_finishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()

    class Slow:
        def load(self, spec: BaseModelSpec) -> None:
            release.wait(10)

        def status(self) -> list[dict[str, Any]]:
            return [{"base_model": BASE, "adapters": []}]

    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: Slow())
    app = create_engine_app(
        QWEN3_0_6B,
        "http://coordinator",
        "t",
        tmp_path / "engine",
        node=with_engines(CPU, "transformers"),
        call_token=ENGINE_CALL_TOKEN,
        start_timeout=0.05,
    )
    with TestClient(app, headers=ENGINE_CALLS) as engine:
        assert wait_until(lambda: engine.get("/health").status_code == 500)
        assert "was still loading after 1 min" in engine.get("/health").json()["detail"]
        release.set()
        assert wait_until(lambda: engine.get("/health").status_code == 200)


@pytest.mark.parametrize(
    ("code", "tail", "reason", "detail"),
    [
        (-signal.SIGKILL, ["loading"], "killed", "was stopped by SIGKILL: the system ends a process this way"),
        (
            1,
            ["ERROR:    [Errno 48] error while attempting to bind on address: address already in use"],
            "port_in_use",
            "exited with code 1: ERROR:",
        ),
        (
            1,
            ["OSError: /srv/models/qwen does not appear to have a file named config.json."],
            "weights_missing",
            "OSError: /srv",
        ),
        (1, ["ModuleNotFoundError: No module named 'vllm'"], "cant_run", "No module named 'vllm'"),
        (-signal.SIGSEGV, ["loading"], "crashed", "was stopped by SIGSEGV."),
        (3, [], "crashed", "exited with code 3."),
        (-signal.SIGKILL, ["nvidia-smi: No such file or directory", "loading"], "killed", "SIGKILL"),
        (-signal.SIGKILL, ["[METAL] Command buffer execution failed: Insufficient Memory"], "no_memory", "SIGKILL"),
    ],
)
def test_an_exit_is_named_by_what_the_engine_printed_last(code: int, tail: list[str], reason: str, detail: str) -> None:
    found = exit_failure(code, tail, BASE, "pool local (mac)")
    assert found.reason == reason
    assert found.error.startswith(f"The engine for {BASE} in pool local (mac) ") and detail in found.error


@pytest.mark.parametrize("code", [0, -signal.SIGTERM, -signal.SIGINT])
def test_an_engine_that_was_asked_to_stop_is_not_a_failure(tmp_path: Path, code: int) -> None:
    reported: list[Ended] = []
    run = EngineRun(tmp_path, reported.append)
    run.ended(code, stopping=False)
    run.ended(1, stopping=True)
    assert reported == []
    run.ended(1, stopping=False)
    assert [found.code for found in reported] == [1]


def test_an_engine_log_keeps_its_newest_lines_within_its_cap(tmp_path: Path) -> None:
    path = tmp_path / "e.log"
    output = OutputLog(path, limit=200)
    for number in range(20):
        output.write(f"line {number}")
    assert older(path).is_file() and path.stat().st_size <= 200
    text = read_log(path) or ""
    assert text.splitlines()[-1].endswith("line 19")
    assert read_tail(path, 2) == ["line 18", "line 19"]
    assert len((read_log(path, 100) or "").encode()) <= 100


def spawns_a_child(own_session: bool = False) -> str:
    return textwrap.dedent(
        f"""
        import subprocess, sys, time
        waits = [sys.executable, "-c", "import time; time.sleep(120)"]
        child = subprocess.Popen(waits, start_new_session={own_session})
        open(sys.argv[1], "w").write(str(child.pid))
        time.sleep(120)
        """
    )


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def spawned_child(tmp_path: Path) -> tuple[Supervisor, Path]:
    written = tmp_path / "child.pid"
    command = [sys.executable, "-c", spawns_a_child(), str(written)]
    return Supervisor("engine test", command, dict(os.environ)), written


def test_stopping_a_supervised_engine_stops_the_processes_it_started(tmp_path: Path) -> None:
    supervisor, written = spawned_child(tmp_path)
    supervisor.start()
    assert soon(lambda: written.is_file() and written.read_text() != "")
    child = int(written.read_text())
    try:
        supervisor.shutdown()
        assert soon(lambda: gone(child))
    finally:
        if not gone(child):
            os.kill(child, signal.SIGKILL)


def test_a_supervisor_stopped_while_preparing_starts_nothing(tmp_path: Path) -> None:
    preparing = threading.Event()
    release = threading.Event()

    def prepare() -> None:
        preparing.set()
        release.wait(5)

    supervisor = Supervisor("engine test", [sys.executable, "-c", "import time; time.sleep(120)"], {}, prepare=prepare)
    supervisor.start()
    assert preparing.wait(5)
    threading.Timer(0.2, release.set).start()
    supervisor.shutdown()
    supervisor.thread.join(5)
    started = supervisor.process
    if started is not None:
        started.kill()
    assert started is None and not supervisor.thread.is_alive()


def test_an_engine_server_that_never_becomes_healthy_is_stopped(tmp_path: Path) -> None:
    written = tmp_path / "child.pid"

    def command(_spec: object, _socket: Path) -> list[str]:
        return [sys.executable, "-c", spawns_a_child(), str(written)]

    backend = VllmBackend(lambda _artifact: tmp_path, command=command, startup_seconds=3)
    with pytest.raises(EngineUnavailableError):
        backend.load(QWEN3_0_6B)
    child = int(written.read_text())
    try:
        assert backend.servers == {} and soon(lambda: gone(child))
    finally:
        if not gone(child):
            os.kill(child, signal.SIGKILL)


def test_an_unresponsive_engine_is_stopped_with_the_servers_it_started(tmp_path: Path) -> None:
    written = tmp_path / "child.pid"
    command = [sys.executable, "-c", spawns_a_child(own_session=True), str(written)]
    process = Supervisor("engine test", command, dict(os.environ)).spawn(None)
    assert soon(lambda: written.is_file() and written.read_text() != "")
    child = int(written.read_text())
    ticks = iter([0.0])
    run = EngineRun(tmp_path, lambda _ended: None, silence=1.0, clock=lambda: next(ticks, 10.0))
    try:
        run.watch(process)
        process.wait(10)
        assert soon(lambda: gone(child))
    finally:
        if not gone(child):
            os.kill(child, signal.SIGKILL)


def test_an_engine_with_no_way_to_serve_its_weights_starts_and_says_it_cannot_run(tmp_path: Path) -> None:
    app = create_engine_app(
        QWEN3_0_6B,
        "http://coordinator",
        "t",
        tmp_path / "engine",
        node=with_engines(CPU, "transformers"),
        requested="vllm",
        call_token=ENGINE_CALL_TOKEN,
    )
    with TestClient(app, headers=ENGINE_CALLS) as engine:
        found = engine.get("/health")
        assert found.status_code == 500 and "vllm is not installed" in found.json()["detail"]


KV_STARVED = "ValueError: No available memory for the cache blocks. The KV cache gets what is left within it"
EXITS_AT_START = textwrap.dedent(
    f"""
    import sys
    from pathlib import Path
    with Path(sys.argv[1]).open("a") as runs:
        runs.write("run\\n")
    print("Loading weights", flush=True)
    print("{KV_STARVED}", file=sys.stderr, flush=True)
    print("RuntimeError: Engine core initialization failed. See root cause above.", file=sys.stderr, flush=True)
    sys.exit(1)
    """
)


def exits_at_start(tmp_path: Path) -> VllmBackend:
    runs = tmp_path / "runs.txt"

    def command(_spec: object, _socket: Path) -> list[str]:
        return [sys.executable, "-c", EXITS_AT_START, str(runs)]

    return VllmBackend(lambda _artifact: tmp_path, command=command, startup_seconds=120, turns=GpuTurns(tmp_path))


def test_a_server_that_exits_twice_before_it_is_healthy_fails_with_what_it_printed(tmp_path: Path) -> None:
    backend = exits_at_start(tmp_path)
    started = time.monotonic()
    try:
        with pytest.raises(ServerStartError) as raised:
            backend.load(QWEN3_0_6B)
    finally:
        backend.close()
    assert time.monotonic() - started < LONGEST_WAIT
    assert raised.value.reason == "no_memory"
    assert str(raised.value) == f"vLLM exited with code 1 before it became healthy: {KV_STARVED}"
    assert (tmp_path / "runs.txt").read_text().splitlines() == ["run", "run"]
    assert backend.servers == {}


def failed_reason(harness: Harness) -> str | None:
    with harness.sessions() as session:
        found = session.get(EngineReplica, "e-oom")
        return found.reason if found is not None and found.failed_at is not None else None


def test_an_engine_whose_server_runs_out_of_memory_at_start_fails_and_never_falls_back(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_module, "ANNOUNCE_SECONDS", 0.05)
    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: exits_at_start(tmp_path))
    fallen: list[str] = []
    monkeypatch.setattr(engine_module.TransformersBackend, "load", lambda _self, spec: fallen.append(spec.key))
    app = create_engine_app(
        QWEN3_0_6B,
        "http://testserver",
        harness.settings.secret("gateway_token"),
        tmp_path / "engine",
        http=harness.client,
        url="http://127.0.0.1:9",
        node=with_engines(CPU, "vllm", "transformers"),
        call_token=ENGINE_CALL_TOKEN,
        identity="e-oom",
    )
    calls = call_headers(harness.settings.secret("gateway_token"), LOCAL_POOL)
    with TestClient(app, headers=calls) as engine:
        assert soon(lambda: failed_reason(harness) is not None)
        found = engine.get("/health")
        assert found.status_code == 500
        assert found.json()["detail"] == (
            f"Ran out of memory loading {BASE} in pool local (cpu-01): vLLM exited with code 1 before it became "
            f"healthy: {KV_STARVED}."
        )
    assert failed_reason(harness) == "no_memory" and fallen == []


def test_engines_on_one_gpu_start_one_at_a_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(VISIBLE_DEVICES, "0")
    script = Path(__file__).parent / "fake_sglang.py"
    moments: list[tuple[str, str, float]] = []
    lock = threading.Lock()

    def note(key: str, what: str) -> None:
        with lock:
            moments.append((key, what, time.monotonic()))

    def started(key: str) -> SglangBackend:
        def command(_spec: object, port: int) -> list[str]:
            note(key, "launched")
            return [sys.executable, str(script), "--port", str(port), "--log", str(tmp_path / f"{key}.jsonl")]

        return SglangBackend(lambda _artifact: tmp_path, command=command, startup_seconds=30, turns=GpuTurns(tmp_path))

    backends = {key: started(key) for key in ("first", "second")}

    def load(key: str) -> None:
        backends[key].load(QWEN3_0_6B)
        note(key, "ready")

    threads = [threading.Thread(target=load, args=(key,)) for key in backends]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(LONGEST_WAIT)
    finally:
        for backend in backends.values():
            backend.close()
    order = [(key, what) for key, what, _ in sorted(moments, key=lambda item: item[2])]
    first, second = order[0][0], order[2][0]
    assert first != second and order == [(first, "launched"), (first, "ready"), (second, "launched"), (second, "ready")]


def test_a_stop_ends_the_wait_for_another_engines_start(tmp_path: Path) -> None:
    turns = GpuTurns(tmp_path, poll=0.05)
    stop = threading.Event()
    with turns.taken(["0"], threading.Event(), "first"):
        stop.set()
        with pytest.raises(EngineStoppingError), turns.taken(["1", "0"], stop, "second"):
            pass
    with turns.taken(["0", "1"], threading.Event(), "third"):
        pass


class Loads(FakeBackend):
    def load(self, spec: BaseModelSpec) -> None:
        return None


def test_a_full_disk_during_the_weight_copy_reads_disk_full_and_the_copy_goes_on_once_there_is_room(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_model(harness)
    assert deploy(harness).status_code == 200
    monkeypatch.setattr(engine_module, "ANNOUNCE_SECONDS", 0.05)
    monkeypatch.setattr(engine_module, "DISK_CHECK_SECONDS", 0.05)
    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: Loads())
    room = {"free": 3 * GIB}
    monkeypatch.setattr(engine_module, "free_bytes", lambda _folder: room["free"])
    copies: list[str] = []
    folder = tmp_path / "weights"

    def fetch(_progress: object) -> None:
        copies.append("copy")
        if room["free"] < 61 * GIB:
            raise DiskFullError(folder, 61 * GIB, room["free"])

    app = create_engine_app(
        QWEN3_0_6B,
        "http://testserver",
        harness.settings.secret("gateway_token"),
        tmp_path / "engine",
        http=harness.client,
        url="http://127.0.0.1:9",
        node=with_engines(CPU, "transformers"),
        call_token=ENGINE_CALL_TOKEN,
        identity="e-oom",
        fetch=fetch,
    )
    calls = call_headers(harness.settings.secret("gateway_token"), LOCAL_POOL)
    text = (
        f"No disk space left in pool local (cpu-01) for the weights of {BASE}: 61.0 GB more is needed under {folder} "
        "and its disk has 3.0 GB free."
    )
    with TestClient(app, headers=calls) as engine:
        assert soon(lambda: failed_reason(harness) == "disk_full")
        assert engine.get("/health").json()["detail"] == text
        failure = deployment(harness)["failure"]
        assert (failure["label"], failure["text"], failure["restartable"]) == ("Disk full", text, True)
        assert "Free space on it" in failure["advice"]
        [problem] = problems(harness)
        assert problem["text"] == "Support Triage is down: disk full"
        room["free"] = 80 * GIB
        assert soon(lambda: engine.get("/health").status_code == 200)
        assert soon(lambda: failed_reason(harness) is None)
    assert copies == ["copy", "copy"]
