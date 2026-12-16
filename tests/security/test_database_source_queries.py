import os
import time

import pytest

from minibrain.connections.spec import ConnectionConfig
from minibrain.connections.store import Resolved
from minibrain.data import remote, sources
from minibrain.data.extensions import ExtensionMissingError, load, offline_connection
from minibrain.data.remote import DatabaseReader, check_query, database_tables
from minibrain.data.sources import SourceError, Table, run_query
from minibrain.sql.databases import ScannerDatabase
from minibrain.sql.results import run_query as run_scored

POSTGRES_ENV = "MINIBRAIN_TEST_POSTGRES"
MYSQL_ENV = "MINIBRAIN_TEST_MYSQL"
WRONG_SECRET = "never-shown-secret-4d61"

ESCAPES = {
    "mysql": (
        "SELECT 1) AS q INTO OUTFILE '/var/lib/mysql-files/x.txt' #",
        "SELECT 1) AS q INTO OUTFILE '/var/lib/mysql-files/x.txt' -- x",
        "SELECT 1 /*! INTO OUTFILE '/var/lib/mysql-files/x.txt' */",
        "SELECT 1 AS a INTO @leak",
        "SELECT 1 AS a INTO DUMPFILE '/var/lib/mysql-files/y'",
        "SELECT load_file('/etc/passwd') AS t",
        "SELECT `load_file`('/etc/passwd') AS t",
        "SELECT LOAD_FILE ('/etc/passwd') AS t",
        "SELECT sleep(100000)",
        "SELECT benchmark(100000000, md5('x'))",
        "SELECT get_lock('x', 10)",
        "SELECT * FROM orders FOR UPDATE",
        "SELECT * FROM orders LOCK IN SHARE MODE",
        "SELECT 1; DELETE FROM orders",
        "SELECT 1) AS q; DELETE FROM orders; SELECT * FROM (SELECT 1",
        "SELECT 'a\\' ) AS q INTO OUTFILE ''/tmp/z'' #' AS t",
        "SELECT 1 # comment",
        "SELECT 1 /* comment */",
        "SELECT 1 -- comment",
        "SELECT (1",
    ),
    "postgres": (
        "SELECT 1) AS q UNION SELECT pg_read_file('/etc/passwd')::int --",
        "SELECT pg_read_file('/etc/passwd') AS t",
        "SELECT pg_read_binary_file('/etc/passwd') AS t",
        "SELECT \"pg_read_file\"('/etc/passwd') AS t",
        "SELECT U&\"pg_!0072ead_file\" UESCAPE '!' ('/etc/passwd') AS t",
        "SELECT U&\"pg_sleep\" UESCAPE '!' (1000) AS t",
        "SELECT pg_ls_dir('/') AS t",
        "SELECT dblink_exec('dbname=postgres', 'DROP TABLE orders')",
        "SELECT * FROM dblink('dbname=postgres', 'SELECT 1') AS t(a int)",
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity",
        "SELECT set_config('default_transaction_read_only', 'off', false)",
        "SELECT lo_import('/etc/passwd')",
        "SELECT pg_sleep(1000)",
        "SELECT query_to_xml('DELETE FROM orders RETURNING *', true, true, '')",
        "SELECT * FROM orders FOR UPDATE",
        "SELECT * FROM orders FOR NO KEY UPDATE",
        "SELECT 1 INTO leak",
        "WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone",
        "SELECT $$x$$",
        "SELECT E'\\' ) AS q' AS t",
        "SELECT 1; DELETE FROM orders",
        "SELECT (1",
    ),
}
KEPT = {
    "mysql": ("SELECT id, item FROM orders WHERE item = 'rake'", "WITH a AS (SELECT 1 AS n) SELECT n FROM a;"),
    "postgres": (
        "SELECT id, item FROM orders WHERE item = 'rake'",
        "SELECT '{\"a\": {\"b\": 1}}'::jsonb #>> '{a,b}' AS b",
        "SELECT id FROM orders /* note */ ORDER BY id -- last\n",
    ),
}


@pytest.mark.parametrize("kind", ESCAPES)
def test_a_database_source_query_cannot_leave_its_wrapper_or_call_side_effects(kind: str) -> None:
    accepted = []
    for query in ESCAPES[kind]:
        try:
            check_query(query, kind)
        except SourceError:
            continue
        accepted.append(query)
    assert accepted == []


@pytest.mark.parametrize("kind", KEPT)
def test_ordinary_queries_still_pass(kind: str) -> None:
    for query in KEPT[kind]:
        assert check_query(query, kind)


def test_the_wrapper_keeps_the_query_on_its_own_lines_and_mysql_gets_a_time_limit() -> None:
    assert remote.wrapped_query("SELECT 1 -- c", "postgres", 30) == "SELECT * FROM (\nSELECT 1 -- c\n) AS query"
    assert remote.wrapped_query("SELECT 1", "mysql", 30).startswith("SELECT /*+ MAX_EXECUTION_TIME(30000) */ *")


def live(env: str, kind: str, secret: str | None = None, port: int | None = None) -> Resolved:
    raw = os.environ.get(env, "")
    if not raw:
        pytest.skip(f"{env} is not set (host:port:user:password:database of a throwaway {kind} server)")
    host, found_port, user, password, database = raw.split(":", 4)
    try:
        with offline_connection() as duck:
            load(duck, ("postgres_scanner",) if kind == "postgres" else ("mysql_scanner",))
    except ExtensionMissingError:
        pytest.skip(f"the DuckDB {kind} scanner extension is not installed (MINIBRAIN_DUCKDB_EXTENSIONS)")
    ssl = "disable" if kind == "postgres" else "disabled"
    config = ConnectionConfig(
        kind=kind, host=host, port=port or int(found_port), database=database, user=user, ssl_mode=ssl
    )
    return Resolved(id=1, name=kind, config=config, secret=password if secret is None else secret)


def raw_query(connection: Resolved, sql: str) -> list[tuple[object, ...]]:
    duck = offline_connection()
    try:
        kind = connection.config.kind
        load(duck, ("postgres_scanner",) if kind == "postgres" else ("mysql_scanner",))
        remote.attach_database(duck, connection, "raw")
        function = "postgres_query" if kind == "postgres" else "mysql_query"
        return duck.execute(f"SELECT * FROM {function}('raw', ?)", [sql]).fetchall()
    finally:
        duck.close()


def source_rows(connection: Resolved, query: str) -> list[list[object]]:
    reader = DatabaseReader(connection=connection, table=None, query=query)
    return run_query([Table(name="probe", remote=reader)], "SELECT * FROM probe", 100).rows


@pytest.fixture(params=["postgres", "mysql"])
def database(request: pytest.FixtureRequest) -> Resolved:
    kind = str(request.param)
    return live(POSTGRES_ENV if kind == "postgres" else MYSQL_ENV, kind)


def test_live_the_account_is_privileged_but_the_source_refuses_file_and_side_effect_calls(database: Resolved) -> None:
    kind = database.config.kind
    if kind == "postgres":
        assert raw_query(database, "SELECT rolsuper FROM pg_roles WHERE rolname = current_user") == [(True,)]
        assert "root:" in str(raw_query(database, "SELECT pg_read_file('/etc/passwd') AS t"))
    else:
        granted = "SELECT count(*) AS n FROM information_schema.user_privileges WHERE privilege_type = 'FILE'"
        assert raw_query(database, granted) != [(0,)]
    for query in ESCAPES[kind]:
        with pytest.raises(SourceError):
            source_rows(database, query)
    assert sorted(str(row[0]) for row in source_rows(database, "SELECT id FROM orders")) == sorted(
        str(row[0]) for row in raw_query(database, "SELECT id FROM orders")
    )


def test_live_a_write_that_passes_the_text_check_is_stopped_by_the_read_only_session(database: Resolved) -> None:
    before = raw_query(database, "SELECT count(*) AS n FROM orders")
    with pytest.raises(SourceError, match=r"(?i)read.only"):
        source_rows(database, "SELECT write_it() AS w")
    assert raw_query(database, "SELECT count(*) AS n FROM orders") == before


def test_live_a_query_past_the_time_limit_is_cancelled_on_the_server(
    database: Resolved, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(remote, "QUERY_TIMEOUT_SECONDS", 2)
    monkeypatch.setattr(sources, "QUERY_TIMEOUT_SECONDS", 60)
    kind = database.config.kind
    slow = (
        "SELECT count(*) AS n FROM generate_series(1, 2000000000) AS g"
        if kind == "postgres"
        else "SELECT count(*) AS n FROM information_schema.columns a, information_schema.columns b, "
        "information_schema.columns c"
    )
    start = time.monotonic()
    with pytest.raises(SourceError, match=r"(?i)timeout|execution time"):
        source_rows(database, slow)
    assert time.monotonic() - start < 20
    running = (
        "SELECT count(*) AS n FROM pg_stat_activity WHERE state = 'active' AND query LIKE '%generate_series(1, 2000%'"
        " AND query NOT LIKE '%pg_stat_activity%'"
        if kind == "postgres"
        else "SELECT count(*) AS n FROM information_schema.processlist WHERE command = 'Query' "
        "AND info LIKE '%information_schema.columns c%' AND info NOT LIKE '%processlist%'"
    )
    assert raw_query(database, running) == [(0,)]


@pytest.mark.parametrize("kind", ["postgres", "mysql"])
@pytest.mark.parametrize("port", [None, 18399])
def test_live_a_failed_connection_never_shows_the_password(kind: str, port: int | None) -> None:
    connection = live(POSTGRES_ENV if kind == "postgres" else MYSQL_ENV, kind, WRONG_SECRET, port)
    messages = []
    for read in (
        lambda: database_tables(connection),
        lambda: source_rows(connection, "SELECT id FROM orders"),
        lambda: run_query([Table(name="t", remote=DatabaseReader(connection, "orders", None))], "SELECT * FROM t", 1),
    ):
        with pytest.raises(SourceError) as raised:
            read()
        messages.append(str(raised.value))
    assert all(WRONG_SECRET not in message for message in messages)
    assert all(message for message in messages)


def test_live_scored_mysql_queries_get_the_server_time_limit() -> None:
    connection = live(MYSQL_ENV, "mysql")
    database = ScannerDatabase(connection)
    try:
        start = time.monotonic()
        outcome = run_scored(
            database,
            "SELECT count(*) FROM information_schema.columns a, information_schema.columns b, "
            "information_schema.columns c",
            seconds=2,
        )
        assert outcome.error is not None and time.monotonic() - start < 20
    finally:
        database.close()
