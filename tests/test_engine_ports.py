from dataclasses import replace
from typing import Any

from minibrain.models.engine_waits import PORTS, EngineWaits
from minibrain.models.placement import rank
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import BASE, deploy, join
from tests.test_flow import SLUG, create_model

POOL = "rack"
OTHER = "other-base"


def hosts_by_rank() -> tuple[str, str]:
    first, second = sorted(["gpu-01", "gpu-02"], key=lambda host: rank(BASE, host))
    return first, second


def joined(harness: Harness, host: str, ports: int | None) -> dict[str, Any]:
    body = join(harness, POOL, replace(RACK, host=host)) | {"engine_ports": ports}
    assert harness.internal("/register", body).status_code == 200
    return body


def engines_for(
    harness: Harness, worker: dict[str, Any], running: list[str], waiting: dict[str, str] | None = None
) -> list[str]:
    body = {"worker": worker, "running": running, "waiting": waiting or {}}
    reply = harness.internal("/check-in", body)
    assert reply.status_code == 200, reply.text
    return [item["model"] for item in reply.json()["engines"]]


def deployed(harness: Harness) -> None:
    create_model(harness)
    assert deploy(harness, POOL).status_code == 200


def test_a_model_goes_to_a_machine_with_a_free_engine_port_instead_of_waiting(harness: Harness) -> None:
    preferred, other = hosts_by_rank()
    full = joined(harness, preferred, ports=1)
    free = joined(harness, other, ports=4)
    deployed(harness)
    assert BASE not in engines_for(harness, full, running=[OTHER])
    assert BASE in engines_for(harness, free, running=[])
    assert BASE not in engines_for(harness, full, running=[OTHER])


def test_without_a_port_shortage_the_preferred_machine_keeps_the_model(harness: Harness) -> None:
    preferred, other = hosts_by_rank()
    first = joined(harness, preferred, ports=2)
    second = joined(harness, other, ports=2)
    deployed(harness)
    assert BASE in engines_for(harness, first, running=[OTHER])
    assert BASE not in engines_for(harness, second, running=[])


def test_a_model_waits_only_when_no_machine_in_the_pool_has_a_free_port(harness: Harness) -> None:
    preferred, other = hosts_by_rank()
    full = joined(harness, preferred, ports=1)
    also_full = joined(harness, other, ports=1)
    deployed(harness)
    assert BASE not in engines_for(harness, also_full, running=[OTHER])
    assert BASE in engines_for(harness, full, running=[OTHER])
    assert BASE in engines_for(harness, full, running=[OTHER], waiting={BASE: PORTS})
    wait = harness.app.state.engine_waits.of(POOL, BASE)
    assert wait is not None and wait.host == preferred
    row = next(item for item in harness.client.get("/api/models").json() if item["key"] == SLUG)
    assert f"Waiting for a free port on {preferred}" in str(row)


def test_a_machine_that_found_every_port_taken_hands_the_model_on(harness: Harness) -> None:
    preferred, other = hosts_by_rank()
    busy = joined(harness, preferred, ports=None)
    spare = joined(harness, other, ports=None)
    deployed(harness)
    assert BASE in engines_for(harness, busy, running=[])
    assert BASE not in engines_for(harness, spare, running=[])
    assert BASE not in engines_for(harness, busy, running=[], waiting={BASE: PORTS})
    assert BASE in engines_for(harness, spare, running=[])
    assert BASE not in engines_for(harness, busy, running=[])


def test_an_engine_stays_on_the_machine_that_runs_it_when_the_preferred_one_frees_up(harness: Harness) -> None:
    preferred, other = hosts_by_rank()
    full = joined(harness, preferred, ports=1)
    free = joined(harness, other, ports=1)
    deployed(harness)
    assert BASE not in engines_for(harness, full, running=[OTHER])
    assert BASE in engines_for(harness, free, running=[])
    engine = {"id": "e-free", "host": other, "url": f"http://{other}:8300", "base_model": BASE}
    engine |= {"engine": "sglang", "state": "ready", "pool": POOL}
    assert harness.client.post("/internal/gateway/engines", json=engine, headers=harness.gateway_headers).is_success
    assert BASE in engines_for(harness, free, running=[BASE])
    assert BASE not in engines_for(harness, full, running=[])


def test_a_port_shortage_is_forgotten_once_an_engine_on_the_machine_stops() -> None:
    moment = [0.0]
    waits = EngineWaits(clock=lambda: moment[0])
    waits.checked_in(POOL, "gpu-01", None, ["a"], {"b": PORTS})
    assert not waits.has_room(POOL, "gpu-01", "b") and waits.has_room(POOL, "gpu-01", "a")
    waits.checked_in(POOL, "gpu-01", None, ["a"], {})
    assert not waits.has_room(POOL, "gpu-01", "b")
    waits.checked_in(POOL, "gpu-01", None, [], {})
    assert waits.has_room(POOL, "gpu-01", "b")
    waits.checked_in(POOL, "gpu-01", 1, ["a"], {})
    assert not waits.has_room(POOL, "gpu-01", "b")
    moment[0] += 61
    assert waits.has_room(POOL, "gpu-01", "b")


def test_a_machine_lists_the_models_waiting_there_for_a_port_by_name(harness: Harness) -> None:
    preferred, other = hosts_by_rank()
    full = joined(harness, preferred, ports=1)
    also_full = joined(harness, other, ports=1)
    deployed(harness)
    engines_for(harness, also_full, running=[OTHER])
    engines_for(harness, full, running=[OTHER], waiting={BASE: PORTS})
    pools = harness.client.get("/api/compute/pools").json()
    node = next(item for pool in pools for item in pool["nodes"] if item["host"] == preferred)
    assert node["waiting"] == [{"base_model": BASE, "name": "Qwen3 0.6B"}]
