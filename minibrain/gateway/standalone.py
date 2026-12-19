import asyncio
import logging
import socket
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import PlainTextResponse, Response

from minibrain.api.access import KnownHost, SecurityHeaders
from minibrain.auth.hosts import load_hosts
from minibrain.body_gate import RELAY_PREFIX, BodyGate, gateway_known
from minibrain.body_limit import limit_bodies
from minibrain.data.feedback import Submission
from minibrain.gateway import routes
from minibrain.gateway.capacity import Generations
from minibrain.gateway.config import (
    REPORT_SECONDS,
    GatewayConfig,
    RemoteConfig,
    gateway_id,
    hold_of,
    served_bases,
    stream_minutes,
)
from minibrain.gateway.errors import OpenAIError, Unavailable, invalid_body, openai_error, unavailable_answer
from minibrain.gateway.front_door import open_front_door
from minibrain.gateway.logs import LogBuffer, LogEntry
from minibrain.gateway.relay import relay_router
from minibrain.lifecycle import Loop, joined, started
from minibrain.providers.chat import TIMEOUT
from minibrain.releases import version_headers
from minibrain.retrieval.service import RemoteRetriever
from minibrain.serve.backend import ServingBackend
from minibrain.serve.engines import DemandBackend, Demanded, EngineBackend
from minibrain.settings import GATEWAY_CONCURRENCY
from minibrain.telemetry.context import RequestContext
from minibrain.telemetry.logs import configure_logging
from minibrain.telemetry.prometheus import load_metrics_access, metrics_response
from minibrain.telemetry.setup import gateway_telemetry
from minibrain.telemetry.trace import forwarded
from minibrain.upstream.forward import RemoteForwarder
from minibrain.worker import HttpClient

UPSTREAM_TIMEOUT = httpx.Timeout((TIMEOUT.read or 180.0) + 10, connect=10.0)

log = logging.getLogger("minibrain.gateway")


def create_gateway_app(
    coordinator_url: str,
    token: str,
    home: Path,
    http: HttpClient | None = None,
    backend: ServingBackend | None = None,
    background: bool = True,
    concurrency: int = GATEWAY_CONCURRENCY,
    front_door: str | None = None,
    zone: str | None = None,
    address: str | None = None,
) -> FastAPI:
    client: HttpClient = http or httpx.Client(base_url=coordinator_url, timeout=httpx.Timeout(60.0, connect=10.0))
    headers = {"Authorization": f"Bearer {token}"} | version_headers()

    def fetch(version: str, wait: float) -> GatewayConfig | None:
        response = client.request("GET", f"/internal/gateway/config?version={version}&wait={wait}", headers=headers)
        if response.status_code == 304:
            return None
        response.raise_for_status()
        return GatewayConfig.from_json(response.text)

    def ship(batch: list[LogEntry]) -> None:
        body = {"entries": [entry.as_json() for entry in batch]}
        client.request("POST", "/internal/gateway/logs", json=body, headers=headers).raise_for_status()

    def retrieve(body: dict[str, Any]) -> list[dict[str, Any]]:
        response = client.request("POST", "/internal/gateway/retrieve", json=body, headers=headers)
        response.raise_for_status()
        return list(response.json()["hits"])

    def send_feedback(submission: Submission) -> int:
        try:
            sent = headers | forwarded()
            response = client.request("POST", "/internal/gateway/feedback", json=asdict(submission), headers=sent)
        except Exception as error:
            detail = "the coordinator is unreachable, so the feedback was not stored; send it again"
            raise HTTPException(status_code=503, detail=detail) from error
        if response.status_code in (404, 422):
            raise HTTPException(status_code=response.status_code, detail=response.json().get("detail"))
        response.raise_for_status()
        return int(response.json()["id"])

    def ask(base: str, pool: str | None) -> Demanded:
        try:
            body = {"base": base, "pool": pool}
            response = client.request("POST", "/internal/gateway/demand", json=body, headers=headers)
        except Exception:
            return Demanded(False)
        if response.status_code != 200:
            return Demanded(False)
        found = response.json()
        return Demanded(
            bool(found.get("starts")),
            found.get("reason"),
            found.get("waiting_for"),
            found.get("failure"),
            found.get("held_by"),
        )

    identity = {"id": gateway_id("gateway"), "host": socket.gethostname(), "address": address, "zone": zone}
    reported: dict[str, Any] = {"version": "", "at": 0.0}

    def report(config: GatewayConfig) -> None:
        if config.version == reported["version"] and time.monotonic() - reported["at"] < REPORT_SECONDS:
            return
        body = identity | {"version": config.version, "routes": sorted(config.routes), "bases": served_bases(config)}
        try:
            client.request("POST", "/internal/gateway/gateways", json=body, headers=headers).raise_for_status()
        except Exception:
            log.warning("could not tell the coordinator which config this gateway serves")
            return
        reported.update(version=config.version, at=time.monotonic())

    source = RemoteConfig(fetch, home / "gateway-config.json", coordinator_url, report)
    logs = LogBuffer(ship)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        stop = threading.Event()
        loops: list[Loop] = [
            (source.follow, (stop,)),
            (logs.flush_forever, (stop,)),
            (app.state.telemetry.refresh_forever, (stop,)),
        ]
        if isinstance(serving, EngineBackend):
            loops.append((serving.probe_forever, (stop,)))
        threads = started(loops) if background else []
        yield
        stop.set()
        await asyncio.to_thread(joined, threads)
        try:
            logs.flush()
        except Exception:
            log.warning("request logs not yet sent to the coordinator were lost at shutdown")
        app.state.telemetry.shutdown()

    app = FastAPI(title="minibrain gateway", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.gateway_config = source
    app.state.request_logs = logs
    app.state.generations = Generations(concurrency, stream_minutes=stream_minutes(source.current))
    app.state.feedback = send_feedback
    app.state.upstream = RemoteForwarder(http or httpx.Client(base_url=coordinator_url, timeout=UPSTREAM_TIMEOUT))
    app.state.retriever = RemoteRetriever(retrieve)
    serving = backend or DemandBackend(
        lambda: source.current().engines,
        token,
        ask,
        trust=lambda: source.current().engine_tls,
        zone=zone,
        holds=lambda key, pool: hold_of(source.current(), key, pool),
    )
    app.state.backend = serving
    app.state.metrics_access = load_metrics_access()
    app.state.telemetry = gateway_telemetry(app.state.metrics_access, lambda: source.current().telemetry)
    app.state.telemetry.refresh()
    app.add_exception_handler(OpenAIError, openai_error)
    app.add_exception_handler(Unavailable, unavailable_answer)
    app.add_exception_handler(RequestValidationError, invalid_body)
    limit_bodies(app)
    known = gateway_known(lambda: source.current().keys, token)
    app.add_middleware(BodyGate, known=known, checked=("/v1/", RELAY_PREFIX))
    app.add_middleware(RequestContext)
    app.add_middleware(KnownHost, hosts=load_hosts())
    app.add_middleware(SecurityHeaders)
    app.include_router(routes.router)
    app.include_router(relay_router(token))
    own = "/gateway" if front_door is not None else ""

    @app.get(f"{own}/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get(f"{own}/readyz")
    def readyz(request: Request) -> dict[str, str]:
        version = request.app.state.gateway_config.current().version
        if version == "empty":
            raise HTTPException(status_code=503, detail="no config yet")
        problem = request.app.state.gateway_config.serving_problem()
        if problem is not None:
            raise HTTPException(status_code=503, detail=problem)
        return {"status": "ready", "config": version}

    @app.get(f"{own}/metrics", response_class=PlainTextResponse)
    def metrics(request: Request) -> Response:
        return metrics_response(request)

    if front_door is not None:
        open_front_door(app, coordinator_url, front_door)
    return app
