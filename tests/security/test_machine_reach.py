from typing import Any

from httpx2 import Response

from minibrain.models.health import NO_MEMORY
from minibrain.registry.models import BaseModel
from tests.conftest import Harness
from tests.test_gateway import CHAT
from tests.test_teardown import BASE, add_base

ELSEWHERE = "rack"


def announce(harness: Harness, base: str, **extra: Any) -> Response:
    body = {"id": "rack-engine", "host": "rack-1", "url": "http://127.0.0.1:9", "engine": "vllm", "pool": ELSEWHERE}
    body |= {"base_model": base, "state": "failed", "code": NO_MEMORY, "error": "out of memory"} | extra
    headers = {"Authorization": f"Bearer {harness.join_token(ELSEWHERE)}"}
    return harness.client.post("/internal/gateway/engines", json=body, headers=headers)


def health_of(harness: Harness, key: str) -> str | None:
    with harness.sessions() as session:
        found = session.get(BaseModel, key)
        assert found is not None
        return found.health


def test_a_machine_changes_the_health_only_of_models_placed_in_its_pool(harness: Harness) -> None:
    add_base(harness)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    bearer = {"Authorization": f"Bearer {secret}"}
    chat = CHAT | {"model": BASE}
    assert harness.client.post("/v1/chat/completions", json=chat, headers=bearer).status_code == 200
    assert announce(harness, BASE).status_code == 200
    assert health_of(harness, BASE) is None
    assert harness.client.post("/v1/chat/completions", json=chat, headers=bearer).status_code == 200
    harness.app.state.demand.ask(BASE, ELSEWHERE)
    assert announce(harness, BASE).status_code == 200
    assert health_of(harness, BASE) == NO_MEMORY
