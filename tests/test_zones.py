from dataclasses import replace

from minibrain import cli
from minibrain.gateway.balance import Balancer
from minibrain.models.placement import across_zones, assigned, rank
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import BASE, deploy, join
from tests.test_flow import create_model

ENGINE = {"engine": "sglang", "state": "ready", "base_model": BASE, "pool": "rack"}


def joined_in(harness: Harness, host: str, zone: str) -> None:
    body = join(harness, "rack", replace(RACK, host=host)) | {"zone": zone}
    assert harness.internal("/register", body).status_code == 200


def test_copies_of_a_model_spread_across_zones(harness: Harness) -> None:
    for host, zone in [("gpu-01", "a"), ("gpu-02", "a"), ("gpu-03", "a"), ("gpu-04", "b")]:
        joined_in(harness, host, zone)
    create_model(harness)
    assert deploy(harness, "rack", replicas=2).status_code == 200
    with harness.sessions() as session:
        chosen = assigned(session, "rack", BASE, 2)
    assert "gpu-04" in chosen and len(chosen) == 2
    zones = {"h1": "a", "h2": "a", "h3": "b"}
    assert {zones[host] for host in across_zones(["h1", "h2", "h3"], zones, "m")[:2]} == {"a", "b"}
    assert across_zones(["h1", "h2"], {}, "m") == sorted(["h1", "h2"], key=lambda host: rank("m", host))


def test_engines_carry_their_machines_zone_to_gateways(harness: Harness) -> None:
    joined_in(harness, "gpu-01", "eu-west-1a")
    create_model(harness)
    assert deploy(harness, "rack").status_code == 200
    engine = ENGINE | {"id": "e-1", "host": "gpu-01", "url": "http://gpu-01:8300"}
    assert harness.client.post("/internal/gateway/engines", json=engine, headers=harness.gateway_headers).is_success
    config = harness.app.state.gateway_config.rebuild()
    assert [entry.get("zone") for entry in config.engines[BASE]] == ["eu-west-1a"]


def test_a_gateway_prefers_engines_in_its_own_zone() -> None:
    near, far = {"url": "http://near:8300", "zone": "a"}, {"url": "http://far:8300", "zone": "b"}
    balancer = Balancer(zone="a")
    assert {balancer.choose([far, near], f"k{index}") for index in range(20)} == {near["url"]}
    balancer.mark(near["url"], "down")
    assert balancer.choose([far, near], "k-down") == far["url"]
    anywhere = Balancer()
    assert {anywhere.choose([far, near], f"k{index}") for index in range(40)} == {near["url"], far["url"]}


def test_workers_and_gateways_take_a_zone() -> None:
    assert cli.build_parser().parse_args(["worker", "--zone", "eu-west-1a"]).zone == "eu-west-1a"
    assert cli.build_parser().parse_args(["gateway", "--zone", "eu-west-1b"]).zone == "eu-west-1b"
    assert cli.build_parser().parse_args(["worker"]).zone is None
