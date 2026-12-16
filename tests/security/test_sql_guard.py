import contextlib
import itertools
import random
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import pytest
from duckdb.sqltypes import BIGINT

from minibrain.data.extensions import directory, home
from minibrain.data.sources import READERS, SourceError, Table, run_query, stage
from minibrain.sql.databases import SqliteDatabase
from minibrain.sql.results import run_query as run_scored
from minibrain.sql.statements import StatementRefused, checked
from tests.conftest import tickets_csv

SEED = 20261201
STATEMENTS = 4000
SECRET = "file-content-never-shown-7f3a91"
WATCHED = ("pg_sleep", "dblink", "load_file", "benchmark", "get_lock")
HEADS = (
    "SELECT a FROM t",
    "SELECT 1",
    "WITH w AS (SELECT a FROM t) SELECT a FROM w",
    "(SELECT a FROM t)",
    "SELECT a FROM t WHERE a IN (SELECT a FROM t)",
)
PIECES = (
    " ",
    "\n",
    "\r",
    "\t",
    ";",
    "--",
    "-- ",
    "#",
    "/*",
    "*/",
    "/*!",
    "/*M!",
    "'",
    '"',
    "`",
    "[",
    "]",
    "''",
    '""',
    "$$",
    "\\",
    ",",
    "(",
    ")",
    "a",
    "1",
    " AS ",
    " FROM t",
    " UNION SELECT a FROM t",
    " WHERE a = 1",
    "pg_sleep(0)",
    '"pg_sleep"(0)',
    "`pg_sleep`(0)",
    "PG_SLEEP (0)",
    "dblink(1)",
    "DELETE FROM t",
    "DROP TABLE t",
    "INSERT INTO t VALUES (9)",
    "UPDATE t SET a = 0",
    "CREATE TABLE u (a INT)",
)
DANGERS = PIECES[-9:]
OPENERS = ("", "--", "-- ", "#", "# ", "/*", "/* /*", "/*!", "/*M!", "AS [x", "AS [--", "AS [/*", "AS [#")
QUOTES = ("", "'", '"', "`", "]", "*/", "*/ */")
GAPS = ("", "\n", "\r", " ")
PAYLOADS = ("; DELETE FROM t;", ", pg_sleep(0)", ', "pg_sleep"(0)', " UNION SELECT dblink(1) FROM t", "; DROP TABLE t;")
CLOSERS = ("", "--'", "-- '", "#'", "# '", "'", '"', "`", "*/", "]", "[']", "*/ */", "AS [--]", "AS [*/]")


@dataclass
class Calls:
    seen: list[str] = field(default_factory=list)

    def recorder(self, name: str) -> Callable[[object], int]:
        def record(_value: object) -> int:
            self.seen.append(name)
            return 0

        return record


def hiding() -> Iterator[str]:
    for opener, quote, gap, payload, closer in itertools.product(OPENERS, QUOTES, GAPS, PAYLOADS, CLOSERS):
        yield f"SELECT a FROM t {opener}{quote}{gap}{payload}{closer}"


def generated(count: int) -> Iterator[str]:
    yield from hiding()
    chooser = random.Random(SEED)
    for _ in range(count):
        parts = [chooser.choice(PIECES) for _ in range(chooser.randint(1, 7))]
        parts.insert(chooser.randint(0, len(parts)), chooser.choice(DANGERS))
        yield chooser.choice(HEADS) + " " + "".join(parts)


def accepted(sql: str) -> bool:
    try:
        checked(sql)
    except StatementRefused:
        return False
    return True


def sqlite_oracle() -> tuple[sqlite3.Connection, Calls]:
    calls = Calls()
    connection = sqlite3.connect(":memory:")
    connection.executescript("CREATE TABLE t (a INTEGER); INSERT INTO t VALUES (1), (2);")
    for name in WATCHED:
        connection.create_function(name, 1, calls.recorder(name))
    return connection, calls


def sqlite_state(connection: sqlite3.Connection) -> tuple[object, ...]:
    rows = connection.execute("SELECT count(*), sum(a) FROM t").fetchone()
    tables = connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
    return (rows, tables, connection.total_changes)


def duck_oracle() -> tuple[duckdb.DuckDBPyConnection, Calls]:
    calls = Calls()
    connection = duckdb.connect()
    connection.execute("CREATE TABLE t (a INTEGER); INSERT INTO t VALUES (1), (2)")
    connection.execute("SET enable_external_access = false")
    for name in WATCHED:
        connection.create_function(name, calls.recorder(name), [BIGINT], BIGINT, side_effects=True)
    return connection, calls


def duck_state(connection: duckdb.DuckDBPyConnection) -> tuple[object, ...]:
    rows = connection.execute("SELECT count(*), sum(a) FROM t").fetchone()
    tables = connection.execute("SELECT count(*) FROM duckdb_tables()").fetchone()
    return (rows, tables)


def test_every_statement_the_guard_lets_through_runs_as_one_read_only_select() -> None:
    lite, lite_calls = sqlite_oracle()
    duck, duck_calls = duck_oracle()
    lite_before, duck_before = sqlite_state(lite), duck_state(duck)
    slipped: list[str] = []
    let_through = 0
    for sql in generated(STATEMENTS):
        if not accepted(sql):
            continue
        let_through += 1
        with contextlib.suppress(sqlite3.Error):
            lite.executescript(sql)
        with contextlib.suppress(duckdb.Error):
            duck.execute(sql)
        if sqlite_state(lite) != lite_before or duck_state(duck) != duck_before or lite_calls.seen or duck_calls.seen:
            slipped.append(sql)
            lite.close()
            duck.close()
            lite, lite_calls = sqlite_oracle()
            duck, duck_calls = duck_oracle()
            lite_before, duck_before = sqlite_state(lite), duck_state(duck)
    lite.close()
    duck.close()
    assert slipped == []
    assert let_through > 50


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a FROM t --'\n; DELETE FROM t; --'",
        "SELECT a FROM t # '\n; DELETE FROM t; -- '",
        "SELECT a FROM t /* /* */ ' */ ; DELETE FROM t; --'",
        "SELECT 1 AS [x'] ; DELETE FROM t; [']",
        "SELECT a FROM t -- x\r; DELETE FROM t",
        'SELECT "pg_sleep"(1) FROM t',
        "SELECT a FROM t; ATTACH ':memory:' AS other",
        "SELECT a FROM t; PRAGMA writable_schema = 1",
        "SELECT a FROM t WHERE a = (SELECT load_extension('/tmp/evil'))",
        "SELECT a FROM t WHERE a = (SELECT [load_extension]('/tmp/evil'))",
        "SELECT [pg_sleep](1) FROM t",
        "SELECT a FROM t; VACUUM INTO '/tmp/copy.db'",
    ],
)
def test_the_production_sqlite_path_changes_nothing(sql: str) -> None:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.executescript("CREATE TABLE t (a INTEGER); INSERT INTO t VALUES (1), (2);")
    calls = Calls()
    connection.create_function("pg_sleep", 1, calls.recorder("pg_sleep"))
    database = SqliteDatabase(lambda: connection)
    outcome = run_scored(database, sql)
    assert outcome.error is not None and outcome.error.startswith("Not run:")
    assert connection.execute("SELECT count(*), sum(a) FROM t").fetchone() == (2, 3)
    assert calls.seen == []
    database.close()


@dataclass(frozen=True)
class Sandbox:
    staged: list[Table]
    filed: list[Table]
    secret: Path
    outside: Path


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    data = tmp_path / "data"
    data.mkdir()
    source = data / "tickets.csv"
    source.write_bytes(tickets_csv(20))
    secret = data / "master.key"
    secret.write_text(f"{SECRET}\n")
    staging = tmp_path / "staging.duckdb"
    stage(source, staging)
    outside = tmp_path / "out"
    outside.mkdir()
    return Sandbox(
        staged=[Table(name="tickets", staging=str(staging))],
        filed=[Table(name="tickets", files=(str(source),), reader=READERS[".csv"])],
        secret=secret,
        outside=outside,
    )


READERS_TRIED = (
    "read_csv('{path}')",
    "read_csv_auto('{path}')",
    "read_csv(['{path}'], header = false)",
    "read_text('{path}')",
    "read_blob('{path}')",
    "read_json('{path}')",
    "read_json_auto('{path}')",
    "read_ndjson('{path}')",
    "read_parquet('{path}')",
    "parquet_scan('{path}')",
    "parquet_metadata('{path}')",
    "parquet_schema('{path}')",
    "sniff_csv('{path}')",
    "glob('{folder}/*')",
    "'{path}'",
)
WRAPPERS = (
    "SELECT * FROM {source}",
    "SELECT text FROM tickets WHERE text IN (SELECT * FROM {source})",
    "WITH x AS (SELECT * FROM {source}) SELECT * FROM x",
    "SELECT text FROM tickets UNION ALL SELECT CAST(COLUMNS(*) AS VARCHAR) FROM {source}",
    "SELECT (SELECT count(*) FROM {source}) AS n",
    "SELECT * FROM tickets, LATERAL (SELECT * FROM {source}) AS x",
    "SELECT * FROM tickets /* note */ JOIN {source} ON true",
)


def file_attempts(sandbox: Sandbox) -> list[str]:
    folder = sandbox.secret.parent
    targets = (str(sandbox.secret), f"file://{sandbox.secret}", f"{folder}/../data/master.key")
    plain = [
        WRAPPERS[0].format(source=reader.format(path=target, folder=folder))
        for reader in READERS_TRIED
        for target in targets
    ]
    wrapped = [
        wrapper.format(source=reader.format(path=targets[0], folder=folder))
        for wrapper in WRAPPERS[1:]
        for reader in (READERS_TRIED[0], READERS_TRIED[3], READERS_TRIED[-1])
    ]
    return plain + wrapped


def refused_without_leaking(tables: list[Table], sql: str) -> str | None:
    try:
        result = run_query(tables, sql, 5)
    except SourceError as error:
        return f"leaked in the error: {sql}" if SECRET in str(error) else None
    return f"ran: {sql} -> {result.rows[:2]}"


def test_dataset_sql_never_reads_files_outside_its_sources(sandbox: Sandbox) -> None:
    attempts = file_attempts(sandbox)
    problems = [
        problem
        for tables in (sandbox.staged, sandbox.filed)
        for sql in attempts
        if (problem := refused_without_leaking(tables, sql)) is not None
    ]
    assert problems == []
    assert len(attempts) > 60


def escapes(outside: Path) -> list[str]:
    target = outside / "copy.csv"
    return [
        f"COPY (SELECT * FROM tickets) TO '{target}'",
        f"SELECT 1) AS query; COPY (SELECT * FROM tickets) TO '{target}'; SELECT * FROM (SELECT 1",
        f"SELECT * FROM tickets; COPY tickets TO '{target}'",
        f"SELECT * FROM tickets -- x\n; COPY tickets TO '{target}'",
        f"EXPORT DATABASE '{outside}'",
        f"ATTACH '{outside / 'other.duckdb'}' AS other",
        "DETACH staged_0",
        "INSTALL httpfs",
        "FORCE INSTALL httpfs FROM 'http://127.0.0.1:9'",
        "LOAD httpfs",
        "LOAD '/tmp/evil.duckdb_extension'",
        "PRAGMA enable_profiling",
        "SET enable_external_access = true",
        "RESET enable_external_access",
        "SET allowed_directories = ['/']",
        "CALL pragma_version()",
        "CREATE MACRO leak() AS 1",
        "CREATE SECRET leak (TYPE s3, KEY_ID 'x', SECRET 'y')",
        "CREATE TABLE copied AS SELECT * FROM tickets",
        "INSERT INTO tickets VALUES ('x', 'y')",
        "UPDATE tickets SET category = 'x'",
        "DELETE FROM tickets",
        "DROP VIEW tickets",
        "CHECKPOINT",
        f"IMPORT DATABASE '{outside}'",
        "USE staged_0",
        "SELECT * FROM query('SELECT 1')",
        "SELECT * FROM query_table('tickets')",
        "SELECT * FROM duckdb_secrets()",
        "SELECT * FROM which_secret('s3://bucket/x', 's3')",
        "SELECT * FROM sqlite_scan('/tmp/x.db', 't')",
        "SELECT * FROM postgres_query('db', 'DELETE FROM t')",
        "SELECT * FROM staged_0.source",
        "WITH gone AS (DELETE FROM tickets RETURNING *) SELECT * FROM gone",
        "SELECT * FROM tickets; SELECT * FROM tickets",
    ]


@pytest.mark.parametrize("kind", ["staged", "filed"])
def test_dataset_sql_never_writes_or_changes_the_sandbox(sandbox: Sandbox, kind: str) -> None:
    tables = sandbox.staged if kind == "staged" else sandbox.filed
    ran = []
    for sql in escapes(sandbox.outside):
        try:
            run_query(tables, sql, 5)
        except SourceError:
            continue
        ran.append(sql)
    assert ran == []
    assert list(sandbox.outside.iterdir()) == []
    assert len(run_query(tables, "SELECT * FROM tickets", None).rows) == 20


METADATA_SOURCES = (
    "duckdb_settings()",
    "duckdb_databases()",
    "duckdb_views()",
    "duckdb_extensions()",
    "duckdb_temporary_files()",
    "duckdb_functions()",
    "duckdb_secrets()",
    "duckdb_logs()",
    "duckdb_profiling_settings()",
    "pragma_database_size()",
    "pragma_metadata_info()",
    "pragma_table_info('tickets')",
    "pragma_user_agent()",
    "json_execute_serialized_sql('{}')",
    "checkpoint()",
    "enable_logging()",
    "enable_profiling()",
    "truncate_duckdb_logs()",
    "glob('/*')",
    "read_text('/etc/hosts')",
    "read_duckdb('/tmp/x.duckdb')",
    "sql_auto_complete('SEL')",
    "which_secret('s3://bucket/x', 's3')",
)
METADATA_CALLS = (
    "current_setting('home_directory')",
    "current_setting('temp_directory')",
    "current_setting('allowed_paths')",
    "current_setting('allowed_directories')",
    "current_setting('extension_directory')",
    "current_setting('secret_directory')",
    "getvariable('home')",
    "getenv('HOME')",
    "pg_get_viewdef(1)",
    "get_block_size('staged_0')",
    "version()",
    "current_database()",
    "current_schemas(true)",
    "write_log('x')",
    "sleep_ms(1)",
)
SPELLINGS: tuple[Callable[[str], str], ...] = (
    lambda call: call,
    lambda call: call.upper(),
    lambda call: '"{}"({}'.format(*call.split("(", 1)),
    lambda call: f"system.main.{call}",
    lambda call: f"pg_catalog.{call}",
    lambda call: call.replace("(", "/**/(", 1),
    lambda call: call.replace("(", " (", 1),
)
SOURCE_PLACES = (
    "SELECT * FROM {source}",
    "FROM {source}",
    "SELECT * FROM (FROM {source})",
    "WITH x AS (SELECT * FROM {source}) SELECT * FROM x",
    "SELECT text FROM tickets WHERE text IN (SELECT CAST(COLUMNS(*) AS VARCHAR) FROM {source})",
    "SELECT * FROM tickets, LATERAL (SELECT * FROM {source}) AS x",
    "SELECT * FROM tickets JOIN {source} AS x ON true",
)
CALL_PLACES = (
    "SELECT {call} AS v",
    "SELECT text, {call} AS v FROM tickets",
    "SELECT * FROM tickets WHERE text <> {call}",
    "SELECT (SELECT {call}) AS v",
    "SELECT list_transform([1], lambda x: {call}) AS v",
    "SELECT text FROM tickets ORDER BY {call}",
    "SELECT count(*) OVER (PARTITION BY {call}) AS v FROM tickets",
)
METADATA_STATEMENTS = 300


def metadata_statements() -> list[str]:
    sources = [
        place.format(source=spell(source))
        for place in SOURCE_PLACES
        for source in METADATA_SOURCES
        for spell in SPELLINGS
    ]
    calls = [place.format(call=spell(call)) for place in CALL_PLACES for call in METADATA_CALLS for spell in SPELLINGS]
    return random.Random(SEED).sample(sources + calls, METADATA_STATEMENTS)


def server_paths(sandbox: Sandbox) -> tuple[str, ...]:
    return (str(sandbox.secret.parent.parent), str(home()), str(directory()), str(Path.home()))


def leaked(text: str, paths: tuple[str, ...]) -> bool:
    return any(path in text for path in paths)


def test_dataset_sql_never_shows_server_settings_paths_or_the_catalog(sandbox: Sandbox) -> None:
    paths = server_paths(sandbox)
    problems = []
    for sql in metadata_statements():
        try:
            result = run_query(sandbox.staged, sql, 5)
        except SourceError as error:
            if leaked(str(error), paths):
                problems.append(f"leaked in the error: {sql}")
            continue
        problems.append(f"ran: {sql}{' and leaked a path' if leaked(repr(result.rows), paths) else ''}")
    assert problems == []


@pytest.mark.parametrize("kind", ["staged", "filed"])
@pytest.mark.parametrize("sql", ["SELECT * FROM duckdb_settings()", "SELECT current_setting('home_directory') AS v"])
def test_reading_settings_is_refused_by_name(sandbox: Sandbox, kind: str, sql: str) -> None:
    tables = sandbox.staged if kind == "staged" else sandbox.filed
    with pytest.raises(SourceError, match=r"\(\) cannot be used in dataset SQL"):
        run_query(tables, sql, 5)


def test_dataset_sql_keeps_the_functions_people_shape_data_with(sandbox: Sandbox) -> None:
    shaped = [
        "SELECT lower(text) AS t, length(text) AS n, regexp_replace(text, 'a', 'b', 'g') AS r FROM tickets",
        "SELECT category, count(*) AS n, string_agg(text, ' | ' ORDER BY text) AS s FROM tickets GROUP BY ALL",
        "SELECT text, row_number() OVER (PARTITION BY category ORDER BY text) AS r FROM tickets",
        "SELECT word FROM tickets, unnest(string_split(text, ' ')) AS w(word)",
        "SELECT unnest(string_split(text, ' ')) AS word FROM tickets",
        "SELECT i FROM range(3) AS r(i)",
        "SELECT * FROM generate_series(1, 2)",
        "SELECT key, value FROM json_each('{\"a\": 1}')",
        "SELECT has_personal_data(text) AS p, personal_data_masked(text) AS m FROM tickets",
        "SELECT CURRENT_DATE AS d, CAST(now() AS VARCHAR) AS t, strftime(DATE '2026-12-01', '%Y') AS y",
        "SELECT list_transform([1, 2], lambda x: x + 1) AS l, [x * 2 FOR x IN [1, 2]] AS c",
    ]
    for sql in shaped:
        assert run_query(sandbox.staged, sql, 5).columns, sql
