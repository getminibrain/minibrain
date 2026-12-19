import hashlib
import io
import os
import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fsspec.implementations.memory import MemoryFileSystem
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from minibrain import object_store
from minibrain.artifacts import CHUNK as ARTIFACT_CHUNK
from minibrain.artifacts import ArtifactStore
from minibrain.connections import vault
from minibrain.encryption import envelope, keys, rekey, sealed
from minibrain.encryption.envelope import CHUNK, HEADER, TAG, EnvelopeError, Wrapped
from minibrain.encryption.providers import KeyFile, LocalKeys
from minibrain.registry.files import store_for
from minibrain.registry.models import Connection
from minibrain.settings import Settings
from tests.conftest import FOLDER, Harness, stored_bytes, tickets_csv

SMALL = 64


class RingKeys:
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
def ring(tmp_path: Path) -> RingKeys:
    return RingKeys(LocalKeys(KeyFile(tmp_path / "keys" / "master.key", mounted=False)))


def sealed_bytes(ring: RingKeys, data: bytes, context: bytes = b"ctx", chunk: int = SMALL) -> bytes:
    sink = io.BytesIO()
    sealed.seal_stream(io.BytesIO(data), sink, ring, lambda _digest: context, chunk)
    return sink.getvalue()


def opened(ring: RingKeys, blob: bytes, context: bytes = b"ctx") -> bytes:
    with sealed.open_reader(io.BytesIO(blob), ring, context) as stream:
        return stream.read()


@pytest.mark.parametrize("size", [0, 1, SMALL - 1, SMALL, SMALL + 1, 3 * SMALL, 5 * SMALL + 7])
def test_every_size_round_trips_and_streams(ring: RingKeys, size: int) -> None:
    data = os.urandom(size)
    blob = sealed_bytes(ring, data)
    chunks = max(1, -(-size // SMALL))
    assert len(blob) == HEADER + size + chunks * TAG
    assert size < 16 or data[:16] not in blob
    assert opened(ring, blob) == data
    header = envelope.parse_header(blob[:HEADER])
    key = sealed.unwrap_any(ring, header, b"ctx")
    streamed = b"".join(envelope.plain_chunks(io.BytesIO(blob[HEADER:]), envelope.open_chunks(header, key)))
    assert streamed == data


def test_random_reads_match_the_plaintext(ring: RingKeys) -> None:
    data = os.urandom(10 * SMALL + 5)
    with sealed.open_reader(io.BytesIO(sealed_bytes(ring, data)), ring, b"ctx") as stream:
        for start, length in ((0, 3), (SMALL - 2, 5), (3 * SMALL, SMALL * 2), (10 * SMALL, 100), (len(data) + 4, 9)):
            stream.seek(start)
            assert stream.read(length) == data[start : start + length]
        assert stream.seek(0, io.SEEK_END) == len(data)


def test_a_read_on_another_thread_continues_where_the_last_one_stopped(ring: RingKeys) -> None:
    data = os.urandom(3 * SMALL + 5)
    found: list[bytes] = []
    with sealed.open_reader(io.BytesIO(sealed_bytes(ring, data)), ring, b"ctx") as stream:
        stream.seek(SMALL + 3)
        reader = threading.Thread(target=lambda: found.extend([stream.read(SMALL), stream.read(), stream.read()]))
        reader.start()
        reader.join()
    assert found == [data[SMALL + 3 : 2 * SMALL + 3], data[2 * SMALL + 3 :], b""]


def test_an_artifact_streamed_by_threads_taking_turns_arrives_whole(harness: Harness) -> None:
    store = store_for(harness.settings)
    payload = os.urandom(3 * ARTIFACT_CHUNK + 5)
    artifact_id = store.put_stream(io.BytesIO(payload)).id
    assert envelope.is_sealed(stored_bytes(store, artifact_id))
    pieces = store.chunks(artifact_id)
    with ThreadPoolExecutor(1) as first, ThreadPoolExecutor(1) as second:
        turns = [first, second, first, second, first, second]
        received = [turn.submit(next, pieces, b"").result() for turn in turns]
    assert b"".join(received) == payload


def chunk_slices(blob: bytes) -> list[bytes]:
    body = blob[HEADER:]
    return [body[start : start + SMALL + TAG] for start in range(0, len(body), SMALL + TAG)]


def test_flipped_bytes_reordered_and_cut_files_are_refused(ring: RingKeys) -> None:
    data = os.urandom(4 * SMALL + 10)
    blob = sealed_bytes(ring, data)
    parts = chunk_slices(blob)
    flipped = bytearray(blob)
    flipped[HEADER + SMALL + 3] ^= 1
    reordered = blob[:HEADER] + parts[1] + parts[0] + b"".join(parts[2:])
    cut_at_chunk = blob[:HEADER] + b"".join(parts[:2])
    cut_inside = blob[: HEADER + SMALL + 5]
    extended = blob + parts[1]
    fixed = bytearray(blob)
    fixed[20] ^= 1
    for broken in (bytes(flipped), reordered, cut_at_chunk, cut_inside, extended, bytes(fixed)):
        with pytest.raises(EnvelopeError):
            opened(ring, broken)


def flipped_at(blob: bytes, at: int) -> bytes:
    changed = bytearray(blob)
    changed[at] ^= 1
    return bytes(changed)


def changed_copies(ring: RingKeys, blob: bytes) -> dict[str, bytes]:
    head, parts = blob[:HEADER], chunk_slices(blob)
    other = chunk_slices(sealed_bytes(ring, os.urandom(4 * SMALL + 10)))
    starts = [HEADER + index * (SMALL + TAG) for index in range(len(parts))]
    found = {f"chunk {index} changed": flipped_at(blob, start + 1) for index, start in enumerate(starts)}
    found |= {
        f"chunk {index} tag changed": flipped_at(blob, start + len(parts[index]) - 1)
        for index, start in enumerate(starts)
    }
    found |= {
        "chunk size in the header changed": flipped_at(blob, len(envelope.MAGIC) + 7),
        "nonce prefix in the header changed": flipped_at(blob, len(envelope.MAGIC) + 8),
        "header of another file": sealed_bytes(ring, os.urandom(4 * SMALL + 10))[:HEADER] + blob[HEADER:],
        "cut after a chunk": head + b"".join(parts[:-1]),
        "cut inside a chunk": blob[:-5],
        "cut to the header": head,
        "chunks reordered": head + parts[1] + parts[0] + b"".join(parts[2:]),
        "middle chunk dropped": head + parts[0] + b"".join(parts[2:]),
        "chunk repeated": head + parts[0] + b"".join(parts),
        "last chunk appended again": blob + parts[-1],
        "chunk of another file appended": blob + other[0],
        "chunk of another file swapped in": head + other[0] + b"".join(parts[1:]),
        "bytes appended": blob + b"\0" * TAG,
    }
    return found


def test_every_chunk_the_header_and_the_length_are_authenticated(ring: RingKeys) -> None:
    data = os.urandom(4 * SMALL + 10)
    blob = sealed_bytes(ring, data)
    for case, broken in changed_copies(ring, blob).items():
        with pytest.raises(EnvelopeError):
            opened(ring, broken)
            pytest.fail(f"{case} opened")
    for case in ("cut after a chunk", "cut inside a chunk", "last chunk appended again", "bytes appended"):
        with (
            pytest.raises(EnvelopeError),
            sealed.open_reader(io.BytesIO(changed_copies(ring, blob)[case]), ring, b"ctx") as stream,
        ):
            stream.seek(-1, io.SEEK_END)
            stream.read(1)
            pytest.fail(f"the end of a file {case} was read")
    assert opened(ring, blob) == data


def test_bytes_sealed_again_with_the_files_own_data_key_pass_the_encryption_alone(ring: RingKeys) -> None:
    blob = sealed_bytes(ring, b"payroll " * 100, context=sealed.artifact_context("a" * 64))
    header = envelope.parse_header(blob[:HEADER])
    chunks = envelope.open_chunks(header, sealed.unwrap_any(ring, header, sealed.artifact_context("a" * 64)))
    forged = blob[:HEADER] + chunks.seal(0, b"forged", final=True)
    assert opened(ring, forged, context=sealed.artifact_context("a" * 64)) == b"forged"


def test_a_file_moved_to_another_name_does_not_open(ring: RingKeys) -> None:
    blob = sealed_bytes(ring, b"payroll", context=sealed.artifact_context("a" * 64))
    with pytest.raises(EnvelopeError):
        opened(ring, blob, context=sealed.artifact_context("b" * 64))


def test_plaintext_files_read_as_they_are(ring: RingKeys) -> None:
    assert opened(ring, b"text,label\nhello,greeting\n") == b"text,label\nhello,greeting\n"
    assert opened(ring, b"") == b""


def test_a_damaged_key_slot_falls_back_to_the_other(ring: RingKeys, tmp_path: Path) -> None:
    path = tmp_path / "blob"
    path.write_bytes(sealed_bytes(ring, b"x" * 300))
    with path.open("r+b") as handle:
        header = envelope.parse_header(handle.read(HEADER))
        key = sealed.unwrap_any(ring, header, b"ctx")
        envelope.rewrite_slot(handle, header, ring.wrap(key, b"ctx"))
    raw = bytearray(path.read_bytes())
    assert envelope.parse_header(bytes(raw[:HEADER])).newest.offset == envelope.SLOTS[1]
    raw[envelope.SLOTS[1] + 40] ^= 1
    with pytest.raises(EnvelopeError, match="key slots"):
        opened(ring, bytes(raw))


def artifact_files(root: Path) -> list[Path]:
    return [path for path in root.rglob("*") if path.is_file() and sealed_name(path)]


def sealed_name(path: Path) -> bool:
    return len(path.name) == 64 and path.parent.name == path.name[:2]


@pytest.mark.both_stores
def test_uploads_dataset_versions_and_staging_are_encrypted_at_rest(harness: Harness) -> None:
    data = tickets_csv()
    source = harness.client.post("/api/sources", files={"file": ("tickets.csv", data, "text/csv")})
    assert source.status_code == 201, source.text
    harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": source.json()["id"]})
    dataset_version = harness.client.post("/api/datasets/tickets/versions")
    assert dataset_version.status_code == 201, dataset_version.text
    home = harness.settings.home
    store = store_for(harness.settings)
    with harness.sessions() as session:
        stored = rekey.stored_ids(session, store)
    assert len(stored) == 2
    assert len(artifact_files(home / "artifacts")) == (2 if harness.store_kind == FOLDER else 0)
    for artifact_id in stored:
        blob = stored_bytes(store, artifact_id)
        assert envelope.is_sealed(blob[:HEADER]) and b"ticket 1 about" not in blob
    staged = list((home / "staging").rglob("staging.duckdb"))
    assert len(staged) == 1 and envelope.is_sealed(staged[0].read_bytes()[:HEADER])
    assert not [path for path in (home / "staging").rglob("*") if path.name.startswith(".building")]
    assert not (home / "cache").exists() or not any((home / "cache").rglob("*.parquet"))
    with store.open(hashlib.sha256(data).hexdigest()) as stream:
        assert stream.read() == data
    rows = harness.client.get(f"/api/sources/{source.json()['id']}/rows")
    assert rows.status_code == 200, rows.text
    assert "ticket 1 about" in rows.text
    key = home / "keys" / "master.key"
    assert stat.S_IMODE(key.stat().st_mode) == 0o600 and stat.S_IMODE(key.parent.stat().st_mode) == 0o700


@pytest.mark.both_stores
def test_workers_get_plaintext_and_store_their_outputs_encrypted(harness: Harness) -> None:
    payload = b"adapter weights " * 1000
    artifact_id = harness.upload(payload, "adapter", "file", "adapter.bin")
    stored = stored_bytes(store_for(harness.settings), artifact_id)
    assert envelope.is_sealed(stored) and payload[:64] not in stored
    downloaded = harness.client.get(
        f"/internal/worker/artifacts/{artifact_id}", headers={"Authorization": f"Bearer {harness.token}"}
    )
    assert downloaded.status_code == 200 and downloaded.content == payload


def test_files_written_before_encryption_stay_readable(harness: Harness) -> None:
    store = store_for(harness.settings)
    payload = b"plaintext artifact"
    plain = ArtifactStore(store.root, store.cache)
    unsealed = plain.put_stream(io.BytesIO(payload))
    assert store.path(unsealed.id).read_bytes() == payload
    with store.open(unsealed.id) as stream:
        assert stream.read() == payload
    assert store.materialize(unsealed.id, "file", "log.txt").read_bytes() == payload


@pytest.mark.both_stores
def test_turning_encryption_off_writes_plaintext_and_keeps_reading_sealed_files(harness: Harness) -> None:
    store = store_for(harness.settings)
    before = store.put_stream(io.BytesIO(b"sealed before"))
    changed = harness.client.put("/api/policies/encryption", json={"value": "off"})
    assert changed.status_code == 200, changed.text
    keys.keys_for(harness.settings).invalidate()
    after = store.put_stream(io.BytesIO(b"plain after"))
    assert stored_bytes(store, after.id) == b"plain after"
    with store.open(before.id) as stream:
        assert stream.read() == b"sealed before"


def test_the_bucket_only_ever_holds_ciphertext(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    filesystem = MemoryFileSystem()
    MemoryFileSystem.store.clear()
    monkeypatch.setitem(object_store.FILESYSTEMS, object_store.S3, lambda _config, _secret: filesystem)
    body = {
        "kind": "s3",
        "endpoint": "https://minio.internal:9000",
        "bucket": "ml-artifacts",
        "prefix": "team-a",
        "region": "",
        "access_key": "AKIAEXAMPLE",
        "secret": "not-a-real-secret",
    }
    assert harness.client.put("/api/settings/storage", json=body).status_code == 200
    data = tickets_csv(50)
    assert harness.client.post("/api/sources", files={"file": ("tickets.csv", data, "text/csv")}).status_code == 201
    artifact_id = hashlib.sha256(data).hexdigest()
    key = f"ml-artifacts/team-a/artifacts/{artifact_id[:2]}/{artifact_id}"
    blob = filesystem.cat_file(key)
    assert envelope.is_sealed(blob) and b"ticket 1 about" not in blob
    store = store_for(harness.settings)
    assert not store.local(artifact_id)
    with store.open(artifact_id) as stream:
        assert stream.read() == data
    assert store.remote is not None and list(store.remote.ids()) == [artifact_id]
    MemoryFileSystem.store.clear()


def test_connection_secrets_use_the_install_key(settings: Settings) -> None:
    settings.home.mkdir(parents=True)
    fresh = vault.seal(settings, "new-password", "minibrain.connection.1")
    assert fresh.startswith("envelope1:") and vault.unseal(settings, fresh, "minibrain.connection.1") == "new-password"
    assert (settings.home / "keys" / "master.key").is_file()
    assert not (settings.home / "secrets").exists()


def test_a_second_coordinator_never_makes_its_own_key(harness: Harness) -> None:
    key = harness.settings.home / "keys" / "master.key"
    assert key.is_file()
    key.rename(key.with_name("elsewhere.key"))
    fresh = keys.Keys(harness.settings)
    with pytest.raises(Exception, match="not on this server"):
        fresh.target()
    assert not key.exists()


def test_a_database_error_on_a_migrated_database_is_raised_not_read_as_no_policy(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def locked(_session: object) -> None:
        raise OperationalError("SELECT", {}, Exception("database is locked"))

    monkeypatch.setattr(keys, "load_policy", locked)
    fresh = keys.Keys(harness.settings)
    fresh.attach(harness.sessions)
    with pytest.raises(OperationalError):
        fresh.state()


def test_connection_rows_hold_envelope_tokens(harness: Harness) -> None:
    created = harness.client.post(
        "/api/connections",
        json={
            "name": "Warehouse",
            "kind": "postgres",
            "host": "db.internal",
            "port": 5432,
            "database": "analytics",
            "user": "ro",
            "ssl_mode": "require",
            "secret": "pg-password-1234",
        },
    )
    assert created.status_code == 201, created.text
    with harness.sessions() as session:
        row = session.scalars(select(Connection)).one()
        assert (row.secret or "").startswith("envelope1:") and "pg-password" not in (row.secret or "")


def test_chunk_size_is_one_mebibyte_by_default() -> None:
    assert CHUNK == 1 << 20
