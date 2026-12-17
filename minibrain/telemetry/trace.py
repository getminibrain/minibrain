import re
import secrets
from dataclasses import dataclass

from minibrain.telemetry.call import Call, current_call

TRACEPARENT = "traceparent"
TRACE_ID_HEADER = "x-trace-id"
REQUEST_ID_HEADER = "x-request-id"
CALL_HEADERS = frozenset({REQUEST_ID_HEADER.encode(), TRACE_ID_HEADER.encode()})
PARENT = re.compile(r"^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})(-.*)?$")
UNUSABLE_VERSION = "ff"
FIRST_VERSION = "00"
ZERO_TRACE = "0" * 32
ZERO_SPAN = "0" * 16
SAMPLED = "01"


@dataclass(frozen=True)
class TraceContext:
    trace_id: str
    span_id: str
    flags: str = SAMPLED

    def header(self) -> str:
        return f"{FIRST_VERSION}-{self.trace_id}-{self.span_id}-{self.flags}"


def parsed(value: str | None) -> TraceContext | None:
    found = PARENT.match((value or "").strip())
    if found is None:
        return None
    version, trace_id, span_id, flags, rest = found.groups()
    if version == UNUSABLE_VERSION or trace_id == ZERO_TRACE or span_id == ZERO_SPAN:
        return None
    if version == FIRST_VERSION and rest:
        return None
    return TraceContext(trace_id, span_id, flags)


def new_trace_id() -> str:
    return secrets.token_hex(16)


def new_span_id() -> str:
    return secrets.token_hex(8)


def hop(parent: TraceContext | None) -> TraceContext:
    if parent is None:
        return TraceContext(new_trace_id(), new_span_id())
    return TraceContext(parent.trace_id, new_span_id(), parent.flags)


def traced(call: Call | None) -> dict[str, str]:
    if call is None or not call.trace_id:
        return {}
    return {TRACEPARENT: TraceContext(call.trace_id, call.span_id or new_span_id(), call.trace_flags).header()}


def forwarded() -> dict[str, str]:
    call = current_call()
    found = traced(call)
    if call is not None and call.request_id:
        found[REQUEST_ID_HEADER] = call.request_id
    return found


def current_trace_id() -> str | None:
    call = current_call()
    return call.trace_id if call is not None and call.trace_id else None
