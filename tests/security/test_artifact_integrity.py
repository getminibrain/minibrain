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
from minibrain.artifacts import CHUNK, ArtifactError, ArtifactStore, write_tar
from minibrain.encryption import duck, envelope
from minibrain.encryption.envelope import EnvelopeError
from minibrain.encryption.sealed import artifact_context, seal_stream
from minibrain.models.copies import CopyError
from minibrain.registry.files import store_for
from minibrain.registry.models import DatasetVersion
from tests.conftest import BUCKET, Harness, tickets_csv
from tests.fake_s3 import FakeS3
from tests.test_bucket_models import WEIGHTS_FILE, bucket_of, gateway_token, installed, object_key
from tests.test_models import pull_base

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
    assert refused.status_code == 422 and f"artifact {artifact_id} was changed" in refused.json()["detail"]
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
    with pytest.raises(duckdb.Error, match=rows_id):
        harness.client.get(rows)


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
