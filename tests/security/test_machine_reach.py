from typing import Any

from httpx2 import Response

from minibrain.models.health import NO_MEMORY
from minibrain.registry.models import BaseModel, EngineReplica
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


def test_a_machine_never_rewrites_the_engine_record_of_another_pool(harness: Harness) -> None:
    add_base(harness)
    harness.engine_ready(BASE)
    with harness.sessions() as session:
        victim = session.query(EngineReplica).one()
        victim_id, url = victim.id, victim.url
    refused = announce(harness, BASE, id=victim_id, state="ready", code=None)
    assert refused.status_code == 403
    failure = {"id": victim_id, "base_model": BASE, "pool": ELSEWHERE, "host": "rack-1", "url": "http://127.0.0.1:9"}
    failure |= {"reason": "crashed", "error": "gone"}
    worker = {"id": "rack-1", "host": "rack-1", "kinds": [], "pool": ELSEWHERE}
    reported = harness.internal("/engines/failed", {"worker": worker, "failure": failure})
    assert reported.status_code == 403
    with harness.sessions() as session:
        found = session.get(EngineReplica, victim_id)
        assert found is not None and (found.pool, found.url, found.state) == ("local", url, "ready")
    assert announce(harness, BASE, id="rack-engine", state="loading", code=None).status_code == 200
