import asyncio
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from minibrain import app as coordinator
from minibrain.gateway.logs import LogEntry
from minibrain.gateway.standalone import create_gateway_app
from minibrain.registry.models import now
from tests.conftest import FakeBackend
from tests.test_gateway import Down


class Recorded(Down):
    def __init__(self) -> None:
        self.posted: list[str] = []

    def request(self, method: str, url: str, *, content: Any = None, json: Any = None, headers: Any = None) -> Any:
        self.posted.append(url)
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None)


def test_the_coordinator_waits_for_its_loops_before_it_gives_up_leadership(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    def slow(stop: threading.Event) -> None:
        stop.wait()
        time.sleep(0.3)
        events.append("loop")

    state = SimpleNamespace(
        background=True,
        leader=SimpleNamespace(release=lambda: events.append("release")),
        request_logs=SimpleNamespace(flush=lambda: events.append("flush")),
        telemetry=SimpleNamespace(shutdown=lambda: None),
        sessions=None,
    )
    monkeypatch.setattr(coordinator, "background_loops", lambda _app, stop: [(slow, (stop,))])
    monkeypatch.setattr(coordinator, "close_sessions", lambda _sessions: events.append("close"))

    async def run() -> None:
        async with coordinator.lifespan(SimpleNamespace(state=state)):  # type: ignore[arg-type]
            pass

    asyncio.run(run())
    assert events == ["loop", "release", "flush", "close"]


def test_a_gateway_sends_its_buffered_request_logs_when_it_stops(tmp_path: Path) -> None:
    http = Recorded()
    gateway: FastAPI = create_gateway_app(
        "http://coordinator", "token", tmp_path, http=http, backend=FakeBackend(), background=False
    )
    with TestClient(gateway):
        gateway.state.request_logs.add(LogEntry(now(), None, None, "triage", 1, 200, 12.0))
    assert "/internal/gateway/logs" in http.posted
