from ipaddress import IPv4Address
from typing import Any

import pytest
from fastapi.testclient import TestClient

from minibrain.api import connections as connection_routes
from tests.conftest import Harness
from tests.security.conftest import METADATA_ADDRESS, METADATA_NAME, Dials, Target

HIDDEN = (METADATA_ADDRESS, "[fd00:ec2::254]", "[::ffff:169.254.169.254]", str(IPv4Address(0)), "224.0.0.1")
DATABASE = {"name": "warehouse", "database": "shop", "user": "reader", "secret": "pw-not-sent"}
BUCKET = {"name": "lake", "kind": "s3", "bucket": "data", "access_key": "AKIAEXAMPLE", "secret": "not-sent"}


def reference(base_url: str) -> dict[str, Any]:
    body = {"name": "probe", "provider": "openai_compatible", "base_url": base_url, "model": "m"}
    return body | {"key": "sk-not-sent"}


def open_reference_models(harness: Harness) -> None:
    for name, value in (("network", "open"), ("reference_models", True)):
        harness.client.put(f"/api/policies/{name}", json={"value": value}).raise_for_status()


def refused(answer: Any) -> bool:
    if answer.status_code >= 400:
        return True
    return answer.json().get("ok") is False


@pytest.fixture
def probes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    reached: list[str] = []

    def probe(resolved: Any) -> str:
        reached.append(resolved.config.address)
        return "reached"

    monkeypatch.setattr(connection_routes, "probe", probe)
    return reached


@pytest.mark.parametrize("host", HIDDEN)
@pytest.mark.parametrize("kind", ["postgres", "mysql"])
def test_a_database_connection_never_names_a_metadata_or_unroutable_address(
    harness: Harness, probes: list[str], kind: str, host: str
) -> None:
    body = DATABASE | {"kind": kind, "host": host}
    tested = harness.client.post("/api/connections/test", json=body)
    assert tested.status_code == 200 and tested.json()["ok"] is False, tested.text
    assert "cloud metadata service" in tested.json()["message"]
    saved = harness.client.post("/api/connections", json=body)
    assert saved.status_code == 422, saved.text
    assert probes == []


@pytest.mark.parametrize("host", HIDDEN)
def test_a_bucket_connection_never_names_a_metadata_or_unroutable_endpoint(
    harness: Harness, probes: list[str], host: str
) -> None:
    body = BUCKET | {"endpoint": f"http://{host}"}
    tested = harness.client.post("/api/connections/test", json=body)
    assert tested.status_code == 200 and tested.json()["ok"] is False, tested.text
    assert harness.client.post("/api/connections", json=body).status_code == 422
    assert probes == []


def test_a_database_connection_on_this_machine_or_a_private_network_still_tests(
    harness: Harness, probes: list[str]
) -> None:
    for host in ("127.0.0.1", "10.1.2.3", "db.internal.example", "[::1]"):
        tested = harness.client.post("/api/connections/test", json=DATABASE | {"kind": "postgres", "host": host})
        assert tested.json() == {"ok": True, "message": "reached"}, host
    assert len(probes) == 4


@pytest.mark.parametrize("host", [METADATA_NAME, METADATA_ADDRESS, "[fd00:ec2::254]"])
def test_a_reference_model_never_reaches_a_metadata_service(
    harness: Harness, dials: Dials, internal_target: Target, host: str
) -> None:
    open_reference_models(harness)
    control = harness.client.post("/api/reference-models/test", json=reference(f"{internal_target.url}/v1"))
    assert control.status_code == 200 and internal_target.hits, control.text
    answer = harness.client.post("/api/reference-models/test", json=reference(f"http://{host}/v1"))
    assert refused(answer), answer.text
    assert dials.refused == []


@pytest.mark.parametrize("host", [METADATA_NAME, METADATA_ADDRESS, "[fd00:ec2::254]"])
def test_storage_never_reaches_a_metadata_service(harness: Harness, dials: Dials, host: str) -> None:
    body = {"kind": "s3", "endpoint": f"http://{host}", "bucket": "b", "region": "us-east-1"}
    answer = harness.client.post("/api/settings/storage/test", json=body | {"access_key": "AKIA", "secret": "s"})
    assert refused(answer), answer.text
    assert dials.refused == []


@pytest.mark.parametrize("host", [METADATA_NAME, METADATA_ADDRESS, "localhost", "loopback.attack.test", "[::1]"])
def test_a_builders_https_source_never_reaches_this_machine_or_a_metadata_service(
    harness: Harness, people: dict[str, TestClient], dials: Dials, internal_target: Target, host: str
) -> None:
    harness.client.put("/api/policies/network", json={"value": "open"}).raise_for_status()
    port = f":{internal_target.port}" if "metadata" not in host and host != METADATA_ADDRESS else ""
    body = {"url": f"https://{host}{port}/latest/meta-data/", "name": "probe", "json_path": ""}
    answer = people["builder"].post("/api/sources/https", json=body)
    assert answer.status_code >= 400, answer.text
    assert dials.refused == [] and internal_target.hits == []
