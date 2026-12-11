import threading
import time
from collections.abc import Generator, Iterator
from pathlib import Path
from typing import Any, cast

import anyio
import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.gateway import capacity
from minibrain.gateway.capacity import Generations, GenerationStream
from minibrain.ml.completion import Completion
from minibrain.serve import backend as backend_module
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError, TransformersBackend

SCOPE = {"type": "http", "asgi": {"spec_version": "2.4"}, "method": "POST", "path": "/v1/chat/completions"}


class Tokenizer:
    bos_token = ""


class Runtime:
    tokenizer = Tokenizer()
    device = "cpu"

    def __init__(self, pieces: int) -> None:
        self.pieces = pieces
        self.made = 0
        self.adapters: list[str] = []

    def stream(self, _prompt: str, *_args: Any) -> Iterator[Any]:
        for _ in range(self.pieces):
            self.made += 1
            yield "x"
        yield Completion("x" * self.pieces, 1, self.pieces, True, 0.0)

    def generate(self, _prompts: list[str], *_args: Any) -> list[Completion]:
        return [Completion("done", 1, 1, True, 0.0)]


def engine_with(runtime: Runtime) -> TransformersBackend:
    backend = TransformersBackend(lambda _artifact: Path("."))
    backend.runtimes[QWEN3_0_6B.key] = cast(Any, runtime)
    return backend


def request() -> CompletionRequest:
    return CompletionRequest(QWEN3_0_6B, [], None, 8, prompt="go")


def finishes(backend: TransformersBackend, seconds: float = 2.0) -> bool:
    done = threading.Event()
    threading.Thread(target=lambda: (backend.complete(request()), done.set()), daemon=True).start()
    return done.wait(seconds)


def test_an_unread_stream_never_holds_an_in_process_engine_from_other_calls() -> None:
    engine = engine_with(Runtime(1_000))
    unread = cast(Generator[Any], engine.stream(request()))
    next(unread)
    assert finishes(engine)
    unread.close()


def test_a_stream_left_unread_stops_its_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backend_module, "BUFFERED_EVENTS", 50)
    runtime = Runtime(1_000_000)
    engine = engine_with(runtime)
    unread = cast(Generator[Any], engine.stream(request()))
    next(unread)
    assert finishes(engine, 10.0)
    assert runtime.made < 1_000
    with pytest.raises(EngineUnavailableError, match="not read"):
        list(unread)


def test_closing_a_stream_cancels_its_generation() -> None:
    runtime = Runtime(10_000_000)
    engine = engine_with(runtime)
    reading = cast(Generator[Any], engine.stream(request()))
    next(reading)
    reading.close()
    assert finishes(engine, 10.0)
    assert runtime.made < 10_000_000


def slow_chunks(made: list[str], delay: float) -> Iterator[str]:
    while True:
        made.append("chunk")
        time.sleep(delay)
        yield "data: {}\n\n"


def run_stream(generations: Generations, chunks: Iterator[str], send: Any) -> bool:
    async def receive() -> dict[str, Any]:
        await anyio.sleep_forever()
        return {}

    async def streamed() -> bool:
        slot = generations.admit()
        stream = GenerationStream(generations, slot, cast(Generator[str], chunks))
        await stream(cast(Any, SCOPE), receive, send)
        generations.release(generations.admit())
        return generations.in_use == 0

    return anyio.run(streamed)


def test_a_client_that_stops_reading_frees_its_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(capacity, "WRITE_STALL_SECONDS", 0.3)
    generations = Generations(1)
    sent: list[dict[str, Any]] = []

    async def stalls(message: dict[str, Any]) -> None:
        sent.append(message)
        if len(sent) > 2:
            await anyio.sleep_forever()

    made: list[str] = []
    started = time.monotonic()
    assert run_stream(generations, slow_chunks(made, 0.0), stalls)
    assert time.monotonic() - started < 5


def test_an_answer_running_past_the_policy_ends_and_frees_its_slot() -> None:
    generations = Generations(1, stream_minutes=lambda: 0.01)
    sent: list[dict[str, Any]] = []

    async def reads(message: dict[str, Any]) -> None:
        sent.append(message)

    made: list[str] = []
    started = time.monotonic()
    assert run_stream(generations, slow_chunks(made, 0.05), reads)
    assert time.monotonic() - started < 5
    bodies = b"".join(message.get("body", b"") for message in sent)
    assert b"answer_too_long" in bodies and bodies.endswith(b"data: [DONE]\n\n")
    assert sent[-1] == {"type": "http.response.body", "body": b"", "more_body": False}
