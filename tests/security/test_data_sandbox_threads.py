from pathlib import Path
from typing import Any

import duckdb
import psutil
import pytest

from minibrain.artifacts import ArtifactStore
from minibrain.data import sources
from minibrain.data.runs import preview_capped, preview_caps
from minibrain.data.sources import Table, sandbox, stage


def staged_table(tmp_path: Path) -> Table:
    store = ArtifactStore(tmp_path / "artifacts", tmp_path / "cache")
    csv = tmp_path / "tickets.csv"
    csv.write_text("text,label\n" + "".join(f"ticket {index},label{index % 3}\n" for index in range(200)))
    return Table(name="tickets", staging=store.staged("tickets/tickets.csv", lambda target: stage(csv, target)))


def test_a_preview_over_staged_data_starts_no_duckdb_threads(tmp_path: Path) -> None:
    table = staged_table(tmp_path)
    process = psutil.Process()
    before = process.num_threads()
    with preview_capped(), sandbox([table]) as connection:
        found = connection.execute(
            "SELECT current_setting('threads'), current_setting('async_threads'), count(*) "
            "FROM tickets WHERE trim(label) <> ''"
        ).fetchone()
        during = process.num_threads()
    assert found == (preview_caps().threads, 0, 200)
    assert during - before <= preview_caps().threads


class Recorded:
    def __init__(self, inner: duckdb.DuckDBPyConnection, calls: list[str]) -> None:
        self.inner = inner
        self.calls = calls

    def execute(self, sql: str, *args: Any) -> "Recorded":
        self.calls.append(sql)
        self.inner.execute(sql, *args)
        return self

    def close(self) -> None:
        self.calls.append("close")
        self.inner.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


def test_a_sandbox_ends_its_query_before_it_closes_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = staged_table(tmp_path)
    calls: list[str] = []
    real = sources.connect
    monkeypatch.setattr(sources, "connect", lambda *args: Recorded(real(*args), calls))
    with sandbox([table]) as connection:
        assert connection.execute("SELECT count(*) FROM tickets WHERE trim(label) <> ''").fetchone() == (200,)
    assert calls[-2:] == [sources.FINISH_QUERY, "close"]
