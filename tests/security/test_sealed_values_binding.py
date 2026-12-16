import base64
import hashlib
import io
import json
import random
import stat
import struct
from pathlib import Path

import pytest
from sqlalchemy import select

from minibrain import shared_secrets
from minibrain.connections.spec import ConnectionProblem
from minibrain.connections.store import secret_of
from minibrain.encryption import envelope, sealed
from minibrain.encryption.envelope import DIGEST, HEADER, SLOT, SLOTS, EnvelopeError, Wrapped
from minibrain.encryption.keys import key_file, keys_for
from minibrain.encryption.providers import KeyFile, KeyUnavailableError, LocalKeys
from minibrain.encryption.secrets import FORMAT, open_text, parse, seal_text
from minibrain.registry.models import Connection
from minibrain.registry.settings_store import write
from tests.conftest import Harness

WAREHOUSE = {
    "kind": "postgres",
    "host": "127.0.0.1",
    "port": 9,
    "database": "analytics",
    "user": "reader",
    "ssl_mode": "disable",
}
REFUSED = (EnvelopeError, KeyUnavailableError)
MUTATIONS = 400


class Ring:
    def __init__(self, ring: LocalKeys) -> None:
        self.ring = ring

    def sealing(self) -> bool:
        return True

    def wrap(self, key: bytes, context: bytes) -> Wrapped:
        return self.ring.wrap(key, context)

    def unwrap(self, wrapped: Wrapped, context: bytes) -> bytes:
        return self.ring.unwrap(wrapped, context)

    def is_current(self, wrapped: Wrapped) -> bool:
        return wrapped.key == self.ring.current()


@pytest.fixture
def ring(tmp_path: Path) -> Ring:
    return Ring(LocalKeys(KeyFile(tmp_path / "keys" / "master.key", mounted=False)))


def sealed_blob(ring: Ring, data: bytes, context: bytes) -> bytes:
    sink = io.BytesIO()
    sealed.seal_stream(io.BytesIO(data), sink, ring, lambda _digest: context, 64)
    return sink.getvalue()


def read_back(ring: Ring, blob: bytes, context: bytes) -> bytes:
    with sealed.open_reader(io.BytesIO(blob), ring, context) as stream:
        return stream.read()


def resigned(blob: bytearray) -> bytearray:
    for offset in SLOTS:
        body = bytes(blob[offset : offset + SLOT - DIGEST])
        blob[offset + SLOT - DIGEST : offset + SLOT] = hashlib.sha256(body).digest()
    return blob


def test_a_connection_secret_copied_to_another_connection_does_not_open(harness: Harness) -> None:
    first = harness.client.post("/api/connections", json=WAREHOUSE | {"name": "First", "secret": "first-password"})
    second = harness.client.post("/api/connections", json=WAREHOUSE | {"name": "Second", "secret": "second-password"})
    assert first.status_code == 201 and second.status_code == 201, (first.text, second.text)
    with harness.sessions() as session:
        rows = {row.name: row for row in session.scalars(select(Connection))}
        assert secret_of(harness.settings, rows["Second"]) == "second-password"
        rows["Second"].secret = rows["First"].secret
        with pytest.raises(ConnectionProblem):
            secret_of(harness.settings, rows["Second"])


def test_a_sealed_setting_copied_under_another_name_does_not_open(harness: Harness) -> None:
    with harness.sessions() as session:
        gateway = shared_secrets.sealed_value(session, "gateway_token")
        assert gateway is not None
        shared_secrets.store(session, harness.settings, "engine_token", "placeholder")
        session.flush()
        setting = shared_secrets.setting_key("engine_token")
        write(session, setting, {"sealed": gateway})
        with pytest.raises(REFUSED):
            shared_secrets.stored(session, harness.settings, "engine_token")
        session.rollback()


def test_a_sealed_value_whose_wrapped_key_is_swapped_or_changed_does_not_open(harness: Harness) -> None:
    keys = keys_for(harness.settings)
    first, second = seal_text(keys, "one", "minibrain.x.1"), seal_text(keys, "two", "minibrain.x.2")
    assert open_text(keys, first, "minibrain.x.1") == "one"
    wrapped_first, data_first = parse(first)
    wrapped_second, data_second = parse(second)

    def token(wrapped: Wrapped, data: bytes) -> str:
        body = {"wrap": wrapped.as_dict(), "data": base64.b64encode(data).decode()}
        encoded = json.dumps(body, separators=(",", ":"), sort_keys=True)
        return f"{FORMAT}:{base64.b64encode(encoded.encode()).decode()}"

    for forged in (
        token(wrapped_second, data_first),
        token(Wrapped(wrapped_first.provider, "0" * 16, wrapped_first.blob), data_first),
        token(wrapped_first, bytes([data_first[0] ^ 1]) + data_first[1:]),
        token(wrapped_first, data_second),
    ):
        with pytest.raises(REFUSED):
            open_text(keys, forged, "minibrain.x.1")


def test_a_hostile_header_is_refused_and_never_read_as_plaintext(ring: Ring) -> None:
    plain = b"payroll," * 40
    blob = sealed_blob(ring, plain, b"minibrain.artifact.a")
    chooser = random.Random(5)
    for _ in range(MUTATIONS):
        damaged = bytearray(blob)
        for _ in range(chooser.randint(1, 8)):
            at = chooser.randrange(len(envelope.MAGIC), HEADER)
            damaged[at] = chooser.randrange(256)
        if chooser.random() < 0.5:
            damaged = resigned(damaged)
        try:
            found = read_back(ring, bytes(damaged), b"minibrain.artifact.a")
        except REFUSED:
            continue
        assert found == plain


def test_a_slot_claiming_a_huge_or_nested_payload_is_refused(ring: Ring) -> None:
    blob = bytearray(sealed_blob(ring, b"payroll", b"ctx"))
    for payload in (b"[" * 1900, b'{"p":' * 380, b"\xff" * 1900):
        for length in (len(payload), 0xFFFF):
            body = struct.pack(">IH", 9, length) + payload
            body += bytes(SLOT - DIGEST - len(body))
            for offset in SLOTS:
                blob[offset : offset + SLOT] = body + hashlib.sha256(body).digest()
            with pytest.raises(EnvelopeError):
                read_back(ring, bytes(blob), b"ctx")


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_the_local_master_key_stays_private_through_rotation_and_retirement(harness: Harness) -> None:
    path = key_file(harness.settings).path
    provider = LocalKeys(KeyFile(path, mounted=False))
    assert mode_of(path) == 0o600 and mode_of(path.parent) == 0o700
    path.parent.chmod(0o755)
    first = provider.current()
    second = provider.rotate()
    assert first != second
    assert mode_of(path) == 0o600 and mode_of(path.parent) == 0o700
    assert provider.retire({second}) == [first]
    assert mode_of(path) == 0o600
    assert sorted(item.name for item in path.parent.iterdir()) == [path.name]
