from typing import Any

import httpx

from minibrain.providers.chat import (
    ChatAnswer,
    ChatRequest,
    ProviderClient,
    ProviderError,
    classified,
    json_of,
    mapping,
    waited,
    whole,
)
from minibrain.providers.schemas import closed

API_VERSION = "2026-10-21"
TEXT = "text"
MAX_TOKENS = "max_tokens"
REFUSAL = "refusal"
SPEND_LIMIT = "enforced_spend_limit_reached"
BILLING = "billing_error"


class AnthropicClient(ProviderClient):
    def url(self) -> str:
        return f"{self.endpoint.base_url}/messages"

    def headers(self) -> dict[str, str]:
        return {"x-api-key": self.endpoint.key, "anthropic-version": API_VERSION}

    def body(self, request: ChatRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.endpoint.model,
            "max_tokens": request.max_tokens,
            "messages": request.turns,
        }
        if request.system:
            body["system"] = request.system
        if request.temperature is not None:
            body["temperature"] = request.temperature
        if request.schema is not None:
            body["output_config"] = {"format": {"type": "json_schema", "schema": closed(request.schema)}}
        return body

    def answer(self, data: dict[str, Any]) -> ChatAnswer:
        blocks = [block for block in data.get("content") or [] if isinstance(block, dict)]
        text = "".join(str(block.get("text") or "") for block in blocks if block.get("type") == TEXT)
        usage = data.get("usage") or {}
        prompt = sum(
            whole(usage.get(name))
            for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        )
        return ChatAnswer(
            text=text,
            prompt_tokens=prompt,
            completion_tokens=whole(usage.get("output_tokens")),
            truncated=data.get("stop_reason") == MAX_TOKENS,
            refused=data.get("stop_reason") == REFUSAL,
        )

    def problem(self, response: httpx.Response) -> ProviderError:
        error = mapping(mapping(json_of(response)).get("error"))
        details = mapping(error.get("details"))
        message = self.told(error.get("message") or response.text)
        quota = error.get("type") == BILLING or details.get("error_code") == SPEND_LIMIT
        return classified(self.endpoint.label, response.status_code, message, waited(response), quota)
