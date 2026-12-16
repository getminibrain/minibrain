import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from minibrain import body_limit
from minibrain.api import internal, jobs
from tests.conftest import Harness
from tests.security.test_artifact_uploads import put, training
from tests.test_flow import SLUG, add_version, deploy, finish
from tests.test_job_paging import add_jobs


def on_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def watched(seen: list[str], name: str, call: Callable[..., Any]) -> Callable[..., Any]:
    def checked(*args: Any, **kwargs: Any) -> Any:
        if on_loop():
            seen.append(name)
        return call(*args, **kwargs)

    return checked


def test_upload_limits_and_free_space_are_read_off_the_event_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    calls: list[str] = []
    monkeypatch.setattr(body_limit, "short_folder", watched(seen, "short_folder", body_limit.short_folder))
    app = FastAPI()

    @app.post("/api/sources")
    async def sources(request: Request) -> int:
        return len(await request.body())

    def limit(_scope: Any) -> int:
        calls.append("limit")
        return 1024

    app.add_middleware(body_limit.BodyLimit, uploads=watched(seen, "uploads", limit), folders=lambda _scope: [tmp_path])
    assert TestClient(app).post("/api/sources", content=b"rows").json() == 4
    assert calls == ["limit"] and seen == []


def test_artifact_uploads_job_events_and_answer_streams_reach_the_database_off_the_event_loop(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    for module, name in ((internal, "check_upload"), (internal, "register"), (jobs, "get_job")):
        monkeypatch.setattr(module, name, watched(seen, name, getattr(module, name)))
    timed: list[str] = []
    playground = harness.app.state.playground
    minutes = playground.stream_minutes

    def counted() -> float:
        timed.append("stream_minutes")
        return minutes()

    monkeypatch.setattr(playground, "stream_minutes", watched(seen, "stream_minutes", counted))
    lease = training(harness)["token"]
    assert put(harness, b"an adapter", "adapter", lease) == 200
    [job] = add_jobs(harness, 1, status="succeeded")
    assert harness.client.get(f"/api/jobs/{job}/events").status_code == 200
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.4)
    deploy(harness)
    body = {"model": SLUG, "stream": True, "messages": [{"role": "user", "content": "hi"}]}
    assert "[DONE]" in harness.client.post("/api/playground/chat/completions", json=body).text
    assert timed and seen == []
