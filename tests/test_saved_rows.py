from pathlib import Path

import duckdb
import pytest

from minibrain.artifacts import Checked
from minibrain.data import sources
from minibrain.encryption import duck
from minibrain.registry.files import store_for
from tests.conftest import Harness

GROUPS = 20
GROUP_ROWS = 2_000


def written(tmp_path: Path) -> Path:
    target = tmp_path / "dataset_version.parquet"
    text = " || ' ' || ".join(f"md5(i::varchar || '{part}')" for part in range(6))
    duckdb.execute(
        f"COPY (SELECT '[]' AS messages, {text} AS input, ['a', 'b', 'c'][1 + i % 3] AS expected "
        f"FROM range({GROUPS * GROUP_ROWS}) t(i) ORDER BY i) TO '{target}' "
        f"(FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE {GROUP_ROWS})"
    )
    return target


def test_pages_after_the_first_neither_hash_nor_scan_the_whole_version(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = written(tmp_path)
    store = store_for(harness.settings)
    stored = store.put_file(target)
    location = store.url(stored.id, target.name)
    hashed: list[int] = []
    take = Checked.take
    monkeypatch.setattr(Checked, "take", lambda self, data: (hashed.append(len(data)), take(self, data))[1])
    read: list[int] = []
    pieces = duck.PositionPerThread.read
    monkeypatch.setattr(duck.PositionPerThread, "read", lambda self, size=-1: read.append(size) or pieces(self, size))
    scans: list[str] = []
    first = sources.first_usable
    monkeypatch.setattr(sources, "first_usable", lambda connection, sql: scans.append(sql) or first(connection, sql))
    page = sources.saved_rows(location, 0, 50)
    assert (page.total, len(page.rows), page.example[1]) == (GROUPS * GROUP_ROWS, 50, "a")
    assert sum(hashed) == stored.size and len(scans) == 1
    hashed.clear()
    read.clear()
    later = sources.saved_rows(location, GROUPS * GROUP_ROWS // 2, 50)
    assert (later.total, len(later.rows), later.example) == (page.total, 50, page.example)
    assert sum(hashed) == 0 and len(scans) == 1
    assert sum(size for size in read if size > 0) < stored.size // 4
