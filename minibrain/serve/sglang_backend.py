import json
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from minibrain.base_models import BaseModelSpec
from minibrain.child_env import only_runtime
from minibrain.models.gpus import CONTEXT_ENV, COUNT_ENV, MAX_LORA_RANK, MAX_LORAS_PER_BATCH, memory_flags
from minibrain.serve.backend import CompletionRequest
from minibrain.serve.dialects import (
    ALWAYS,
    EFFORT,
    GLM,
    HARMONY,
    HERMES,
    LLAMA3,
    MISTRAL,
    QWEN_XML,
    TOGGLE,
    TOGGLE_OPEN,
)
from minibrain.serve.gpu_memory import static_flags
from minibrain.serve.gpu_turns import GpuTurns
from minibrain.serve.openai_server import (
    STARTUP_SECONDS,
    Command,
    OpenAIServerBackend,
)
from minibrain.serve.select import require_version, sglang_python
from minibrain.serve.structured import choice_grammar
from minibrain.serve.tls import write_private
from minibrain.serve.weights import local_dir, tokenizer_flags

KEY_FILE = "keys.yaml"
LOOPBACK = "127.0.0.1"
STORE_SCRIPT = Path(__file__).with_name("loopback_store.py")
STORE_SECONDS = 120.0
STORE_STOP_SECONDS = 10.0
TOOL_PARSERS = {
    HERMES: "qwen",
    QWEN_XML: "qwen3_coder",
    GLM: "glm47",
    LLAMA3: "llama3",
    MISTRAL: "mistral",
    HARMONY: "gpt-oss",
}
REASONING_PARSERS = {TOGGLE: "qwen3", TOGGLE_OPEN: "qwen3", ALWAYS: "deepseek-r1", EFFORT: "gpt-oss"}


def parser_flags(spec: BaseModelSpec) -> list[str]:
    tools = TOOL_PARSERS.get(spec.tools or "")
    reasoning = REASONING_PARSERS.get(spec.reasoning or "")
    found = ["--tool-call-parser", tools] if tools else []
    return found + (["--reasoning-parser", reasoning] if reasoning else [])


def launch_command(spec: BaseModelSpec, port: int) -> list[str]:
    return [
        sglang_python() or sys.executable,
        "-m",
        "sglang.launch_server",
        "--model-path",
        str(local_dir(spec)),
        "--host",
        LOOPBACK,
        "--port",
        str(port),
        "--enable-lora",
        "--max-lora-rank",
        str(MAX_LORA_RANK),
        "--lora-target-modules",
        "all",
        "--max-loras-per-batch",
        str(MAX_LORAS_PER_BATCH),
        *static_flags(local_dir(spec)),
        *memory_flags("--context-length", CONTEXT_ENV),
        *memory_flags("--tp-size", COUNT_ENV),
        *parser_flags(spec),
        *tokenizer_flags("--tokenizer-path", spec),
    ]


def started_command(spec: BaseModelSpec, port: int) -> list[str]:
    command = launch_command(spec, port)
    require_version(command[0], "sglang")
    return command


class StoreHosts:
    def __init__(self, seconds: float = STORE_SECONDS) -> None:
        self.seconds = seconds
        self.ports: dict[int, tuple[str, int]] = {}
        self.running: dict[int, subprocess.Popen[bytes]] = {}
        self.lock = threading.Lock()

    def claim(self, where: int, python: str) -> int:
        from minibrain.serve.engines import free_port

        port = free_port()
        self.ports[where] = (python, port)
        return port

    def environment(self, where: int) -> dict[str, str]:
        found = self.ports.get(where)
        if found is None:
            return {}
        return {"TORCHELASTIC_USE_AGENT_STORE": "True", "MASTER_ADDR": LOOPBACK, "MASTER_PORT": str(found[1])}

    def start(self, where: int) -> None:
        found = self.ports.get(where)
        if found is None:
            return
        self.stop(where)
        python, port = found
        command = [python, "-I", str(STORE_SCRIPT), str(port)]
        process = subprocess.Popen(command, env=only_runtime({}), stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
        with self.lock:
            self.running[where] = process
        if not first_line_is(process, b"ready", self.seconds):
            self.stop(where)
            raise RuntimeError(f"the loopback rendezvous store for SGLang did not start on {LOOPBACK}:{port}")

    def stop(self, where: int) -> None:
        with self.lock:
            process = self.running.pop(where, None)
        if process is None:
            return
        process.terminate()
        try:
            process.wait(STORE_STOP_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    def close(self) -> None:
        with self.lock:
            found = list(self.running)
        for where in found:
            self.stop(where)


def first_line_is(process: subprocess.Popen[bytes], expected: bytes, seconds: float) -> bool:
    found: list[bytes] = []
    reader = threading.Thread(target=lambda: found.append(process.stdout.readline() if process.stdout else b""))
    reader.daemon = True
    reader.start()
    reader.join(seconds)
    return bool(found) and found[0].strip() == expected


class SglangBackend(OpenAIServerBackend[int]):
    engine = "SGLang"
    device = "sglang"

    def __init__(
        self,
        materialize: Callable[[dict[str, Any]], Path],
        command: Command[int] = started_command,
        startup_seconds: float = STARTUP_SECONDS,
        stores: StoreHosts | None = None,
        turns: GpuTurns | None = None,
    ) -> None:
        super().__init__(materialize, command, startup_seconds, turns)
        self.admin_key = secrets.token_urlsafe(32)
        self.folder: Path | None = None
        self.stores = stores

    def listen(self, spec: BaseModelSpec) -> tuple[int, str]:
        from minibrain.serve.engines import free_port

        port = free_port()
        return port, f"http://{LOOPBACK}:{port}"

    def launched(self, spec: BaseModelSpec, where: int) -> list[str]:
        command = [*self.command(spec, where), "--config", str(self.key_file())]
        if self.stores is None:
            return command
        return [*command, "--dist-init-addr", f"{LOOPBACK}:{self.stores.claim(where, command[0])}"]

    def server_environment(self, where: int) -> dict[str, str]:
        found = super().server_environment(where)
        return found if self.stores is None else found | self.stores.environment(where)

    def prepare(self, where: int) -> None:
        if self.stores is not None:
            self.stores.start(where)

    def key_file(self) -> Path:
        if self.folder is None:
            self.folder = Path(tempfile.mkdtemp(prefix="minibrain-sglang-"))
        path = self.folder / KEY_FILE
        write_private(path, f"api-key: {json.dumps(self.key)}\n".encode())
        return path

    def close(self) -> None:
        super().close()
        if self.stores is not None:
            self.stores.close()
        if self.folder is not None:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None

    def environment(self) -> dict[str, str]:
        return only_runtime({"SGLANG_ADMIN_API_KEY": self.admin_key})

    def admin_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.admin_key}"}

    def constraint_fields(self, request: CompletionRequest) -> dict[str, Any]:
        constraint = request.constraint
        if constraint is None:
            return {}
        if constraint.choices:
            return {"ebnf": choice_grammar(constraint.choices)}
        json_schema = {"name": "response", "schema": constraint.json_schema, "strict": True}
        return {"response_format": {"type": "json_schema", "json_schema": json_schema}}

    def adapter_fields(self, request: CompletionRequest) -> dict[str, Any]:
        return {"lora_path": request.adapter.name} if request.adapter else {}

    def body(self, request: CompletionRequest) -> dict[str, Any]:
        found = super().body(request)
        return found | ({"separate_reasoning": True} if request.base.reasoning and not request.raw else {})
