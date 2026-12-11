import pytest
from fastapi.testclient import TestClient

from tests.security.test_route_matrix import (
    EVERYONE,
    NOBODY,
    World,
    all_endpoints,
    audience,
    refused,
    sample,
    world,
)

LOOPBACK = ("127.0.0.1", "::1", "localhost")

__all__ = ["world"]


@pytest.mark.parametrize("address", LOOPBACK)
def test_nobody_on_the_machine_itself_reaches_any_route_without_a_credential(world: World, address: str) -> None:
    let_through = []
    checked = 0
    for endpoint in all_endpoints(world):
        allowed = audience(endpoint)
        if allowed is None or allowed == EVERYONE or NOBODY in allowed:
            continue
        local = TestClient(world.apps[endpoint.app], raise_server_exceptions=False, client=(address, 50000))
        for base in ("http://127.0.0.1:8000", "http://localhost:8000", "http://[::1]:8000"):
            reply = local.request(endpoint.method, base + sample(endpoint.path), json={})
            checked += 1
            if not refused(reply, allowed):
                let_through.append((endpoint.app, endpoint.method, endpoint.path, base, reply.status_code))
    assert let_through == []
    assert checked > 900
