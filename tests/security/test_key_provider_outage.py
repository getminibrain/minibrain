import io
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import select

from minibrain.encryption import envelope, vault_transit
from minibrain.encryption.envelope import HEADER
from minibrain.encryption.providers import KeyUnavailableError
from minibrain.registry.files import store_for
from minibrain.registry.models import Connection
from tests.conftest import Harness, tickets_csv
from tests.fake_vault import ROOT, FakeVault

ADDRESS = "https://vault.internal:8200"
VAULT = {"encryption": "vault", "vault_address": ADDRESS}
WAREHOUSE = {
    "name": "Warehouse",
    "kind": "postgres",
    "host": "127.0.0.1",
    "port": 9,
    "database": "analytics",
    "user": "reader",
    "ssl_mode": "disable",
    "secret": "outage-password-1234",
}


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeVault]:
    fake = FakeVault()
    monkeypatch.setitem(vault_transit.TRANSPORTS, ADDRESS, fake.transport())
    monkeypatch.setenv(vault_transit.SIGN_IN_ENV, ROOT)
    yield fake


def stored_files(root: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_with_the_key_provider_down_nothing_is_written_in_plaintext_and_nothing_opens(
    harness: Harness, vault: FakeVault
) -> None:
    assert harness.client.put("/api/settings/encryption", json={"values": VAULT}).status_code == 200
    store = store_for(harness.settings)
    kept = store.put_stream(io.BytesIO(b"sealed under vault before the outage")).id
    assert envelope.is_sealed(store.path(kept).read_bytes()[:HEADER])
    before = stored_files(store.root)
    vault.down = True
    data = tickets_csv(20)
    uploaded = harness.client.post("/api/sources", files={"file": ("tickets.csv", data, "text/csv")})
    assert uploaded.status_code >= 400
    created = harness.client.post("/api/connections", json=WAREHOUSE)
    assert created.status_code >= 400
    with harness.sessions() as session:
        assert session.scalars(select(Connection)).all() == []
    after = stored_files(store.root)
    added = {path: body for path, body in after.items() if path not in before}
    assert all(envelope.is_sealed(body[:HEADER]) for body in added.values()), sorted(map(str, added))
    assert not any(b"ticket 1 about" in body for body in after.values())
    with pytest.raises(KeyUnavailableError), store.open(kept) as stream:
        stream.read()
