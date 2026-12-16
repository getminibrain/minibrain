import json
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import pytest
from sqlalchemy import select

from minibrain.connections.spec import ConnectionConfig
from minibrain.connections.store import Resolved
from minibrain.presets import PLANNED, preset
from minibrain.registry.models import Job, JobKind, Model
from minibrain.sql import databases
from minibrain.sql.databases import ALIAS, ScannerDatabase, SqliteDatabase, open_demo, scanner_options
from minibrain.sql.job import run_all
from minibrain.sql.results import Outcome, QueryFailed, compare, run_query
from minibrain.sql.schema import TableSchema, rendered_schema
from minibrain.sql.statements import (
    StatementRefused,
    checked,
    normalized_sql,
    ordered,
    query_key,
    query_of,
    sql_answers,
)
from minibrain.tasks.contracts import FREE_TEXT, json_contract
from minibrain.tasks.examples import single
from minibrain.tasks.graders import ExecutionMatch, GraderError, SqlMatch, build, grade
from minibrain.tasks.service import graders_of
from minibrain.tasks.training_methods import reward_graders
from tests.conftest import Harness, blank_dataset
from tests.fake_provider import FakeProvider
from tests.test_extract import answer_all, dataset_of
from tests.test_general import versions
from tests.test_reference_models import add_reference, allow

SLUG = "shop-questions"
PASSWORD = "warehouse-password-never-shown"
SHOP = """
CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT, town TEXT);
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER, total NUMERIC, placed DATE);
INSERT INTO customers VALUES (1, 'Ada', 'Marrowby'), (2, 'Bram', 'Saltmere'), (3, 'Cleo', 'Marrowby');
INSERT INTO orders VALUES (1, 1, 10.5, '2026-01-02'), (2, 1, 4, '2026-01-05'), (3, 2, 7.25, '2026-02-01');
"""


def memory_shop() -> SqliteDatabase:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.executescript(SHOP)
    return SqliteDatabase(lambda: connection)


@pytest.fixture
def shop() -> Iterator[SqliteDatabase]:
    found = memory_shop()
    yield found
    found.close()


@pytest.mark.parametrize(
    ("sql", "kept"),
    [
        ("SELECT * FROM customers", "SELECT * FROM customers"),
        (
            "  with recent AS (SELECT * FROM orders) SELECT count(*) FROM recent;  ",
            "with recent AS (SELECT * FROM orders) SELECT count(*) FROM recent",
        ),
        (
            "(SELECT name FROM customers) UNION (SELECT town FROM customers)",
            "(SELECT name FROM customers) UNION (SELECT town FROM customers)",
        ),
        (
            "SELECT 'a; DELETE FROM x' AS text, \"update\" FROM t -- trailing; comment\n",
            "SELECT 'a; DELETE FROM x' AS text, \"update\" FROM t",
        ),
        ("SELECT /* ; */ 1", "SELECT /* ; */ 1"),
        ("SELECT replace(name, 'a', 'b') FROM customers", "SELECT replace(name, 'a', 'b') FROM customers"),
        (
            "SELECT 5 - -3, '#1', '--x', 'a [b] c' FROM customers -- a note",
            "SELECT 5 - -3, '#1', '--x', 'a [b] c' FROM customers",
        ),
        ("SELECT [order id], tags[1] FROM customers /* one comment */", "SELECT [order id], tags[1] FROM customers"),
        ("SELECT 1; -- done", "SELECT 1"),
        ("SELECT 1 ; /* done */ ;\n-- really", "SELECT 1"),
    ],
)
def test_single_read_only_selects_pass(sql: str, kept: str) -> None:
    assert checked(sql) == kept


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("UPDATE customers SET name = 'x'", "starts with UPDATE"),
        ("DELETE FROM customers", "starts with DELETE"),
        ("DROP TABLE customers", "starts with DROP"),
        ("INSERT INTO customers VALUES (9, 'x', 'y')", "starts with INSERT"),
        ("WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone", "has DELETE"),
        ("WITH moved AS (UPDATE orders SET total = 0 RETURNING id) SELECT * FROM moved", "has UPDATE"),
        ("SELECT 1; DELETE FROM customers", "second statement"),
        ("SELECT 1;; SELECT 2", "second statement"),
        ("SELECT * INTO copy FROM customers", "has INTO"),
        ("SELECT * FROM customers FOR UPDATE", "has UPDATE"),
        ("SELECT * FROM customers FOR SHARE", "locks rows"),
        ("SELECT pg_sleep(100)", r"pg_sleep\(\) is not allowed"),
        ("SELECT 'it\\'s'; DELETE FROM customers; --'", "backslashes"),
        ("SELECT $$ ' $$; DELETE FROM customers; --'", "dollar"),
        ("SELECT 1 /*! ; DELETE FROM customers */", "comments that run code"),
        ("SELECT 1 /* never closed", "comment is not closed"),
        ("SELECT 'never closed", "quote is not closed"),
        ("SELECT 1 --x\n; DELETE FROM customers", "space after --"),
        ("SELECT 1 --'\n; DELETE FROM customers; --'", "space after --"),
        ("SELECT 1 --'\n, pg_sleep(100) --'", "space after --"),
        ("SELECT 1 # '\n, SLEEP(100) -- '", "MySQL reads it as a comment"),
        ("SELECT 1 #'\n; DELETE FROM customers; #'", "MySQL reads it as a comment"),
        ("SELECT 1 /* /* */ ' */ , pg_sleep(9) --'", "nested comments"),
        ("SELECT 1 /*M! , SLEEP(1) */", "comments that run code"),
        ("SELECT 1 -- note\r, pg_sleep(1)", r"pg_sleep\(\) is not allowed"),
        ('SELECT "pg_sleep"(1)', r"pg_sleep\(\) is not allowed"),
        ("SELECT pg_catalog.`sleep`(1)", r"sleep\(\) is not allowed"),
        ("SELECT pg_try_advisory_lock(1)", r"pg_try_advisory_lock\(\) is not allowed"),
        ("SELECT lo_from_bytea(0, 'x')", r"lo_from_bytea\(\) is not allowed"),
        ("SELECT 1 AS [a'] , pg_sleep(0) , ['] FROM customers", "SQLite reads brackets as a name"),
        ("SELECT 1 AS [-- ], pg_sleep(0)", "SQLite reads brackets as a name"),
        ("SELECT tags[pg_sleep(1)] FROM customers", r"pg_sleep\(\) is not allowed"),
        ("   ", "empty"),
        ("EXPLAIN ANALYZE SELECT 1", "starts with EXPLAIN"),
        ("PRAGMA writable_schema = 1", "starts with PRAGMA"),
    ],
)
def test_anything_but_one_read_only_select_is_refused(sql: str, reason: str) -> None:
    with pytest.raises(StatementRefused, match=reason):
        checked(sql)


@pytest.mark.timeout(5)
@pytest.mark.parametrize("sql", ["SELECT 1" + " /*" * 60_000, "SELECT 1 /* x" + " /*" * 60_000])
def test_a_long_run_of_unclosed_comments_is_refused_at_once(sql: str) -> None:
    with pytest.raises(StatementRefused, match="comment is not closed"):
        checked(sql)


def test_order_whitespace_case_and_fences() -> None:
    assert ordered("SELECT name FROM customers ORDER BY name")
    assert not ordered("SELECT * FROM (SELECT name FROM customers ORDER BY name) AS x")
    assert not ordered("SELECT rank() OVER (ORDER BY total) FROM orders")
    assert ordered("SELECT 1 UNION SELECT 2 ORDER BY 1")
    assert query_of("Here it is:\n```sql\nSELECT 1;\n```") == "SELECT 1"
    assert normalized_sql("select a,b\nFROM   t;") == normalized_sql("SELECT a , b FROM t")
    assert normalized_sql("SELECT a FROM t") != normalized_sql("SELECT b FROM t")
    assert sql_answers([f"SELECT {index}" for index in range(10)])
    assert not sql_answers(["Paris"] * 10)


def test_results_match_on_rows_with_order_only_when_asked(shop: SqliteDatabase) -> None:
    expected = run_query(shop, "SELECT name, town FROM customers")
    reordered = run_query(shop, "SELECT town, name FROM customers ORDER BY name DESC")
    assert compare(expected, reordered, ordered=False).matched
    assert not compare(expected, reordered, ordered=True).matched
    assert compare(run_query(shop, "SELECT count(*) FROM orders"), run_query(shop, "SELECT 3.0"), False).matched
    narrower = run_query(shop, "SELECT name FROM customers")
    found = compare(expected, narrower, ordered=False)
    assert not found.matched and found.note == "1 columns, and the expected query returns 2."
    other = run_query(shop, "SELECT name, town FROM customers WHERE id < 3")
    assert not compare(expected, other, ordered=False).matched
    assert (expected.rows, expected.columns, other.rows) == (3, 2, 2)


def test_failures_keep_their_error_and_score_zero(shop: SqliteDatabase) -> None:
    broken = run_query(shop, "SELECT nope FROM customers")
    assert not broken.ran and broken.error is not None and "nope" in broken.error
    refused = run_query(shop, "DELETE FROM customers")
    assert refused.error == "Not run: only a read-only SELECT runs, and this query starts with DELETE."
    good = run_query(shop, "SELECT name FROM customers")
    assert not compare(good, broken, ordered=False).matched
    expected_failed = compare(broken, good, ordered=False)
    assert not expected_failed.matched and expected_failed.note is not None
    assert run_query(shop, "SELECT count(*) FROM customers").rows == 1


def test_sqlite_runs_read_only_with_a_timeout_and_a_row_limit(shop: SqliteDatabase) -> None:
    with pytest.raises(QueryFailed, match="not authorized"):
        shop.fetch("DELETE FROM customers", 10, 5)
    with pytest.raises(QueryFailed, match="not authorized"):
        shop.fetch("ATTACH DATABASE ':memory:' AS other", 10, 5)
    endless = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT count(*) FROM n"
    stopped = run_query(shop, endless, seconds=0.2)
    assert stopped.error == "The query did not finish within 0.2 seconds and was stopped."
    many = run_query(
        shop, "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n LIMIT 50) SELECT x FROM n", 10
    )
    assert (many.rows, many.truncated) == (10, True)
    assert shop.fetch("SELECT name FROM customers", 10, 5)[1] == [("Ada",), ("Bram",), ("Cleo",)]


def test_too_many_rows_compare_only_when_ordered(shop: SqliteDatabase) -> None:
    sql = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n LIMIT 50) SELECT x FROM n"
    left, right = run_query(shop, sql, 10), run_query(shop, f"{sql} ORDER BY x", 10)
    assert compare(left, right, ordered=True).matched
    unordered = compare(left, right, ordered=False)
    assert not unordered.matched and "ORDER BY" in (unordered.note or "")
    assert not compare(left, run_query(shop, "SELECT 1", 10), ordered=True).matched


def test_schema_is_compact_and_trimmed_with_the_tables_queries_use_first(shop: SqliteDatabase) -> None:
    tables = shop.tables()
    assert tables == [
        TableSchema("customers", (("id", "INTEGER"), ("name", "TEXT"), ("town", "TEXT"))),
        TableSchema(
            "orders", (("id", "INTEGER"), ("customer_id", "INTEGER"), ("total", "NUMERIC"), ("placed", "DATE"))
        ),
    ]
    rendered = rendered_schema(tables, ["SELECT * FROM orders"])
    assert rendered.text.splitlines()[0] == "orders(id INTEGER, customer_id INTEGER, total NUMERIC, placed DATE)"
    assert (rendered.tables, rendered.shown) == (2, 2)
    wide = [TableSchema(f"t{index}", tuple((f"c{column}", "TEXT") for column in range(60))) for index in range(400)]
    trimmed = rendered_schema(wide, ['SELECT c1 FROM "t399"'])
    lines = trimmed.text.splitlines()
    assert lines[0].startswith("t399(c0 TEXT") and lines[0].endswith("… 20 more columns)")
    assert lines[-1].startswith(f"… {400 - trimmed.shown} more tables, columns not shown: t")
    assert lines[-1].endswith("more")
    assert trimmed.tables == 400 and 0 < trimmed.shown < 400 and len(trimmed.text) < 8000


def test_the_graders_score_from_the_runs(shop: SqliteDatabase) -> None:
    example = single("Who lives in Marrowby?", "SELECT name FROM customers WHERE town = 'Marrowby'")
    right, wrong = "SELECT c.name FROM customers c WHERE c.town = 'Marrowby'", "SELECT name FROM customers"
    runs = {key: run_query(shop, sql).as_dict() for key, sql in keyed(example.expected, right, wrong).items()}
    grader = build({"name": "execution_match", "database": {"demo": "shop"}}, FREE_TEXT, None, runs)
    assert isinstance(grader, ExecutionMatch)
    assert grader.score(right, example) == {"execution_match": 1.0}
    assert grader.score(wrong, example) == {"execution_match": 0.0}
    assert grader.score("SELECT 42", example) == {}
    found = grade([grader, SqlMatch()], FREE_TEXT, [example, example, example], [right, wrong, "SELECT 42"])
    scores = {item["metric"]: item["value"] for item in found["scores"]}
    assert scores == {"execution_match": 0.5, "sql_match": 0.0}
    assert found["reports"]["execution_match"] == {"ran": 2, "pending": 1, "failed": 0, "expected_failed": 0}
    assert SqlMatch().score("select name  from customers where town = 'marrowby';", example) == {"sql_match": 1.0}
    with pytest.raises(GraderError, match="needs the model's database"):
        build({"name": "execution_match"}, FREE_TEXT)
    with pytest.raises(GraderError, match="free text"):
        build({"name": "execution_match", "database": {"demo": "shop"}}, json_contract({"type": "object"}))


def keyed(*queries: str) -> dict[str, str]:
    return {query_key(sql): sql for sql in queries}


def test_text_to_sql_is_a_preset_with_the_schema_in_both_prompts() -> None:
    sql = preset("sql")
    assert (sql.label, sql.noun, sql.contract, sql.view, sql.database) == (
        "Text-to-SQL",
        "Query writer",
        "text",
        "sql",
        True,
    )
    database = {"schema": "orders(id INTEGER)", "dialect": "SQLite"}
    for trained in (False, True):
        text = sql.instructions(FREE_TEXT, trained=trained, database=database)
        assert "orders(id INTEGER)" in text and "SQLite" in text and "{" not in text
    assert [item["name"] for item in sql.default_graders(FREE_TEXT)] == ["execution_match", "sql_match"]
    assert sql.checks == ("queries_run",) and PLANNED == ()
    assert "{database}" not in preset("general").instructions(FREE_TEXT, database=database)


def shop_dataset(harness: Harness, extra: list[dict[str, str]] | None = None) -> str:
    lines = Path(databases.demo_file("demo_shop_questions.jsonl")).read_text().splitlines()[:120]
    rows = [json.loads(line) for line in lines] + list(extra or [])
    return dataset_of(harness, "shop.jsonl", "".join(json.dumps(row) + "\n" for row in rows).encode())


def create_sql_model(harness: Harness, dataset: str | None = None, **extra: Any) -> dict[str, Any]:
    body = {"name": "Shop questions", "preset": "sql", "dataset": dataset or shop_dataset(harness)}
    created = harness.client.post("/api/models", json=body | {"database": {"demo": "shop"}} | extra)
    assert created.status_code == 201, created.text
    return created.json()


def run_sql_job(harness: Harness, opener: Callable[[], Any] = lambda: open_demo("shop")) -> dict[str, Any]:
    claim = harness.claim([JobKind.SQL])
    assert claim is not None, "no SQL job queued"
    database = opener()
    try:
        runs = run_all(database, claim["params"]["queries"])
    finally:
        database.close()
    body = {"token": claim["token"], "result": {"runs": runs}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204
    return claim


def test_a_query_writer_sees_the_schema_and_is_scored_by_running_both_queries(harness: Harness) -> None:
    created = create_sql_model(harness)
    assert (created["preset"], created["contract"]["kind"]) == ("sql", "text")
    assert created["mapping"]["template"] == {"input_column": "question", "label_column": "sql"}
    database = created["database"]
    assert (database["demo"], database["name"], database["dialect"], database["tables"]) == (
        "shop",
        "Demo shop",
        "SQLite",
        4,
    )
    assert "order_lines(order_id INTEGER" in database["schema_text"]
    assert [item["name"] for item in created["graders"]] == ["execution_match", "sql_match"]
    v0 = versions(harness, SLUG)[0]
    assert (v0["view"], v0["main_metric"], v0["status"]) == ("sql", "execution_match", "evaluating")
    assert "customers(id INTEGER" in v0["instructions"] and "SQLite" in v0["instructions"]
    answers = answer_all(harness, {0: "SELECT 1", 1: "DELETE FROM customers", 2: "```sql\nSELECT nope FROM x\n```"})
    assert versions(harness, SLUG)[0]["status"] == "evaluating"
    claim = run_sql_job(harness)
    params = claim["params"]
    assert params["database"] == {"demo": "shop"} and "connection_id" not in params and claim["env"] == {}
    assert len(params["queries"]) >= len(answers["eval"])
    scored = versions(harness, SLUG)[0]
    assert (scored["status"], scored["main_metric"]) == ("ready", "execution_match")
    eval_rows = len(answers["eval"])
    assert scored["score"] == pytest.approx((eval_rows - 3) / eval_rows)
    found = harness.client.get(f"/api/models/{SLUG}/versions/0/answers").json()
    by_answer = {row["version"]["answer"]: row["version"] for row in found["examples"]}
    refused = by_answer["DELETE FROM customers"]["sql"]
    assert refused["matched"] is False and refused["answer"]["error"].startswith("Not run: only a read-only SELECT")
    assert by_answer["```sql\nSELECT nope FROM x\n```"]["sql"]["answer"]["error"] == "no such table: x"
    wrong = by_answer["SELECT 1"]["sql"]
    assert wrong["matched"] is False and wrong["answer"]["rows"] == 1 and wrong["expected"]["error"] is None
    right = next(row["version"] for row in found["examples"] if row["version"]["answer"] == row["expected"])
    assert right["sql"]["matched"] is True and right["scores"] == {"execution_match": 1.0, "sql_match": 1.0}
    assert right["sql"]["expected"]["rows"] == right["sql"]["answer"]["rows"]


def test_the_data_check_runs_every_expected_query(harness: Harness) -> None:
    broken = [
        {"question": "Who are the suppliers?", "sql": "SELECT name FROM suppliers"},
        {"question": "Customers from Atlantis?", "sql": "SELECT name FROM customers WHERE town = 'Atlantis'"},
    ]
    create_sql_model(harness, shop_dataset(harness, broken))
    before = harness.client.get(f"/api/models/{SLUG}/answer-checks").json()
    assert [(check["check"], check["status"]) for check in before["checks"]] == [("queries_run", "skipped")]
    answer_all(harness)
    claim = run_sql_job(harness)
    assert claim["params"]["checked_dataset_version"] is not None
    found = harness.client.get(f"/api/models/{SLUG}/answer-checks").json()
    [check] = found["checks"]
    assert (check["status"], check["count"], check["columns"]) == (
        "warning",
        2,
        ["Question", "Expected SQL", "Problem"],
    )
    problems = {row[0]: row[2] for row in check["table"]}
    assert problems == {
        "Who are the suppliers?": "no such table: suppliers",
        "Customers from Atlantis?": "Returns no rows.",
    }


def test_presets_databases_suggestion_and_demo_data(harness: Harness) -> None:
    listed = harness.client.get("/api/presets").json()
    assert "sql" in [item["key"] for item in listed["presets"]] and listed["planned"] == []
    graders = {item["name"]: item for item in listed["graders"]}
    assert graders["execution_match"]["presets"] == ["sql"] and graders["judge"]["presets"] == []
    options = harness.client.get("/api/sql-databases").json()
    assert options == [
        {
            "connection_id": None,
            "demo": "shop",
            "name": "Demo shop",
            "dialect": "SQLite",
            "description": databases.DEMO_DATABASES["shop"].description,
        }
    ]
    demos = {demo["file"]: demo for demo in harness.client.get("/api/demo-data").json()}
    assert (demos["demo_shop_questions.jsonl"]["task"], demos["demo_shop_questions.jsonl"]["rows"]) == (
        "Text-to-SQL",
        len(Path(databases.demo_file("demo_shop_questions.jsonl")).read_text().splitlines()),
    )
    added = harness.client.post("/api/demo-data/demo_shop_questions.jsonl")
    assert added.status_code in (200, 201), added.text
    made = harness.client.post("/api/datasets", json={"name": "Demo shop", "source_id": added.json()["id"]})
    assert made.status_code == 201, made.text
    suggestion = harness.client.get(f"/api/datasets/{made.json()['slug']}/output").json()
    assert (suggestion["preset"], suggestion["basis"]) == ("sql", "the answers are SQL queries")


def test_a_query_writer_needs_a_database_and_moves_in_and_out_of_text_to_sql(harness: Harness) -> None:
    dataset = blank_dataset(harness.client)
    missing = harness.client.post("/api/models", json={"name": "No db", "preset": "sql", "dataset": dataset})
    assert missing.status_code == 409 and "needs the database" in missing.json()["detail"]
    unknown = {"name": "Odd", "preset": "sql", "dataset": dataset, "database": {"demo": "moon"}}
    assert harness.client.post("/api/models", json=unknown).status_code == 422
    assert harness.client.post("/api/models", json={"name": "Notes", "dataset": dataset}).status_code == 201
    refused = harness.client.put("/api/models/notes/contract", json={"contract": {"kind": "text"}, "preset": "sql"})
    assert refused.status_code == 409 and "needs the database" in refused.json()["detail"]
    body = {"contract": {"kind": "text"}, "preset": "sql", "database": {"demo": "shop"}}
    moved = harness.client.put("/api/models/notes/contract", json=body)
    assert moved.status_code == 200, moved.text
    assert (moved.json()["preset"], moved.json()["database"]["name"]) == ("sql", "Demo shop")
    assert [item["name"] for item in moved.json()["graders"]] == ["execution_match", "sql_match"]
    again = harness.client.put("/api/models/notes/database", json={"demo": "shop"})
    assert again.status_code == 200 and again.json()["database"]["tables"] == 4
    back = harness.client.put("/api/models/notes/contract", json={"contract": {"kind": "text"}, "preset": "general"})
    assert (back.json()["preset"], back.json()["database"]) == ("general", None)
    not_sql = harness.client.put("/api/models/notes/database", json={"demo": "shop"})
    assert not_sql.status_code == 409


@dataclass
class FileScanner(ScannerDatabase):
    def extensions(self) -> tuple[str, ...]:
        return ()

    def attach(self, duck: duckdb.DuckDBPyConnection) -> None:
        duck.execute(f"ATTACH '{self.connection.config.database}' AS {ALIAS} (READ_ONLY)")
        duck.execute(f"USE {ALIAS}")

    def relation(self, sql: str, seconds: float = 10) -> str:
        return f"({sql})"


@pytest.fixture
def warehouse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "warehouse.duckdb"
    with duckdb.connect(str(path)) as connection:
        connection.execute("CREATE TABLE customers (id INTEGER, name VARCHAR, town VARCHAR)")
        connection.execute("INSERT INTO customers VALUES (1, 'Ada', 'Marrowby'), (2, 'Bram', 'Saltmere')")
    monkeypatch.setattr(databases, "ScannerDatabase", FileScanner)
    return path


def test_postgres_runs_in_a_read_only_session_through_the_scanner() -> None:
    config = ConnectionConfig(kind="postgres", host="db", port=5432, database="shop", user="ro", ssl_mode="require")
    scanner = ScannerDatabase(Resolved(id=1, name="Warehouse", config=config, secret=PASSWORD))
    assert scanner.relation("SELECT 'a'") == "postgres_query('db', 'SELECT ''a''')"
    assert "default_transaction_read_only=on" in scanner_options(config)
    assert "statement_timeout=10000" in scanner_options(config)
    assert scanner.dialect == "PostgreSQL" and scanner.extensions() == ("postgres_scanner",)
    mysql = ScannerDatabase(Resolved(id=2, name="Shop", config=ConnectionConfig(kind="mysql"), secret=""))
    assert mysql.relation("SELECT 1").startswith("mysql_query(")
    assert "MAX_EXECUTION_TIME(10000)" in mysql.relation("SELECT 1")


def test_a_connection_is_a_database_the_job_reaches_with_its_secret(harness: Harness, warehouse: Path) -> None:
    body = {"name": "Warehouse", "kind": "postgres", "host": "127.0.0.1", "database": str(warehouse), "user": "ro"}
    connection = harness.client.post("/api/connections", json=body | {"secret": PASSWORD}).json()
    options = harness.client.get("/api/sql-databases").json()
    assert options[0] | {"description": ""} == {
        "connection_id": connection["id"],
        "demo": None,
        "name": "Warehouse",
        "dialect": "PostgreSQL",
        "description": "",
    }
    rows = [
        {"question": f"Who has id {index}?", "sql": f"SELECT name FROM customers WHERE id = {index % 2 + 1}"}
        for index in range(40)
    ]
    dataset = dataset_of(harness, "warehouse.jsonl", "".join(json.dumps(row) + "\n" for row in rows).encode())
    created = harness.client.post(
        "/api/models",
        json={
            "name": "Shop questions",
            "preset": "sql",
            "dataset": dataset,
            "database": {"connection_id": connection["id"]},
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["database"]["schema_text"] == "customers(id INTEGER, name VARCHAR, town VARCHAR)"
    answer_all(harness)
    resolved = Resolved(
        id=connection["id"],
        name="Warehouse",
        config=ConnectionConfig(kind="postgres", database=str(warehouse)),
        secret="",
    )
    claim = run_sql_job(harness, lambda: FileScanner(resolved))
    assert claim["params"]["connection_id"] == connection["id"]
    handed = json.loads(claim["env"]["MINIBRAIN_JOB_CONNECTION"])
    assert (handed["secret"], handed["database"]) == (PASSWORD, str(warehouse))
    assert versions(harness, SLUG)[0]["score"] == 1.0
    in_use = harness.client.delete(f"/api/connections/{connection['id']}")
    assert in_use.status_code == 409 and "Shop questions" in in_use.json()["detail"]
    assert PASSWORD not in json.dumps(harness.client.get(f"/api/models/{SLUG}").json())


def test_a_failed_sql_job_leaves_the_version_ready_without_execution_scores(harness: Harness) -> None:
    create_sql_model(harness)
    answer_all(harness)
    claim = harness.claim([JobKind.SQL])
    assert claim is not None
    body = {"token": claim["token"], "error": "the database is down", "retryable": False}
    assert harness.internal(f"/jobs/{claim['job_id']}/fail", body).status_code == 204
    scored = versions(harness, SLUG)[0]
    assert scored["status"] == "ready" and scored["score"] is None
    with harness.sessions() as session:
        job = session.get(Job, claim["job_id"])
        assert job is not None and job.version is not None
        assert graders_of(job.version)[0].name == "execution_match"


def test_reinforcement_rewards_leave_out_execution_match(harness: Harness) -> None:
    create_sql_model(harness)
    with harness.sessions() as session:
        model = session.scalars(select(Model).where(Model.slug == SLUG)).one()
        assert [config["name"] for config in reward_graders(session, model)] == ["sql_match"]
    assert Outcome.from_dict(Outcome(rows=2, error="x").as_dict()) == Outcome(rows=2, error="x")


def test_the_worker_runs_the_sql_job_child_on_the_demo_database(harness: Harness) -> None:
    create_sql_model(harness)
    answer_all(harness, {0: "SELECT 1"})
    assert harness.worker(kinds=[JobKind.SQL]).run_once()
    scored = versions(harness, SLUG)[0]
    assert scored["status"] == "ready" and 0 < scored["score"] < 1
    with harness.sessions() as session:
        job = session.scalars(select(Job).where(Job.kind == JobKind.SQL)).one()
        assert job.status == "succeeded" and job.result is not None
        assert all("error" in run for run in job.result["runs"].values())


def test_reference_models_on_a_query_writer_are_scored_by_running_their_queries(
    harness: Harness, provider: FakeProvider
) -> None:
    allow(harness)
    create_sql_model(harness)
    answer_all(harness)
    run_sql_job(harness)
    reference = add_reference(harness, provider)
    queued = harness.client.post(f"/api/models/{SLUG}/reference-runs", json={"reference_model_ids": [reference["id"]]})
    assert queued.status_code == 201, queued.text
    assert harness.worker(kinds=[JobKind.REFERENCE]).run_once()
    waiting = harness.client.get(f"/api/models/{SLUG}/reference-runs").json()["runs"][0]
    assert waiting["status"] == "scoring"
    claim = run_sql_job(harness)
    assert claim["params"]["reference_run"] == waiting["id"]
    run = harness.client.get(f"/api/models/{SLUG}/reference-runs").json()["runs"][0]
    assert (run["status"], run["main_metric"]) == ("ready", "execution_match")
    assert run["score"] is not None


def test_a_stopped_query_drops_the_handle_so_the_next_one_opens_fresh(
    warehouse: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(databases, "GRACE_SECONDS", 0)
    config = ConnectionConfig(kind="postgres", database=str(warehouse))
    scanner = FileScanner(Resolved(id=1, name="Warehouse", config=config, secret=""))
    slow = "SELECT count(*) FROM range(10000000000) AS a(n) WHERE hash(n) = 0"
    with pytest.raises(QueryFailed, match="did not finish"):
        scanner.timed(slow, 0.2)
    assert scanner.handle is None
    assert scanner.fetch("SELECT name FROM customers ORDER BY id", 5, 5) == (1, [("Ada",), ("Bram",)])
    scanner.close()
