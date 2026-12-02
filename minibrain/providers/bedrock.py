import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials

from minibrain.providers.anthropic import API_VERSION, AnthropicClient
from minibrain.providers.chat import ProviderError, classified, json_of, mapping, waited
from minibrain.providers.translate import StreamTranslation, completion_of, messages_body, wants_usage

SERVICE = "bedrock-mantle"
MESSAGES_PATH = "/anthropic/v1/messages"
REGIONAL_URL = "https://bedrock-mantle.{region}.api.aws"
REGION = re.compile(r"^[a-z]{2}(?:-[a-z]+)+-\d{1,2}$")
FIRST_VERSION = "2023-06-01"
CURRENT = re.compile(r"claude-(?:fable|mythos|(?:opus|sonnet|haiku)-(?:[5-9]|4-[7-9]))")
QUOTA_TYPES = ("ServiceQuotaExceededException",)
ERROR_TYPE = "x-amzn-errortype"
API_KEY = "api_key"
ACCESS_KEY = "access_key"
AUTHS = (API_KEY, ACCESS_KEY)


@dataclass(frozen=True)
class AwsKeys:
    access_key_id: str
    secret_access_key: str = field(repr=False)
    session_token: str = field(default="", repr=False)

    def sealed(self) -> str:
        return json.dumps(
            {
                "access_key_id": self.access_key_id,
                "secret_access_key": self.secret_access_key,
                "session_token": self.session_token,
            }
        )


def aws_keys(key: str) -> AwsKeys | None:
    try:
        found = json.loads(key)
    except ValueError:
        return None
    if not isinstance(found, dict) or not found.get("access_key_id") or not found.get("secret_access_key"):
        return None
    return AwsKeys(str(found["access_key_id"]), str(found["secret_access_key"]), str(found.get("session_token") or ""))


def regional_url(region: str) -> str:
    return REGIONAL_URL.format(region=region)


def api_version(model: str) -> str:
    return API_VERSION if CURRENT.search(model) else FIRST_VERSION


def signed_with(keys: AwsKeys, region: str, url: str, headers: dict[str, str], content: bytes) -> dict[str, str]:
    request = AWSRequest(method="POST", url=url, data=content, headers=headers)
    credentials = Credentials(keys.access_key_id, keys.secret_access_key, keys.session_token or None)
    SigV4Auth(credentials, SERVICE, region).add_auth(request)
    return dict(request.headers.items())


class BedrockClient(AnthropicClient):
    def url(self) -> str:
        return f"{self.endpoint.base_url}{MESSAGES_PATH}"

    def headers(self) -> dict[str, str]:
        return {"anthropic-version": api_version(self.endpoint.model)}

    def signed(self, url: str, headers: dict[str, str], content: bytes) -> dict[str, str]:
        keys = aws_keys(self.endpoint.key)
        if keys is None:
            return headers | {"Authorization": f"Bearer {self.endpoint.key}"}
        if not self.endpoint.region:
            raise ProviderError(f"{self.endpoint.label} needs a region to sign requests", fatal=True)
        return signed_with(keys, self.endpoint.region, url, headers, content)

    def forward_url(self) -> str:
        return self.url()

    def forward_headers(self) -> dict[str, str]:
        return self.headers()

    def forward_body(self, body: dict[str, Any]) -> dict[str, Any]:
        return messages_body(body, self.endpoint.model)

    def forward_answer(self, data: dict[str, Any]) -> dict[str, Any]:
        return completion_of(data, self.endpoint.model)

    def forward_events(self, events: Iterator[str], body: dict[str, Any]) -> Iterator[str]:
        return StreamTranslation(self.endpoint.model, wants_usage(body)).events(events)

    def problem(self, response: httpx.Response) -> ProviderError:
        data = mapping(json_of(response))
        if "error" in data:
            return super().problem(response)
        kind = response.headers.get(ERROR_TYPE, "").split(":", 1)[0]
        message = self.told(data.get("message") or data.get("Message") or response.text)
        quota = kind in QUOTA_TYPES
        return classified(self.endpoint.label, response.status_code, message, waited(response), quota)
