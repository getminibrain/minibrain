from typing import Any

import httpx

from minibrain.providers.chat import (
    ChatAnswer,
    ChatRequest,
    ProviderClient,
    ProviderError,
    classified,
    json_of,
    waited,
    whole,
)
from minibrain.providers.schemas import strict_ready

SCHEMA_NAME = "answer"
LENGTH = "length"
QUOTA_CODES = frozenset({"insufficient_quota", "billing_hard_limit_reached"})


def error_of(data: Any) -> dict[str, Any]:
    found = data.get("error") if isinstance(data, dict) else None
    if isinstance(found, dict):
        return found
    return {"message": found} if isinstance(found, str) else {}


class OpenAIClient(ProviderClient):
    limit_field = "max_completion_tokens"

    def sampling(self, request: ChatRequest) -> dict[str, Any]:
        return {} if request.temperature is None else {"temperature": request.temperature}

    def url(self) -> str:
        return f"{self.endpoint.base_url}/chat/completions"

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.endpoint.key}"}

    def body(self, request: ChatRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.endpoint.model,
            "messages": [dict(message) for message in request.messages],
            self.limit_field: request.max_tokens,
        }
        if request.schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": SCHEMA_NAME, "schema": request.schema, "strict": strict_ready(request.schema)},
            }
        return body | self.sampling(request)

    def answer(self, data: dict[str, Any]) -> ChatAnswer:
        choices = data.get("choices") or []
        choice = choices[0] if choices and isinstance(choices[0], dict) else {}
        message = choice.get("message") or {}
        usage = data.get("usage") or {}
        content = message.get("content")
        refused = bool(message.get("refusal")) and not content
        return ChatAnswer(
            text=content if isinstance(content, str) else "",
            prompt_tokens=whole(usage.get("prompt_tokens")),
            completion_tokens=whole(usage.get("completion_tokens")),
            truncated=choice.get("finish_reason") == LENGTH,
            refused=refused,
        )

    def problem(self, response: httpx.Response) -> ProviderError:
        error = error_of(json_of(response))
        message = self.told(error.get("message") or response.text)
        quota = error.get("code") in QUOTA_CODES or error.get("type") in QUOTA_CODES
        return classified(self.endpoint.label, response.status_code, message, waited(response), quota)


class CompatibleClient(OpenAIClient):
    limit_field = "max_tokens"
    reports_usage = False

    def sampling(self, request: ChatRequest) -> dict[str, Any]:
        return {"temperature": 0 if request.temperature is None else request.temperature}
