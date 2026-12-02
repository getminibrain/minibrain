import httpx

from minibrain.providers.anthropic import AnthropicClient
from minibrain.providers.bedrock import ACCESS_KEY, API_KEY, BedrockClient, regional_url
from minibrain.providers.chat import (
    ANTHROPIC,
    BEDROCK,
    COMPATIBLE,
    DEFAULT_URLS,
    GOOGLE,
    OPENAI,
    Endpoint,
    ProviderClient,
)
from minibrain.providers.google import GoogleClient
from minibrain.providers.openai import CompatibleClient, OpenAIClient

CLIENTS: dict[str, type[ProviderClient]] = {
    OPENAI: OpenAIClient,
    ANTHROPIC: AnthropicClient,
    GOOGLE: GoogleClient,
    BEDROCK: BedrockClient,
    COMPATIBLE: CompatibleClient,
}
REGIONAL = frozenset({BEDROCK})
SIGNED = frozenset({BEDROCK})


def client_for(endpoint: Endpoint, http: httpx.Client | None = None) -> ProviderClient:
    return CLIENTS[endpoint.provider](endpoint, http)


def regional(provider: str) -> bool:
    return provider in REGIONAL


def auths_of(provider: str) -> tuple[str, ...]:
    return (API_KEY, ACCESS_KEY) if provider in SIGNED else (API_KEY,)


def default_url(provider: str, region: str | None) -> str:
    if regional(provider):
        return regional_url(region) if region else ""
    return DEFAULT_URLS.get(provider, "")


def public_url(provider: str, url: str) -> bool:
    return not regional(provider) and url == DEFAULT_URLS.get(provider)
