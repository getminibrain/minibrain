import logging

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from starlette.requests import ClientDisconnect

from minibrain.cookies import no_cookies
from minibrain.telemetry.trace import forwarded

FRONT_DOOR_HEADER = "x-minibrain-front-door"
FRONT_DOOR_KEY_ENV = "MINIBRAIN_FRONT_DOOR_KEY"
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)
CLIENT_GONE = 499
METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
BAD_ADDRESS = "The address holds a character an address may not carry."
SERVER_STAMPED = frozenset({"date", "server"})
COORDINATOR_DOWN = "The coordinator is not answering yet; it starts or restarts in a few seconds. Try again."

log = logging.getLogger("minibrain.gateway")


def forwarded_headers(request: Request, key: str) -> list[tuple[bytes, bytes]]:
    peer = request.client.host if request.client else ""
    chain = ", ".join(part for part in (request.headers.get("x-forwarded-for", ""), peer) if part)
    traced = forwarded()
    kept = [
        (name, value)
        for name, value in request.headers.raw
        if name.decode("latin-1").lower() not in HOP_BY_HOP | traced.keys() | {"x-forwarded-for", FRONT_DOOR_HEADER}
    ]
    added = [(b"x-forwarded-for", chain.encode("latin-1")), (FRONT_DOOR_HEADER.encode(), key.encode("latin-1"))]
    added += [(name.encode("latin-1"), value.encode("latin-1")) for name, value in traced.items()]
    if "x-forwarded-proto" not in request.headers:
        added.append((b"x-forwarded-proto", request.url.scheme.encode("latin-1")))
    return kept + added


def as_sent(request: Request) -> httpx.URL:
    raw = request.scope.get("raw_path") or request.url.path.encode()
    query = request.url.query.encode("latin-1")
    return httpx.URL(raw_path=raw + (b"?" + query if query else b""))


def answered_headers(response: httpx.Response) -> list[tuple[bytes, bytes]]:
    dropped = HOP_BY_HOP | SERVER_STAMPED
    return [(name, value) for name, value in response.headers.raw if name.decode("latin-1").lower() not in dropped]


def open_front_door(
    app: FastAPI, coordinator_url: str, key: str, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    timeout = httpx.Timeout(None, connect=10.0)
    client = httpx.AsyncClient(base_url=coordinator_url, timeout=timeout, transport=transport, cookies=no_cookies())
    down = {"now": False}

    async def to_coordinator(request: Request) -> Response:
        try:
            sent = client.build_request(
                request.method, as_sent(request), headers=forwarded_headers(request, key), content=request.stream()
            )
        except httpx.InvalidURL:
            return JSONResponse({"detail": BAD_ADDRESS}, status_code=400)
        try:
            answer = await client.send(sent, stream=True)
        except ClientDisconnect:
            return Response(status_code=CLIENT_GONE)
        except httpx.TransportError as error:
            if not down["now"]:
                log.warning("the front door cannot reach the coordinator: %s", error)
            down["now"] = True
            return JSONResponse({"detail": COORDINATOR_DOWN}, status_code=502, headers={"Retry-After": "2"})
        if down["now"]:
            log.warning("the coordinator answers the front door again")
        down["now"] = False
        response = StreamingResponse(
            answer.aiter_raw(), status_code=answer.status_code, background=BackgroundTask(answer.aclose)
        )
        response.raw_headers = answered_headers(answer)
        return response

    app.add_api_route("/{path:path}", to_coordinator, methods=METHODS, include_in_schema=False)
    app.state.front_door = client
