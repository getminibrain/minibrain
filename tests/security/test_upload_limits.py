from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import func, select

from minibrain import body_limit, storage
from minibrain.api import uploads
from minibrain.registry.models import Source
from tests.conftest import Harness

KIB = 1024
BOUNDARY = "minibrain-test-boundary"
MULTIPART = {"content-type": f"multipart/form-data; boundary={BOUNDARY}"}


def rows(size: int) -> bytes:
    line = b"some text,label\n"
    return b"text,label\n" + line * (size // len(line))


def streamed(data: bytes) -> Iterator[bytes]:
    yield (
        f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="big.csv"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode()
    for start in range(0, len(data), KIB):
        yield data[start : start + KIB]
    yield f"\r\n--{BOUNDARY}--\r\n".encode()


def sources(harness: Harness) -> int:
    with harness.sessions() as session:
        return int(session.scalar(select(func.count(Source.id))) or 0)


def incoming(harness: Harness) -> list[Path]:
    folder = harness.app.state.store.root / "incoming"
    return list(folder.iterdir()) if folder.is_dir() else []


@pytest.fixture
def small_uploads(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> Harness:
    monkeypatch.setattr(uploads, "GIB", KIB)
    saved = harness.client.put("/api/settings/data", json={"upload_gib": 4})
    assert saved.status_code == 200 and saved.json()["upload_gib"] == 4
    return harness


def test_an_upload_within_the_setting_is_stored(small_uploads: Harness) -> None:
    files = {"file": ("small.csv", rows(2 * KIB), "text/csv")}
    assert small_uploads.client.post("/api/sources", files=files).status_code == 201


def test_an_upload_over_the_setting_is_refused_before_it_is_read(small_uploads: Harness) -> None:
    files = {"file": ("big.csv", rows(6 * KIB), "text/csv")}
    refused = small_uploads.client.post("/api/sources", files=files)
    assert refused.status_code == 413
    assert sources(small_uploads) == 0


def test_a_streamed_upload_stops_at_the_setting(small_uploads: Harness) -> None:
    refused = small_uploads.client.post("/api/sources", content=streamed(rows(64 * KIB)), headers=MULTIPART)
    assert refused.status_code == 413
    assert sources(small_uploads) == 0
    assert incoming(small_uploads) == []


def test_the_default_is_ten_gib_and_the_environment_can_lock_it(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert harness.client.get("/api/settings/data").json()["upload_gib"] == 10
    assert body_limit.limit_for("/api/sources") == 10 * 1024**3
    monkeypatch.setenv("MINIBRAIN_DATA_UPLOAD_GIB", "3")
    found = harness.client.get("/api/settings/data").json()
    assert found["upload_gib"] == 3 and "upload_gib" in found["locked"]
    assert harness.client.put("/api/settings/data", json={"upload_gib": 5}).status_code == 409


def test_an_upload_that_would_eat_the_disk_reserve_is_refused(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(body_limit, "free_bytes", lambda folder: storage.RESERVE_BYTES + 3 * KIB)
    files = {"file": ("small.csv", rows(4 * KIB), "text/csv")}
    refused = harness.client.post("/api/sources", files=files)
    assert refused.status_code == 507 and "free" in refused.json()["detail"]
    assert sources(harness) == 0


def test_a_streamed_upload_stops_when_the_disk_fills(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    left = iter([10 * 1024**3] + [storage.RESERVE_BYTES - 1] * 1000)
    monkeypatch.setattr(body_limit, "ROOM_EVERY", 4 * KIB)
    monkeypatch.setattr(body_limit, "free_bytes", lambda folder: next(left))
    refused = harness.client.post("/api/sources", content=streamed(rows(64 * KIB)), headers=MULTIPART)
    assert refused.status_code == 507
    assert sources(harness) == 0


def test_the_store_copy_needs_room_too(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(body_limit, "free_bytes", lambda folder: 10 * 1024**3)
    monkeypatch.setattr(
        storage, "disk_space", lambda folder: storage.Space(free=storage.RESERVE_BYTES + KIB, total=10 * KIB)
    )
    refused = harness.client.post("/api/sources", content=b"".join(streamed(rows(4 * KIB))), headers=MULTIPART)
    assert refused.status_code == 507 and "minibrain keeps" in refused.json()["detail"]
    assert sources(harness) == 0
