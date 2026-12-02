import json
import re
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

OPENAI_PATH = "/openai/v1"
ANTHROPIC_PATH = "/anthropic/v1"
GOOGLE_PATH = "/google/v1beta"
COMPATIBLE_PATH = "/compatible/v1"
BEDROCK_PATH = "/bedrock"
WIRES = {"bedrock": "anthropic"}
MESSAGE_ID = "msg_fake"
ABOUT = re.compile(r"about (\w+)")
RESPONSE_ID = "chatcmpl-fake"
CHAT_PATH = "/chat/completions"
GOOGLE_MODEL = re.compile(r"/models/([^/:]+):generateContent$")
ERROR_TYPES = {
    400: ("invalid_request_error", "INVALID_ARGUMENT"),
    401: ("authentication_error", "UNAUTHENTICATED"),
    404: ("not_found_error", "NOT_FOUND"),
    429: ("rate_limit_error", "RESOURCE_EXHAUSTED"),
    500: ("api_error", "INTERNAL"),
    529: ("overloaded_error", "UNAVAILABLE"),
}


@dataclass
class Seen:
    provider: str
    path: str
    headers: dict[str, str]
    body: dict[str, Any]
    raw: bytes = b""


@dataclass
class Failure:
    status: int
    message: str = "try again"
    code: str | None = None
    retry_after: str | None = "0"


def guessed(text: str) -> str:
    found = ABOUT.search(text)
    return found.group(1) if found else "billing"


def text_in(content: Any) -> str:
    if isinstance(content, list):
        return " ".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
    return str(content)


def last_user_text(provider: str, body: dict[str, Any]) -> str:
    if provider == "google":
        turns = [turn for turn in body.get("contents") or [] if turn.get("role") == "user"]
        return str(turns[-1]["parts"][0]["text"]) if turns else ""
    turns = [message for message in body.get("messages") or [] if message.get("role") == "user"]
    return text_in(turns[-1]["content"]) if turns else ""


def wants_json(provider: str, body: dict[str, Any]) -> bool:
    if provider == "anthropic":
        return "output_config" in body
    if provider == "google":
        return "responseJsonSchema" in (body.get("generationConfig") or {})
    return "response_format" in body


def words(value: Any) -> int:
    return len(json.dumps(value).split())


@dataclass
class FakeProvider:
    port: int = 0
    seen: list[Seen] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)
    always: Failure | None = None
    answer: Callable[[str], str] = guessed
    tool_call: dict[str, Any] | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def root(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def url(self, provider: str) -> str:
        paths = {"openai": OPENAI_PATH, "anthropic": ANTHROPIC_PATH, "google": GOOGLE_PATH, "bedrock": BEDROCK_PATH}
        return self.root + paths.get(provider, COMPATIBLE_PATH)

    def next_failure(self) -> Failure | None:
        with self.lock:
            if self.always is not None:
                return self.always
            return self.failures.pop(0) if self.failures else None

    def reply_text(self, provider: str, body: dict[str, Any]) -> str:
        text = self.answer(last_user_text(provider, body))
        return json.dumps({"label": text}) if wants_json(provider, body) else text

    def requests_to(self, provider: str) -> list[Seen]:
        return [item for item in self.seen if item.provider == provider]


def error_body(provider: str, failure: Failure) -> dict[str, Any]:
    kind, status = ERROR_TYPES.get(failure.status, ("api_error", "UNKNOWN"))
    if provider == "anthropic":
        return {"type": "error", "error": {"type": kind, "message": failure.message}}
    if provider == "google":
        details = [{"reason": failure.code}] if failure.code else []
        return {"error": {"code": failure.status, "message": failure.message, "status": status, "details": details}}
    return {"error": {"message": failure.message, "type": kind, "code": failure.code}}


def success_body(provider: str, body: dict[str, Any], text: str, call: dict[str, Any] | None = None) -> dict[str, Any]:
    prompt, completion = words(body), len(text.split())
    if provider == "anthropic":
        usage = {"input_tokens": prompt, "output_tokens": completion}
        content: list[dict[str, Any]] = [{"type": "thinking", "thinking": "", "signature": "sig"}]
        content.append({"type": "text", "text": text})
        if call is not None:
            content.append({"type": "tool_use", "id": "toolu_fake", "name": call["name"], "input": call["input"]})
        head = {"id": MESSAGE_ID, "type": "message", "role": "assistant", "model": body.get("model")}
        reason = "tool_use" if call is not None else "end_turn"
        return head | {"content": content, "stop_reason": reason, "usage": usage}
    if provider == "google":
        candidate = {"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}
        usage = {"promptTokenCount": prompt, "candidatesTokenCount": completion, "thoughtsTokenCount": 1}
        return {"candidates": [candidate], "usageMetadata": usage}
    message = {"role": "assistant", "content": text}
    usage = {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}
    choices = [{"index": 0, "message": message, "finish_reason": "stop"}]
    return {"id": RESPONSE_ID, "object": "chat.completion", "model": body.get("model"), "choices": choices} | {
        "usage": usage
    }


def stream_events(body: dict[str, Any], text: str) -> list[dict[str, Any]]:
    head = {"id": RESPONSE_ID, "object": "chat.completion.chunk", "model": body.get("model")}
    pieces = [{"role": "assistant", "content": ""}, *({"content": f"{word} "} for word in text.split())]
    events = [head | {"choices": [{"index": 0, "delta": piece, "finish_reason": None}]} for piece in pieces]
    events.append(head | {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
    if (body.get("stream_options") or {}).get("include_usage"):
        usage = {"prompt_tokens": words(body), "completion_tokens": len(text.split())}
        events.append(head | {"choices": [], "usage": usage})
    return events


def anthropic_events(body: dict[str, Any], text: str, call: dict[str, Any] | None) -> list[dict[str, Any]]:
    head = {"id": MESSAGE_ID, "type": "message", "role": "assistant", "model": body.get("model"), "content": []}
    usage = {"input_tokens": words(body), "output_tokens": 1}
    events: list[dict[str, Any]] = [{"type": "message_start", "message": head | {"usage": usage}}, {"type": "ping"}]
    events.append({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}})
    events.append({"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "s"}})
    events.append({"type": "content_block_stop", "index": 0})
    events.append({"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}})
    for word in text.split():
        events.append({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": f"{word} "}})
    events.append({"type": "content_block_stop", "index": 1})
    if call is not None:
        block = {"type": "tool_use", "id": "toolu_fake", "name": call["name"], "input": {}}
        events.append({"type": "content_block_start", "index": 2, "content_block": block})
        arguments = json.dumps(call["input"])
        for piece in (arguments[: len(arguments) // 2], arguments[len(arguments) // 2 :]):
            delta = {"type": "input_json_delta", "partial_json": piece}
            events.append({"type": "content_block_delta", "index": 2, "delta": delta})
        events.append({"type": "content_block_stop", "index": 2})
    reason = "tool_use" if call is not None else "end_turn"
    events.append(
        {"type": "message_delta", "delta": {"stop_reason": reason}, "usage": {"output_tokens": len(text.split())}}
    )
    events.append({"type": "message_stop"})
    return events


def provider_of(path: str) -> str | None:
    for prefix, name in (
        (BEDROCK_PATH, "bedrock"),
        (OPENAI_PATH, "openai"),
        (ANTHROPIC_PATH, "anthropic"),
        (GOOGLE_PATH, "google"),
        (COMPATIBLE_PATH, "openai_compatible"),
    ):
        if path.startswith(prefix):
            return name
    return None


def handler_for(fake: FakeProvider) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def send_json(self, status: int, payload: dict[str, Any], headers: dict[str, str] | None = None) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length)
            body = json.loads(raw or b"{}")
            provider = provider_of(self.path)
            if provider is None:
                self.send_json(404, {"error": {"message": "no such path"}})
                return
            headers = {name.lower(): value for name, value in self.headers.items()}
            with fake.lock:
                fake.seen.append(Seen(provider, self.path, headers, body, raw))
            wire = "openai" if self.path.endswith(CHAT_PATH) else WIRES.get(provider, provider)
            failure = fake.next_failure()
            if failure is not None:
                extra = {"retry-after": failure.retry_after} if failure.retry_after is not None else {}
                self.send_json(failure.status, error_body(wire, failure), extra)
                return
            text = fake.reply_text(wire, body)
            call = fake.tool_call if body.get("tools") else None
            if body.get("stream") and wire == "anthropic":
                self.send_anthropic_stream(anthropic_events(body, text, call))
                return
            if body.get("stream"):
                self.send_stream(stream_events(body, text))
                return
            self.send_json(200, success_body(wire, body, text, call))

        def send_stream(self, events: list[dict[str, Any]]) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def send_anthropic_stream(self, events: list[dict[str, Any]]) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in events:
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()

    return Handler


@contextmanager
def fake_provider() -> Iterator[FakeProvider]:
    fake = FakeProvider()
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(fake))
    fake.port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield fake
    finally:
        server.shutdown()
        server.server_close()
