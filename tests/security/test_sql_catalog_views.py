from collections.abc import Callable
from pathlib import Path

import duckdb
import pytest

from minibrain.data.extensions import home
from minibrain.data.sources import READERS, SourceError, Table, run_query, stage, table_name_base
from tests.conftest import Harness, tickets_csv
from tests.test_datasets import upload

KNOWN = ("pg_settings", "pg_views", "pg_database", "duckdb_databases", "duckdb_tables", "sqlite_master")
SPELLINGS: tuple[Callable[[str], str], ...] = (
    lambda name: name,
    lambda name: name.upper(),
    lambda name: f'"{name}"',
    lambda name: f"main.{name}",
)
PLACES = (
    "SELECT * FROM {view}",
    "FROM {view}",
    "WITH x AS (SELECT * FROM {view}) SELECT * FROM x",
    "SELECT text FROM tickets WHERE text IN (SELECT CAST(COLUMNS(*) AS VARCHAR) FROM {view})",
    "SELECT * FROM tickets, LATERAL (SELECT * FROM {view}) AS x",
    "SELECT * FROM tickets JOIN {view} AS x ON true",
)


def system_views() -> list[str]:
    with duckdb.connect(config={"enable_external_access": False}) as connection:
        found = connection.execute(
            "SELECT DISTINCT view_name FROM duckdb_views() "
            "WHERE internal AND schema_name IN ('main', 'pg_catalog') ORDER BY 1"
        ).fetchall()
    return [str(row[0]) for row in found]


def sandboxes(tmp_path: Path) -> dict[str, list[Table]]:
    source = tmp_path / "tickets.csv"
    source.write_bytes(tickets_csv(20))
    staging = tmp_path / "staging.duckdb"
    stage(source, staging)
    return {
        "staged": [Table(name="tickets", staging=str(staging))],
        "filed": [Table(name="tickets", files=(str(source),), reader=READERS[".csv"])],
    }


def test_dataset_sql_never_reads_duckdb_catalog_views(tmp_path: Path) -> None:
    views = system_views()
    assert set(KNOWN) <= set(views)
    paths = (str(tmp_path), str(home()), str(Path.home()))
    problems = []
    for kind, tables in sandboxes(tmp_path).items():
        for view in views:
            for spell in SPELLINGS:
                sql = PLACES[0].format(view=spell(view))
                try:
                    result = run_query(tables, sql, 5)
                except SourceError as error:
                    if any(path in str(error) for path in paths):
                        problems.append(f"{kind}: leaked a path refusing {sql}")
                    continue
                problems.append(f"{kind}: ran {sql} -> {result.rows[:1]}")
    assert problems == []
    assert len(views) > 30


@pytest.mark.parametrize("place", PLACES)
def test_catalog_views_are_refused_wherever_they_appear(tmp_path: Path, place: str) -> None:
    tables = sandboxes(tmp_path)["staged"]
    for view in KNOWN:
        with pytest.raises(SourceError, match="DuckDB's own catalogue"):
            run_query(tables, place.format(view=view), 5)


def test_sources_are_never_named_after_a_catalog_view() -> None:
    for view in system_views():
        assert table_name_base(f"{view}.csv") != view


def test_every_dataset_route_refuses_the_catalog(harness: Harness) -> None:
    upload(harness, "tickets.csv", tickets_csv())
    for sql in ("SELECT * FROM pg_settings", "SELECT path FROM duckdb_databases", "SELECT sql FROM sqlite_master"):
        answers = {
            "query": harness.client.post("/api/query", json={"sql": sql}),
            "shape": harness.client.post("/api/query/shape", json={"sql": sql}),
            "create": harness.client.post("/api/datasets", json={"name": "Probe", "sql": sql}),
        }
        for route, answer in answers.items():
            assert answer.status_code == 422, f"{route}: {answer.text}"
            assert "DuckDB's own catalogue" in answer.json()["detail"], f"{route}: {answer.text}"
            assert "temp_directory" not in answer.text and "staging" not in answer.text
