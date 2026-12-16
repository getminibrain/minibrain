import json
import logging
from collections.abc import AsyncIterator, Callable, Generator
from contextvars import ContextVar
from functools import partial
from typing import Any

import anyio
from anyio import to_thread
from fastapi.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from minibrain.gateway.errors import OpenAIError
from minibrain.serve.engines import START_WAIT

BUSY_RETRY_SECONDS = 5
WRITE_STALL_SECONDS = 60.0
DEFAULT_STREAM_MINUTES = 60.0
TOO_LONG = "the answer ran longer than {minutes:g} minutes, the longest a call may run on this gateway, so it ended"
START_WAIT_SECONDS = 5.0
PLAYGROUND_CONCURRENCY = 8
EVENT_STREAM = "text/event-stream"
GATEWAY = "This gateway"
PLAYGROUND = "The Playground"

Answer = dict[str, Any] | Generator[str]
Work = Callable[[], Answer]


log = logging.getLogger("minibrain.gateway")
ENDED_FOR_TIME: ContextVar[OpenAIError | None] = ContextVar("ended_for_time", default=None)


def too_long_error(minutes: float) -> OpenAIError:
    return OpenAIError(504, TOO_LONG.format(minutes=minutes), None, "answer_too_long", "server_error")


def too_long(minutes: float) -> bytes:
    return f"data: {json.dumps(too_long_error(minutes).body())}\n\ndata: [DONE]\n\n".encode()


def ended_for_time() -> OpenAIError | None:
    return ENDED_FOR_TIME.get()


def close_chunks(chunks: Generator[str], reason: OpenAIError | None) -> None:
    token = ENDED_FOR_TIME.set(reason)
    try:
        chunks.close()
    finally:
        ENDED_FOR_TIME.reset(token)


def busy(limit: int, name: str = GATEWAY) -> OpenAIError:
    message = f"{name} is answering {limit} calls, as many as it takes at once; try again in {BUSY_RETRY_SECONDS} s."
    headers = {"Retry-After": str(BUSY_RETRY_SECONDS)}
    return OpenAIError(503, message, None, "overloaded", "server_error", headers)


def impatient(work: Work) -> Answer:
    START_WAIT.set(START_WAIT_SECONDS)
    return work()


def patient(work: Work) -> Answer:
    START_WAIT.set(None)
    return work()


def default_minutes() -> float:
    return DEFAULT_STREAM_MINUTES


class Generations:
    def __init__(
        self,
        limit: int,
        name: str = GATEWAY,
        waits_for_engines: bool = False,
        stream_minutes: Callable[[], float] = default_minutes,
    ) -> None:
        self.limit = limit
        self.name = name
        self.waits_for_engines = waits_for_engines
        self.stream_minutes = stream_minutes
        self.slots = anyio.CapacityLimiter(limit)
        self.threads = anyio.CapacityLimiter(limit)

    @property
    def in_use(self) -> int:
        return self.slots.borrowed_tokens

    def admit(self) -> object:
        slot = object()
        try:
            self.slots.acquire_on_behalf_of_nowait(slot)
        except anyio.WouldBlock:
            raise busy(self.limit, self.name) from None
        return slot

    def release(self, slot: object) -> None:
        self.slots.release_on_behalf_of(slot)

    async def answer(self, slot: object, work: Work) -> dict[str, Any] | StreamingResponse:
        try:
            waiting = patient if self.waits_for_engines else impatient
            found = await to_thread.run_sync(waiting, work, limiter=self.threads)
        except BaseException:
            self.release(slot)
            raise
        if isinstance(found, dict):
            self.release(slot)
            return found
        return GenerationStream(self, slot, found)

    async def queued[T](self, work: Callable[[], T]) -> T:
        return await to_thread.run_sync(work, limiter=self.threads)

    async def relay(self, chunks: Generator[str]) -> AsyncIterator[str]:
        while (chunk := await to_thread.run_sync(partial(next, chunks, None), limiter=self.threads)) is not None:
            yield chunk


class GenerationStream(StreamingResponse):
    def __init__(self, generations: Generations, slot: object, chunks: Generator[str]) -> None:
        super().__init__(generations.relay(chunks), media_type=EVENT_STREAM)
        self.generations = generations
        self.slot = slot
        self.chunks = chunks
        self.time_up: OpenAIError | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self.finish()

    async def stream_response(self, send: Send) -> None:
        start = {"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers}
        await send(start)
        minutes = await to_thread.run_sync(self.generations.stream_minutes)
        try:
            with anyio.move_on_after(minutes * 60) as limit:
                async for chunk in self.body_iterator:
                    body = chunk if isinstance(chunk, bytes) else str(chunk).encode(self.charset)
                    with anyio.fail_after(WRITE_STALL_SECONDS):
                        await send({"type": "http.response.body", "body": body, "more_body": True})
            if limit.cancelled_caught:
                self.time_up = too_long_error(minutes)
                log.warning("ended an answer after %g minutes, the longest a call may run", minutes)
                with anyio.fail_after(WRITE_STALL_SECONDS):
                    await send({"type": "http.response.body", "body": too_long(minutes), "more_body": True})
        except TimeoutError:
            log.warning("ended an answer whose client read nothing for %.0f s", WRITE_STALL_SECONDS)
            return
        await send({"type": "http.response.body", "body": b"", "more_body": False})

    async def finish(self) -> None:
        try:
            with anyio.CancelScope(shield=True):
                await to_thread.run_sync(
                    partial(close_chunks, self.chunks, self.time_up), limiter=self.generations.threads
                )
        finally:
            self.generations.release(self.slot)
