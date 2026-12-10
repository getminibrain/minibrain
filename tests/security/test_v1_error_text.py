import logging
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.models.health import NO_MEMORY
from minibrain.registry.models import BaseModel
from minibrain.serve.engines import DemandBackend, Demanded
from tests.conftest import Harness
from tests.test_teardown import BASE, add_base

SECRET_PLACES = ("10.0.1.7", "gpu-secure-01", "pool", "secure", "8300", "CUDA", "Traceback")


def deployed_key(harness: Harness) -> dict[str, str]:
    add_base(harness)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    return {"Authorization": f"Bearer {secret}"}


def gateway_with(harness: Harness, replicas: list[dict[str, str]], http: Any, reason: str | None = None) -> TestClient:
    gateway = harness.gateway
    gateway.state.gateway_config.poll(0)
    gateway.state.backend = DemandBackend(
        lambda: {BASE: replicas},
        harness.settings.secret("gateway_token"),
        lambda _key, _pool: Demanded(False, reason),
        http=http,
        sleep=lambda _seconds: None,
    )
    return TestClient(gateway, raise_server_exceptions=False)


def refused(status: int, body: dict[str, Any]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(lambda _request: httpx.Response(status, json=body)))


def ask(client: TestClient, auth: dict[str, str], stream: bool = False) -> Any:
    body = {"model": BASE, "messages": [{"role": "user", "content": "hi"}], "stream": stream}
    return client.post("/v1/chat/completions", json=body, headers=auth)


@pytest.mark.parametrize(
    ("replicas", "status", "body", "reason", "says"),
    [
        ([], 200, {}, "no machine in pool secure is online to start tiny on gpu-secure-01", "no engine serves tiny"),
        (
            [{"url": "https://10.0.1.7:8300", "pool": "local", "state": "ready"}],
            500,
            {"detail": "Could not load tiny in pool secure on gpu-secure-01: CUDA error at 10.0.1.7"},
            None,
            "the engine for tiny could not answer",
        ),
    ],
    ids=["nothing serves", "the engine failed"],
)
def test_v1_errors_name_the_kind_of_reason_and_the_request_but_no_place(
    harness: Harness, caplog: pytest.LogCaptureFixture, replicas: Any, status: int, body: Any, reason: Any, says: str
) -> None:
    auth = deployed_key(harness)
    client = gateway_with(harness, replicas, refused(status, body), reason)
    with caplog.at_level(logging.WARNING, logger="minibrain.gateway"):
        found = ask(client, auth)
    assert found.status_code == 503
    detail = found.json()["detail"]
    assert detail.startswith(says) and found.headers["x-request-id"] in detail
    assert not any(place in detail for place in SECRET_PLACES), detail
    logged = " ".join(record.getMessage() for record in caplog.records)
    assert (reason or body["detail"]) in logged


def test_a_model_that_cannot_load_says_why_without_the_engines_own_text(harness: Harness) -> None:
    auth = deployed_key(harness)
    with harness.sessions() as session:
        model = session.scalar(select(BaseModel).where(BaseModel.id == BASE))
        assert model is not None
        model.health = NO_MEMORY
        model.health_detail = {"message": "Ran out of memory loading tiny in pool secure on gpu-secure-01: CUDA OOM"}
        session.commit()
    harness.gateway.state.gateway_config.poll(0)
    found = ask(TestClient(harness.gateway), auth)
    assert found.status_code == 503
    assert found.json()["detail"] == "Tiny cannot be loaded: it ran out of memory"
    page = harness.client.get(f"/api/models/{BASE}")
    assert "gpu-secure-01" in page.text


def test_a_stream_that_fails_midway_says_so_without_the_engines_text(harness: Harness) -> None:
    auth = deployed_key(harness)
    lines = '{"piece": {"content": "he"}}\n{"error": {"status": 500, "detail": "segfault at 10.0.1.7 pool secure"}}\n'
    http = httpx.Client(transport=httpx.MockTransport(lambda _request: httpx.Response(200, text=lines)))
    replicas = [{"url": "https://10.0.1.7:8300", "pool": "local", "state": "ready"}]
    found = ask(gateway_with(harness, replicas, http), auth, stream=True)
    assert found.status_code == 200
    assert "the engine for tiny failed while answering" in found.text
    assert not any(place in found.text for place in SECRET_PLACES), found.text
