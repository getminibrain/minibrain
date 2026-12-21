import base64
import hashlib
import io
import os
import shutil
from pathlib import Path

import duckdb
import httpx2
import pytest
from fsspec.implementations.memory import MemoryFileSystem

from minibrain import object_store
from minibrain.artifacts import CHUNK, ArtifactError, ArtifactStore, Checked, write_tar
from minibrain.encryption import duck, envelope
from minibrain.encryption.envelope import HEADER, EnvelopeError
from minibrain.encryption.sealed import artifact_context, open_reader, seal_stream, unwrap_any
from minibrain.models.copies import CopyError
from minibrain.models.registry import base_config, read_chat_template
from minibrain.registry.files import store_for
from minibrain.registry.models import BaseModel, BaseModelStatus, DatasetVersion
from tests.conftest import BUCKET, Harness, tickets_csv
from tests.fake_s3 import FakeS3
from tests.test_bucket_models import WEIGHTS_FILE, bucket_of, gateway_token, installed, listing, object_key
from tests.test_models import pull_base
from tests.test_tools import gguf

FORGED = b"text,label\nforged row,forged\n"


def bucket_storage(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> MemoryFileSystem:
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
    return filesystem


def read_all(store: ArtifactStore, artifact_id: str) -> bytes:
    with store.open(artifact_id) as stream:
        return stream.read()


def streamed(store: ArtifactStore, artifact_id: str) -> bytes:
    return b"".join(store.chunks(artifact_id))


def worker_fetch(harness: Harness, artifact_id: str) -> httpx2.Response:
    return harness.client.get(
        f"/internal/worker/artifacts/{artifact_id}", headers={"Authorization": f"Bearer {harness.token}"}
    )


def nothing_cached(store: ArtifactStore) -> bool:
    return not store.cache.exists() or not any(store.cache.iterdir())


def test_a_plain_file_written_over_an_encrypted_one_in_the_bucket_fails_to_read(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    filesystem = bucket_storage(harness, monkeypatch)
    data = tickets_csv(50)
    assert harness.client.post("/api/sources", files={"file": ("tickets.csv", data, "text/csv")}).status_code == 201
    artifact_id = hashlib.sha256(data).hexdigest()
    key = f"ml-artifacts/team-a/artifacts/{artifact_id[:2]}/{artifact_id}"
    assert envelope.is_sealed(filesystem.cat_file(key))
    filesystem.pipe_file(key, FORGED)
    store = store_for(harness.settings)
    for read in (read_all, streamed):
        with pytest.raises(ArtifactError, match=f"artifact {artifact_id} was changed in storage"):
            read(store, artifact_id)
    with pytest.raises(ArtifactError, match=artifact_id):
        store.materialize(artifact_id, "file", "tickets.csv")
    assert nothing_cached(store)
    refused = worker_fetch(harness, artifact_id)
    assert refused.status_code == 409 and refused.json()["artifact"] == artifact_id
    assert refused.json()["detail"].startswith("The source tickets.csv failed its integrity check")
    worker = harness.worker(kinds=["train"])
    with pytest.raises(httpx2.HTTPStatusError, match=artifact_id):
        worker.material({"id": artifact_id, "packing": "file", "name": "tickets.csv"})
    assert not worker.store.has(artifact_id) and nothing_cached(worker.store)
    assert not any(worker.store.incoming().iterdir())
    MemoryFileSystem.store.clear()


def test_a_sealed_file_swapped_for_another_or_sealed_from_other_bytes_fails_to_read(harness: Harness) -> None:
    store = store_for(harness.settings)
    kept = harness.upload(b"adapter weights " * 1000, "adapter", "file", "adapter.bin")
    other = harness.upload(b"other weights " * 1000, "adapter", "file", "other.bin")
    original = store.path(kept).read_bytes()
    assert envelope.is_sealed(original)
    shutil.copyfile(store.path(other), store.path(kept))
    with pytest.raises(EnvelopeError, match=f"artifact {kept}"):
        read_all(store, kept)
    assert store.keys is not None
    sink = io.BytesIO()
    seal_stream(io.BytesIO(b"forged weights " * 1000), sink, store.keys, lambda _digest: artifact_context(kept))
    store.path(kept).write_bytes(sink.getvalue())
    for read in (read_all, streamed):
        with pytest.raises(ArtifactError, match=f"artifact {kept} was changed in storage"):
            read(store, kept)
    with pytest.raises(ArtifactError, match=kept):
        store.materialize(kept, "file", "adapter.bin")
    assert nothing_cached(store)
    store.path(kept).write_bytes(original)
    assert read_all(store, kept) == b"adapter weights " * 1000


def forged_tar(tmp_path: Path) -> bytes:
    folder = tmp_path / "forged"
    folder.mkdir()
    (folder / "adapter_config.json").write_text('{"forged": true}')
    sink = io.BytesIO()
    write_tar(folder, sink)
    return sink.getvalue()


def test_files_changed_in_the_local_folder_fail_every_read(harness: Harness, tmp_path: Path) -> None:
    store = store_for(harness.settings)
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter_config.json").write_text('{"r": 8}')
    (adapter / "adapter_model.safetensors").write_bytes(b"weights " * 4096)
    packed = store.put_dir(adapter).id
    store.path(packed).write_bytes(forged_tar(tmp_path))
    with pytest.raises(ArtifactError, match=packed):
        store.materialize(packed, "tar", "adapter")
    assert nothing_cached(store)
    log = harness.upload(b"step 1 loss 0.5\n" * 100, "log", "file", "log.txt")
    store.path(log).write_bytes(b"")
    with pytest.raises(ArtifactError, match=log):
        read_all(store, log)
    large = harness.upload(os.urandom(2 * CHUNK + 5), "adapter", "file", "adapter.bin")
    store.path(large).write_bytes(os.urandom(2 * CHUNK + 5))
    pieces = store.chunks(large)
    assert len(next(pieces)) == len(next(pieces)) == CHUNK
    with pytest.raises(ArtifactError, match=large):
        next(pieces)
    data = tickets_csv(50)
    source = harness.client.post("/api/sources", files={"file": ("tickets.csv", data, "text/csv")})
    harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": source.json()["id"]})
    saved = harness.client.post("/api/datasets/tickets/versions")
    assert saved.status_code == 201, saved.text
    rows = f"/api/dataset-versions/{saved.json()['id']}/rows"
    assert harness.client.get(rows).status_code == 200
    with harness.sessions() as session:
        version = session.get(DatasetVersion, saved.json()["id"])
        assert version is not None and version.artifact_id is not None
        rows_id = version.artifact_id
    duckdb.execute(f"COPY (SELECT 'forged' AS input) TO '{tmp_path / 'forged.parquet'}' (FORMAT parquet)")
    store.path(rows_id).write_bytes((tmp_path / "forged.parquet").read_bytes())
    connection = duckdb.connect()
    duck.register(connection)
    with pytest.raises(duckdb.Error, match=rows_id):
        connection.execute(f"SELECT count(*) FROM read_parquet('{store.url(rows_id, 'rows.parquet')}')")
    refused = harness.client.get(rows)
    assert refused.status_code == 409 and refused.json()["artifact"] == rows_id
    assert f"artifact {rows_id[:12]}" in refused.json()["detail"]


@pytest.mark.parametrize("store_kind", [BUCKET])
@pytest.mark.usefixtures("hub")
def test_a_machine_refuses_a_base_model_file_swapped_in_the_bucket(
    harness: Harness, moto: FakeS3, tmp_path: Path
) -> None:
    detail = installed(harness)
    sha = next(entry["sha256"] for entry in detail["files"] if entry["path"] == WEIGHTS_FILE)
    moto.client.put_object(Bucket=bucket_of(harness), Key=object_key(sha), Body=b"forged weights")
    weights = tmp_path / "engine" / "weights"
    with pytest.raises(CopyError, match="SHA-256"):
        pull_base(harness.client, gateway_token(harness), "tiny", weights)
    assert not (weights / WEIGHTS_FILE).exists()


def hashed_bytes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    counted: list[int] = []
    take = Checked.take

    def counting(self: Checked, data: bytes | memoryview) -> None:
        counted.append(len(data))
        take(self, data)

    monkeypatch.setattr(Checked, "take", counting)
    return counted


def parquet_rows(store: ArtifactStore, artifact_id: str) -> list[tuple[object, ...]]:
    connection = duckdb.connect()
    duck.register(connection)
    try:
        return connection.execute(f"SELECT * FROM read_parquet('{store.url(artifact_id, 'rows.parquet')}')").fetchall()
    finally:
        connection.close()


def place(harness: Harness, request: pytest.FixtureRequest, artifact_id: str, data: bytes) -> None:
    if harness.store_kind == BUCKET:
        moto: FakeS3 = request.getfixturevalue("moto")
        moto.client.put_object(Bucket=bucket_of(harness), Key=object_key(artifact_id), Body=data)
        return
    target = store_for(harness.settings).path(artifact_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    swap = target.with_name(f"{artifact_id}.swap")
    swap.write_bytes(data)
    os.replace(swap, target)


def later_mtime(path: Path) -> None:
    found = path.stat()
    os.utime(path, ns=(found.st_atime_ns, found.st_mtime_ns + 10**9))


def test_a_sealed_file_is_hashed_once_and_then_read_without_hashing_until_it_changes(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = store_for(harness.settings)
    payload = os.urandom(3 * CHUNK + 5)
    artifact_id = harness.upload(payload, "adapter", "file", "adapter.bin")
    path = store.path(artifact_id)
    assert envelope.is_sealed(path.read_bytes()[:HEADER])
    hashed = hashed_bytes(monkeypatch)
    assert read_all(store, artifact_id) == payload and sum(hashed) == len(payload)
    hashed.clear()
    assert read_all(store, artifact_id) == payload and streamed(store, artifact_id) == payload
    assert store.materialize(artifact_id, "file", "adapter.bin").read_bytes() == payload
    assert sum(hashed) == 0
    original = path.read_bytes()
    second_chunk = HEADER + CHUNK + envelope.TAG + 7
    path.write_bytes(original[:second_chunk] + bytes([original[second_chunk] ^ 1]) + original[second_chunk + 1 :])
    with pytest.raises(EnvelopeError, match=f"artifact {artifact_id}: chunk 1 failed authentication"):
        read_all(store, artifact_id)
    assert store.keys is not None
    header = envelope.parse_header(original[:HEADER])
    chunks = envelope.open_chunks(header, unwrap_any(store.keys, header, artifact_context(artifact_id)))
    path.write_bytes(original[:HEADER] + chunks.seal(0, b"forged weights", final=True))
    with pytest.raises(ArtifactError, match=f"artifact {artifact_id} was changed in storage"):
        read_all(store, artifact_id)


@pytest.mark.parametrize("store_kind", [BUCKET])
@pytest.mark.usefixtures("hub")
def test_bytes_sealed_with_the_data_key_a_machine_gets_pass_the_encryption_and_fail_the_hash(
    harness: Harness, moto: FakeS3
) -> None:
    installed(harness)
    entry = next(item for item in listing(harness).json()["files"] if item["path"] == "config.json")
    key = object_key(entry["sha256"])
    head = moto.client.get_object(Bucket=bucket_of(harness), Key=key)["Body"].read()[:HEADER]
    chunks = envelope.open_chunks(envelope.parse_header(head), base64.b64decode(entry["key"]))
    forged = head + chunks.seal(0, b'{"model_type": "forged"}', final=True)
    store = store_for(harness.settings)
    with open_reader(io.BytesIO(forged), store.keys, artifact_context(entry["sha256"])) as stream:
        assert stream.read() == b'{"model_type": "forged"}'
    moto.client.put_object(Bucket=bucket_of(harness), Key=key, Body=forged)
    with pytest.raises(ArtifactError, match=f"artifact {entry['sha256']} was changed in storage"):
        read_all(store, entry["sha256"])
    with harness.sessions() as session:
        model = session.get(BaseModel, "tiny")
        assert model is not None and base_config(harness.settings, model) is None


@pytest.mark.both_stores
def test_a_plain_file_is_hashed_once_and_a_file_swapped_after_that_is_caught(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, tmp_path: Path
) -> None:
    store = store_for(harness.settings)
    payload = os.urandom(2 * CHUNK + 5)
    artifact_id = hashlib.sha256(payload).hexdigest()
    place(harness, request, artifact_id, payload)
    hashed = hashed_bytes(monkeypatch)
    assert read_all(store, artifact_id) == payload and sum(hashed) == len(payload)
    hashed.clear()
    assert read_all(store, artifact_id) == payload and streamed(store, artifact_id) == payload
    assert sum(hashed) == 0
    place(harness, request, artifact_id, os.urandom(len(payload)))
    for read in (read_all, streamed):
        with pytest.raises(ArtifactError, match=f"artifact {artifact_id} was changed in storage"):
            read(store, artifact_id)
    duckdb.execute(f"COPY (SELECT range AS id FROM range(50000)) TO '{tmp_path / 'rows.parquet'}' (FORMAT parquet)")
    rows = (tmp_path / "rows.parquet").read_bytes()
    rows_id = hashlib.sha256(rows).hexdigest()
    place(harness, request, rows_id, rows)
    hashed.clear()
    assert len(parquet_rows(store, rows_id)) == 50000 and sum(hashed) == len(rows)
    hashed.clear()
    assert len(parquet_rows(store, rows_id)) == 50000 and sum(hashed) == 0
    duckdb.execute(
        f"COPY (SELECT range + 1 AS id FROM range(50000)) TO '{tmp_path / 'forged.parquet'}' (FORMAT parquet)"
    )
    place(harness, request, rows_id, (tmp_path / "forged.parquet").read_bytes())
    with pytest.raises(duckdb.Error, match=rows_id):
        parquet_rows(store, rows_id)


def test_a_plain_file_written_in_place_after_its_check_fails_even_in_the_middle_of_a_read(harness: Harness) -> None:
    store = store_for(harness.settings)
    payload = os.urandom(2 * CHUNK + 5)
    artifact_id = hashlib.sha256(payload).hexdigest()
    path = store.path(artifact_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    assert read_all(store, artifact_id) == payload
    with store.open(artifact_id) as stream:
        assert stream.read(CHUNK) == payload[:CHUNK]
        with path.open("r+b") as handle:
            handle.write(os.urandom(len(payload)))
        later_mtime(path)
        with pytest.raises(ArtifactError, match=f"artifact {artifact_id} changed in storage while it was read"):
            stream.read(CHUNK)
    with pytest.raises(ArtifactError, match=f"artifact {artifact_id} was changed in storage"):
        read_all(store, artifact_id)


@pytest.mark.parametrize("store_kind", [BUCKET])
def test_a_plain_gguf_in_the_bucket_is_checked_whole_before_its_chat_template_is_trusted(
    harness: Harness, moto: FakeS3, monkeypatch: pytest.MonkeyPatch
) -> None:
    weights = gguf("{{ messages }}") + os.urandom(2 * CHUNK)
    artifact_id = hashlib.sha256(weights).hexdigest()
    moto.client.put_object(Bucket=bucket_of(harness), Key=object_key(artifact_id), Body=weights)
    entry = {"path": "model.gguf", "size": len(weights), "sha256": artifact_id}
    model = BaseModel(
        id="plain-gguf", source="hub", name="Plain GGUF", status=BaseModelStatus.AVAILABLE, store=BUCKET, files=[entry]
    )
    hashed = hashed_bytes(monkeypatch)
    assert read_chat_template(harness.settings, model) == "{{ messages }}" and sum(hashed) == len(weights)
    hashed.clear()
    assert read_chat_template(harness.settings, model) == "{{ messages }}" and sum(hashed) == 0
    forged = gguf("{{ forged }}") + os.urandom(2 * CHUNK)
    moto.client.put_object(Bucket=bucket_of(harness), Key=object_key(artifact_id), Body=forged)
    assert read_chat_template(harness.settings, model) is None
