from typing import Any

import pytest
from httpx2 import HTTPStatusError
from sqlalchemy import func, select

from minibrain import body_limit
from minibrain.gateway import logs
from minibrain.gateway.logs import LogEntry
from minibrain.gateway.standalone import create_gateway_app
from minibrain.registry.models import RequestLog, now
from tests.conftest import Harness

LIMIT = 256 * 1024


def entry(text: str) -> LogEntry:
    return LogEntry(
        at=now(), key_id=None, model_id=None, model="kept", version=None, status=200, latency_ms=1.0, input=text
    )


def stored(harness: Harness) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.count(RequestLog.id))) or 0)


def test_large_kept_requests_never_stop_a_gateway_from_sending_its_logs(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(body_limit, "PREFIX_LIMITS", (("/internal/", LIMIT),))
    monkeypatch.setattr(logs, "SINK_BYTES", LIMIT // 4, raising=False)
    gateway = create_gateway_app(
        "http://testserver", harness.settings.secret("gateway_token"), harness.settings.home / "gw", http=harness.client
    )
    buffer = gateway.state.request_logs
    for _ in range(3):
        buffer.add(entry("x" * (LIMIT // 3)))
    for _ in range(5):
        buffer.add(entry("small"))
    attempts: list[Any] = []
    for _ in range(3):
        try:
            attempts.append(buffer.flush())
        except HTTPStatusError as error:
            attempts.append(error.response.status_code)
    assert attempts == [8, 0, 0] and buffer.entries == []
    assert stored(harness) == 8
