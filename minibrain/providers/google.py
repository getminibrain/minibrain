from typing import Any

import httpx

from minibrain.providers.chat import (
    ASSISTANT,
    ChatAnswer,
    ChatRequest,
    ProviderClient,
    ProviderError,
    classified,
    json_of,
    listing,
    mapping,
    waited,
    whole,
)

MODEL_ROLE = "model"
USER_ROLE = "user"
JSON_TYPE = "application/json"
MAX_TOKENS = "MAX_TOKENS"
BLOCKED = frozenset({"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"})
KEY_REASONS = frozenset({"API_KEY_INVALID", "API_KEY_EXPIRED"})


def model_path(model: str) -> str:
    return model.removeprefix("models/")


def reasons_of(error: dict[str, Any]) -> set[str]:
    details = [mapping(item) for item in listing(error.get("details"))]
    return {str(item["reason"]) for item in details if item.get("reason")}


class GoogleClient(ProviderClient):
    def forward_url(self) -> str:
        return f"{self.endpoint.base_url}/openai/chat/completions"

    def url(self) -> str:
        return f"{self.endpoint.base_url}/models/{model_path(self.endpoint.model)}:generateContent"

    def headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self.endpoint.key}

    def body(self, request: ChatRequest) -> dict[str, Any]:
        config: dict[str, Any] = {"maxOutputTokens": request.max_tokens}
        if request.temperature is not None:
            config["temperature"] = request.temperature
        if request.schema is not None:
            config |= {"responseMimeType": JSON_TYPE, "responseJsonSchema": request.schema}
        body: dict[str, Any] = {
            "contents": [
                {
                    "role": MODEL_ROLE if turn["role"] == ASSISTANT else USER_ROLE,
                    "parts": [{"text": turn["content"]}],
                }
                for turn in request.turns
            ],
            "generationConfig": config,
        }
        if request.system:
            body["systemInstruction"] = {"parts": [{"text": request.system}]}
        return body

    def answer(self, data: dict[str, Any]) -> ChatAnswer:
        candidates = [item for item in data.get("candidates") or [] if isinstance(item, dict)]
        candidate = candidates[0] if candidates else {}
        parts = [part for part in (candidate.get("content") or {}).get("parts") or [] if isinstance(part, dict)]
        text = "".join(str(part.get("text") or "") for part in parts if not part.get("thought"))
        usage = data.get("usageMetadata") or {}
        reason = candidate.get("finishReason")
        blocked = bool((data.get("promptFeedback") or {}).get("blockReason")) and not candidates
        return ChatAnswer(
            text=text,
            prompt_tokens=whole(usage.get("promptTokenCount")),
            completion_tokens=whole(usage.get("candidatesTokenCount")) + whole(usage.get("thoughtsTokenCount")),
            truncated=reason == MAX_TOKENS,
            refused=blocked or reason in BLOCKED,
        )

    def problem(self, response: httpx.Response) -> ProviderError:
        error = mapping(mapping(json_of(response)).get("error"))
        message = self.told(error.get("message") or response.text)
        status = response.status_code
        if reasons_of(error) & KEY_REASONS:
            status = 401
        return classified(self.endpoint.label, status, message, waited(response))
