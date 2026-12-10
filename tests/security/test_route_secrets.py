import json
import re
import secrets

import pytest
from fastapi.testclient import TestClient

from minibrain import shared_secrets
from minibrain.auth.roles import Role
from tests.conftest import Harness
from tests.fake_provider import FakeProvider
from tests.security.test_route_matrix import endpoints
from tests.test_flow import SLUG, create_on_data
from tests.test_reference_models import allow, reference_body

CONNECTION_SECRET = f"warehouse-{secrets.token_hex(10)}"
PROVIDER_KEY = f"sk-test-{secrets.token_hex(12)}"
COLLECTOR_TOKEN = f"collector-{secrets.token_hex(12)}"
WAREHOUSE = {
    "name": "Warehouse",
    "kind": "postgres",
    "host": "127.0.0.1",
    "port": 9,
    "database": "analytics",
    "user": "reader",
    "ssl_mode": "disable",
}
STREAMS = frozenset({"/api/jobs/{job_id}/events"})


def planted(harness: Harness, provider: FakeProvider) -> dict[str, str]:
    client = harness.client
    create_on_data(harness)
    assert client.post("/api/connections", json=WAREHOUSE | {"secret": CONNECTION_SECRET}).status_code == 201
    allow(harness)
    assert client.post("/api/reference-models", json=reference_body(provider, key=PROVIDER_KEY)).status_code == 201
    headers = client.put("/api/policies/otel_headers", json={"value": f"Authorization=Bearer {COLLECTOR_TOKEN}"})
    assert headers.status_code == 200, headers.text
    join = client.post("/api/compute/join-tokens", json={"pool": "rack"})
    assert join.status_code == 201, join.text
    key = client.post("/api/keys", json={"name": "app", "models": [{"kind": "custom", "key": SLUG}]})
    assert key.status_code == 201, key.text
    found = {
        "connection secret": CONNECTION_SECRET,
        "provider key": PROVIDER_KEY,
        "collector token": COLLECTOR_TOKEN,
        "join token": join.json()["secret"],
        "api key": key.json()["secret"],
    }
    return found | {name: harness.settings.secret(name) for name in shared_secrets.TOKENS}


def filled(path: str) -> str:
    path = path.replace("{name}", SLUG).replace("{number}", "0").replace("{path:path}", "x")
    return re.sub(r"\{[^}]+\}", "1", path)


def shown(text: str, values: dict[str, str]) -> list[str]:
    return sorted(name for name, value in values.items() if value in text or json.dumps(value)[1:-1] in text)


def test_no_route_returns_a_secret_once_it_is_set(
    harness: Harness, provider: FakeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MINIBRAIN_OFFLINE", raising=False)
    values = planted(harness, provider)
    readers = {
        "admin": TestClient(harness.app, raise_server_exceptions=False, cookies=harness.client.cookies),
        "builder": harness.person(Role.BUILDER),
        "viewer": harness.person(Role.VIEWER),
    }
    leaked = {}
    read = 0
    for endpoint in endpoints(harness.app, "coordinator"):
        if endpoint.method != "GET" or not endpoint.path.startswith("/api/") or endpoint.path in STREAMS:
            continue
        for name, client in readers.items():
            reply = client.get(filled(endpoint.path))
            read += 1
            found = shown(reply.text, values)
            if found:
                leaked[(name, endpoint.path)] = found
    assert leaked == {}
    assert read > 350
