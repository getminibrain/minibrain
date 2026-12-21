import threading
from collections import OrderedDict
from collections.abc import Callable, Generator, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from queue import Queue
from typing import TYPE_CHECKING, Any, Protocol

from minibrain.base_models import BaseModelSpec
from minibrain.ml.completion import Completion, Piece
from minibrain.serve.dialects import (
    Reader,
    ToolUse,
    prefill,
    read_all,
    reader_for,
    reasoning_kwargs,
    template_messages,
    think_mode,
)
from minibrain.serve.rendering import Renderer, TemplateTools, chat_text
from minibrain.serve.sampling import Sampling
from minibrain.serve.structured import Constraint

if TYPE_CHECKING:
    from minibrain.ml.runtime import Runtime

Message = dict[str, Any]
MAX_ADAPTERS = 32


NO_ENGINE = "no engine can answer right now"


UNFINISHED = "the engine ended its answer before it finished"


class EngineUnavailableError(Exception):
    def __init__(self, message: str, retry_after: int | None = None, public: str | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after
        self.public = public or NO_ENGINE


class ModelLoadError(EngineUnavailableError):
    def __init__(self, message: str, public: str, code: str, retry_after: int | None = None) -> None:
        super().__init__(message, retry_after, public)
        self.code = code


class EngineStoppingError(EngineUnavailableError):
    pass


class ServerStartError(EngineUnavailableError):
    def __init__(self, message: str, reason: str) -> None:
        super().__init__(message)
        self.reason = reason


class AdapterNotSupportedError(Exception):
    pass


class OutputFormatError(Exception):
    pass


@dataclass(frozen=True)
class AdapterRef:
    name: str
    artifact: dict[str, Any]
    base_hash: str | None = None


@dataclass(frozen=True)
class CompletionRequest:
    base: BaseModelSpec
    messages: list[Message]
    adapter: AdapterRef | None
    max_tokens: int | None
    constraint: Constraint | None = None
    route: str | None = None
    sampling: Sampling = field(default_factory=Sampling)
    tools: ToolUse = field(default_factory=ToolUse)
    reasoning: str | None = None
    template_extra: dict[str, Any] = field(default_factory=dict)
    prompt: str | None = None
    pool: str | None = None

    @property
    def raw(self) -> bool:
        return self.prompt is not None

    def decoding_choices(self) -> tuple[str, ...]:
        return self.constraint.options() if self.constraint else ()

    def template_messages(self) -> list[Message]:
        return template_messages(self.messages)

    def template_tools(self) -> TemplateTools:
        return [*self.tools.tools] if self.tools.active else None

    def think(self) -> str | None:
        if self.decoding_choices():
            return None
        return think_mode(self.base.reasoning, self.template_kwargs())

    def prefill(self) -> str:
        return prefill(self.base.tools, self.tools, self.think())

    def template_kwargs(self) -> dict[str, Any]:
        found = self.base.template_kwargs | reasoning_kwargs(self.base.reasoning, self.reasoning, self.base.efforts)
        return found | self.template_extra

    def reader(self) -> Reader:
        if self.raw:
            return reader_for(None, ToolUse())
        return reader_for(self.base.tools, self.tools, self.think())


Event = Piece | Completion


def close_events(events: Iterator[Event]) -> None:
    if isinstance(events, Generator):
        events.close()


def chat_prompt(renderer: Renderer, request: CompletionRequest) -> str:
    messages, tools, kwargs = request.template_messages(), request.template_tools(), request.template_kwargs()
    return chat_text(renderer, messages, True, kwargs, tools) + request.prefill()


def with_bos(bos: object, prompt: str) -> str:
    return bos + prompt if isinstance(bos, str) and bos and not prompt.startswith(bos) else prompt


Raw = Iterator[str | Completion]


def answered(raw: Completion, piece: Piece) -> Completion:
    thought = piece.reasoning.strip() or None
    return replace(raw, text=piece.content, tool_calls=piece.tool_calls, reasoning=thought)


def parsed(request: CompletionRequest, raw: Completion) -> Completion:
    return answered(raw, read_all(request.reader(), request.prefill() + raw.text))


def streamed(request: CompletionRequest, raw: Raw) -> Iterator[Event]:
    reader = request.reader()
    total = reader.feed(request.prefill())
    final: Completion | None = None
    for item in raw:
        if isinstance(item, Completion):
            final = item
            continue
        piece = reader.feed(item)
        total += piece
        if piece:
            yield piece
    rest = reader.finish()
    total += rest
    if rest:
        yield rest
    if final is None:
        raise EngineUnavailableError("the engine stopped before it finished the answer")
    yield answered(final, total)


BUFFERED_EVENTS = 100_000
UNREAD = "the answer was not read: more than 100,000 pieces waited, so the engine stopped generating it"
Item = Event | BaseException | None


def produced(
    lock: threading.Lock, produce: Callable[[], Iterator[Event]], pending: Queue[Item], stop: threading.Event
) -> None:
    events: Iterator[Event] | None = None
    try:
        with lock:
            events = produce()
            for event in events:
                if stop.is_set():
                    return
                if pending.qsize() >= BUFFERED_EVENTS:
                    raise EngineUnavailableError(UNREAD)
                pending.put(event)
    except BaseException as error:
        pending.put(error)
    finally:
        close = getattr(events, "close", None)
        if close is not None:
            close()
        pending.put(None)


def apart(lock: threading.Lock, produce: Callable[[], Iterator[Event]]) -> Iterator[Event]:
    pending: Queue[Item] = Queue()
    stop = threading.Event()
    threading.Thread(target=produced, args=(lock, produce, pending, stop), daemon=True).start()
    try:
        while (item := pending.get()) is not None:
            if isinstance(item, BaseException):
                raise item
            yield item
    finally:
        stop.set()


class ServingBackend(Protocol):
    def complete(self, request: CompletionRequest) -> Completion: ...

    def status(self) -> list[dict[str, Any]]: ...


class EngineRuntime(ServingBackend, Protocol):
    def load(self, spec: BaseModelSpec) -> Any: ...


class TransformersBackend:
    def __init__(self, materialize: Callable[[dict[str, Any]], Path], max_adapters: int = MAX_ADAPTERS) -> None:
        self.materialize = materialize
        self.max_adapters = max_adapters
        self.runtimes: dict[str, Runtime] = {}
        self.recent: OrderedDict[tuple[str, str], None] = OrderedDict()
        self.lock = threading.Lock()

    def load(self, spec: BaseModelSpec) -> None:
        self.runtime(spec)

    def runtime(self, spec: BaseModelSpec) -> "Runtime":
        from minibrain.ml.runtime import Runtime

        if spec.key not in self.runtimes:
            self.runtimes[spec.key] = Runtime(spec)
        return self.runtimes[spec.key]

    def use_adapter(self, runtime: "Runtime", adapter: AdapterRef) -> None:
        runtime.ensure_adapter(adapter.name, self.materialize(adapter.artifact))
        slot = (runtime.spec.key, adapter.name)
        self.recent[slot] = None
        self.recent.move_to_end(slot)
        while len(self.recent) > self.max_adapters:
            (key, name), _ = self.recent.popitem(last=False)
            self.runtimes[key].drop_adapter(name)

    def unload_adapter(self, name: str) -> None:
        with self.lock:
            for key, runtime in self.runtimes.items():
                runtime.drop_adapter(name)
                self.recent.pop((key, name), None)

    def prompt(self, runtime: "Runtime", request: CompletionRequest) -> str:
        if request.adapter is not None:
            self.use_adapter(runtime, request.adapter)
        if request.prompt is not None:
            return with_bos(runtime.tokenizer.bos_token, request.prompt)
        return chat_prompt(runtime.tokenizer, request)

    def complete(self, request: CompletionRequest) -> Completion:
        with self.lock:
            runtime = self.runtime(request.base)
            prompt = self.prompt(runtime, request)
            adapter = request.adapter.name if request.adapter else None
            choices = request.decoding_choices()
            raw = runtime.generate([prompt], adapter, request.max_tokens, choices, request.sampling)[0]
            return parsed(request, raw)

    def stream(self, request: CompletionRequest) -> Iterator[Event]:
        return apart(self.lock, lambda: self.generated(request))

    def generated(self, request: CompletionRequest) -> Iterator[Event]:
        runtime = self.runtime(request.base)
        prompt = self.prompt(runtime, request)
        adapter = request.adapter.name if request.adapter else None
        choices = request.decoding_choices()
        raw = runtime.stream(prompt, adapter, request.max_tokens, choices, request.sampling)
        yield from streamed(request, raw)

    def status(self) -> list[dict[str, Any]]:
        return [
            {"base_model": key, "device": runtime.device, "adapters": sorted(runtime.adapters)}
            for key, runtime in self.runtimes.items()
        ]
