import json
import logging
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from minibrain.base_models import BaseModelSpec, tokenizer_folder
from minibrain.child_env import only_runtime
from minibrain.ml.completion import Completion, Piece, ToolCall
from minibrain.models.hardware import visible_list
from minibrain.serve.backend import (
    CompletionRequest,
    EngineStoppingError,
    EngineUnavailableError,
    Event,
    OutputFormatError,
    ServerStartError,
)
from minibrain.serve.controls import Controls, folder_controls
from minibrain.serve.dialects import EFFORT, EFFORTS
from minibrain.serve.engine_output import CRASHED, KILLED, Capture, cause_line, exit_text, killed, last_error
from minibrain.serve.gpu_turns import GpuTurns
from minibrain.serve.sampling import UnsupportedParameterError
from minibrain.serve.weights import local_dir
from minibrain.supervise import Supervisor, tell

STARTUP_SECONDS = 900.0
START_EXITS = 2
SERVER_TAIL_LINES = 200
WARM_UP_SECONDS = 600.0
WARM_UP_MESSAGES = [{"role": "user", "content": "Hello"}]

type Command[L] = Callable[[BaseModelSpec, L], list[str]]

log = logging.getLogger("minibrain.engine")


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


TOO_LONG = re.compile(r"context length|maximum model length|max_model_len|maximum context|longer than the model", re.I)


def too_long_text(engine: str, message: str) -> str:
    return (
        f"the request is longer than the longest request this deployment takes; shorten it, lower max_tokens or "
        f"raise its Longest request ({engine}: {message})"
    )


def error_message(response: httpx.Response) -> str:
    try:
        found = response.json()
    except ValueError:
        return response.text
    if not isinstance(found, dict):
        return str(found)
    nested = found.get("error")
    if isinstance(nested, dict) and nested.get("message"):
        return str(nested["message"])
    return str(found.get("message") or found.get("detail") or found)


def tool_fields(request: CompletionRequest, controls: Controls) -> dict[str, Any]:
    use = request.tools
    if not use.active:
        return {}
    tools = controls.value(list(use.tools))
    return {"tools": tools, "tool_choice": use.choice or use.mode, "parallel_tool_calls": use.parallel}


def server_controls(spec: BaseModelSpec) -> Controls:
    return Controls() if spec.path is None else folder_controls(tokenizer_folder(local_dir(spec)))


def error_text(error: Any) -> str:
    return str(error.get("message") or error) if isinstance(error, dict) else str(error)


@dataclass
class PartialCalls:
    parts: dict[int, dict[str, str]] = field(default_factory=dict)

    def add(self, deltas: Any) -> None:
        for delta in deltas:
            found = self.parts.setdefault(int(delta.get("index", 0)), {"id": "", "name": "", "arguments": ""})
            function = delta.get("function") or {}
            found["id"] = delta.get("id") or found["id"]
            found["name"] = function.get("name") or found["name"]
            found["arguments"] += function.get("arguments") or ""

    def done(self) -> tuple[ToolCall, ...]:
        return tuple(
            tool_call_of({"id": part["id"], "function": {"name": part["name"], "arguments": part["arguments"]}})
            for _, part in sorted(self.parts.items())
        )


def tool_call_of(call: dict[str, Any]) -> ToolCall:
    function = call.get("function") or {}
    arguments = function.get("arguments")
    text = arguments if isinstance(arguments, str) else json.dumps(arguments or {})
    name = str(function.get("name") or "")
    return ToolCall(name, text, str(call["id"])) if call.get("id") else ToolCall(name, text)


def tool_calls_of(message: dict[str, Any]) -> tuple[ToolCall, ...]:
    return tuple(tool_call_of(call) for call in message.get("tool_calls") or ())


def sampling_fields(request: CompletionRequest) -> dict[str, Any]:
    given = request.sampling.given()
    stops = [*request.base.stop_tokens, *request.sampling.stop]
    return {key: value for key, value in given.items() if key != "stop"} | {"stop": stops}


def endpoint(url: str, request: CompletionRequest) -> str:
    return f"{url}/v1/completions" if request.raw else f"{url}/v1/chat/completions"


LOOPBACK_ENV = {"NCCL_SOCKET_IFNAME": "lo", "GLOO_SOCKET_IFNAME": "lo"}


def with_interpreter_tools(environment: dict[str, str], interpreter: str) -> dict[str, str]:
    folder = str(Path(interpreter).parent)
    path = environment.get("PATH", "")
    return environment | {"PATH": f"{folder}{os.pathsep}{path}" if path else folder}


@dataclass(frozen=True)
class ServerExit:
    code: int
    tail: list[str]

    @property
    def reason(self) -> str:
        found = cause_line(self.tail)
        return found[0] if found is not None else KILLED if killed(self.code) else CRASHED

    def text(self, engine: str) -> str:
        found = cause_line(self.tail)
        detail = found[1] if found is not None else last_error(self.tail)
        said = f"{engine} {exit_text(self.code)} before it became healthy"
        return f"{said}: {detail}" if detail else said


class ServerRun:
    def __init__(self, exits: "ServerExits") -> None:
        self.exits = exits
        self.arguments: list[str] = []
        self.capture: Capture | None = None

    def attach(self, process: subprocess.Popen[bytes]) -> None:
        if process.stdout is not None:
            self.capture = Capture(process.stdout, None, getattr(sys.stderr, "buffer", None), SERVER_TAIL_LINES)

    def ended(self, code: int, stopping: bool) -> None:
        if not stopping:
            self.exits.add(ServerExit(code, self.capture.lines() if self.capture is not None else []))


class ServerExits:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.found: list[ServerExit] = []

    def __call__(self) -> ServerRun:
        return ServerRun(self)

    def add(self, found: ServerExit) -> None:
        with self.lock:
            self.found.append(found)

    def failed(self) -> ServerExit | None:
        with self.lock:
            return self.found[-1] if len(self.found) >= START_EXITS else None


class OpenAIServerBackend[L]:
    engine = ""
    device = ""

    def __init__(
        self,
        materialize: Callable[[dict[str, Any]], Path],
        command: Command[L],
        startup_seconds: float = STARTUP_SECONDS,
        turns: GpuTurns | None = None,
    ) -> None:
        self.materialize = materialize
        self.command = command
        self.startup_seconds = startup_seconds
        self.turns = turns or GpuTurns()
        self.servers: dict[str, tuple[str, Supervisor]] = {}
        self.adapters: dict[str, set[str]] = {}
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.key = secrets.token_urlsafe(32)
        self.http = httpx.Client(
            timeout=httpx.Timeout(300.0, connect=5.0),
            headers=bearer(self.key),
            transport=self.transport(),
            trust_env=False,
        )

    def environment(self) -> dict[str, str]:
        return only_runtime({})

    def transport(self) -> httpx.BaseTransport | None:
        return None

    def listen(self, spec: BaseModelSpec) -> tuple[L, str]:
        raise NotImplementedError

    def prepare(self, where: L) -> None:
        return None

    def wait_healthy(self, url: str, exits: ServerExits | None = None) -> None:
        deadline = time.monotonic() + self.startup_seconds
        while time.monotonic() < deadline:
            if self.closed.is_set():
                raise EngineStoppingError(f"{self.engine} stopped before it became healthy at {url}")
            failed = exits.failed() if exits is not None else None
            if failed is not None:
                raise ServerStartError(failed.text(self.engine), failed.reason)
            try:
                if self.http.get(f"{url}/health").status_code == 200:
                    return
            except httpx.TransportError:
                pass
            self.closed.wait(0.5)
        raise EngineUnavailableError(f"{self.engine} did not become healthy at {url}")

    def warm_up(self, spec: BaseModelSpec, url: str) -> None:
        body = {"model": spec.key, "messages": WARM_UP_MESSAGES, "max_tokens": 1}
        started = time.monotonic()
        try:
            response = self.http.post(f"{url}/v1/chat/completions", json=body, timeout=WARM_UP_SECONDS)
        except httpx.HTTPError as error:
            log.warning("%s warm-up call for %s failed: %s", self.engine, spec.key, error)
            return
        seconds = time.monotonic() - started
        if response.status_code != 200:
            log.warning("%s warm-up call for %s answered %d", self.engine, spec.key, response.status_code)
            return
        tell(f"{self.engine} answered its first call for {spec.key} in {seconds:.1f} s")

    def running(self, spec: BaseModelSpec) -> str | None:
        with self.lock:
            if self.closed.is_set():
                raise EngineStoppingError(f"{self.engine} is stopping, so it does not start {spec.key}")
            found = self.servers.get(spec.key)
            return found[0] if found is not None else None

    def load(self, spec: BaseModelSpec) -> str:
        found = self.running(spec)
        if found is not None:
            return found
        with self.turns.taken(visible_list(os.environ), self.closed, f"{self.engine} for {spec.key}"):
            return self.start(spec)

    def start(self, spec: BaseModelSpec) -> str:
        exits = ServerExits()
        with self.lock:
            if self.closed.is_set():
                raise EngineStoppingError(f"{self.engine} is stopping, so it does not start {spec.key}")
            found = self.servers.get(spec.key)
            if found is not None:
                return found[0]
            where, url = self.listen(spec)
            command = self.launched(spec, where)
            environment = with_interpreter_tools(self.server_environment(where), command[0])
            supervisor = Supervisor(
                f"{self.device} {spec.key}", command, environment, runs=exits, prepare=partial(self.prepare, where)
            )
            supervisor.start()
            self.servers[spec.key] = (url, supervisor)
            self.adapters[spec.key] = set()
        try:
            self.wait_healthy(url, exits)
            self.warm_up(spec, url)
        except BaseException:
            self.stop_server(spec.key, supervisor)
            raise
        return url

    def server_environment(self, where: L) -> dict[str, str]:
        return self.environment() | LOOPBACK_ENV

    def stop_server(self, key: str, supervisor: Supervisor) -> None:
        with self.lock:
            if self.servers.get(key, (None, None))[1] is supervisor:
                del self.servers[key]
                self.adapters.pop(key, None)
        supervisor.shutdown()

    def launched(self, spec: BaseModelSpec, where: L) -> list[str]:
        return self.command(spec, where)

    def admin_headers(self) -> dict[str, str]:
        return {}

    def load_path(self) -> str:
        return "/load_lora_adapter"

    def unload_path(self) -> str:
        return "/unload_lora_adapter"

    def ensure_adapter(self, spec: BaseModelSpec, url: str, name: str, artifact: dict[str, Any]) -> None:
        with self.lock:
            if name in self.adapters[spec.key]:
                return
            body = {"lora_name": name, "lora_path": str(self.materialize(artifact))}
            self.http.post(f"{url}{self.load_path()}", json=body, headers=self.admin_headers()).raise_for_status()
            self.adapters[spec.key].add(name)

    def unload_adapter(self, name: str) -> None:
        with self.lock:
            for key, (url, _) in self.servers.items():
                if name in self.adapters.get(key, set()):
                    unload = f"{url}{self.unload_path()}"
                    self.http.post(unload, json={"lora_name": name}, headers=self.admin_headers()).raise_for_status()
                    self.adapters[key].discard(name)

    def constraint_fields(self, request: CompletionRequest) -> dict[str, Any]:
        raise NotImplementedError

    def adapter_fields(self, request: CompletionRequest) -> dict[str, Any]:
        raise NotImplementedError

    def body(self, request: CompletionRequest) -> dict[str, Any]:
        spec = request.base
        found: dict[str, Any] = {"model": spec.key}
        if request.max_tokens is not None:
            found["max_tokens"] = request.max_tokens
        if request.prompt is not None:
            return found | {"prompt": request.prompt} | sampling_fields(request) | self.constraint_fields(request)
        controls = server_controls(spec)
        found |= {"messages": controls.value(request.messages), "chat_template_kwargs": request.template_kwargs()}
        if spec.reasoning == EFFORT and request.reasoning in EFFORTS:
            found["reasoning_effort"] = request.reasoning
        return found | sampling_fields(request) | tool_fields(request, controls) | self.constraint_fields(request)

    def refused(self, request: CompletionRequest, response: httpx.Response) -> None:
        if response.status_code != 400:
            return
        message = error_message(response)
        if TOO_LONG.search(message):
            raise UnsupportedParameterError("messages", too_long_text(self.engine, message))
        if request.constraint is not None:
            raise OutputFormatError(f"{self.engine} refused it ({message})")
        for name in request.sampling.names():
            if name in message:
                raise UnsupportedParameterError(name, f"the {self.engine} engine refused {name} ({message})")

    def prepared(self, request: CompletionRequest) -> tuple[str, dict[str, Any]]:
        url = self.load(request.base)
        body = self.body(request)
        if request.adapter is not None:
            self.ensure_adapter(request.base, url, request.adapter.name, request.adapter.artifact)
            body |= self.adapter_fields(request)
        return url, body

    def stream(self, request: CompletionRequest) -> Iterator[Event]:
        url, body = self.prepared(request)
        body |= {"stream": True, "stream_options": {"include_usage": True}}
        started = time.perf_counter()
        with self.http.stream("POST", endpoint(url, request), json=body) as response:
            if response.status_code != 200:
                response.read()
                self.refused(request, response)
                response.raise_for_status()
            yield from self.events(request, response.iter_lines(), started)

    def events(self, request: CompletionRequest, lines: Iterator[str], started: float) -> Iterator[Event]:
        total, calls = Piece(), PartialCalls()
        usage: dict[str, Any] = {}
        finish: str | None = None
        done = False
        for line in lines:
            data = line.removeprefix("data:").strip()
            done = done or data == "[DONE]"
            if not line.startswith("data:") or not data or data == "[DONE]":
                continue
            chunk = json.loads(data)
            if chunk.get("error"):
                raise EngineUnavailableError(f"{self.engine} failed while answering: {error_text(chunk['error'])}")
            usage = chunk.get("usage") or usage
            for choice in chunk.get("choices") or ():
                finish = choice.get("finish_reason") or finish
                delta = choice.get("delta") or {"content": choice.get("text")}
                calls.add(delta.get("tool_calls") or ())
                thought = delta.get("reasoning_content") or delta.get("reasoning") or ""
                piece = Piece(content=delta.get("content") or "", reasoning=thought)
                total += piece
                if piece:
                    yield piece
        if finish is None and not done:
            raise EngineUnavailableError(f"{self.engine} ended its answer before it finished")
        found = calls.done() if request.tools.active else ()
        if found:
            yield Piece(tool_calls=found)
        yield Completion(
            text=total.content,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            stopped=finish != "length",
            seconds=time.perf_counter() - started,
            tool_calls=found,
            reasoning=total.reasoning or None,
        )

    def complete(self, request: CompletionRequest) -> Completion:
        url, body = self.prepared(request)
        started = time.perf_counter()
        response = self.http.post(endpoint(url, request), json=body)
        self.refused(request, response)
        response.raise_for_status()
        result = response.json()
        choice = result["choices"][0]
        usage = result.get("usage") or {}
        message = choice.get("message") or {"content": choice.get("text")}
        return Completion(
            text=str(message.get("content") or ""),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            stopped=choice.get("finish_reason") != "length",
            seconds=time.perf_counter() - started,
            tool_calls=tool_calls_of(message) if request.tools.active else (),
            reasoning=message.get("reasoning_content") or message.get("reasoning") or None,
        )

    def status(self) -> list[dict[str, Any]]:
        return [
            {"base_model": key, "device": self.device, "adapters": sorted(self.adapters.get(key, set()))}
            for key in self.servers
        ]

    def close(self) -> None:
        with self.lock:
            self.closed.set()
            running = [supervisor for _, supervisor in self.servers.values()]
        for supervisor in running:
            supervisor.shutdown()
        self.http.close()
