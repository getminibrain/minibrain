import argparse
import socket
import stat
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from minibrain import cli
from minibrain.serve.engine_socket import NOT_FOR_ENGINES, EngineSocket, engine_client, engine_socket_app, for_engines
from minibrain.serve.host import EngineHost, PortsTakenError, Running, engine_command
from minibrain.worker import CoordinatorClient, WorkerConfig
from tests.conftest import Harness
from tests.test_trace_ids import serving


def test_engines_reach_the_coordinator_only_through_their_workers_socket(harness: Harness) -> None:
    with serving(harness.app) as url:
        opened = EngineSocket(url)
        try:
            path = opened.start()
            assert stat.S_IMODE(opened.folder.stat().st_mode) == 0o700
            with engine_client(path) as client:
                bases = client.get("/internal/gateway/bases", headers=harness.gateway_headers)
                assert bases.status_code == 200 and "bases" in bases.json()
                elsewhere = client.get("/api/models", headers=harness.gateway_headers)
                assert elsewhere.status_code == 404 and elsewhere.json()["detail"] == NOT_FOR_ENGINES
        finally:
            opened.stop()
    assert not opened.folder.exists()
    assert for_engines("/internal/gateway/artifacts/abc") and for_engines("/internal/gateway/engines")
    assert not for_engines("/internal/gateway/config") and not for_engines("/internal/gateway/enginesx")


@pytest.mark.parametrize(
    "path",
    [
        "/internal/gateway/bases/%2e%2e/config",
        "/internal/gateway/bases/..%2f..%2fworker/check-in",
        "/internal/gateway/artifacts/%2E%2E/%2E%2E/worker/kept",
        "/internal/gateway/bases/%252e%252e/config",
        "/internal/gateway/bases//config",
        "/internal/gateway/bases/%2e/tiny",
    ],
)
def test_an_engine_cannot_step_out_of_its_paths_with_dot_segments(path: str) -> None:
    forwarded: list[str] = []

    def coordinator(request: httpx.Request) -> httpx.Response:
        forwarded.append(request.url.path)
        return httpx.Response(200, stream=httpx.ByteStream(b"{}"))

    app = engine_socket_app("http://coordinator", transport=httpx.MockTransport(coordinator))
    with TestClient(app) as client:
        refused = client.get(path)
    assert refused.status_code == 404 and refused.json()["detail"] == NOT_FOR_ENGINES
    assert forwarded == []


def worker_config(tmp_path: Path) -> WorkerConfig:
    return WorkerConfig(api_url="http://coordinator:8000", token="t", home=tmp_path, pool="rack", host="gpu-01")


def test_the_worker_starts_engines_on_its_socket_and_a_port_from_its_range(tmp_path: Path) -> None:
    command = engine_command(worker_config(tmp_path), "qwen", 8301, "gpu-01", "10.0.0.5", "/run/e.sock", "vllm")
    assert command[command.index("--socket") + 1] == "/run/e.sock" and "--coordinator-url" not in command
    assert command[command.index("--url") + 1] == "http://gpu-01:8301"
    assert command[command.index("--engine") + 1] == "vllm"
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        taken = busy.getsockname()[1]
        config = worker_config(tmp_path)
        ports = range(taken, taken + 2)
        host = EngineHost(config, CoordinatorClient(config), bind="127.0.0.1", ports=ports)
        assert host.port_for("a") == taken + 1
        with pytest.raises(PortsTakenError, match="--engine-ports"):
            host.port_for("b")
    assert host.held == {"a": taken + 1}


def test_a_worker_with_every_engine_port_taken_waits_and_says_why(tmp_path: Path) -> None:
    config = worker_config(tmp_path)

    def taken(_key: str, _token: str, _env: dict[str, str]) -> Running:
        raise PortsTakenError("every engine port from 8300 to 8301 on 0.0.0.0 is in use")

    host = EngineHost(config, CoordinatorClient(config), launch=taken)
    host.begin("qwen", {"model": "qwen"}, "token")
    assert host.running == {} and "8300 to 8301" in host.waits["qwen"]


def test_an_engine_that_fails_to_start_gives_its_port_back(tmp_path: Path) -> None:
    config = worker_config(tmp_path)
    host = EngineHost(config, CoordinatorClient(config), bind="127.0.0.1", ports=range(0, 1))

    def fails(key: str, _token: str, _env: dict[str, str]) -> Running:
        host.port_for(key)
        raise RuntimeError("the engine command is missing")

    host.launch = fails
    with pytest.raises(RuntimeError, match="missing"):
        host.begin("qwen", {"model": "qwen"}, "token")
    assert host.held == {} and host.running == {}


def test_the_engine_socket_closes_its_coordinator_client_when_it_stops() -> None:
    app = engine_socket_app("http://coordinator", transport=httpx.MockTransport(lambda _r: httpx.Response(200)))
    with TestClient(app):
        assert not app.state.client.is_closed
    assert app.state.client.is_closed


def test_the_worker_takes_an_engine_port_range_and_an_engine_choice() -> None:
    parsed = cli.build_parser().parse_args(["worker"])
    assert (parsed.engine_ports, parsed.engine) == (range(8300, 8400), "auto")
    parsed = cli.build_parser().parse_args(["worker", "--engine-ports", "9000-9009", "--engine", "sglang"])
    assert (parsed.engine_ports, parsed.engine) == (range(9000, 9010), "sglang")
    assert cli.port_range("9000") == range(9000, 9001)
    for wrong in ("8399-8300", "ports", "0-10", "65000-70000"):
        with pytest.raises(argparse.ArgumentTypeError):
            cli.port_range(wrong)


def test_an_engine_runs_only_under_a_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MINIBRAIN_ENGINE_TOKEN", raising=False)
    args = argparse.Namespace(alive=None, socket="/nowhere", model="m", parent=1)
    with pytest.raises(SystemExit, match="run minibrain worker"):
        cli.engine(args)
