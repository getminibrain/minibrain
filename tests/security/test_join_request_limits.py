import secrets

from fastapi.testclient import TestClient
from httpx2 import Response

from tests.conftest import Harness


def ask(harness: Harness, address: str, host: str, **hardware: object) -> Response:
    client = TestClient(harness.app, client=(address, 1))
    key = "mbr_" + secrets.token_urlsafe(32)
    body = {"host": host} | ({"hardware": hardware} if hardware else {})
    return client.post("/internal/join/requests", json=body, headers={"Authorization": f"Bearer {key}"})


def test_waiting_join_requests_are_counted_per_network(harness: Harness) -> None:
    for index in range(5):
        assert ask(harness, f"198.51.100.{index + 1}", f"box-{index}").status_code == 201
    crowded = ask(harness, "198.51.100.200", "box-6")
    assert crowded.status_code == 429 and "198.51.100.0/24" in crowded.json()["detail"]
    assert ask(harness, "203.0.113.9", "real-gpu").status_code == 201
    for index in range(5):
        assert ask(harness, f"2001:db8:0:1::{index + 1}", f"six-{index}").status_code == 201
    assert ask(harness, "2001:db8:0:1:ffff::1", "six-6").status_code == 429
    assert ask(harness, "2001:db8:0:2::1", "six-other").status_code == 201


def test_a_stranger_names_a_machine_only_with_printable_text(harness: Harness) -> None:
    for host in ("gpu\n01", "gpu\u202e10", "\x1b[31mgpu", "g" * 254, ""):
        assert ask(harness, "192.0.2.1", host).status_code == 422, repr(host)
    assert ask(harness, "192.0.2.1", "gpu-01", system="Linux\x00").status_code == 422
    assert ask(harness, "192.0.2.1", "gpu-01.example.com").status_code == 201
