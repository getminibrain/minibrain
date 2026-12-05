import hmac
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import replace
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse, Response, StreamingResponse

from minibrain.base_models import BaseModelSpec
from minibrain.ml.completion import Piece
from minibrain.serve.backend import (
    AdapterRef,
    CompletionRequest,
    EngineUnavailableError,
    Event,
    OutputFormatError,
    ServingBackend,
)
from minibrain.serve.engine import GenerateBody, ndjson
from minibrain.serve.engines import GENERATE_TIMEOUT, EngineBackend, failed
from minibrain.serve.sampling import UnsupportedParameterError
from minibrain.telemetry.trace import forwarded
from minibrain.worker import HttpClient

RELAY_PATH = "/internal/relay/generate"
NO_GATEWAY = (
    "No gateway is set, so the Playground and Test cannot reach a model: set MINIBRAIN_GATEWAY_URL on the "
    "coordinator to a gateway's address"
)


class RelayBody(GenerateBody):
    base: dict[str, Any]
    pool: str | None = None

    def relayed(self) -> CompletionRequest:
        adapter = self.adapter
        found = AdapterRef(adapter.name, adapter.artifact, adapter.base_hash) if adapter is not None else None
        return replace(self.request(BaseModelSpec.from_dict(self.base), found), pool=self.pool)


def events_of(backend: ServingBackend, request: CompletionRequest) -> Iterator[Event]:
    stream = getattr(backend, "stream", None)
    if stream is not None:
        yield from stream(request)
        return
    completion = backend.complete(request)
    yield Piece(content=completion.text, tool_calls=completion.tool_calls, reasoning=completion.reasoning or "")
    yield completion


def relay_router(token: str, backend: Callable[[], ServingBackend]) -> APIRouter:
    router = APIRouter()

    def from_coordinator(authorization: Annotated[str, Header()] = "") -> None:
        given = authorization.removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given.encode(), token.encode()):
            raise HTTPException(status_code=401, detail="only the coordinator relays calls through a gateway")

    @router.post(RELAY_PATH, dependencies=[Depends(from_coordinator)], include_in_schema=False)
    def relay(body: RelayBody) -> Response:
        request = body.relayed()
        serving = backend()
        try:
            if not body.stream:
                return JSONResponse(serving.complete(request).as_dict())
            events = events_of(serving, request)
            first = next(events)
        except EngineUnavailableError as error:
            return JSONResponse({"detail": str(error)}, status_code=503)
        except (OutputFormatError, UnsupportedParameterError) as error:
            return JSONResponse({"detail": str(error)}, status_code=400)
        return StreamingResponse(ndjson(first, events), media_type="application/x-ndjson")

    return router


class RelayBackend(EngineBackend):
    def __init__(
        self,
        gateway_url: str,
        gateway_token: str,
        ask: Callable[[str], None],
        http: HttpClient | None = None,
    ) -> None:
        super().__init__(dict, gateway_token, http or httpx.Client(timeout=GENERATE_TIMEOUT))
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
                response = stack.enter_context(self.http.stream("POST", url, json=body, headers=headers))
                if response.status_code != 200:
                    response.read()
            else:
                response = self.http.request("POST", url, json=body, headers=headers)
        except (httpx.TransportError, OSError) as error:
            stack.close()
            raise EngineUnavailableError(f"no gateway answers at {self.gateway_url}: {error}") from error
        if response.status_code == 503:
            stack.close()
            raise EngineUnavailableError(str(response.json().get("detail") or "no engine is ready"))
        if response.status_code != 200:
            stack.close()
            failed(response)
        return response, stack

    def status(self) -> list[dict[str, Any]]:
        return []


class NoGateway:
    def complete(self, request: CompletionRequest) -> Any:
        raise EngineUnavailableError(NO_GATEWAY)

    def status(self) -> list[dict[str, Any]]:
        return []
