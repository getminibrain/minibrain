import os
import stat
import sys
import time
from pathlib import Path

import httpx
import yaml

from minibrain.base_models import QWEN3_0_6B
from minibrain.serve.backend import CompletionRequest
from minibrain.serve.sglang_backend import SglangBackend
from minibrain.serve.vllm_backend import VllmBackend

FAKE_SERVER = Path(__file__).parents[1] / "fake_sglang.py"
HELLO = [{"role": "user", "content": "hello"}]


def fake_command(_spec: object, port: int) -> list[str]:
    return ["python", "-m", "engine.server", "--host", "127.0.0.1", "--port", str(port)]


def fake_vllm(_spec: object, socket: Path) -> list[str]:
    return ["python", "-m", "engine.server", "--uds", str(socket)]


def no_files(_artifact: dict[str, object]) -> Path:
    return Path("/nonexistent")


def served_vllm(log: Path) -> VllmBackend:
    def command(_spec: object, socket: Path) -> list[str]:
        return [sys.executable, str(FAKE_SERVER), "--uds", str(socket), "--log", str(log)]

    return VllmBackend(no_files, command=command, startup_seconds=30)


def test_vllm_gets_a_random_key_through_its_environment_and_every_call_carries_it() -> None:
    backend = VllmBackend(no_files, command=fake_vllm)
    other = VllmBackend(no_files, command=fake_vllm)
    environment = backend.environment()
    assert environment["VLLM_API_KEY"] == backend.key and len(backend.key) >= 40 and backend.key != other.key
    assert environment["VLLM_SERVER_DEV_MODE"] == "0"
    socket, url = backend.listen(QWEN3_0_6B)
    command = backend.launched(QWEN3_0_6B, socket)
    assert backend.key not in " ".join(command) and "--api-key" not in command
    for path in ("/health", "/v1/chat/completions", backend.load_path(), backend.unload_path()):
        sent = backend.http.build_request("POST", f"{url}{path}")
        assert sent.headers["authorization"] == f"Bearer {backend.key}"
    assert backend.load_path() == "/v1/load_lora_adapter" and backend.unload_path() == "/v1/unload_lora_adapter"
    backend.close()


def test_vllm_listens_only_on_a_socket_in_a_folder_of_its_own_and_keeps_its_key(tmp_path: Path) -> None:
    backend = served_vllm(tmp_path / "requests.jsonl")
    try:
        url = backend.load(QWEN3_0_6B)
        answer = backend.complete(CompletionRequest(QWEN3_0_6B, HELLO, None, 8))
        [socket] = list(backend.folder.iterdir()) if backend.folder else []
        folder = socket.parent.stat()
        assert stat.S_IMODE(folder.st_mode) == 0o700 and folder.st_uid == os.getuid()
        assert stat.S_ISSOCK(socket.stat().st_mode) and url == f"http://{socket.stem}"
        with httpx.Client(transport=httpx.HTTPTransport(uds=str(socket))) as stranger:
            refused = stranger.post(f"{url}/v1/chat/completions", json={"messages": HELLO})
    finally:
        backend.close()
    assert answer.text == "base:hello" and refused.status_code == 401
    assert not socket.parent.exists()


def test_a_vllm_server_that_dies_starts_again_on_the_same_socket(tmp_path: Path) -> None:
    backend = served_vllm(tmp_path / "requests.jsonl")
    try:
        backend.load(QWEN3_0_6B)
        [(_, supervisor)] = backend.servers.values()
        assert supervisor.process is not None
        supervisor.process.kill()
        supervisor.process.wait()
        deadline = time.monotonic() + 30
        while supervisor.restarts == 0 and time.monotonic() < deadline:
            time.sleep(0.1)
        backend.wait_healthy(backend.servers[QWEN3_0_6B.key][0])
        again = backend.complete(CompletionRequest(QWEN3_0_6B, HELLO, None, 8))
    finally:
        backend.close()
    assert supervisor.restarts == 1 and again.text == "base:hello"


def test_sglang_reads_its_key_from_a_private_file_and_its_admin_key_from_its_environment() -> None:
    backend = SglangBackend(no_files, command=fake_command)
    command = backend.launched(QWEN3_0_6B, 18692)
    assert backend.key not in " ".join(command) and backend.admin_key not in " ".join(command)
    assert command[-2] == "--config"
    path = Path(command[-1])
    assert path.suffix == ".yaml" and yaml.safe_load(path.read_text()) == {"api-key": backend.key}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert backend.environment()["SGLANG_ADMIN_API_KEY"] == backend.admin_key
    sent = backend.http.build_request("POST", "http://127.0.0.1:18692/generate")
    assert sent.headers["authorization"] == f"Bearer {backend.key}"
    assert backend.admin_headers() == {"Authorization": f"Bearer {backend.admin_key}"}
    backend.close()
    assert not path.parent.exists()


def test_closing_a_server_backend_closes_its_http_client() -> None:
    backend = VllmBackend(no_files, command=fake_vllm)
    backend.close()
    assert backend.http.is_closed
