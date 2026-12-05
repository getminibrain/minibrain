from dataclasses import replace
from typing import Any

import httpx
import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.models.hardware import LOCAL_POOL
from minibrain.serve.engines import Demand
from minibrain.serve.host import advertise_address, machine_name
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import deploy, host, join, reconcile
from tests.test_flow import create_with_dataset

COORDINATOR_BOX = replace(RACK, host="coordinator-box")


def test_the_worker_on_the_coordinators_machine_starts_the_engines_placed_there(harness: Harness) -> None:
    create_with_dataset(harness)
    body = join(harness, LOCAL_POOL, COORDINATOR_BOX)
    engine_host, started = host(harness, body)
    assert reconcile(engine_host) == set() and started == []
    assert deploy(harness, LOCAL_POOL).status_code == 200
    harness.app.state.gateway_config.rebuild()
    assert reconcile(engine_host) == {QWEN3_0_6B.key} and started == [QWEN3_0_6B.key]


def test_a_call_to_a_model_with_no_engine_asks_the_local_worker_for_one(harness: Harness) -> None:
    create_with_dataset(harness)
    body = join(harness, LOCAL_POOL, COORDINATOR_BOX)
    engine_host, started = host(harness, body)
    harness.app.state.gateway_config.rebuild()
    assert reconcile(engine_host) == set()
    harness.app.state.demand.ask(QWEN3_0_6B.key)
    assert reconcile(engine_host) == {QWEN3_0_6B.key} and started == [QWEN3_0_6B.key]


def test_engines_on_the_coordinators_machine_listen_on_loopback() -> None:
    assert advertise_address(None, "http://127.0.0.1:8000", LOCAL_POOL) == "127.0.0.1"
    assert not machine_name().endswith(".arpa")


def test_engines_running_on_the_coordinators_machine_outlive_a_coordinator_restart(harness: Harness) -> None:
    create_with_dataset(harness)
    body = join(harness, LOCAL_POOL, COORDINATOR_BOX)
    engine_host, started = host(harness, body)
    harness.app.state.gateway_config.rebuild()
    harness.app.state.demand.ask(QWEN3_0_6B.key)
    assert reconcile(engine_host) == {QWEN3_0_6B.key}
    harness.app.state.demand = Demand()
    assert reconcile(engine_host) == {QWEN3_0_6B.key} and started == [QWEN3_0_6B.key]
    harness.app.state.demand = Demand(idle=0.0, clock=lambda: 10.0**9)
    harness.app.state.demand.adopt([QWEN3_0_6B.key])
    harness.app.state.demand.clock = lambda: 10.0**9 + 1
    assert reconcile(engine_host) == set() and started == []


def test_a_worker_that_cannot_reach_the_coordinator_keeps_its_engines(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_with_dataset(harness)
    body = join(harness, LOCAL_POOL, COORDINATOR_BOX)
    engine_host, started = host(harness, body)
    harness.app.state.gateway_config.rebuild()
    harness.app.state.demand.ask(QWEN3_0_6B.key)
    reconcile(engine_host)

    def unreachable(running: list[str], job: bool, wait: float) -> dict[str, Any]:
        raise httpx.ConnectError(f"refused while running {running}, asking for a job: {job}, for {wait} s")

    monkeypatch.setattr(engine_host.client, "check_in", unreachable)
    with pytest.raises(httpx.ConnectError):
        reconcile(engine_host)
    assert started == [QWEN3_0_6B.key] and set(engine_host.running) == {QWEN3_0_6B.key}
