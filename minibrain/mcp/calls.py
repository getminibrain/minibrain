from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from minibrain.auth.clients import CLIENT_HEADER, MCP_CLIENT

TIMEOUT = httpx.Timeout(120.0, connect=10.0)
JSON_TYPES = ("application/json", "+json")


class ApiRefusal(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def segment(value: str | int) -> str:
    return quote(str(value), safe="@")


def problem_text(item: Any) -> str:
    if not isinstance(item, dict):
        return str(item)
    place = ".".join(str(part) for part in item.get("loc", []) if part != "body")
    message = str(item.get("msg", "invalid"))
    return f"{place}: {message}" if place else message


def detail_of(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text.strip()[:500] or f"HTTP {response.status_code}"
    if not isinstance(body, dict):
        return f"HTTP {response.status_code}"
    detail = body.get("detail")
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        return "; ".join(problem_text(item) for item in detail)
    error = body.get("error")
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"]
    return f"HTTP {response.status_code}"


def api_headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", CLIENT_HEADER: MCP_CLIENT}


@dataclass(frozen=True)
class Api:
    client: httpx.AsyncClient

    async def call(
        self, method: str, path: str, params: dict[str, Any] | None = None, body: Any = None
    ) -> httpx.Response:
        response = await self.client.request(method, path, params=params, json=body)
        if response.status_code >= 400:
            raise ApiRefusal(response.status_code, detail_of(response))
        return response

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return parsed(await self.call("GET", path, params=params))

    async def post(self, path: str, body: Any = None) -> Any:
        return parsed(await self.call("POST", path, body=body))

    async def text(self, path: str) -> str:
        return (await self.call("GET", path)).text


def parsed(response: httpx.Response) -> Any:
    if not response.content:
        return None
    kind = response.headers.get("content-type", "")
    if any(marker in kind for marker in JSON_TYPES):
        return response.json()
    return response.text
