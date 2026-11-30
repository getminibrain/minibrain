import json
from collections.abc import Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from sqlalchemy.orm import Session, sessionmaker

from minibrain.gateway.config import Upstream
from minibrain.gateway.errors import OpenAIError
from minibrain.policy import PolicyError
from minibrain.providers.chat import (
    ANTHROPIC,
    GOOGLE,
    OPENAI,
    PROVIDER_LABELS,
    TIMEOUT,
    Endpoint,
    ProviderError,
    json_of,
    listing,
    mapping,
    scrubbed,
    waited,
    whole,
)
from minibrain.providers.clients import client_for
from minibrain.references.store import ReferenceProblem, resolve
from minibrain.registry.models import UpstreamRoute
from minibrain.settings import Settings
from minibrain.upstream.store import NO_REFERENCE

DATA = "data:"
DONE = "[DONE]"
CHAT_PATH = "/chat/completions"
REPORTS_USAGE = frozenset({OPENAI, ANTHROPIC, GOOGLE})
MINIBRAIN_FIELDS = ("safety",)
UPSTREAM_KIND = "upstream_error"
FATAL_CODES = {401: "upstream_key_refused", 403: "upstream_key_refused", 404: "upstream_not_found"}
UNREACHABLE_MAIN = "main is unreachable, so this upstream route could not be called; try again"


@dataclass
class Tally:
    pieces: list[str] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    finish_reason: str | None = None
    response_id: str | None = None
    finished: bool = False
    broken: bool = False

    @property
    def text(self) -> str:
        return "".join(self.pieces)


@dataclass
class Relayed:
    tally: Tally
    body: dict[str, Any] | None = None
    events: Iterator[str] | None = None


class Forwarder(Protocol):
    logs: bool

    def send(self, upstream: Upstream, body: dict[str, Any], headers: dict[str, str]) -> Relayed: ...


def forward_url(endpoint: Endpoint) -> str:
    if endpoint.provider == GOOGLE:
        return f"{endpoint.base_url}/openai{CHAT_PATH}"
    return f"{endpoint.base_url}{CHAT_PATH}"


def wants_usage(body: dict[str, Any]) -> bool:
    options = body.get("stream_options")
    return isinstance(options, dict) and bool(options.get("include_usage"))


def adds_usage(endpoint: Endpoint, body: dict[str, Any]) -> bool:
    return bool(body.get("stream")) and endpoint.provider in REPORTS_USAGE and not wants_usage(body)


def outgoing(body: dict[str, Any], endpoint: Endpoint, usage: bool) -> dict[str, Any]:
    found = {name: value for name, value in body.items() if name not in MINIBRAIN_FIELDS}
    found["model"] = endpoint.model
    if usage:
        options = found.get("stream_options")
        found["stream_options"] = (options if isinstance(options, dict) else {}) | {"include_usage": True}
    return found


def answer_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str) and content:
        return content
    calls = [mapping(call).get("function") for call in listing(message.get("tool_calls"))]
    return json.dumps([call for call in calls if call], ensure_ascii=False) if calls else ""


def counted(tally: Tally, usage: Any) -> None:
    found = mapping(usage)
    if found:
        tally.prompt_tokens = whole(found.get("prompt_tokens"))
        tally.completion_tokens = whole(found.get("completion_tokens"))


def tally_of(data: dict[str, Any]) -> Tally:
    tally = Tally(response_id=str(data["id"]) if data.get("id") else None, finished=True)
    choices = [mapping(choice) for choice in listing(data.get("choices"))]
    first = choices[0] if choices else {}
    tally.pieces.append(answer_text(mapping(first.get("message"))))
    tally.finish_reason = str(first["finish_reason"]) if first.get("finish_reason") else None
    counted(tally, data.get("usage"))
    return tally


def payload_of(event: str) -> str | None:
    lines = [line[len(DATA) :].strip() for line in event.splitlines() if line.startswith(DATA)]
    return "\n".join(lines) if lines else None


def noted(tally: Tally, event: str, strip_usage: bool) -> bool:
    payload = payload_of(event)
    if payload is None:
        return True
    if payload == DONE:
        tally.finished = True
        return True
    try:
        chunk = json.loads(payload)
    except json.JSONDecodeError:
        return True
    if not isinstance(chunk, dict):
        return True
    if chunk.get("id") and tally.response_id is None:
        tally.response_id = str(chunk["id"])
    choices = [mapping(choice) for choice in listing(chunk.get("choices"))]
    for choice in choices:
        delta = mapping(choice.get("delta"))
        if isinstance(delta.get("content"), str):
            tally.pieces.append(delta["content"])
        if choice.get("finish_reason"):
            tally.finish_reason = str(choice["finish_reason"])
    counted(tally, chunk.get("usage"))
    return not (strip_usage and not choices and chunk.get("usage"))


def sse_events(lines: Iterator[str]) -> Iterator[str]:
    gathered: list[str] = []
    for line in lines:
        if line:
            gathered.append(line)
            continue
        if gathered:
            yield "\n".join(gathered)
            gathered = []
    if gathered:
        yield "\n".join(gathered)


def relayed_events(lines: Iterator[str], tally: Tally, strip_usage: bool, close: Any) -> Iterator[str]:
    try:
        for event in sse_events(lines):
            if noted(tally, event, strip_usage):
                yield f"{event}\n\n"
    except httpx.HTTPError:
        tally.broken = True
    finally:
        close()


def refused(upstream: Upstream, error: ProviderError) -> OpenAIError:
    message = f"{upstream.name} forwards to {upstream.reference}: {error}"
    headers = {"Retry-After": str(int(error.wait))} if error.wait is not None else None
    status = error.status or 502
    if status == 429:
        return OpenAIError(429, message, None, "upstream_rate_limited", UPSTREAM_KIND, headers)
    if error.fatal:
        return OpenAIError(502, message, None, FATAL_CODES.get(status, "upstream_out_of_credit"), UPSTREAM_KIND)
    if error.retry:
        return OpenAIError(502, message, None, "upstream_unavailable", UPSTREAM_KIND, headers)
    return OpenAIError(status if 400 <= status < 500 else 502, message, None, "upstream_refused", UPSTREAM_KIND)


class LocalForwarder:
    logs = True

    def __init__(self, sessions: sessionmaker[Session], settings: Settings, http: httpx.Client | None = None) -> None:
        self.sessions = sessions
        self.settings = settings
        self.http = http or httpx.Client(timeout=TIMEOUT, follow_redirects=False)

    def endpoint_for(self, upstream: Upstream) -> Endpoint:
        with self.sessions() as session:
            route = session.get(UpstreamRoute, upstream.route_id)
            if route is None:
                raise OpenAIError(404, f"model {upstream.name} not found", "model", "model_not_found")
            reference = route.reference_model
            if reference is None:
                message = NO_REFERENCE.format(name=upstream.name)
                raise OpenAIError(503, message, None, "upstream_unavailable", UPSTREAM_KIND)
            try:
                return resolve(session, self.settings, reference)
            except PolicyError as error:
                message = f"{upstream.name} forwards to {reference.name}, and {error}"
                raise OpenAIError(403, message, None, "upstream_not_allowed", "permission_error") from error
            except ReferenceProblem as error:
                raise OpenAIError(503, str(error), None, "upstream_unavailable", UPSTREAM_KIND) from error

    def sent(self, endpoint: Endpoint, payload: dict[str, Any], stream: bool) -> httpx.Response:
        label = PROVIDER_LABELS.get(endpoint.provider, endpoint.provider)
        headers = {"Authorization": f"Bearer {endpoint.key}"}
        request = self.http.build_request("POST", forward_url(endpoint), json=payload, headers=headers)
        try:
            return self.http.send(request, stream=stream)
        except httpx.TimeoutException as error:
            raise OpenAIError(
                504, f"{label} did not answer in time", None, "upstream_timeout", UPSTREAM_KIND
            ) from error
        except httpx.TransportError as error:
            reason = scrubbed(str(error), endpoint.key) or type(error).__name__
            message = f"could not reach {endpoint.host}: {reason}"
            raise OpenAIError(502, message, None, "upstream_unreachable", UPSTREAM_KIND) from error

    def send(self, upstream: Upstream, body: dict[str, Any], headers: dict[str, str]) -> Relayed:
        endpoint = self.endpoint_for(upstream)
        stream = bool(body.get("stream"))
        usage = adds_usage(endpoint, body)
        response = self.sent(endpoint, outgoing(body, endpoint, usage), stream)
        if response.status_code >= 300:
            if stream:
                response.read()
                response.close()
            raise refused(upstream, client_for(endpoint, self.http).problem(response))
        if not stream:
            data = json_of(response)
            if not isinstance(data, dict):
                label = PROVIDER_LABELS.get(endpoint.provider, endpoint.provider)
                message = f"{label} answered with something that is not JSON"
                raise OpenAIError(502, message, None, "upstream_unavailable", UPSTREAM_KIND)
            return Relayed(tally=tally_of(data), body=data)
        tally = Tally()
        return Relayed(tally=tally, events=relayed_events(response.iter_lines(), tally, usage, response.close))


class MainClient(Protocol):
    def stream(self, method: str, url: str, *, headers: Any = ..., json: Any = ...) -> AbstractContextManager[Any]: ...


def main_error(response: Any) -> OpenAIError:
    error = mapping(mapping(json_of(response)).get("error"))
    message = str(error.get("message") or mapping(json_of(response)).get("detail") or response.text)
    retry = waited(response)
    headers = {"Retry-After": str(int(retry))} if retry is not None else None
    kind = str(error.get("type") or UPSTREAM_KIND)
    param = error.get("param")
    code = error.get("code")
    return OpenAIError(
        response.status_code, message, str(param) if param else None, str(code) if code else None, kind, headers
    )


class RemoteForwarder:
    logs = False

    def __init__(self, client: MainClient) -> None:
        self.client = client

    def send(self, upstream: Upstream, body: dict[str, Any], headers: dict[str, str]) -> Relayed:
        manager = self.client.stream("POST", f"/v1{CHAT_PATH}", headers=headers, json=body)
        try:
            response = manager.__enter__()
        except Exception as error:
            raise OpenAIError(502, UNREACHABLE_MAIN, None, "upstream_unreachable", UPSTREAM_KIND) from error
        stream = bool(body.get("stream"))
        data: dict[str, Any] = {}
        try:
            if response.status_code >= 300:
                response.read()
                raise main_error(response)
            if not stream:
                response.read()
                data = mapping(json_of(response))
        except BaseException:
            manager.__exit__(None, None, None)
            raise
        if not stream:
            manager.__exit__(None, None, None)
            return Relayed(tally=tally_of(data), body=data)
        tally = Tally()

        def close() -> None:
            manager.__exit__(None, None, None)

        return Relayed(tally=tally, events=relayed_events(response.iter_lines(), tally, False, close))
