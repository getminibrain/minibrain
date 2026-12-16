import json
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from minibrain.providers.anthropic import prompt_tokens
from minibrain.providers.chat import ASSISTANT, USER, listing, mapping, whole
from minibrain.providers.schemas import closed
from minibrain.providers.sse import DONE, payload_of

DEFAULT_MAX_TOKENS = 4096
SYSTEM_ROLES = frozenset({"system", "developer"})
TOOL_ROLE = "tool"
FINISHED = "stop"
FINISH = {
    "end_turn": FINISHED,
    "stop_sequence": FINISHED,
    "pause_turn": FINISHED,
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "tool_use": "tool_calls",
    "refusal": "content_filter",
}
EFFORTS = {"minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh"}
DATA_URL = re.compile(r"^data:(?P<media>[\w.+/-]+);base64,(?P<data>.+)$", re.DOTALL)
EMPTY_SCHEMA = {"type": "object", "properties": {}}


def finish_of(reason: Any) -> str:
    return FINISH.get(str(reason), FINISHED)


def text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    parts = [mapping(part) for part in listing(content)]
    return "".join(str(part.get("text") or "") for part in parts if part.get("type") == "text")


def image_of(part: dict[str, Any]) -> dict[str, Any]:
    url = str(mapping(part.get("image_url")).get("url") or "")
    found = DATA_URL.match(url)
    if found is None:
        return {"type": "image", "source": {"type": "url", "url": url}}
    return {"type": "image", "source": {"type": "base64", "media_type": found["media"], "data": found["data"]}}


def blocks_of(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    found: list[dict[str, Any]] = []
    for part in (mapping(item) for item in listing(content)):
        if part.get("type") == "text" and part.get("text"):
            found.append({"type": "text", "text": str(part["text"])})
        elif part.get("type") == "image_url":
            found.append(image_of(part))
    return found


def arguments_of(text: Any) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip():
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def tool_use_of(call: dict[str, Any]) -> dict[str, Any]:
    function = mapping(call.get("function"))
    return {
        "type": "tool_use",
        "id": str(call.get("id") or ""),
        "name": str(function.get("name") or ""),
        "input": arguments_of(function.get("arguments")),
    }


def message_blocks(message: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    role = message.get("role")
    if role == TOOL_ROLE:
        result = {
            "type": "tool_result",
            "tool_use_id": str(message.get("tool_call_id") or ""),
            "content": text_of(message.get("content")),
        }
        return USER, [result]
    if role == ASSISTANT:
        calls = [tool_use_of(mapping(call)) for call in listing(message.get("tool_calls"))]
        return ASSISTANT, [*blocks_of(message.get("content")), *calls]
    return USER, blocks_of(message.get("content"))


def turns_of(messages: Any) -> tuple[str, list[dict[str, Any]]]:
    system: list[str] = []
    turns: list[dict[str, Any]] = []
    for message in (mapping(item) for item in listing(messages)):
        if message.get("role") in SYSTEM_ROLES:
            system.append(text_of(message.get("content")))
            continue
        role, blocks = message_blocks(message)
        if not blocks:
            continue
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"].extend(blocks)
        else:
            turns.append({"role": role, "content": blocks})
    return "\n\n".join(part for part in system if part), turns


def tool_of(function: dict[str, Any]) -> dict[str, Any]:
    tool: dict[str, Any] = {
        "name": str(function.get("name") or ""),
        "input_schema": mapping(function.get("parameters")) or EMPTY_SCHEMA,
    }
    if function.get("description"):
        tool["description"] = str(function["description"])
    if function.get("strict") is True:
        tool["strict"] = True
    return tool


def tools_of(tools: Any) -> list[dict[str, Any]]:
    found = [mapping(item) for item in listing(tools)]
    return [tool_of(mapping(item.get("function"))) for item in found if item.get("type") == "function"]


def tool_choice_of(choice: Any, parallel: Any) -> dict[str, Any] | None:
    named = mapping(mapping(choice).get("function")).get("name")
    if choice == "none":
        return {"type": "none"}
    if named:
        picked: dict[str, Any] = {"type": "tool", "name": str(named)}
    elif choice == "required":
        picked = {"type": "any"}
    elif choice == "auto" or parallel is False:
        picked = {"type": "auto"}
    else:
        return None
    if parallel is False:
        picked["disable_parallel_tool_use"] = True
    return picked


def stops_of(stop: Any) -> list[str]:
    if isinstance(stop, str):
        return [stop] if stop else []
    return [item for item in listing(stop) if isinstance(item, str) and item]


def output_config_of(body: dict[str, Any]) -> dict[str, Any]:
    config: dict[str, Any] = {}
    form = mapping(body.get("response_format"))
    schema = mapping(form.get("json_schema")).get("schema")
    if form.get("type") == "json_schema" and isinstance(schema, dict):
        config["format"] = {"type": "json_schema", "schema": closed(schema)}
    effort = EFFORTS.get(str(body.get("reasoning_effort") or ""))
    if effort:
        config["effort"] = effort
    return config


def messages_body(body: dict[str, Any], model: str) -> dict[str, Any]:
    system, turns = turns_of(body.get("messages"))
    limit = whole(body.get("max_completion_tokens")) or whole(body.get("max_tokens")) or DEFAULT_MAX_TOKENS
    found: dict[str, Any] = {"model": model, "max_tokens": limit, "messages": turns}
    if system:
        found["system"] = system
    tools = tools_of(body.get("tools"))
    choice = tool_choice_of(body.get("tool_choice"), body.get("parallel_tool_calls"))
    if tools:
        found["tools"] = tools
    if tools and choice is not None:
        found["tool_choice"] = choice
    sequences = stops_of(body.get("stop"))
    if sequences:
        found["stop_sequences"] = sequences
    config = output_config_of(body)
    if config:
        found["output_config"] = config
    if body.get("stream"):
        found["stream"] = True
    return found


def tool_call_of(block: dict[str, Any]) -> dict[str, Any]:
    arguments = json.dumps(block.get("input") or {}, ensure_ascii=False)
    function = {"name": str(block.get("name") or ""), "arguments": arguments}
    return {"id": str(block.get("id") or ""), "type": "function", "function": function}


def usage_of(prompt: int, completion: int) -> dict[str, int]:
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}


def completion_of(data: dict[str, Any], model: str) -> dict[str, Any]:
    blocks = [mapping(block) for block in listing(data.get("content"))]
    text = "".join(str(block.get("text") or "") for block in blocks if block.get("type") == "text")
    calls = [tool_call_of(block) for block in blocks if block.get("type") == "tool_use"]
    message: dict[str, Any] = {"role": ASSISTANT, "content": text if text or not calls else None}
    if calls:
        message["tool_calls"] = calls
    usage = mapping(data.get("usage"))
    return {
        "id": str(data.get("id") or ""),
        "object": "chat.completion",
        "created": int(time.time()),
        "model": str(data.get("model") or model),
        "choices": [{"index": 0, "message": message, "finish_reason": finish_of(data.get("stop_reason"))}],
        "usage": usage_of(prompt_tokens(usage), whole(usage.get("output_tokens"))),
    }


def event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}"


@dataclass
class StreamTranslation:
    model: str
    usage: bool
    response_id: str = ""
    created: int = field(default_factory=lambda: int(time.time()))
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: dict[int, int] = field(default_factory=dict)
    argued: set[int] = field(default_factory=set)

    def chunk(self, choices: list[dict[str, Any]], **extra: Any) -> str:
        head = {"id": self.response_id, "object": "chat.completion.chunk", "created": self.created}
        return event(head | {"model": self.model, "choices": choices} | extra)

    def delta(self, delta: dict[str, Any], finish: str | None = None) -> str:
        return self.chunk([{"index": 0, "delta": delta, "finish_reason": finish}])

    def counted(self, usage: dict[str, Any]) -> None:
        self.prompt_tokens = prompt_tokens(usage) or self.prompt_tokens
        if "output_tokens" in usage:
            self.completion_tokens = whole(usage["output_tokens"])

    def started(self, message: dict[str, Any]) -> list[str]:
        self.response_id = str(message.get("id") or "")
        self.model = str(message.get("model") or self.model)
        self.counted(mapping(message.get("usage")))
        return [self.delta({"role": ASSISTANT, "content": ""})]

    def opened(self, index: int, block: dict[str, Any]) -> list[str]:
        if block.get("type") == "text" and block.get("text"):
            return [self.delta({"content": str(block["text"])})]
        if block.get("type") != "tool_use":
            return []
        position = self.calls[index] = len(self.calls)
        function = {"name": str(block.get("name") or ""), "arguments": ""}
        call = {"index": position, "id": str(block.get("id") or ""), "type": "function", "function": function}
        return [self.delta({"tool_calls": [call]})]

    def added(self, index: int, delta: dict[str, Any]) -> list[str]:
        if delta.get("type") == "text_delta":
            return [self.delta({"content": str(delta.get("text") or "")})]
        if delta.get("type") == "input_json_delta" and index in self.calls:
            partial = str(delta.get("partial_json") or "")
            if partial:
                self.argued.add(index)
            call = {"index": self.calls[index], "function": {"arguments": partial}}
            return [self.delta({"tool_calls": [call]})]
        return []

    def closed(self, index: int) -> list[str]:
        if index not in self.calls or index in self.argued:
            return []
        self.argued.add(index)
        call = {"index": self.calls[index], "function": {"arguments": "{}"}}
        return [self.delta({"tool_calls": [call]})]

    def ended(self, data: dict[str, Any]) -> list[str]:
        self.counted(mapping(data.get("usage")))
        reason = mapping(data.get("delta")).get("stop_reason")
        return [self.delta({}, finish_of(reason))] if reason else []

    def stopped(self) -> list[str]:
        usage = [self.chunk([], usage=usage_of(self.prompt_tokens, self.completion_tokens))] if self.usage else []
        return [*usage, f"data: {DONE}"]

    def failed(self, data: dict[str, Any]) -> list[str]:
        error = mapping(data.get("error"))
        return [event({"error": {"message": str(error.get("message") or ""), "type": str(error.get("type") or "")}})]

    def translated(self, data: dict[str, Any]) -> list[str]:
        kind = data.get("type")
        index = whole(data.get("index"))
        if kind == "message_start":
            return self.started(mapping(data.get("message")))
        if kind == "content_block_start":
            return self.opened(index, mapping(data.get("content_block")))
        if kind == "content_block_delta":
            return self.added(index, mapping(data.get("delta")))
        if kind == "content_block_stop":
            return self.closed(index)
        if kind == "message_delta":
            return self.ended(data)
        if kind == "message_stop":
            return self.stopped()
        if kind == "error":
            return self.failed(data)
        return []

    def events(self, events: Iterator[str]) -> Iterator[str]:
        for item in events:
            payload = payload_of(item)
            if not payload:
                continue
            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                yield from self.translated(data)


def wants_usage(body: dict[str, Any]) -> bool:
    options = body.get("stream_options")
    return isinstance(options, dict) and bool(options.get("include_usage"))
