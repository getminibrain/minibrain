import secrets

import pytest
from sqlalchemy import select

from minibrain.registry.models import AuditEvent
from tests.conftest import Harness

SECRET = f"warehouse-{secrets.token_hex(10)}"
WAREHOUSE = {
    "name": "Warehouse",
    "kind": "postgres",
    "host": "127.0.0.1",
    "port": 9,
    "database": "analytics",
    "user": "reader",
    "ssl_mode": "disable",
}


def test_a_saved_connection_secret_never_follows_a_new_address(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MINIBRAIN_OFFLINE", raising=False)
    created = harness.client.post("/api/connections", json=WAREHOUSE | {"secret": SECRET})
    assert created.status_code == 201, created.text
    found = created.json()["id"]
    for moved in ({"host": "198.51.100.7"}, {"host": "db.example.com", "port": 5433}):
        refused = harness.client.put(f"/api/connections/{found}", json=WAREHOUSE | moved)
        assert refused.status_code == 422 and "give the secret again" in refused.json()["detail"], moved
    same_host = {"name": "Analytics", "user": "etl", "port": 6432}
    renamed = harness.client.put(f"/api/connections/{found}", json=WAREHOUSE | same_host)
    assert renamed.status_code == 200, renamed.text
    moved = WAREHOUSE | {"host": "198.51.100.7", "secret": "new-password-9"}
    given = harness.client.put(f"/api/connections/{found}", json=moved)
    assert given.status_code == 200, given.text
    with harness.sessions() as session:
        kept = [
            event.detail
            for event in session.scalars(select(AuditEvent).where(AuditEvent.action == "connection.update"))
        ]
    assert [detail["secret"] for detail in kept] == ["kept", "replaced"]
