import itertools
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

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
from minibrain.serve.gpu_memory import utilization_flags
from minibrain.serve.gpu_turns import GpuTurns
from minibrain.serve.openai_server import (
    STARTUP_SECONDS,
    Command,
    OpenAIServerBackend,
)
from minibrain.serve.select import require_version, vllm_python
from minibrain.serve.weights import local_dir, tokenizer_flags

LOOPBACK_HOSTS = {"VLLM_HOST_IP": "127.0.0.1", "VLLM_LOOPBACK_IP": "127.0.0.1"}
TOOL_PARSERS = {
    HERMES: "hermes",
    QWEN_XML: "qwen3_coder",
    GLM: "glm47",
    LLAMA3: "llama3_json",
    MISTRAL: "mistral",
    HARMONY: "openai",
}
REASONING_PARSERS = {TOGGLE: "qwen3", TOGGLE_OPEN: "qwen3", ALWAYS: "deepseek_r1", EFFORT: "openai_gptoss"}


def parser_flags(spec: BaseModelSpec) -> list[str]:
    tools = TOOL_PARSERS.get(spec.tools or "")
    reasoning = REASONING_PARSERS.get(spec.reasoning or "")
    found = ["--enable-auto-tool-choice", "--tool-call-parser", tools] if tools else []
    return found + (["--reasoning-parser", reasoning] if reasoning else [])


class EngineSockets(httpx.BaseTransport):
    def __init__(self) -> None:
        self.found: dict[str, httpx.HTTPTransport] = {}

    def add(self, host: str, path: Path) -> None:
        self.found[host] = httpx.HTTPTransport(uds=str(path))

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        found = self.found.get(request.url.host)
        if found is None:
            raise httpx.ConnectError(f"no vLLM server answers as {request.url.host}", request=request)
        return found.handle_request(request)

    def close(self) -> None:
        for found in self.found.values():
            found.close()


def launch_command(spec: BaseModelSpec, socket: Path) -> list[str]:
    return [
        vllm_python() or sys.executable,
        "-m",
        "vllm.entrypoints.openai.api_server",
        "--model",
        str(local_dir(spec)),
        "--served-model-name",
        spec.key,
        "--uds",
        str(socket),
        "--enable-lora",
        "--max-lora-rank",
        str(MAX_LORA_RANK),
        "--max-loras",
        str(MAX_LORAS_PER_BATCH),
        *utilization_flags(),
        *memory_flags("--max-model-len", CONTEXT_ENV),
        *memory_flags("--tensor-parallel-size", COUNT_ENV),
        *parser_flags(spec),
        *tokenizer_flags("--tokenizer", spec),
    ]


def started_command(spec: BaseModelSpec, socket: Path) -> list[str]:
    command = launch_command(spec, socket)
    require_version(command[0], "vllm")
    return command


class VllmBackend(OpenAIServerBackend[Path]):
    engine = "vLLM"
    device = "vllm"

    def __init__(
        self,
        materialize: Callable[[dict[str, Any]], Path],
        command: Command[Path] = started_command,
        startup_seconds: float = STARTUP_SECONDS,
        turns: GpuTurns | None = None,
    ) -> None:
        self.sockets = EngineSockets()
        self.numbers = itertools.count()
        self.folder: Path | None = None
        super().__init__(materialize, command, startup_seconds, turns)

    def transport(self) -> httpx.BaseTransport:
        return self.sockets

    def listen(self, spec: BaseModelSpec) -> tuple[Path, str]:
        if self.folder is None:
            self.folder = Path(tempfile.mkdtemp(prefix="minibrain-vllm-"))
        host = f"vllm-{next(self.numbers)}"
        socket = self.folder / f"{host}.sock"
        self.sockets.add(host, socket)
        return socket, f"http://{host}"

    def prepare(self, where: Path) -> None:
        where.unlink(missing_ok=True)

    def close(self) -> None:
        super().close()
        if self.folder is not None:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None

    def environment(self) -> dict[str, str]:
        given = {"VLLM_ALLOW_RUNTIME_LORA_UPDATING": "True", "VLLM_SERVER_DEV_MODE": "0", "VLLM_API_KEY": self.key}
        return only_runtime(given | LOOPBACK_HOSTS)

    def load_path(self) -> str:
        return "/v1/load_lora_adapter"

    def unload_path(self) -> str:
        return "/v1/unload_lora_adapter"

    def constraint_fields(self, request: CompletionRequest) -> dict[str, Any]:
        constraint = request.constraint
        if constraint is None:
            return {}
        if constraint.choices:
            return {"structured_outputs": {"choice": list(constraint.choices)}}
        json_schema = {"name": "response", "schema": constraint.json_schema, "strict": True}
        return {"response_format": {"type": "json_schema", "json_schema": json_schema}}

    def adapter_fields(self, request: CompletionRequest) -> dict[str, Any]:
        return {"model": request.adapter.name} if request.adapter else {}
