import time
from collections.abc import Callable, Generator, Iterator
from functools import partial
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse

from minibrain.gateway.capacity import Answer, Generations, ended_for_time
from minibrain.gateway.config import Grant, Upstream
from minibrain.gateway.errors import OpenAIError
from minibrain.gateway.logs import CHAT_KIND, LogBuffer, LogEntry
from minibrain.registry.models import now
from minibrain.telemetry import trace
from minibrain.telemetry.call import current_call
from minibrain.upstream.forward import Forwarder, Tally

CLIENT_CLOSED = 499
BROKEN = 502
TEXT_ONLY = "{name} is an upstream route, which forwards chat completions only; call /v1/chat/completions"

Finish = Callable[[Tally | None, int, str | None], None]


def text_parts(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(str(part.get("text") or "") for part in content if isinstance(part, dict))


def kept_input(raw: dict[str, Any]) -> str | None:
    found = raw.get("messages")
    messages = [item for item in found if isinstance(item, dict)] if isinstance(found, list) else []
    users = [text_parts(item.get("content")) for item in messages if item.get("role") == "user"]
    texts = [text for text in users if text]
    return texts[-1] if texts else None


def status_of(error: BaseException) -> int:
    return error.status_code if isinstance(error, HTTPException | OpenAIError) else 500


def code_of(error: BaseException) -> str | None:
    return error.code if isinstance(error, OpenAIError) else None


def noted(upstream: Upstream, tally: Tally | None, code: str | None) -> None:
    call = current_call()
    if call is None:
        return
    call.operation = "chat"
    call.request_model = upstream.name
    call.model_known = True
    call.response_model = upstream.provider_model or None
    call.error_type = code
    call.labels |= {"minibrain.upstream_route.id": upstream.route_id}
    if tally is not None:
        call.response_id = tally.response_id
        call.input_tokens = tally.prompt_tokens
        call.output_tokens = tally.completion_tokens
        call.finish_reasons = (tally.finish_reason,) if tally.finish_reason else ()


def recorder(logs: LogBuffer | None, upstream: Upstream, grant: Grant, raw: dict[str, Any], started: float) -> Finish:
    trace_id = trace.current_trace_id()

    def finish(tally: Tally | None, status: int, code: str | None) -> None:
        answered = tally is not None and status == 200
        noted(upstream, tally if answered else None, code)
        if logs is None:
            return
        kept = answered and upstream.request_bodies
        logs.add(
            LogEntry(
                at=now(),
                key_id=grant.key_id,
                model_id=None,
                model=upstream.name,
                version=None,
                status=status,
                latency_ms=(time.monotonic() - started) * 1000,
                prompt_tokens=tally.prompt_tokens if tally else 0,
                completion_tokens=tally.completion_tokens if tally else 0,
                response_id=tally.response_id if tally and answered else None,
                input=kept_input(raw) if kept else None,
                output=tally.text if tally and kept else None,
                finish_reason=tally.finish_reason if tally and answered else None,
                kind=CHAT_KIND,
                trace_id=trace_id,
                upstream_route_id=upstream.route_id,
            )
        )

    return finish


def streamed(events: Iterator[str], tally: Tally, finish: Finish) -> Generator[str]:
    ended = False
    try:
        yield from events
        ended = True
    finally:
        cut = None if ended or tally.finished else ended_for_time()
        if tally.broken:
            finish(tally, BROKEN, "upstream_broken")
        elif cut is not None:
            finish(tally, cut.status_code, cut.code)
        else:
            finish(tally, 200 if ended or tally.finished else CLIENT_CLOSED, None)


def relayed(
    forwarder: Forwarder, upstream: Upstream, raw: dict[str, Any], headers: dict[str, str], finish: Finish
) -> Answer:
    try:
        answer = forwarder.send(upstream, raw, headers)
    except Exception as error:
        finish(None, status_of(error), code_of(error))
        raise
    if answer.events is None:
        finish(answer.tally, 200, None)
        return answer.body or {}
    return streamed(answer.events, answer.tally, finish)


def refuse_text(logs: LogBuffer, upstream: Upstream, grant: Grant, started: float) -> Exception:
    finish = recorder(logs, upstream, grant, {}, started)
    if not grant.owns(upstream.owner):
        finish(None, 403, None)
        return HTTPException(status_code=403, detail=f"this API key does not cover {upstream.name}")
    error = OpenAIError(400, TEXT_ONLY.format(name=upstream.name), "model", "unsupported_model")
    finish(None, error.status_code, error.code)
    return error


async def forwarded(upstream: Upstream, grant: Grant, request: Request) -> dict[str, Any] | StreamingResponse:
    started = time.monotonic()
    state = request.app.state
    forwarder: Forwarder = state.upstream
    raw = await request.json()
    here = recorder(state.request_logs, upstream, grant, raw, started)
    finish = here if forwarder.logs else recorder(None, upstream, grant, raw, started)
    if not grant.owns(upstream.owner):
        here(None, 403, None)
        raise HTTPException(status_code=403, detail=f"this API key does not cover {upstream.name}")
    generations: Generations = state.generations
    try:
        slot = generations.admit()
    except OpenAIError as error:
        here(None, error.status_code, error.code)
        raise
    headers = {"Authorization": request.headers.get("authorization", "")} | trace.forwarded()
    return await generations.answer(slot, partial(relayed, forwarder, upstream, raw, headers, finish))
