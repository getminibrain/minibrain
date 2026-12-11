import pytest
from fastapi.testclient import TestClient

from tests.conftest import Harness

TOO_LARGE = {
    "session_idle_minutes": (90 * 24 * 60, 90 * 24 * 60 + 1, 10**13),
    "key_expiry_days": (3650, 3651, 10**10),
}


@pytest.mark.parametrize("name", sorted(TOO_LARGE))
def test_session_and_key_lifetimes_stay_within_what_the_install_can_count(harness: Harness, name: str) -> None:
    largest, over, absurd = TOO_LARGE[name]
    admin = TestClient(harness.app, raise_server_exceptions=False, headers=dict(harness.client.headers))
    admin.cookies = harness.client.cookies
    for value in (over, absurd):
        refused = admin.put(f"/api/policies/{name}", json={"value": value})
        assert refused.status_code == 403 and "cannot be more than" in refused.json()["detail"], value
    assert admin.put(f"/api/policies/{name}", json={"value": largest}).status_code == 200
    assert admin.get("/api/models").status_code == 200
    created = admin.post("/api/keys", json={"name": f"lasting {name}", "all_models": True})
    assert created.status_code == 201, created.text
    stranger = TestClient(harness.app, raise_server_exceptions=False)
    assert stranger.post("/api/auth/login", json={"email": "a@example.com", "password": "x" * 12}).status_code == 401
