from datetime import timedelta
from typing import Any

from sqlalchemy import update

from minibrain.auth.roles import Role
from minibrain.cli import advertised_url
from minibrain.registry.models import Gateway, now
from tests.conftest import Harness
from tests.test_deploy_pools import join


def check_in(harness: Harness, host: str, version: str, **extra: Any) -> None:
    body = {"id": f"gateway-{host}", "host": host, "version": version, "routes": ["a", "b"], "bases": []} | extra
    response = harness.client.post("/internal/gateway/gateways", json=body, headers=harness.gateway_headers)
    assert response.status_code == 204, response.text


def gateways(harness: Harness) -> dict[str, dict[str, Any]]:
    found = harness.person(Role.VIEWER).get("/api/compute/gateways")
    assert found.status_code == 200, found.text
    return {item["host"]: item for item in found.json()}


def test_a_machine_that_runs_only_a_gateway_is_listed_with_its_address_and_check_in(harness: Harness) -> None:
    current = harness.app.state.gateway_config.current().version
    check_in(harness, "edge-1", current, address="http://edge-1:8100", zone="eu-west-1a")
    edge = gateways(harness)["edge-1"]
    assert (edge["address"], edge["zone"], edge["routes"]) == ("http://edge-1:8100", "eu-west-1a", 2)
    assert (edge["online"], edge["current"], edge["machine"]) == (True, True, None)
    assert edge["seen_at"] is not None


def test_a_gateway_beside_a_worker_points_at_that_machine(harness: Harness) -> None:
    join(harness, "rack")
    check_in(harness, "gpu-01", "old-config")
    beside = gateways(harness)["gpu-01"]
    assert beside["machine"] == "rack/gpu-01" and beside["current"] is False


def test_a_gateway_that_stopped_checking_in_reads_offline(harness: Harness) -> None:
    check_in(harness, "edge-2", "v1")
    with harness.sessions() as session:
        session.execute(update(Gateway).values(seen_at=now() - timedelta(minutes=5)))
        session.commit()
    assert gateways(harness)["edge-2"]["online"] is False


def test_workers_are_listed_with_the_address_they_check_in_from(harness: Harness) -> None:
    join(harness, "rack")
    pools = harness.client.get("/api/compute/pools").json()
    node = next(item for pool in pools for item in pool["nodes"] if item["host"] == "gpu-01")
    assert node["address"] == "testclient"


def test_a_gateway_on_every_interface_advertises_its_machine_name(monkeypatch: Any) -> None:
    monkeypatch.setattr("socket.gethostname", lambda: "edge-3")
    assert advertised_url("::", 8100) == "http://edge-3:8100"
    assert advertised_url("10.0.0.7", 8100) == "http://10.0.0.7:8100"
    assert advertised_url("fd00::7", 8100) == "http://[fd00::7]:8100"
    assert advertised_url("edge-3.internal", 8100) == "http://edge-3.internal:8100"


def test_a_restarted_gateway_is_one_row_with_its_newest_check_in(harness: Harness) -> None:
    check_in(harness, "edge-4", "v1", address="http://edge-4:8100")
    with harness.sessions() as session:
        session.execute(update(Gateway).values(seen_at=now() - timedelta(minutes=5)))
        session.commit()
    body = {"id": "gateway-edge-4-again", "host": "edge-4", "version": "v2", "routes": [], "bases": []}
    sent = harness.client.post("/internal/gateway/gateways", json=body, headers=harness.gateway_headers)
    assert sent.status_code == 204
    found = harness.person(Role.VIEWER).get("/api/compute/gateways").json()
    assert [(item["id"], item["online"]) for item in found] == [("gateway-edge-4-again", True)]
