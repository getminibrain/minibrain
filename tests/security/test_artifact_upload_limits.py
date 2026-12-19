import hashlib
import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from minibrain import body_limit, storage
from minibrain.api import uploads
from minibrain.artifacts import INCOMING, SIZES_KEPT, VERIFIED_KEPT, Recent
from minibrain.registry.files import PACKED, PACKED_KEPT, store_for
from minibrain.registry.models import Artifact
from minibrain.worker import LEASE_HEADER
from tests.conftest import Harness
from tests.test_flow import add_version, create_with_dataset

KIB = 1024
RACK = "rack"


def leased(harness: Harness) -> str:
    create_with_dataset(harness)
    add_version(harness, "lora")
    claim = harness.claim(["train"], "rack-1", RACK)
    assert claim is not None
    return str(claim["token"])


def headers(harness: Harness, lease: str, **extra: str) -> dict[str, str]:
    found = {
        "Authorization": f"Bearer {harness.join_token(RACK)}",
        "X-Artifact-Kind": "adapter",
        "X-Artifact-Packing": "file",
        "X-Artifact-Name": "adapter.bin",
        LEASE_HEADER: lease,
    }
    return found | extra


def chunks(size: int) -> Iterator[bytes]:
    for _ in range(size // KIB):
        yield b"x" * KIB


def put(harness: Harness, artifact_id: str, content: Any, sent: dict[str, str]) -> int:
    return harness.client.put(f"/internal/worker/artifacts/{artifact_id}", content=content, headers=sent).status_code


def stored(harness: Harness) -> list[Path]:
    root = harness.app.state.store.root
    return [path for path in root.rglob("*") if path.is_file()] if root.is_dir() else []


def registered(harness: Harness) -> int:
    with harness.sessions() as session:
        return session.query(Artifact).filter(Artifact.kind == "adapter").count()


def test_an_artifact_upload_without_a_declared_size_is_refused(harness: Harness) -> None:
    lease = leased(harness)
    before = stored(harness)
    assert put(harness, "a" * 64, chunks(64 * KIB), headers(harness, lease)) == 411
    assert stored(harness) == before and registered(harness) == 0


def test_an_artifact_upload_stops_at_its_declared_size(harness: Harness) -> None:
    lease = leased(harness)
    before = stored(harness)
    sent = headers(harness, lease, **{"Content-Length": str(4 * KIB)})
    assert put(harness, "a" * 64, chunks(64 * KIB), sent) == 413
    assert stored(harness) == before and registered(harness) == 0


def test_an_artifact_upload_that_would_eat_the_disk_reserve_is_refused(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    lease = leased(harness)
    asked: list[Path] = []

    def free(folder: Path) -> int:
        asked.append(folder)
        return storage.RESERVE_BYTES + 3 * KIB

    monkeypatch.setattr(body_limit, "free_bytes", free)
    data = b"y" * (8 * KIB)
    before = stored(harness)
    assert put(harness, hashlib.sha256(data).hexdigest(), data, headers(harness, lease)) == 507
    assert stored(harness) == before and registered(harness) == 0
    root = harness.app.state.store.root
    assert asked[0] == root
    assert uploads.artifact_folders({"app": harness.app}) == [root, root / INCOMING]


def test_an_artifact_upload_stops_when_the_disk_fills(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    lease = leased(harness)
    left = iter([10 * 1024**3, 10 * 1024**3, storage.RESERVE_BYTES - 1, storage.RESERVE_BYTES - 1])
    monkeypatch.setattr(body_limit, "ROOM_EVERY", 4 * KIB)
    monkeypatch.setattr(body_limit, "free_bytes", lambda folder: next(left, storage.RESERVE_BYTES - 1))
    data = b"z" * (16 * KIB)
    reply = put(
        harness,
        hashlib.sha256(data).hexdigest(),
        iter([data[i : i + KIB] for i in range(0, len(data), KIB)]),
        headers(harness, lease, **{"Content-Length": str(len(data))}),
    )
    assert reply == 507 and registered(harness) == 0


def test_a_worker_states_the_size_of_what_it_uploads(harness: Harness) -> None:
    assert harness.upload(b"a log of a job", "log", "file", "log.txt")


def test_remembered_artifact_sizes_and_file_lists_stay_bounded(harness: Harness) -> None:
    recent: Recent[str, int] = Recent(2)
    for key in ("a", "b", "a", "c"):
        recent.get(key, lambda key=key: len(key))
    assert list(recent.found) == ["a", "c"]
    recent.forget("a")
    assert list(recent.found) == ["c"]
    store = store_for(harness.settings)
    stored = store.put_stream(io.BytesIO(b"twelve bytes")).id
    assert store.plain_size(stored) == 12 and stored in store.sizes.found
    store.delete(stored)
    assert stored not in store.sizes.found
    assert PACKED.size == PACKED_KEPT and store.sizes.size == SIZES_KEPT and store.verified.size == VERIFIED_KEPT
