import json
import stat
from pathlib import Path

from minibrain.base_models import QWEN3_0_6B
from minibrain.serve.sglang_backend import SglangBackend
from minibrain.serve.vllm_backend import VllmBackend


def fake_command(_spec: object, port: int) -> list[str]:
    return ["python", "-m", "engine.server", "--host", "127.0.0.1", "--port", str(port)]


def no_files(_artifact: dict[str, object]) -> Path:
    return Path("/nonexistent")


def test_vllm_gets_a_random_key_through_its_environment_and_every_call_carries_it() -> None:
    backend = VllmBackend(no_files, command=fake_command)
    other = VllmBackend(no_files, command=fake_command)
    environment = backend.environment()
    assert environment["VLLM_API_KEY"] == backend.key and len(backend.key) >= 40 and backend.key != other.key
    assert environment["VLLM_SERVER_DEV_MODE"] == "0"
    command = backend.launched(QWEN3_0_6B, 18691)
    assert backend.key not in " ".join(command) and "--api-key" not in command
    for path in ("/health", "/v1/chat/completions", backend.load_path(), backend.unload_path()):
        sent = backend.http.build_request("POST", f"http://127.0.0.1:18691{path}")
        assert sent.headers["authorization"] == f"Bearer {backend.key}"
    assert backend.load_path() == "/v1/load_lora_adapter" and backend.unload_path() == "/v1/unload_lora_adapter"


def test_sglang_reads_its_key_from_a_private_file_and_its_admin_key_from_its_environment() -> None:
    backend = SglangBackend(no_files, command=fake_command)
    command = backend.launched(QWEN3_0_6B, 18692)
    assert backend.key not in " ".join(command) and backend.admin_key not in " ".join(command)
    assert command[-2] == "--config"
    path = Path(command[-1])
    assert json.loads(path.read_text()) == {"api-key": backend.key}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert backend.environment()["SGLANG_ADMIN_API_KEY"] == backend.admin_key
    sent = backend.http.build_request("POST", "http://127.0.0.1:18692/generate")
    assert sent.headers["authorization"] == f"Bearer {backend.key}"
    assert backend.admin_headers() == {"Authorization": f"Bearer {backend.admin_key}"}
    backend.close()
    assert not path.parent.exists()
