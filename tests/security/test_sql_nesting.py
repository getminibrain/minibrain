import subprocess
import sys
from pathlib import Path

import pytest

from minibrain.data.mapping_parse import serialized
from minibrain.data.schema_changes import sql_usage
from minibrain.data.sources import MAX_NESTING, READERS, SourceError, Table, run_query, statement_tables, too_nested
from tests.conftest import Harness, tickets_csv
from tests.test_datasets import upload


def subqueries(depth: int) -> str:
    return "SELECT * FROM " + "(SELECT * FROM " * depth + "tickets" + ") AS q" * depth


def deep_shapes(depth: int) -> dict[str, str]:
    return {
        "subqueries": subqueries(depth),
        "scalar": "SELECT " + "(SELECT " * depth + "1" + ")" * depth,
        "case": "SELECT " + "CASE WHEN true THEN " * depth + "1" + " END" * depth,
        "calls": "SELECT " + "lower(" * depth + "'x'" + ")" * depth,
        "lists": "SELECT " + "[" * depth + "1" + "]" * depth,
    }


def test_deeply_nested_sql_is_refused_without_crashing_the_process() -> None:
    child = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import sys, threading\n"
            "from minibrain.data.sources import SourceError, statement_tables\n"
            "depth = int(sys.argv[1])\n"
            "sql = 'SELECT * FROM ' + '(SELECT * FROM ' * depth + 'tickets' + ') AS q' * depth\n"
            "def check():\n"
            "    try:\n"
            "        statement_tables(sql)\n"
            "    except SourceError as error:\n"
            "        print('refused:', error)\n"
            "worker = threading.Thread(target=check)\n"
            "worker.start()\n"
            "worker.join()\n",
            "150000",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert child.returncode == 0, f"the guard's process ended with {child.returncode}: {child.stderr[-500:]}"
    assert "nests too deeply" in child.stdout


@pytest.mark.parametrize("depth", [300, 600, 3000])
def test_nesting_beyond_python_recursion_is_a_refusal_not_a_500(depth: int) -> None:
    for name, sql in deep_shapes(depth).items():
        with pytest.raises(SourceError, match=r"nests too deeply|expression depth"):
            statement_tables(sql)
        assert serialized(sql) is None, name
        assert sql_usage(sql) == {}, name


def test_the_query_routes_answer_deep_sql_with_a_refusal(harness: Harness) -> None:
    upload(harness, "tickets.csv", tickets_csv())
    for sql in (subqueries(3000), "SELECT " + "CASE WHEN true THEN " * 400 + "1" + " END" * 400):
        answers = {
            "query": harness.client.post("/api/query", json={"sql": sql}),
            "shape": harness.client.post("/api/query/shape", json={"sql": sql}),
            "create": harness.client.post("/api/datasets", json={"name": "Probe", "sql": sql}),
        }
        for route, answer in answers.items():
            assert answer.status_code == 422, f"{route}: {answer.status_code}"


def test_ordinary_nesting_still_runs(tmp_path: Path) -> None:
    source = tmp_path / "tickets.csv"
    source.write_bytes(tickets_csv(20))
    tables = [Table(name="tickets", files=(str(source),), reader=READERS[".csv"])]
    assert len(run_query(tables, subqueries(40), None).rows) == 20
    for sql in deep_shapes(40).values():
        statement_tables(sql)


def test_brackets_in_strings_and_comments_neither_hide_nor_add_nesting() -> None:
    deep = subqueries(MAX_NESTING + 5)
    closers = ")" * (MAX_NESTING + 5)
    assert too_nested(f"SELECT '{closers}' AS hidden, * FROM {deep[len('SELECT * FROM ') :]}")
    assert too_nested(f"-- {closers}\n{deep}")
    assert too_nested(f"/* {closers} */ {deep}")
    assert too_nested(f"SELECT 1 {closers}, * FROM {deep[len('SELECT * FROM ') :]}")
    assert not too_nested(f"SELECT '{'(' * (MAX_NESTING + 5)}' AS text FROM tickets")
    assert not too_nested(f"SELECT 1 AS n -- {'(' * (MAX_NESTING + 5)}\nFROM tickets")
