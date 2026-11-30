import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

OPENAI = "openai"
ANTHROPIC = "anthropic"
GOOGLE = "google"
COMPATIBLE = "openai_compatible"
PROVIDERS = (OPENAI, ANTHROPIC, GOOGLE, COMPATIBLE)
PROVIDER_LABELS = {OPENAI: "OpenAI", ANTHROPIC: "Anthropic", GOOGLE: "Google", COMPATIBLE: "OpenAI-compatible"}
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


def scrubbed(text: str, key: str) -> str:
    cleaned = " ".join(str(text).split())
    if key:
        cleaned = cleaned.replace(key, HIDDEN)
    return cleaned[:MESSAGE_CHARACTERS]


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
    def __init__(self, endpoint: Endpoint, http: httpx.Client | None = None) -> None:
        self.endpoint = endpoint
        self.http = http or httpx.Client(timeout=TIMEOUT, follow_redirects=False)

    def url(self) -> str:
        raise NotImplementedError

    def headers(self) -> dict[str, str]:
        raise NotImplementedError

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
            response = self.http.post(self.url(), headers=self.headers(), json=self.body(request))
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
