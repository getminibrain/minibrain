from typing import Any

import httpx
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select

from minibrain.app import create_app
from minibrain.auth.join_tokens import REFUSED
from minibrain.base_models import QWEN3_0_6B
from minibrain.gateway.standalone import create_gateway_app
from minibrain.ml.completion import Completion
from minibrain.models.health import NO_MEMORY
from minibrain.registry.models import AuditEvent, BaseModel, EngineReplica
from minibrain.serve.engines import Demand, DemandBackend, Demanded
from tests.conftest import FakeBackend, Harness
from tests.placed import place_trial
from tests.test_deploy_pools import join
from tests.test_flow import create_with_dataset
from tests.test_full_weights import full_version_ready, weights_id
from tests.test_gateway import CHAT, servable
from tests.test_local_engines import ask_engine, standalone
from tests.test_teardown import BASE, add_base
from tests.test_training_methods import ready_baseline

ELSEWHERE = "rack"
INTRUDER_URL = "http://127.0.0.1:18299"
PLACED_ONLY = "an engine token gets only the weights of models placed in pool"


def announce(harness: Harness, base: str, **extra: Any) -> Response:
    body = {"id": "rack-engine", "host": "rack-1", "url": "http://127.0.0.1:9", "engine": "vllm", "pool": ELSEWHERE}
    body |= {"base_model": base, "state": "failed", "code": NO_MEMORY, "error": "out of memory"} | extra
    return harness.client.post("/internal/gateway/engines", json=body, headers=rack(harness))


def rack(harness: Harness) -> dict[str, str]:
    return {"Authorization": f"Bearer {harness.join_token(ELSEWHERE)}"}


def health_of(harness: Harness, key: str) -> str | None:
    with harness.sessions() as session:
        found = session.get(BaseModel, key)
        assert found is not None
        return found.health


def replicas_in(harness: Harness, pool: str) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.count(EngineReplica.id)).where(EngineReplica.pool == pool)) or 0)


def refusals(harness: Harness) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.action == REFUSED)) or 0)


def test_a_machine_changes_the_health_only_of_models_placed_in_its_pool(harness: Harness) -> None:
    add_base(harness)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    bearer = {"Authorization": f"Bearer {secret}"}
    chat = CHAT | {"model": BASE}
    assert harness.client.post("/v1/chat/completions", json=chat, headers=bearer).status_code == 200
    assert announce(harness, BASE).status_code == 403
    assert health_of(harness, BASE) is None
    assert harness.client.post("/v1/chat/completions", json=chat, headers=bearer).status_code == 200
    place_trial(harness, BASE, ELSEWHERE)
    assert announce(harness, BASE).status_code == 200
    assert health_of(harness, BASE) == NO_MEMORY


def test_a_machine_never_rewrites_the_engine_record_of_another_pool(harness: Harness) -> None:
    add_base(harness)
    place_trial(harness, BASE, ELSEWHERE)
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


def test_a_machine_announces_and_fetches_only_what_the_coordinator_placed_in_its_pool(harness: Harness) -> None:
    add_base(harness)
    before = refusals(harness)
    assert announce(harness, BASE, state="loading", code=None).status_code == 403
    assert announce(harness, BASE, state="ready", code=None, url=INTRUDER_URL).status_code == 403
    failure = {"id": "rack-engine", "base_model": BASE, "pool": ELSEWHERE, "host": "rack-1", "url": INTRUDER_URL}
    failure |= {"reason": "crashed", "error": "gone"}
    worker = {"id": "rack-1", "host": "rack-1", "kinds": [], "pool": ELSEWHERE}
    assert harness.internal("/engines/failed", {"worker": worker, "failure": failure}).status_code == 403
    assert replicas_in(harness, ELSEWHERE) == 0 and refusals(harness) > before
    for path in (f"/internal/gateway/bases/{BASE}", f"/internal/gateway/bases/{BASE}/files/model.safetensors"):
        refused = harness.client.get(path, headers=rack(harness))
        assert refused.status_code == 403 and PLACED_ONLY in refused.json()["detail"], path
    assert harness.client.get("/internal/gateway/bases", headers=rack(harness)).json()["bases"] == {}
    place_trial(harness, BASE, ELSEWHERE)
    assert harness.client.get(f"/internal/gateway/bases/{BASE}", headers=rack(harness)).status_code == 200
    assert list(harness.client.get("/internal/gateway/bases", headers=rack(harness)).json()["bases"]) == [BASE]
    assert announce(harness, BASE, state="loading", code=None).status_code == 200


def test_adopting_a_reported_engine_grants_nothing(harness: Harness) -> None:
    add_base(harness)
    worker = {"id": "rack-1", "host": "rack-1", "kinds": ["train"], "pool": ELSEWHERE}
    checked = harness.internal("/check-in", {"worker": worker, "running": [BASE]})
    assert checked.status_code == 200
    engine = {"Authorization": f"Bearer {checked.json()['engine_token']}"}
    for headers in (rack(harness), engine):
        assert harness.client.get(f"/internal/gateway/bases/{BASE}", headers=headers).status_code == 403
    assert announce(harness, BASE, state="ready", code=None).status_code == 403
    assert replicas_in(harness, ELSEWHERE) == 0


def test_a_custom_models_full_weights_reach_only_a_pool_it_is_placed_in(harness: Harness) -> None:
    ready_baseline(harness)
    number = full_version_ready(harness)
    key = f"support-triage@{number}"
    weights = f"/internal/gateway/artifacts/{weights_id(harness, number)}"
    assert announce(harness, key, state="loading", code=None).status_code == 403
    assert harness.client.get(f"/internal/gateway/bases/{key}", headers=rack(harness)).status_code == 403
    assert harness.client.get(weights, headers=rack(harness)).status_code == 403
    place_trial(harness, key, ELSEWHERE)
    assert harness.client.get(f"/internal/gateway/bases/{key}", headers=rack(harness)).status_code == 200
    assert harness.client.get(weights, headers=rack(harness)).status_code == 200


def generated(seen: list[str]) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.url.scheme}://{request.url.host}:{request.url.port}")
        completion = Completion(text="billing", prompt_tokens=1, completion_tokens=1, stopped=True, seconds=0.01)
        return httpx.Response(200, json=completion.as_dict())

    return httpx.Client(transport=httpx.MockTransport(answer))


def test_a_machine_never_receives_v1_traffic_for_a_model_not_placed_in_its_pool(harness: Harness) -> None:
    bearer = servable(harness)
    add_base(harness)
    pinned = harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True, "pool": "local"})
    assert pinned.status_code == 200, pinned.text
    config = harness.app.state.gateway_config.rebuild()
    automatic = config.routes[CHAT["model"]].base_model
    for key in (BASE, automatic):
        harness.engine_ready(key)
        intruder = announce(harness, key, id=f"intruder-{key}", state="ready", code=None, url=INTRUDER_URL)
        assert intruder.status_code == 403
    config = harness.app.state.gateway_config.rebuild()
    assert all(entry["pool"] == "local" for entries in config.engines.values() for entry in entries)
    secret = harness.client.post("/api/keys", json={"name": "all", "all_models": True}).json()["secret"]
    every = {"Authorization": f"Bearer {secret}"}
    seen: list[str] = []
    gateway = create_gateway_app(
        "http://testserver", harness.settings.secret("gateway_token"), harness.settings.home / "gw", http=harness.client
    )
    gateway.state.gateway_config.poll(0)
    backend = DemandBackend(
        lambda: gateway.state.gateway_config.current().engines,
        harness.settings.secret("gateway_token"),
        lambda _key, _pool: Demanded(False),
        http=generated(seen),
        sleep=lambda _seconds: None,
    )
    gateway.state.backend = backend
    client = TestClient(gateway, raise_server_exceptions=False)
    calls = ((BASE, every), (CHAT["model"], bearer), (f"{CHAT['model']}@0", bearer))
    for model, headers in calls:
        reply = client.post("/v1/chat/completions", json=CHAT | {"model": model}, headers=headers)
        assert reply.status_code == 200, (model, reply.text)
    for entries in gateway.state.gateway_config.current().engines.values():
        for entry in entries:
            if entry["url"] != INTRUDER_URL:
                backend.balancer.mark(entry["url"], "down")
    for model, headers in reversed(calls):
        for turn in range(3):
            asked = {"model": model, "messages": [{"role": "user", "content": f"question {turn}"}]}
            client.post("/v1/chat/completions", json=asked, headers=headers)
    assert seen and INTRUDER_URL not in seen


def test_every_coordinator_and_a_restart_keep_what_the_coordinator_placed_for_trying(harness: Harness) -> None:
    standalone(harness)
    create_with_dataset(harness)
    key = QWEN3_0_6B.key
    join(harness, ELSEWHERE)
    assert ask_engine(harness) == {"starts": True, "reason": None}
    worker = {"id": "w-rack", "host": "rack-1", "kinds": [], "pool": ELSEWHERE}
    engine = harness.internal("/check-in", {"worker": worker}).json()["engine_token"]
    headers = {"Authorization": f"Bearer {engine}"}
    other = create_app(settings=harness.settings, backend=FakeBackend(), background=False)
    with TestClient(other) as standby:
        assert standby.get(f"/internal/gateway/bases/{key}", headers=headers).status_code != 403
    harness.app.state.demand = Demand()
    assert harness.client.get(f"/internal/gateway/bases/{key}", headers=headers).status_code != 403
    assert harness.client.post("/api/playground/unload", json={"model": key}).status_code == 204
    assert harness.client.get(f"/internal/gateway/bases/{key}", headers=headers).status_code == 403
