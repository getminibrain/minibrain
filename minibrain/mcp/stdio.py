import anyio
import httpx
from mcp.server.stdio import stdio_server

from minibrain.mcp.calls import TIMEOUT, Api, api_headers
from minibrain.mcp.server import build_server

URL_ENV = "MINIBRAIN_URL"
KEY_ENV = "MINIBRAIN_API_KEY"
DEFAULT_URL = "http://127.0.0.1:8000"


async def serve(url: str, key: str) -> None:
    async with httpx.AsyncClient(base_url=url.rstrip("/"), headers=api_headers(key), timeout=TIMEOUT) as client:
        api = Api(client)
        server = build_server(lambda _ctx: api)
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())


def run(url: str, key: str) -> None:
    anyio.run(serve, url, key)
