import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from minibrain.base_models import BaseModelSpec
from minibrain.child_env import only_runtime
from minibrain.models.gpus import FRACTION_ENV, memory_flags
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
from minibrain.serve.openai_server import (
    MAX_LORA_RANK,
    MAX_LORAS_PER_BATCH,
    STARTUP_SECONDS,
    Command,
    OpenAIServerBackend,
)
from minibrain.serve.select import require_version, vllm_python
from minibrain.serve.weights import local_dir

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


def launch_command(spec: BaseModelSpec, port: int) -> list[str]:
    return [
        vllm_python() or sys.executable,
        "-m",
        "vllm.entrypoints.openai.api_server",
        "--model",
        str(local_dir(spec)),
        "--served-model-name",
        spec.key,
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--enable-lora",
        "--max-lora-rank",
        str(MAX_LORA_RANK),
        "--max-loras",
        str(MAX_LORAS_PER_BATCH),
        *memory_flags("--gpu-memory-utilization", FRACTION_ENV),
        *parser_flags(spec),
    ]


def started_command(spec: BaseModelSpec, port: int) -> list[str]:
    command = launch_command(spec, port)
    require_version(command[0], "vllm")
    return command


class VllmBackend(OpenAIServerBackend):
    engine = "vLLM"
    device = "vllm"

    def __init__(
        self,
        materialize: Callable[[dict[str, Any]], Path],
        command: Command = started_command,
        startup_seconds: float = STARTUP_SECONDS,
    ) -> None:
        super().__init__(materialize, command, startup_seconds)

    def environment(self) -> dict[str, str]:
        given = {"VLLM_ALLOW_RUNTIME_LORA_UPDATING": "True", "VLLM_SERVER_DEV_MODE": "0", "VLLM_API_KEY": self.key}
        return only_runtime(given)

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
