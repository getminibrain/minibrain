import sqlite3
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from minibrain.connections.spec import KIND_LABELS, MYSQL, POSTGRES, ConnectionConfig, ConnectionProblem
from minibrain.connections.store import Resolved
from minibrain.data.extensions import ExtensionMissingError, load, offline_connection
from minibrain.data.remote import SYSTEM_SCHEMAS, database_secret, plain_message, wrapped_query
from minibrain.data.sources import quote_literal
from minibrain.settings import demo_file
from minibrain.sql.results import QUERY_SECONDS, QueryFailed
from minibrain.sql.schema import TableSchema
from minibrain.sql.statements import balanced, code_tokens

ALIAS = "db"
SQLITE = "SQLite"
CONNECT_SECONDS = 10
GRACE_SECONDS = 2
PROGRESS_STEPS = 1000
ALLOWED_PRAGMAS = frozenset({"table_info", "table_xinfo"})
SQLITE_ALLOWED = frozenset(
    {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
)
SCANNER_FUNCTIONS = {POSTGRES: "postgres_query", MYSQL: "mysql_query"}
SCANNER_EXTENSIONS = {POSTGRES: "postgres_scanner", MYSQL: "mysql_scanner"}


DatabaseProblem = ConnectionProblem


@dataclass(frozen=True)
class DemoDatabase:
    key: str
    name: str
    file: str
    description: str

    @property
    def path(self) -> Path:
        return demo_file(self.file)


DEMO_DATABASES = {
    "shop": DemoDatabase(
        key="shop",
        name="Demo shop",
        file="demo_shop.sqlite",
        description="An invented garden shop: customers, products, orders and their lines. Every name is fictional.",
    )
}


def demo_database(key: str) -> DemoDatabase:
    found = DEMO_DATABASES.get(key)
    if found is None:
        raise DatabaseProblem(f"no demo database called {key}; pick one of {', '.join(DEMO_DATABASES)}")
    return found


@dataclass(frozen=True)
class DatabaseRef:
    connection: int | None = None
    demo: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"connection": self.connection} if self.connection is not None else {"demo": self.demo}

    @staticmethod
    def from_dict(data: dict[str, Any] | None) -> "DatabaseRef | None":
        if not data:
            return None
        connection, demo = data.get("connection"), data.get("demo")
        if isinstance(connection, int) and not isinstance(connection, bool):
            return DatabaseRef(connection=connection)
        if isinstance(demo, str) and demo:
            return DatabaseRef(demo=demo)
        return None


def sqlite_guard(action: int, first: str | None, _second: str | None, _database: str | None, _view: str | None) -> int:
    if action in SQLITE_ALLOWED:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and (first or "").lower() in ALLOWED_PRAGMAS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


@dataclass
class SqliteDatabase:
    opener: Callable[[], sqlite3.Connection]
    dialect: str = SQLITE
    handle: sqlite3.Connection | None = field(default=None, repr=False)

    @staticmethod
    def read_only(path: Path) -> "SqliteDatabase":
        if not path.is_file():
            raise DatabaseProblem(f"{path.name} is not on this install")
        return SqliteDatabase(lambda: sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, check_same_thread=False))

    def connection(self) -> sqlite3.Connection:
        if self.handle is None:
            handle = self.opener()
            handle.execute("PRAGMA query_only = ON")
            handle.set_authorizer(sqlite_guard)
            self.handle = handle
        return self.handle

    def tables(self) -> list[TableSchema]:
        handle = self.connection()
        names = [
            str(row[0])
            for row in handle.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            )
        ]
        found: list[TableSchema] = []
        for name in names:
            quoted = '"' + name.replace('"', '""') + '"'
            columns = tuple(
                (str(row[1]), str(row[2] or "").upper() or "ANY")
                for row in handle.execute(f"PRAGMA table_info({quoted})")
            )
            found.append(TableSchema(name, columns))
        return found

    def fetch(self, sql: str, limit: int, seconds: float) -> tuple[int, list[tuple[Any, ...]]]:
        handle = self.connection()
        deadline = time.monotonic() + seconds
        handle.set_progress_handler(lambda: int(time.monotonic() > deadline), PROGRESS_STEPS)
        try:
            cursor = handle.execute(sql)
            rows = cursor.fetchmany(limit + 1)
            columns = len(cursor.description or ())
            cursor.close()
        except sqlite3.Error as error:
            if time.monotonic() > deadline:
                raise QueryFailed(f"The query did not finish within {seconds:g} seconds and was stopped.") from error
            raise QueryFailed(str(error)) from error
        finally:
            handle.set_progress_handler(None, 0)
        return columns, rows

    def close(self) -> None:
        if self.handle is not None:
            self.handle.close()
            self.handle = None


def scanner_options(config: ConnectionConfig) -> str:
    if config.kind == POSTGRES:
        settings = f"-c default_transaction_read_only=on -c statement_timeout={QUERY_SECONDS * 1000}"
        return f"sslmode={config.ssl_mode} connect_timeout={CONNECT_SECONDS} options='{settings}'"
    return f"ssl_mode={config.ssl_mode}"


@dataclass
class ScannerDatabase:
    connection: Resolved = field(repr=False)
    handle: duckdb.DuckDBPyConnection | None = field(default=None, repr=False)

    @property
    def dialect(self) -> str:
        return KIND_LABELS[self.connection.config.kind]

    def attach(self, duck: duckdb.DuckDBPyConnection) -> None:
        duck.execute(database_secret(ALIAS, self.connection))
        options = quote_literal(scanner_options(self.connection.config))
        kind = self.connection.config.kind
        duck.execute(f"ATTACH {options} AS {ALIAS} (TYPE {kind}, SECRET {ALIAS}, READ_ONLY)")

    def relation(self, sql: str, seconds: float = QUERY_SECONDS) -> str:
        kind = self.connection.config.kind
        function = SCANNER_FUNCTIONS[kind]
        if kind == MYSQL:
            if not balanced(code_tokens(sql)):
                raise QueryFailed("Not run: the brackets in the query do not pair up outside its quotes.")
            sql = wrapped_query(sql, kind, seconds)
        return f"{function}({quote_literal(ALIAS)}, {quote_literal(sql)})"

    def extensions(self) -> tuple[str, ...]:
        return (SCANNER_EXTENSIONS[self.connection.config.kind],)

    def own_schema(self) -> str | None:
        config = self.connection.config
        return config.database if config.kind == MYSQL else None

    def duck(self) -> duckdb.DuckDBPyConnection:
        if self.handle is not None:
            return self.handle
        kind = self.connection.config.kind
        if kind not in SCANNER_FUNCTIONS:
            raise DatabaseProblem(f"{self.connection.name} is not a PostgreSQL or MySQL connection")
        duck = offline_connection()
        try:
            load(duck, self.extensions())
            self.attach(duck)
            duck.execute("SET enable_external_access = false")
            duck.execute("SET lock_configuration = true")
        except ExtensionMissingError as error:
            duck.close()
            raise DatabaseProblem(str(error)) from error
        except duckdb.Error as error:
            duck.close()
            raise DatabaseProblem(f"could not open {self.connection.name}: {plain_message(error)}") from error
        self.handle = duck
        return duck

    def timed(self, statement: str, seconds: float) -> tuple[int, list[tuple[Any, ...]]]:
        duck = self.duck()
        fired = threading.Event()

        def stop() -> None:
            fired.set()
            duck.interrupt()

        timer = threading.Timer(seconds + GRACE_SECONDS, stop)
        timer.start()
        try:
            result = duck.execute(statement)
            return len(result.description or ()), result.fetchall()
        except duckdb.InterruptException as error:
            raise QueryFailed(f"The query did not finish within {seconds:g} seconds and was stopped.") from error
        except duckdb.Error as error:
            raise QueryFailed(plain_message(error)) from error
        finally:
            timer.cancel()
            timer.join()
            if fired.is_set():
                self.close()

    def tables(self) -> list[TableSchema]:
        try:
            _, found = self.timed(
                "SELECT schema_name, table_name, column_name, data_type FROM duckdb_columns() "
                f"WHERE database_name = {quote_literal(ALIAS)} ORDER BY schema_name, table_name, column_index",
                QUERY_SECONDS * 3,
            )
        except QueryFailed as error:
            raise DatabaseProblem(f"could not read the tables of {self.connection.name}: {error}") from error
        return grouped(found, self.own_schema())

    def fetch(self, sql: str, limit: int, seconds: float) -> tuple[int, list[tuple[Any, ...]]]:
        return self.timed(f"SELECT * FROM {self.relation(sql, seconds)} LIMIT {limit + 1}", seconds)

    def close(self) -> None:
        if self.handle is not None:
            self.handle.close()
            self.handle = None


def grouped(rows: Sequence[tuple[Any, ...]], own: str | None) -> list[TableSchema]:
    default = own or "public"
    tables: dict[str, list[tuple[str, str]]] = {}
    for schema, table, column, kind in rows:
        if str(schema).lower() in SYSTEM_SCHEMAS or (own is not None and schema != own):
            continue
        name = str(table) if schema in (default, "main") else f"{schema}.{table}"
        tables.setdefault(name, []).append((str(column), str(kind)))
    return [TableSchema(name, tuple(columns)) for name, columns in tables.items()]


OpenDatabase = SqliteDatabase | ScannerDatabase


def open_demo(key: str) -> SqliteDatabase:
    return SqliteDatabase.read_only(demo_database(key).path)


def open_database(ref: DatabaseRef, connection: Resolved | None) -> OpenDatabase:
    if ref.demo is not None:
        return open_demo(ref.demo)
    if connection is None:
        raise DatabaseProblem("the database connection is missing")
    return ScannerDatabase(connection)


def read_at() -> str:
    return datetime.now(UTC).isoformat()
