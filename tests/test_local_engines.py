from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from minibrain.auth.roles import Role
from minibrain.base_models import QWEN3_0_6B
from minibrain.models.hardware import LOCAL_POOL
from minibrain.models.trials import GIVES_WAY, NO_SERVING_MACHINE
from minibrain.registry.models import AuditEvent
from minibrain.serve.engines import IDLE_SECONDS, Demand
from minibrain.serve.host import advertise_address, machine_name
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import BIG_LAPTOP, deploy, host, join, on_coordinator, reconcile
from tests.test_flow import SLUG, create_with_dataset
from tests.test_gpu_sharing import SMALL_GPU
from tests.test_safety import import_base

UNLOAD = "/api/playground/unload"

COORDINATOR_BOX = replace(RACK, host="coordinator-box")


def test_the_worker_on_the_coordinators_machine_starts_the_engines_placed_there(harness: Harness) -> None:
    create_with_dataset(harness)
    body = join(harness, LOCAL_POOL, COORDINATOR_BOX)
    engine_host, started = host(harness, body)
    assert reconcile(engine_host) == set() and started == []
    assert deploy(harness, LOCAL_POOL).status_code == 200
    harness.app.state.gateway_config.rebuild()
    assert reconcile(engine_host) == {QWEN3_0_6B.key} and started == [QWEN3_0_6B.key]


def ask_engine(harness: Harness, key: str = QWEN3_0_6B.key) -> dict[str, Any]:
    response = harness.client.post("/internal/gateway/demand", json={"base": key}, headers=harness.gateway_headers)
    assert response.status_code == 200, response.text
    found = response.json()
    return {"starts": found["starts"], "reason": found["reason"]}


def test_a_call_to_a_model_with_no_engine_asks_the_local_worker_for_one(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    create_with_dataset(harness)
    body = join(harness, LOCAL_POOL, COORDINATOR_BOX)
    engine_host, started = host(harness, body)
    harness.app.state.gateway_config.rebuild()
    assert reconcile(engine_host) == set()
    assert ask_engine(harness) == {"starts": True, "reason": None}
    assert reconcile(engine_host) == {QWEN3_0_6B.key} and started == [QWEN3_0_6B.key]


def test_engines_on_the_coordinators_machine_listen_on_loopback() -> None:
    assert advertise_address(None, "http://127.0.0.1:8000", LOCAL_POOL) == "127.0.0.1"
    assert not machine_name().endswith(".arpa")


def test_engines_running_on_the_coordinators_machine_outlive_a_coordinator_restart(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    create_with_dataset(harness)
    body = join(harness, LOCAL_POOL, COORDINATOR_BOX)
    engine_host, started = host(harness, body)
    harness.app.state.gateway_config.rebuild()
    ask_engine(harness)
    assert reconcile(engine_host) == {QWEN3_0_6B.key}
    harness.app.state.demand = Demand()
    assert reconcile(engine_host) == {QWEN3_0_6B.key} and started == [QWEN3_0_6B.key]
    harness.app.state.demand = Demand(idle=0.0, clock=lambda: 10.0**9)
    harness.app.state.demand.adopt([QWEN3_0_6B.key], LOCAL_POOL)
    harness.app.state.demand.clock = lambda: 10.0**9 + 1
    assert reconcile(engine_host) == set() and started == []


def test_a_worker_that_cannot_reach_the_coordinator_keeps_its_engines(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    create_with_dataset(harness)
    body = join(harness, LOCAL_POOL, COORDINATOR_BOX)
    engine_host, started = host(harness, body)
    harness.app.state.gateway_config.rebuild()
    ask_engine(harness)
    reconcile(engine_host)

    def unreachable(running: list[str], job: bool, wait: float, waiting: dict[str, str]) -> dict[str, Any]:
        raise httpx.ConnectError(f"refused while running {running}, asking for a job: {job}, for {wait} s")

    monkeypatch.setattr(engine_host.client, "check_in", unreachable)
    with pytest.raises(httpx.ConnectError):
        reconcile(engine_host)
    assert started == [QWEN3_0_6B.key] and set(engine_host.running) == {QWEN3_0_6B.key}


def standalone(harness: Harness) -> None:
    harness.app.state.settings = replace(harness.settings, local_serving=False)
    on_coordinator(harness, BIG_LAPTOP)


def test_a_standalone_coordinator_loads_a_model_that_is_not_deployed_on_a_serving_pool(harness: Harness) -> None:
    standalone(harness)
    create_with_dataset(harness)
    refused = ask_engine(harness)
    assert refused == {"starts": False, "reason": f"{QWEN3_0_6B.key} cannot load now: {NO_SERVING_MACHINE}"}
    engine_host, started = host(harness, join(harness, "rack"))
    assert ask_engine(harness) == {"starts": True, "reason": None}
    assert reconcile(engine_host) == {QWEN3_0_6B.key} and started == [QWEN3_0_6B.key]
    token = harness.internal("/check-in", {"worker": {"id": "w", "host": "h", "kinds": [], "pool": "rack"}})
    engine = {"Authorization": f"Bearer {token.json()['engine_token']}"}
    assert harness.client.get(f"/internal/gateway/bases/{QWEN3_0_6B.key}", headers=engine).status_code != 403


def test_an_engine_loaded_for_trying_unloads_after_15_idle_minutes(harness: Harness) -> None:
    standalone(harness)
    moment = [0.0]
    harness.app.state.demand = Demand(clock=lambda: moment[0])
    create_with_dataset(harness)
    engine_host, started = host(harness, join(harness, "rack"))
    ask_engine(harness)
    assert reconcile(engine_host) == {QWEN3_0_6B.key}
    moment[0] = IDLE_SECONDS - 1
    harness.app.state.demand.ask(QWEN3_0_6B.key)
    moment[0] = 2 * IDLE_SECONDS - 2
    assert reconcile(engine_host) == {QWEN3_0_6B.key}
    moment[0] = 2 * IDLE_SECONDS
    assert reconcile(engine_host) == set() and started == []


def test_unload_stops_a_model_loaded_for_trying_without_waiting_for_it_to_idle(harness: Harness) -> None:
    standalone(harness)
    create_with_dataset(harness)
    engine_host, started = host(harness, join(harness, "rack"))
    assert harness.client.post(UNLOAD, json={"model": QWEN3_0_6B.key}).status_code == 404
    ask_engine(harness)
    assert reconcile(engine_host) == {QWEN3_0_6B.key}
    assert harness.person(Role.VIEWER).post(UNLOAD, json={"model": QWEN3_0_6B.key}).status_code == 403
    assert harness.client.post(UNLOAD, json={"model": QWEN3_0_6B.key}).status_code == 204
    assert reconcile(engine_host) == set() and started == []
    with harness.sessions() as session:
        unloaded = session.scalars(select(AuditEvent).where(AuditEvent.action == "playground.unload")).one()
    assert unloaded.target == QWEN3_0_6B.key
    assert deploy(harness, "rack").status_code == 200
    refused = harness.client.post(UNLOAD, json={"model": QWEN3_0_6B.key})
    assert refused.status_code == 409 and "undeploy it from its model page" in refused.json()["detail"]


def test_a_model_loaded_for_trying_never_keeps_a_live_model_from_its_gpu(harness: Harness, tmp_path: Path) -> None:
    standalone(harness)
    engine_host, started = host(harness, join(harness, "rack", SMALL_GPU))
    import_base(harness, tmp_path, "Spare Base", "spare-base")
    assert ask_engine(harness, "spare-base") == {"starts": True, "reason": None}
    assert reconcile(engine_host) == {"spare-base"}
    create_with_dataset(harness)
    assert deploy(harness, "rack").status_code == 200
    assert reconcile(engine_host) == set()
    status = harness.client.get("/api/playground/status", params={"model": "spare-base"}).json()
    assert (status["state"], status["waiting_for"], status["pool"]) == ("waiting", "gpu", "rack")
    assert status["reason"] == f"{SMALL_GPU.host}: {GIVES_WAY}"
    assert reconcile(engine_host) == {QWEN3_0_6B.key} and started == [QWEN3_0_6B.key]
    status = harness.client.get("/api/playground/status", params={"model": "spare-base"}).json()
    assert status["state"] == "waiting" and status["reason"].startswith(f"{SMALL_GPU.host}: GPU 0 has")
    assert f"the engine for {QWEN3_0_6B.key} holds" in status["reason"]
    assert reconcile(engine_host) == {QWEN3_0_6B.key}


def test_an_undeployed_models_engine_stops_at_once_rather_than_staying_for_trying(harness: Harness) -> None:
    standalone(harness)
    create_with_dataset(harness)
    engine_host, started = host(harness, join(harness, "rack"))
    assert deploy(harness, "rack").status_code == 200
    assert reconcile(engine_host) == {QWEN3_0_6B.key}
    assert harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False}).status_code == 202
    harness.settle()
    assert reconcile(engine_host) == set() and started == []
