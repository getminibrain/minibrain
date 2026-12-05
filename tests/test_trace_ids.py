import json
import logging
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import anyio
import httpx
import httpx2
import mcp_types as types
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from minibrain.base_models import base_model
from minibrain.gateway.standalone import create_gateway_app
from minibrain.jobs.queue import enqueue
from minibrain.registry.models import Job, RequestLog
from minibrain.serve.engine import create_engine_app
from minibrain.serve.engines import EngineBackend
from minibrain.telemetry.logs import JsonFormatter
from minibrain.telemetry.trace import TraceContext, hop, parsed
from tests.conftest import ENGINE_CALL_TOKEN, ENGINE_CALLS, GATEWAY_TOKEN, FakeBackend, Harness
from tests.test_flow import SLUG, create_with_dataset
from tests.test_gateway import CHAT, servable
from tests.test_mcp import bearer as key_header
from tests.test_mcp import dataset_slug, management_key

TRACE = "4bf92f3577b34da6a3ce929d0e0e4736"
PARENT_SPAN = "00f067aa0ba902b7"
TRACEPARENT = f"00-{TRACE}-{PARENT_SPAN}-01"
BASE = "qwen3-0.6b"
WATCHED = ("uvicorn.access", "minibrain")
FAKE = {"train": "tests.fake_job", "eval": "tests.fake_job"}


class Captured(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.setFormatter(JsonFormatter())
        self.lines: list[dict[str, Any]] = []
        self.guard = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        line = json.loads(self.format(record))
        with self.guard:
            self.lines.append(line)

    def of(self, logger: str) -> list[dict[str, Any]]:
        with self.guard:
            return [line for line in self.lines if line["logger"] == logger]


@pytest.fixture
def captured() -> Iterator[Captured]:
    handler = Captured()
    loggers = [logging.getLogger(name) for name in WATCHED]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    try:
        yield handler
    finally:
        for logger, level in zip(loggers, levels, strict=True):
            logger.removeHandler(handler)
            logger.setLevel(level)


@contextmanager
def serving(app: FastAPI) -> Iterator[str]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, log_level="info", access_log=True))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()


@contextmanager
def engine(harness: Harness, tmp_path: Path) -> Iterator[EngineBackend]:
    app = create_engine_app(
        base_model(BASE),
        "http://coordinator",
        "t",
        tmp_path / "engine",
        backend=FakeBackend(output="billing"),
        http=harness.client,
        call_token=ENGINE_CALL_TOKEN,
    )
    with TestClient(app, headers=ENGINE_CALLS) as client:
        replicas = {BASE: [{"url": "http://testserver", "state": "ready", "pool": "local"}]}
        yield EngineBackend(lambda: replicas, GATEWAY_TOKEN, http=client)


def answered_lines(found: Captured) -> list[dict[str, Any]]:
    return [line for line in found.of("minibrain.engine") if line["message"].startswith("answered")]


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        (TRACEPARENT, TraceContext(TRACE, PARENT_SPAN, "01")),
        (f"01-{TRACE}-{PARENT_SPAN}-00-later-fields", TraceContext(TRACE, PARENT_SPAN, "00")),
        (f"ff-{TRACE}-{PARENT_SPAN}-01", None),
        (f"00-{'0' * 32}-{PARENT_SPAN}-01", None),
        (f"00-{TRACE}-{'0' * 16}-01", None),
        (f"00-{TRACE.upper()}-{PARENT_SPAN}-01", None),
        (f"00-{TRACE}-{PARENT_SPAN}-01-extra", None),
        ("not a traceparent", None),
        (None, None),
    ],
)
def test_traceparent_is_read_as_w3c_trace_context_reads_it(header: str | None, expected: TraceContext | None) -> None:
    assert parsed(header) == expected


def test_each_hop_keeps_the_trace_and_takes_a_new_span() -> None:
    parent = TraceContext(TRACE, PARENT_SPAN, "01")
    child = hop(parent)
    assert (child.trace_id, child.flags) == (TRACE, "01") and child.span_id != PARENT_SPAN
    fresh = hop(None)
    assert len(fresh.trace_id) == 32 and len(fresh.span_id) == 16 and fresh.trace_id != hop(None).trace_id


def test_a_v1_request_carries_its_trace_from_gateway_to_the_engine(
    harness: Harness, tmp_path: Path, captured: Captured
) -> None:
    headers = servable(harness)
    with engine(harness, tmp_path) as backend:
        harness.use_backend(backend)
        harness.gateway.state.gateway_config.poll(0)
        with serving(harness.gateway) as url:
            reply = httpx.post(f"{url}/v1/chat/completions", headers=headers | {"traceparent": TRACEPARENT}, json=CHAT)
    assert reply.status_code == 200, reply.text
    assert reply.headers["x-trace-id"] == TRACE
    request_id = reply.headers["x-request-id"]
    gateway = [line for line in captured.of("uvicorn.access") if line.get("path") == "/v1/chat/completions"]
    assert [(line["trace_id"], line["request_id"]) for line in gateway] == [(TRACE, request_id)]
    assert gateway[0]["span_id"] != PARENT_SPAN
    lines = answered_lines(captured)
    assert [(line["trace_id"], line["request_id"]) for line in lines] == [(TRACE, request_id)]
    assert lines[0]["span_id"] not in (PARENT_SPAN, gateway[0]["span_id"])
    assert "I was charged twice" not in json.dumps(captured.lines)
    harness.flush_logs()
    with harness.sessions() as session:
        assert session.scalar(select(RequestLog.trace_id).where(RequestLog.model == SLUG)) == TRACE
    found = harness.client.get(f"/api/requests?q={TRACE}").json()["items"]
    assert [item["trace_id"] for item in found] == [TRACE]


def test_a_streamed_answer_logs_the_trace_on_the_engine(harness: Harness, tmp_path: Path, captured: Captured) -> None:
    headers = servable(harness)
    with engine(harness, tmp_path) as backend:
        harness.use_backend(backend)
        body = CHAT | {"stream": True}
        reply = harness.client.post("/v1/chat/completions", headers=headers | {"traceparent": TRACEPARENT}, json=body)
    assert reply.status_code == 200 and reply.headers["x-trace-id"] == TRACE
    assert [line["trace_id"] for line in answered_lines(captured)] == [TRACE]


def test_a_request_without_a_traceparent_starts_its_own_trace(
    harness: Harness, tmp_path: Path, captured: Captured
) -> None:
    headers = servable(harness)
    with engine(harness, tmp_path) as backend:
        harness.use_backend(backend)
        first = harness.client.post("/v1/chat/completions", headers=headers, json=CHAT)
        second = harness.client.post("/v1/chat/completions", headers=headers | {"traceparent": "garbage"}, json=CHAT)
    traces = [first.headers["x-trace-id"], second.headers["x-trace-id"]]
    assert all(len(trace) == 32 for trace in traces) and traces[0] != traces[1]
    assert [line["trace_id"] for line in answered_lines(captured)] == traces


def test_the_standalone_gateway_passes_its_trace_to_the_engine_and_to_coordinator(
    harness: Harness, tmp_path: Path, captured: Captured
) -> None:
    headers = servable(harness)
    token = harness.settings.secret("gateway_token")
    with engine(harness, tmp_path) as backend:
        app = create_gateway_app(
            "http://coordinator", token, tmp_path / "gateway", http=harness.client, background=False
        )
        app.state.backend = backend
        assert app.state.gateway_config.poll(0)
        with serving(app) as url:
            reply = httpx.post(f"{url}/v1/chat/completions", headers=headers | {"traceparent": TRACEPARENT}, json=CHAT)
        assert app.state.request_logs.flush() == 1
    assert reply.status_code == 200 and reply.headers["x-trace-id"] == TRACE
    gateway = [line for line in captured.of("uvicorn.access") if line.get("path") == "/v1/chat/completions"]
    assert [line["trace_id"] for line in gateway] == [TRACE]
    assert [line["trace_id"] for line in answered_lines(captured)] == [TRACE]
    with harness.sessions() as session:
        assert session.scalar(select(RequestLog.trace_id)) == TRACE


def test_jobs_carry_the_trace_of_the_request_that_started_them(harness: Harness, captured: Captured) -> None:
    create_with_dataset(harness)
    started = harness.client.post(
        f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100}, headers={"traceparent": TRACEPARENT}
    )
    assert started.status_code == 201, started.text
    assert started.headers["x-trace-id"] == TRACE
    train = harness.client.get(f"/api/jobs?model={SLUG}&kind=train").json()["items"][0]
    assert train["trace_id"] == TRACE
    assert harness.worker(kinds=["train"], modules=FAKE).run_once()
    worker = [line for line in captured.of("minibrain.worker") if line["message"].startswith(("running", "job "))]
    assert [line["trace_id"] for line in worker] == [TRACE, TRACE]
    scoring = harness.client.get(f"/api/jobs?model={SLUG}&kind=eval").json()["items"][0]
    assert scoring["trace_id"] == TRACE
    with harness.sessions() as session:
        assert session.scalar(select(Job.trace_id).where(Job.id == train["id"])) == TRACE
    claimed = harness.claim(["eval"])
    assert claimed is not None and claimed["trace_id"] == TRACE


def test_jobs_started_outside_a_request_have_no_trace(harness: Harness) -> None:
    create_with_dataset(harness)
    with harness.sessions() as session:
        traces = set(session.scalars(select(Job.trace_id)))
    assert None not in traces
    with harness.sessions() as session:
        job = enqueue(session, "eval", {}, idempotency_key=None)
        session.commit()
        assert job.trace_id is None


def test_jobs_an_agent_starts_over_mcp_carry_its_trace(harness: Harness) -> None:
    secret = management_key(harness)["secret"]
    slug = dataset_slug(harness)
    headers = key_header(secret) | {"traceparent": TRACEPARENT}

    async def run() -> types.CallToolResult:
        transport = httpx2.ASGITransport(app=harness.app)
        http = httpx2.AsyncClient(transport=transport, base_url="http://testserver", headers=headers)
        client = streamable_http_client("http://testserver/mcp", http_client=http)
        async with http, Client(client, mode="legacy") as mcp:
            return await mcp.call_tool("add_model", {"name": "Support Triage", "dataset": slug})

    assert not anyio.run(run).is_error
    jobs = harness.client.get("/api/jobs?kind=eval").json()["items"]
    assert [job["trace_id"] for job in jobs] == [TRACE]
