import hmac
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import replace
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from minibrain.base_models import BaseModelSpec
from minibrain.gateway.errors import RELAY_ONLY
from minibrain.ml.completion import Piece
from minibrain.releases import refusal
from minibrain.serve.backend import (
    UNFINISHED,
    AdapterRef,
    CompletionRequest,
    EngineUnavailableError,
    Event,
    OutputFormatError,
    ServingBackend,
)
from minibrain.serve.engine import GenerateBody, ndjson
from minibrain.serve.engines import DRAIN_TIMEOUT, GENERATE_TIMEOUT, EngineBackend, failed
from minibrain.serve.sampling import UnsupportedParameterError
from minibrain.telemetry.trace import forwarded
from minibrain.worker import HttpClient

RELAY_PATH = "/internal/relay/generate"
DRAIN_PATH = "/internal/relay/drain"
NO_GATEWAY = (
    "No gateway is set, so the Playground and stopping models cannot reach an engine: set "
    "MINIBRAIN_GATEWAY_URL on the coordinator to a gateway's address"
)


class RelayBody(GenerateBody):
    base: dict[str, Any]
    pool: str | None = None

    def relayed(self) -> CompletionRequest:
        adapter = self.adapter
        found = AdapterRef(adapter.name, adapter.artifact, adapter.base_hash) if adapter is not None else None
        return replace(self.request(BaseModelSpec.from_dict(self.base), found), pool=self.pool)


class DrainBody(BaseModel):
    url: str = Field(max_length=300)
    pool: str = Field(max_length=63)
    routes: list[str] = Field(default=[], max_length=1000)
    adapters: list[str] = Field(default=[], max_length=1000)


def events_of(backend: ServingBackend, request: CompletionRequest) -> Iterator[Event]:
    stream = getattr(backend, "stream", None)
    if stream is not None:
        yield from stream(request)
        return
    completion = backend.complete(request)
    yield Piece(content=completion.text, tool_calls=completion.tool_calls, reasoning=completion.reasoning or "")
    yield completion


def relay_router(token: str) -> APIRouter:
    router = APIRouter()

    def from_coordinator(authorization: Annotated[str, Header()] = "") -> None:
        given = authorization.removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given.encode(), token.encode()):
            raise HTTPException(status_code=401, detail=RELAY_ONLY)

    @router.post(RELAY_PATH, dependencies=[Depends(from_coordinator)], include_in_schema=False)
    def relay(body: RelayBody, incoming: Request) -> Response:
        request = body.relayed()
        serving: ServingBackend = incoming.app.state.backend
        try:
            if not body.stream:
                return JSONResponse(serving.complete(request).as_dict())
            events = events_of(serving, request)
            first = next(events, None)
            if first is None:
                raise EngineUnavailableError(UNFINISHED)
        except EngineUnavailableError as error:
            return JSONResponse({"detail": str(error)}, status_code=503)
        except (OutputFormatError, UnsupportedParameterError) as error:
            return JSONResponse({"detail": str(error)}, status_code=400)
        return StreamingResponse(ndjson(first, events), media_type="application/x-ndjson")

    @router.post(DRAIN_PATH, dependencies=[Depends(from_coordinator)], include_in_schema=False)
    def drain(body: DrainBody, incoming: Request) -> dict[str, Any]:
        drains = getattr(incoming.app.state.backend, "drain", None)
        if drains is None:
            raise HTTPException(status_code=503, detail="this gateway does not reach engines")
        try:
            return dict(drains(body.url, body.pool, body.routes, body.adapters))
        except LookupError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (httpx.HTTPError, OSError) as error:
            raise HTTPException(status_code=502, detail=f"the engine at {body.url} did not answer: {error}") from error

    return router


class RelayBackend(EngineBackend):
    def __init__(
        self,
        gateway_url: str,
        gateway_token: str,
        ask: Callable[[str], None],
        http: HttpClient | None = None,
    ) -> None:
        relay = http or httpx.Client(timeout=GENERATE_TIMEOUT)
        super().__init__(dict, gateway_token, relay)
        self.relay = relay
        self.gateway_url = gateway_url.rstrip("/")
        self.ask = ask

    def opened(self, request: CompletionRequest, stream: bool) -> tuple[Any, ExitStack]:
        self.ask(request.base.key)
        body = self.body_of(request) | {"base": request.base.as_dict(), "pool": request.pool, "stream": stream}
        headers = {"Authorization": f"Bearer {self.gateway_token}"} | forwarded()
        stack = ExitStack()
        url = f"{self.gateway_url}{RELAY_PATH}"
        try:
            if stream:
                response = stack.enter_context(self.relay.stream("POST", url, json=body, headers=headers))
                if response.status_code != 200:
                    response.read()
            else:
                response = self.relay.request("POST", url, json=body, headers=headers)
        except (httpx.TransportError, OSError) as error:
            stack.close()
            raise EngineUnavailableError(f"no gateway answers at {self.gateway_url}: {error}") from error
        if response.status_code == 503:
            stack.close()
            raise EngineUnavailableError(str(response.json().get("detail") or "no engine is ready"))
        if response.status_code != 200:
            stack.close()
            failed(response, request.base.key)
        return response, stack

    def status(self) -> list[dict[str, Any]]:
        return []


class GatewayDrain:
    def __init__(self, gateway_url: str, gateway_token: str, http: HttpClient | None = None) -> None:
        self.url = f"{gateway_url.rstrip('/')}{DRAIN_PATH}"
        self.headers = {"Authorization": f"Bearer {gateway_token}"}
        self.http: HttpClient = http or httpx.Client(timeout=DRAIN_TIMEOUT)

    def __call__(self, url: str, pool: str, routes: list[str], adapters: list[str]) -> dict[str, Any]:
        body = {"url": url, "pool": pool, "routes": routes, "adapters": adapters}
        try:
            response = self.http.request("POST", self.url, json=body, headers=self.headers)
        except (httpx.TransportError, OSError) as error:
            raise EngineUnavailableError(f"no gateway answers at {self.url}: {error}") from error
        if response.status_code != 200:
            raise EngineUnavailableError(refusal(response))
        return dict(response.json())


def no_gateway_drain(url: str, pool: str, routes: list[str], adapters: list[str]) -> dict[str, Any]:
    raise EngineUnavailableError(NO_GATEWAY)


class NoGateway:
    def complete(self, request: CompletionRequest) -> Any:
        raise EngineUnavailableError(NO_GATEWAY)

    def status(self) -> list[dict[str, Any]]:
        return []
