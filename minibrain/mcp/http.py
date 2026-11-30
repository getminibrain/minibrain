from functools import partial
from typing import Any

import anyio
import httpx
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.exceptions import MCPError
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from minibrain.auth.clients import MCP_CLIENT
from minibrain.auth.key_access import KeyCheck, bearer_token, check_key
from minibrain.mcp.calls import TIMEOUT, Api, api_headers
from minibrain.mcp.server import NOT_SIGNED_IN, Context, build_server
from minibrain.telemetry.call import current_call
from minibrain.telemetry.trace import traced

MCP_PATH = "/mcp"
API_STATE = "minibrain_mcp_api"
NO_KEY = "Send a minibrain API key with MCP access as a bearer token: Authorization: Bearer mb_..."
METHODS = ["GET", "POST", "DELETE"]
POST_ONLY = "This MCP server is stateless: send every message as a POST, with no SSE stream to open or session to end"


def checked(state: Any, token: str) -> KeyCheck:
    with state.sessions() as session:
        found = check_key(session, state.auth, token, MCP_CLIENT)
        session.commit()
    return found


def refusal(status: int, detail: str) -> JSONResponse:
    headers = {"WWW-Authenticate": 'Bearer realm="minibrain"'} if status == 401 else None
    return JSONResponse(status_code=status, content={"detail": detail}, headers=headers)


def peer(scope: Scope) -> tuple[str, int]:
    client = scope.get("client")
    return (str(client[0]), int(client[1])) if client else ("127.0.0.1", 0)


def request_api(ctx: Context) -> Api:
    request = ctx.request
    found = getattr(request.state, API_STATE, None) if isinstance(request, Request) else None
    if not isinstance(found, Api):
        raise MCPError(NOT_SIGNED_IN, NO_KEY)
    return found


class McpEndpoint:
    def __init__(self) -> None:
        self.server = build_server(request_api)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        if request.method != "POST":
            response = JSONResponse(status_code=405, content={"detail": POST_ONLY}, headers={"Allow": "POST"})
            await response(scope, receive, send)
            return
        token = bearer_token(request.headers.get("authorization"))
        if token is None:
            await refusal(401, NO_KEY)(scope, receive, send)
            return
        found = await anyio.to_thread.run_sync(partial(checked, scope["app"].state, token))
        if found.unknown is not None or found.refused is not None:
            status, detail = (401, found.unknown) if found.unknown is not None else (403, found.refused or "")
            await refusal(status, detail)(scope, receive, send)
            return
        transport = httpx.ASGITransport(app=scope["app"], raise_app_exceptions=False, client=peer(scope))
        base = str(request.base_url)
        async with httpx.AsyncClient(
            transport=transport, base_url=base, headers=api_headers(token) | traced(current_call()), timeout=TIMEOUT
        ) as client:
            scope.setdefault("state", {})[API_STATE] = Api(client)
            manager = StreamableHTTPSessionManager(self.server, json_response=True, stateless=True)
            async with manager.run():
                await manager.handle_request(scope, receive, send)


def mcp_route() -> Route:
    return Route(MCP_PATH, McpEndpoint(), methods=METHODS, include_in_schema=False)
