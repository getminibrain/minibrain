import logging
import posixpath
import shutil
import tempfile
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from starlette.requests import ClientDisconnect

from minibrain.cookies import no_cookies
from minibrain.gateway.front_door import CLIENT_GONE, HOP_BY_HOP, METHODS, answered_headers
from minibrain.releases import version_headers

SOCKET_NAME = "engines.sock"
WORKER_URL = "http://worker"
ENGINE_PATHS = (
    "/internal/gateway/engines",
    "/internal/gateway/certificates",
    "/internal/gateway/bases",
    "/internal/gateway/artifacts",
)
NOT_FOR_ENGINES = "an engine reaches only its state, weights, adapters and certificate through its worker"
START_SECONDS = 10.0

log = logging.getLogger("minibrain.host")


def for_engines(path: str) -> bool:
    if "%" in path or posixpath.normpath(path) != path:
        return False
    return any(path == allowed or path.startswith(f"{allowed}/") for allowed in ENGINE_PATHS)


def passed_headers(request: Request) -> list[tuple[bytes, bytes]]:
    dropped = HOP_BY_HOP | {"host"}
    return [(name, value) for name, value in request.headers.raw if name.decode("latin-1").lower() not in dropped]


def engine_socket_app(coordinator_url: str, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    client = httpx.AsyncClient(
        base_url=coordinator_url,
        timeout=httpx.Timeout(None, connect=10.0),
        transport=transport,
        cookies=no_cookies(),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await client.aclose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.client = client

    async def to_coordinator(request: Request) -> Response:
        if not for_engines(request.url.path):
            return JSONResponse({"detail": NOT_FOR_ENGINES}, status_code=404)
        url = httpx.URL(path=request.url.path, query=request.url.query.encode("latin-1"))
        sent = client.build_request(request.method, url, headers=passed_headers(request), content=request.stream())
        try:
            answer = await client.send(sent, stream=True)
        except ClientDisconnect:
            return Response(status_code=CLIENT_GONE)
        except httpx.TransportError as error:
            detail = f"the worker cannot reach the coordinator at {coordinator_url}: {error}"
            return JSONResponse({"detail": detail}, status_code=502)
        response = StreamingResponse(
            answer.aiter_raw(), status_code=answer.status_code, background=BackgroundTask(answer.aclose)
        )
        response.raw_headers = answered_headers(answer)
        return response

    app.add_api_route("/{path:path}", to_coordinator, methods=METHODS, include_in_schema=False)
    return app


def engine_client(socket: str) -> httpx.Client:
    return httpx.Client(
        base_url=WORKER_URL,
        transport=httpx.HTTPTransport(uds=socket),
        timeout=httpx.Timeout(120.0, connect=10.0),
        headers=version_headers(),
    )


class EngineSocket:
    def __init__(self, coordinator_url: str) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="minibrain-"))
        self.path = self.folder / SOCKET_NAME
        config = uvicorn.Config(
            engine_socket_app(coordinator_url), uds=str(self.path), log_level="warning", access_log=False
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self) -> str:
        self.thread.start()
        deadline = time.monotonic() + START_SECONDS
        while not self.server.started and self.thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not self.server.started:
            raise RuntimeError(f"the worker could not open its engine socket at {self.path}")
        return str(self.path)

    def stop(self) -> None:
        self.server.should_exit = True
        if self.thread.is_alive():
            self.thread.join(timeout=5.0)
        shutil.rmtree(self.folder, ignore_errors=True)
