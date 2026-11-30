import httpx

from minibrain.providers.anthropic import AnthropicClient
from minibrain.providers.chat import ANTHROPIC, COMPATIBLE, GOOGLE, OPENAI, Endpoint, ProviderClient
from minibrain.providers.google import GoogleClient
from minibrain.providers.openai import CompatibleClient, OpenAIClient

CLIENTS: dict[str, type[ProviderClient]] = {
    OPENAI: OpenAIClient,
    ANTHROPIC: AnthropicClient,
    GOOGLE: GoogleClient,
    COMPATIBLE: CompatibleClient,
}


def client_for(endpoint: Endpoint, http: httpx.Client | None = None) -> ProviderClient:
    return CLIENTS[endpoint.provider](endpoint, http)
