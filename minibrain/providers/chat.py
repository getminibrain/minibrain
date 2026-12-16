import json
import random
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from minibrain.cookies import no_cookies
from minibrain.pinned_http import PinnedTransport

OPENAI = "openai"
ANTHROPIC = "anthropic"
GOOGLE = "google"
BEDROCK = "bedrock"
COMPATIBLE = "openai_compatible"
PROVIDERS = (OPENAI, ANTHROPIC, GOOGLE, BEDROCK, COMPATIBLE)
PROVIDER_LABELS = {
    OPENAI: "OpenAI",
    ANTHROPIC: "Anthropic",
    GOOGLE: "Google",
    BEDROCK: "Amazon Bedrock",
    COMPATIBLE: "OpenAI-compatible",
}
DEFAULT_URLS = {
    OPENAI: "https://api.openai.com/v1",
    ANTHROPIC: "https://api.anthropic.com/v1",
    GOOGLE: "https://generativelanguage.googleapis.com/v1beta",
}
SYSTEM = "system"
USER = "user"
ASSISTANT = "assistant"
TIMEOUT = httpx.Timeout(180.0, connect=15.0)
MESSAGE_CHARACTERS = 300
ATTEMPTS = 6
FIRST_DELAY = 1.0
LONGEST_DELAY = 60.0
HIDDEN = "***"
JSON_TYPE = "application/json"

Message = dict[str, str]


class ProviderError(Exception):
    def __init__(
        self,
        message: str,
        status: int | None = None,
        retry: bool = False,
        fatal: bool = False,
        wait: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry = retry
        self.fatal = fatal
        self.wait = wait


@dataclass(frozen=True)
class Endpoint:
    provider: str
    base_url: str
    model: str
    key: str = field(repr=False)
    region: str = ""

    @property
    def label(self) -> str:
        return PROVIDER_LABELS.get(self.provider, self.provider)

    @property
    def host(self) -> str:
        return urlparse(self.base_url).hostname or self.base_url


@dataclass(frozen=True)
class ChatRequest:
    messages: tuple[Message, ...]
    max_tokens: int
    schema: dict[str, Any] | None = None
    temperature: float | None = None

    @property
    def system(self) -> str:
        return "\n\n".join(message["content"] for message in self.messages if message["role"] == SYSTEM)

    @property
    def turns(self) -> list[Message]:
        return [
            {"role": message["role"], "content": message["content"]}
            for message in self.messages
            if message["role"] != SYSTEM
        ]


@dataclass(frozen=True)
class ChatAnswer:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    truncated: bool = False
    refused: bool = False


class ChatClient(Protocol):
    endpoint: Endpoint

    def chat(self, request: ChatRequest) -> ChatAnswer: ...


def mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def listing(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def whole(value: Any) -> int:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0


def secrets_of(key: str) -> list[str]:
    if not key:
        return []
    try:
        found = json.loads(key)
    except ValueError:
        return [key]
    parts = [value for value in found.values() if isinstance(value, str) and value] if isinstance(found, dict) else []
    return [key, *parts]


def scrubbed(text: str, key: str) -> str:
    cleaned = " ".join(str(text).split())
    for secret in sorted(secrets_of(key), key=len, reverse=True):
        cleaned = cleaned.replace(secret, HIDDEN)
    return cleaned[:MESSAGE_CHARACTERS]


def dumped(body: dict[str, Any]) -> bytes:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def waited(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after", "").strip()
    try:
        seconds = float(raw)
    except ValueError:
        return None
    return max(0.0, min(seconds, LONGEST_DELAY))


def json_of(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def classified(label: str, status: int, message: str, wait: float | None, quota: bool = False) -> ProviderError:
    told = f": {message}" if message else ""
    if status in (401, 403):
        return ProviderError(f"{label} refused the key ({status}){told}", status, fatal=True)
    if status == 402 or quota:
        return ProviderError(
            f"{label} says the account is out of credit or over its limit ({status}){told}", status, fatal=True
        )
    if status == 404:
        return ProviderError(f"{label} does not know this model or address ({status}){told}", status, fatal=True)
    if status == 429:
        return ProviderError(f"{label} is rate limiting this key ({status}){told}", status, retry=True, wait=wait)
    if status in (408, 409) or status >= 500:
        return ProviderError(f"{label} had a problem ({status}){told}", status, retry=True, wait=wait)
    return ProviderError(f"{label} refused this request ({status}){told}", status)


class ProviderClient:
    reports_usage = True

    def __init__(self, endpoint: Endpoint, http: httpx.Client | None = None) -> None:
        self.endpoint = endpoint
        self.http = http or httpx.Client(
            transport=PinnedTransport(loopback=True),
            timeout=TIMEOUT,
            follow_redirects=False,
            trust_env=False,
            cookies=no_cookies(),
        )

    def url(self) -> str:
        raise NotImplementedError

    def headers(self) -> dict[str, str]:
        raise NotImplementedError

    def signed(self, url: str, headers: dict[str, str], content: bytes) -> dict[str, str]:
        return headers

    def posted(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> httpx.Request:
        content = dumped(body)
        sent = self.signed(url, {"content-type": JSON_TYPE} | headers, content)
        return self.http.build_request("POST", url, content=content, headers=sent)

    def body(self, request: ChatRequest) -> dict[str, Any]:
        raise NotImplementedError

    def answer(self, data: dict[str, Any]) -> ChatAnswer:
        raise NotImplementedError

    def problem(self, response: httpx.Response) -> ProviderError:
        raise NotImplementedError

    def told(self, text: Any) -> str:
        return scrubbed(str(text or ""), self.endpoint.key)

    def chat(self, request: ChatRequest) -> ChatAnswer:
        label = self.endpoint.label
        started = time.monotonic()
        try:
            response = self.http.send(self.posted(self.url(), self.headers(), self.body(request)))
        except httpx.TimeoutException as error:
            raise ProviderError(f"{label} did not answer in time", retry=True) from error
        except httpx.TransportError as error:
            reason = self.told(error) or type(error).__name__
            raise ProviderError(f"could not reach {self.endpoint.host}: {reason}", retry=True) from error
        if response.status_code >= 300:
            raise self.problem(response)
        data = json_of(response)
        if not isinstance(data, dict):
            raise ProviderError(f"{label} answered with something that is not JSON", response.status_code, retry=True)
        return replace(self.answer(data), seconds=time.monotonic() - started)

    def forward_url(self) -> str:
        return f"{self.endpoint.base_url}/chat/completions"

    def forward_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.endpoint.key}"}

    def forward_body(self, body: dict[str, Any]) -> dict[str, Any]:
        return body

    def forwarded(self, body: dict[str, Any]) -> httpx.Request:
        return self.posted(self.forward_url(), self.forward_headers(), self.forward_body(body))

    def forward_answer(self, data: dict[str, Any]) -> dict[str, Any]:
        return data

    def forward_events(self, events: Iterator[str], body: dict[str, Any]) -> Iterator[str]:
        return events

    def close(self) -> None:
        self.http.close()


def delay_for(error: ProviderError, attempt: int, jitter: Callable[[], float]) -> float:
    if error.wait is not None:
        return error.wait
    return min(LONGEST_DELAY, FIRST_DELAY * 2 ** (attempt - 1)) * (0.5 + jitter() / 2)


def with_retries(
    call: Callable[[], ChatAnswer],
    attempts: int = ATTEMPTS,
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[], float] = random.random,
) -> ChatAnswer:
    attempt = 0
    while True:
        try:
            return call()
        except ProviderError as error:
            attempt += 1
            if not error.retry or attempt >= attempts:
                raise
            sleep(delay_for(error, attempt, jitter))


def provider_label(provider: str) -> str:
    return PROVIDER_LABELS.get(provider, provider)
