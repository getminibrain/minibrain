import json
import re
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from functools import lru_cache, partial
from pathlib import Path
from typing import Any, Literal, Protocol

import duckdb
import pyarrow as pa
from duckdb.sqltypes import BOOLEAN, VARCHAR

from minibrain.artifacts import Recent, damage_in
from minibrain.data.extensions import ExtensionMissingError, load, offline_config
from minibrain.data.patterns import has_personal_data, personal_data_masked
from minibrain.data.runs import (
    QueryCancelled,
    cancelled,
    cap,
    caps,
    out_of_room,
    spill_space,
    watched,
)
from minibrain.data.splits import HELD_OUT, SPLIT_COLUMN
from minibrain.data.watched import FOLDER_CHANGED, FolderChanged, Watched, verified
from minibrain.encryption.duck import register
from minibrain.wording import listed

MAX_ROW_BYTES = 64 * 1024 * 1024
CSV_LIMIT = f"max_line_size = {MAX_ROW_BYTES}"
JSON_LIMIT = f"maximum_object_size = {MAX_ROW_BYTES}"
READERS = {
    ".csv": f"read_csv_auto({{}}, {CSV_LIMIT})",
    ".tsv": f"read_csv_auto({{}}, delim = '\\t', {CSV_LIMIT})",
    ".json": f"read_json_auto({{}}, {JSON_LIMIT})",
    ".jsonl": f"read_json_auto({{}}, {JSON_LIMIT})",
    ".ndjson": f"read_json_auto({{}}, {JSON_LIMIT})",
    ".parquet": "read_parquet({})",
}
LONG_ROW = re.compile(r"Maximum line size of \d+ bytes exceeded")
BINDER = "Binder Error: "
SQL_CONTEXT = re.compile(r"\n+LINE \d+: .*\n *\^+\s*$")
MISSING_COLUMN = re.compile(
    r'Referenced column "(?P<column>[^"]+)" not found in FROM clause!(?:\s*Candidate bindings: (?P<candidates>.*))?',
    re.DOTALL,
)
TABLE_COLUMN = re.compile(
    r'(?:Table|Values list) "(?P<table>[^"]+)" does not have a column named "(?P<column>[^"]+)"'
    r"(?:\s*Candidate bindings: (?P<candidates>.*))?",
    re.DOTALL,
)
CANDIDATE = re.compile(r'"([^"]+)"')
ERROR_FILE = re.compile(r"^\s*file = (.+)$", re.MULTILINE)
SOURCE_TABLE = "source"
QUERY_TIMEOUT_SECONDS = 30
SAVED_FACTS_KEPT = 256
FINISH_QUERY = "SELECT 1"
TABLE_NAME_LENGTH = 48
HAS_PERSONAL_DATA = "has_personal_data"
PERSONAL_DATA_MASKED = "personal_data_masked"
TABLE_FUNCTIONS = frozenset({"range", "generate_series", "unnest", "json_each", "json_tree"})
OWN_FUNCTIONS = frozenset({HAS_PERSONAL_DATA, PERSONAL_DATA_MASKED, "unnest"})
CATALOG_KINDS = ("scalar", "aggregate", "macro", "window")
CATALOG_SCHEMAS = ("main", "pg_catalog")
READS_THE_SERVER = frozenset(
    {
        "current_setting",
        "getvariable",
        "getenv",
        "version",
        "current_catalog",
        "current_database",
        "current_schema",
        "current_schemas",
        "current_query",
        "current_query_id",
        "current_connection_id",
        "current_transaction_id",
        "current_role",
        "current_user",
        "session_user",
        "user",
        "txid_current",
        "in_search_path",
        "get_block_size",
        "nextval",
        "currval",
        "setval",
        "stats",
        "write_log",
        "parse_duckdb_log_message",
        "sleep_ms",
    }
)
INTERNAL_PREFIX = "__internal"
MAX_NESTING = 100
MAX_TREE_DEPTH = 500
NOT_A_BRACKET = re.compile(r"[^()\[\]{}]+")
OPENING_BRACKETS = frozenset("([{")
FILE_LIKE = re.compile(r"[./\\:]")
TOO_NESTED = f"the query nests too deeply (more than {MAX_NESTING} levels); flatten it, for example with WITH"


class SourceError(Exception):
    pass


def closest(candidates: str | None) -> str:
    found = CANDIDATE.findall(candidates or "")
    return f"; the closest is {listed(found, 'or')}" if found else ""


def binder_message(text: str) -> str | None:
    context = SQL_CONTEXT.search(text)
    body = text[: context.start()] if context else text
    if not body.startswith(BINDER):
        return None
    detail = body.removeprefix(BINDER).strip()
    tail = context.group(0) if context else ""
    found = MISSING_COLUMN.match(detail)
    if found is not None:
        return f"no table the query reads has a column called {found['column']}{closest(found['candidates'])}{tail}"
    found = TABLE_COLUMN.match(detail)
    if found is not None:
        return f"{found['table']} has no column called {found['column']}{closest(found['candidates'])}{tail}"
    return f"{detail}{tail}"


def without_context(text: str) -> str:
    found = SQL_CONTEXT.search(text)
    return text[: found.start()].rstrip() if found else text


def readable_error(error: duckdb.Error) -> str:
    text = str(error)
    if isinstance(error, duckdb.OutOfMemoryException):
        return out_of_room(text)
    binder = binder_message(text)
    if binder is not None:
        return binder
    if not LONG_ROW.search(text):
        return text
    file = ERROR_FILE.search(text)
    where = f" in {Path(file.group(1).strip()).name}" if file else ""
    limit = MAX_ROW_BYTES // (1024 * 1024)
    return f"a row{where} is longer than {limit} MB, the most minibrain reads in one row; split or shorten it"


@dataclass(frozen=True)
class Column:
    name: str
    type: str


@dataclass(frozen=True)
class ColumnSummary:
    name: str
    type: str
    nulls: int
    distinct: int
    min: str | None
    max: str | None
    samples: tuple[str, ...] = ()
    average_length: float | None = None


@dataclass(frozen=True)
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    types: list[str] = field(default_factory=list)


class Remote(Protocol):
    @property
    def extensions(self) -> tuple[str, ...]: ...

    @property
    def paths(self) -> tuple[str, ...]: ...

    @property
    def directories(self) -> tuple[str, ...]: ...

    def open(self, connection: duckdb.DuckDBPyConnection, alias: str) -> str: ...


@dataclass(frozen=True)
class Table:
    name: str
    staging: str | None = None
    files: tuple[str, ...] = ()
    reader: str = ""
    fingerprint: str = ""
    remote: Remote | None = field(default=None, repr=False, compare=False)
    watched: Watched = field(default_factory=Watched, repr=False)


@dataclass(frozen=True)
class Quality:
    rows: int
    empty: int
    duplicates: int
    labels: int
    smallest_label: int
    largest_label: int
    mean_input_chars: float


def safe_filename(filename: str) -> str:
    name = Path(filename).name
    if Path(name).suffix.lower() not in READERS:
        raise SourceError("unsupported file type: use CSV, TSV, JSON, JSON Lines or Parquet")
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


@lru_cache(maxsize=1)
def reserved_words() -> frozenset[str]:
    with duckdb.connect() as connection:
        found = connection.execute(
            "SELECT keyword_name FROM duckdb_keywords() WHERE keyword_category IN ('reserved', 'type_function')"
        ).fetchall()
    return frozenset(str(row[0]).lower() for row in found)


def table_name_base(name: str) -> str:
    stem = Path(name).stem if Path(name).suffix.lower() in READERS else name
    base = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_")[:TABLE_NAME_LENGTH].strip("_") or "data"
    if base[0].isdigit():
        base = f"t_{base}"
    if base in reserved_words() or base in catalog_views() or base == SOURCE_TABLE:
        base = f"{base}_data"
    return base


def create_staged(query: str, label: str, staging_path: Path) -> None:
    staging_path.unlink(missing_ok=True)
    try:
        with duckdb.connect(str(staging_path)) as connection:
            register(connection)
            connection.execute(f"CREATE TABLE {SOURCE_TABLE} AS {query}")
    except duckdb.Error as error:
        staging_path.unlink(missing_ok=True)
        raise SourceError(f"could not read {label}: {without_context(readable_error(error))}") from error


def stage(source: str | Path, staging_path: Path) -> None:
    name = Path(str(source)).name
    relation = READERS[Path(name).suffix.lower()].format(quote_literal(str(source)))
    create_staged(f"SELECT * FROM {relation}", name, staging_path)


def file_list(files: Sequence[str]) -> str:
    return "[" + ", ".join(quote_literal(file) for file in files) + "]"


def read_files(reader: str, files: Sequence[str]) -> str:
    return "SELECT * FROM " + reader.format(f"{file_list(files)}, union_by_name = true")


def stage_files(files: Sequence[str], reader: str, label: str, staging_path: Path) -> None:
    create_staged(read_files(reader, files), label, staging_path)


def table_relation(connection: duckdb.DuckDBPyConnection, table: Table, attached: str) -> str:
    if table.remote is not None:
        load(connection, table.remote.extensions)
        return table.remote.open(connection, f"remote_{attached}")
    if table.staging is not None:
        return f"SELECT * FROM {attached}.{SOURCE_TABLE}"
    if not table.files:
        raise SourceError(f"{table.name} has no files to read")
    return read_files(table.reader, table.files)


def add_functions(connection: duckdb.DuckDBPyConnection) -> None:
    connection.create_function(HAS_PERSONAL_DATA, has_personal_data, [VARCHAR], BOOLEAN, side_effects=False)
    connection.create_function(PERSONAL_DATA_MASKED, personal_data_masked, [VARCHAR], VARCHAR, side_effects=False)


def thread_pools(tables: Sequence[Table]) -> dict[str, int]:
    pools = {"threads": caps().threads}
    if all(table.remote is None for table in tables):
        pools["async_threads"] = 0
    return pools


def connect(
    tables: Sequence[Table],
    aliases: dict[str, str] | None = None,
    output: Path | None = None,
    spill: Path | None = None,
) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect(
        config={**offline_config(), **thread_pools(tables), "python_enable_replacements": False}
    )
    try:
        register(connection)
        add_functions(connection)
        readable: list[str] = []
        directories: list[str] = [str(output) + "/"] if output is not None else []
        for index, table in enumerate(tables):
            attached = f"staged_{index}"
            if table.staging is not None:
                connection.execute(f"ATTACH {quote_literal(table.staging)} AS {attached} (READ_ONLY)")
            readable += table.files
            if table.remote is not None:
                readable += table.remote.paths
                directories += table.remote.directories
            relation = table_relation(connection, table, attached)
            connection.execute(f"CREATE VIEW {quote_identifier(table.name)} AS {relation}")
        if readable:
            connection.execute(f"SET allowed_paths = {file_list(readable)}")
        if directories:
            connection.execute(f"SET allowed_directories = {file_list(directories)}")
        names = {table.name for table in tables}
        for alias, target in (aliases or {}).items():
            if target in names and alias not in names:
                connection.execute(f"CREATE VIEW {quote_identifier(alias)} AS SELECT * FROM {quote_identifier(target)}")
        cap(connection, spill)
        connection.execute("SET enable_external_access = false")
        connection.execute("SET lock_configuration = true")
    except ExtensionMissingError as error:
        connection.close()
        raise SourceError(str(error)) from error
    except duckdb.Error as error:
        connection.close()
        raise SourceError(readable_error(error)) from error
    except BaseException:
        connection.close()
        raise
    return connection


@contextmanager
def unchanged(tables: Sequence[Table]) -> Iterator[None]:
    try:
        with verified(table.watched for table in tables):
            yield
    except FolderChanged:
        raise SourceError(FOLDER_CHANGED) from None


@contextmanager
def sandbox(
    tables: Sequence[Table], aliases: dict[str, str] | None = None, output: Path | None = None
) -> Iterator[duckdb.DuckDBPyConnection]:
    with spill_space() as spill, unchanged(tables):
        connection = connect(tables, aliases, output, spill)
        timer = threading.Timer(QUERY_TIMEOUT_SECONDS, connection.interrupt)
        timer.start()
        try:
            with watched(connection):
                yield connection
            if cancelled():
                raise QueryCancelled
        except duckdb.InterruptException as error:
            if cancelled():
                raise QueryCancelled from error
            raise SourceError(f"the query ran for more than {QUERY_TIMEOUT_SECONDS} seconds and was stopped") from error
        except duckdb.Error as error:
            damaged = damage_in(error)
            if damaged is not None:
                raise damaged from error
            raise SourceError(readable_error(error)) from error
        finally:
            timer.cancel()
            finish_query(connection)
            connection.close()


def finish_query(connection: duckdb.DuckDBPyConnection) -> None:
    with suppress(duckdb.Error):
        connection.execute(FINISH_QUERY).fetchall()


@lru_cache(maxsize=1)
def allowed_functions() -> frozenset[str]:
    with duckdb.connect(config={"enable_external_access": False, "autoload_known_extensions": False}) as connection:
        found = connection.execute(
            "SELECT DISTINCT function_name FROM duckdb_functions() "
            "WHERE schema_name = 'main' AND list_contains(?, function_type)",
            [list(CATALOG_KINDS)],
        ).fetchall()
    names = {str(row[0]).lower() for row in found}
    built_in = {name for name in names if name not in READS_THE_SERVER and not name.startswith(INTERNAL_PREFIX)}
    return frozenset(built_in | OWN_FUNCTIONS)


@lru_cache(maxsize=1)
def catalog_views() -> frozenset[str]:
    with duckdb.connect(config={"enable_external_access": False, "autoload_known_extensions": False}) as connection:
        found = connection.execute(
            "SELECT DISTINCT view_name FROM duckdb_views() WHERE internal AND list_contains(?, schema_name)",
            [list(CATALOG_SCHEMAS)],
        ).fetchall()
    return frozenset(str(row[0]).lower() for row in found)


def function_name(node: dict[str, Any]) -> str:
    return str(node.get("function_name") or "").lower()


def check_table(node: dict[str, Any]) -> None:
    catalog, schema = str(node.get("catalog_name") or ""), str(node.get("schema_name") or "")
    name = str(node.get("table_name") or "")
    if catalog or schema.lower() not in ("", "main"):
        qualified = ".".join(part for part in (catalog, schema, name) if part)
        raise SourceError(f"refer to sources by their table name alone, not {qualified}")
    if FILE_LIKE.search(name):
        raise SourceError(f"{name} is not a table name; read sources by the table names listed beside the editor")
    if name.lower() in catalog_views():
        raise SourceError(f"{name} is DuckDB's own catalogue, which dataset SQL cannot read; read sources by name")


def check_table_function(function: Any) -> None:
    name = function_name(function) if isinstance(function, dict) else ""
    if name not in TABLE_FUNCTIONS:
        raise SourceError(f"{name or 'this'}() cannot be used in dataset SQL; read sources by their table names")


def check_function(node: dict[str, Any]) -> None:
    name = function_name(node)
    if name not in allowed_functions():
        raise SourceError(f"{name}() cannot be used in dataset SQL")


def base_tables(node: Any, found: set[str]) -> set[str]:
    if isinstance(node, dict):
        kind = node.get("type")
        if kind == "BASE_TABLE":
            check_table(node)
            if isinstance(node.get("table_name"), str):
                found.add(node["table_name"].lower())
        if kind == "TABLE_FUNCTION":
            function = node.get("function")
            check_table_function(function)
            inside = list(function.values()) if isinstance(function, dict) else []
            for value in [*inside, *(value for key, value in node.items() if key != "function")]:
                base_tables(value, found)
            return found
        if node.get("class") in ("FUNCTION", "WINDOW") and node.get("function_name") is not None:
            check_function(node)
        for value in node.values():
            base_tables(value, found)
    elif isinstance(node, list):
        for value in node:
            base_tables(value, found)
    return found


def error_context(statement: str, position: int) -> str:
    before = statement.encode()[:position].decode(errors="ignore").split("\n")
    line = statement.split("\n")[len(before) - 1].rstrip("\r")
    prefix = f"LINE {len(before)}: "
    return f"\n\n{prefix}{line}\n{' ' * (len(prefix) + len(before[-1]))}^"


def code_brackets(sql: str) -> Iterator[str]:
    raw = sql.encode()
    tokens = duckdb.tokenize(sql)
    ends = [position for position, _ in tokens[1:]] + ([len(raw)] if tokens else [])
    for (position, kind), end in zip(tokens, ends, strict=True):
        if kind == duckdb.token_type.operator:
            yield from NOT_A_BRACKET.sub("", raw[position:end].decode(errors="ignore"))


def too_nested(sql: str) -> bool:
    depth = 0
    for bracket in code_brackets(sql):
        depth = depth + 1 if bracket in OPENING_BRACKETS else max(0, depth - 1)
        if depth > MAX_NESTING:
            return True
    return False


def tree_depth(tree: dict[str, Any]) -> int:
    deepest = 0
    pending: list[tuple[dict[str, Any] | list[Any], int]] = [(tree, 1)]
    while pending:
        node, depth = pending.pop()
        deepest = max(deepest, depth)
        children = node.values() if isinstance(node, dict) else node
        pending += [(child, depth + 1) for child in children if isinstance(child, dict | list)]
    return deepest


def serialized_sql(sql: str) -> dict[str, Any]:
    if too_nested(sql):
        raise SourceError(TOO_NESTED)
    with duckdb.connect(config={"enable_external_access": False}) as connection:
        found = connection.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()
    try:
        tree = json.loads(found[0]) if found else {"error": True, "error_message": "empty query"}
    except RecursionError as error:
        raise SourceError(TOO_NESTED) from error
    if tree_depth(tree) > MAX_TREE_DEPTH:
        raise SourceError(TOO_NESTED)
    return tree


def statement_tables(sql: str) -> set[str]:
    statement = sql.strip().rstrip(";")
    parsed = serialized_sql(statement)
    if parsed.get("error"):
        message = str(parsed.get("error_message") or "the query could not be read")
        if "Only SELECT" in message:
            message = "only a single SELECT query can run here"
        elif str(parsed.get("position", "")).isdigit():
            message += error_context(statement, int(parsed["position"]))
        raise SourceError(message)
    statements = parsed.get("statements") or []
    if len(statements) != 1:
        raise SourceError("write one SELECT query, without a second statement after a semicolon")
    return base_tables(statements, set())


def wrapped(sql: str, limit: int | None = None) -> str:
    statement = sql.strip().rstrip(";")
    statement_tables(statement)
    query = f"SELECT * FROM (\n{statement}\n) AS query"
    return query if limit is None else f"{query} LIMIT {int(limit)}"


def sampled(sql: str, rows: int, seed: int) -> str:
    return f"{wrapped(sql)} USING SAMPLE reservoir({int(rows)} ROWS) REPEATABLE ({int(seed)})"


def columns_of(table: Table) -> list[Column]:
    with sandbox([table]) as connection:
        found = connection.execute(f"DESCRIBE {quote_identifier(table.name)}").fetchall()
    return [Column(name=row[0], type=row[1]) for row in found]


def describe(table: Table) -> tuple[list[Column], int]:
    with sandbox([table]) as connection:
        name = quote_identifier(table.name)
        columns = [Column(name=row[0], type=row[1]) for row in connection.execute(f"DESCRIBE {name}").fetchall()]
        count = connection.execute(f"SELECT count(*) FROM {name}").fetchone()
    return columns, int(count[0]) if count else 0


SAMPLE_VALUES = 3
SAMPLE_CHARS = 40
PROFILED = "profiled"
TEXT_TYPE = "VARCHAR"

PROFILE_SQL = f"""
WITH cells AS (
    UNPIVOT (SELECT COLUMNS(*)::VARCHAR FROM {PROFILED}) ON COLUMNS(*) INTO NAME name VALUE value
),
counted AS (SELECT name, value, count(*) AS n FROM cells GROUP BY ALL),
ranked AS (
    SELECT name, value, n, row_number() OVER (PARTITION BY name ORDER BY n DESC, value) AS rank FROM counted
)
SELECT
    name,
    list(value ORDER BY rank) FILTER (WHERE rank <= {SAMPLE_VALUES}),
    sum(length(value) * n) / sum(n)
FROM ranked
GROUP BY name
"""


def profiled_values(connection: duckdb.DuckDBPyConnection) -> dict[str, tuple[tuple[str, ...], float]]:
    found = connection.execute(PROFILE_SQL).fetchall()
    return {
        str(name): (tuple(clip(value, SAMPLE_CHARS) or "" for value in values or []), float(length or 0))
        for name, values, length in found
    }


def summarize(table: Table, sample: int) -> tuple[list[ColumnSummary], int]:
    with sandbox([table]) as connection:
        connection.execute(
            f"CREATE TEMP TABLE {PROFILED} AS SELECT * FROM {quote_identifier(table.name)} LIMIT {int(sample)}"
        )
        cursor = connection.execute(f"SUMMARIZE {PROFILED}")
        names = [description[0] for description in cursor.description or []]
        found = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        values = profiled_values(connection) if found else {}
    sampled = int(found[0]["count"]) if found else 0
    summaries = []
    for row in found:
        nulls = round(sampled * float(row["null_percentage"] or 0) / 100)
        samples, length = values.get(row["column_name"], ((), 0.0))
        summaries.append(
            ColumnSummary(
                name=row["column_name"],
                type=row["column_type"],
                nulls=nulls,
                distinct=min(int(row["approx_unique"] or 0), sampled - nulls),
                min=clip(row["min"]),
                max=clip(row["max"]),
                samples=samples,
                average_length=round(length, 1) if row["column_type"] == TEXT_TYPE else None,
            )
        )
    return summaries, sampled


def clip(value: Any, limit: int = 80) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


NESTED_TYPES = ("STRUCT", "MAP", "UNION")


def is_nested(type_name: str) -> bool:
    return type_name.endswith("]") or type_name.startswith(NESTED_TYPES)


def as_text_query(connection: duckdb.DuckDBPyConnection, query: str) -> tuple[str, list[str]]:
    found = connection.execute(f"DESCRIBE {query}").fetchall()
    parts = []
    types = []
    for name, type_name, *_ in found:
        column = quote_identifier(name)
        value = f"to_json({column})" if is_nested(type_name) else column
        parts.append(f"{value}::VARCHAR AS {column}")
        types.append(str(type_name))
    return (f"SELECT {', '.join(parts)} FROM ({query})" if parts else query), types


def run_query(
    tables: Sequence[Table], sql: str, limit: int | None, aliases: dict[str, str] | None = None, as_text: bool = False
) -> QueryResult:
    query = wrapped(sql, limit)
    types: list[str] = []
    with sandbox(tables, aliases) as connection:
        if as_text:
            query, types = as_text_query(connection, query)
        cursor = connection.execute(query)
        columns = [description[0] for description in cursor.description or []]
        rows = [list(row) for row in cursor.fetchall()]
    return QueryResult(columns=columns, rows=rows, types=types)


def output_columns(tables: Sequence[Table], sql: str, aliases: dict[str, str] | None = None) -> list[Column]:
    query = wrapped(sql, 0)
    with sandbox(tables, aliases) as connection:
        found = connection.execute(f"DESCRIBE {query}").fetchall()
    return [Column(name=row[0], type=row[1]) for row in found]


MESSAGES_COLUMN = "messages"
PAIR = "pair"
CHAT = "chat"
CHAT_SHAPE = '[{"role":"VARCHAR","content":"VARCHAR"}]'
TEXT_TYPES = ("VARCHAR", "JSON")
EXAMPLE_COLUMNS = ("messages", "input", "expected")
NOT_EXAMPLES = "the query must return an input column and a label column, or a messages column of chat turns"


def shape_of(columns: Sequence[Column]) -> str:
    names = {column.name for column in columns}
    if MESSAGES_COLUMN in names:
        return CHAT
    if "input" in names and "label" in names:
        return PAIR
    raise SourceError(NOT_EXAMPLES)


def require_mapping(columns: Sequence[Column]) -> None:
    shape_of(columns)


def split_of(held: bool) -> str:
    if not held:
        return ""
    value = quote_literal(HELD_OUT)
    return f", CASE WHEN CAST({SPLIT_COLUMN} AS VARCHAR) = {value} THEN {value} END AS {SPLIT_COLUMN}"


def pair_examples(sql: str, limit: int | None = None, held: bool = False) -> str:
    text, answer = "trim(CAST(input AS VARCHAR))", "trim(CAST(label AS VARCHAR))"
    return (
        f"SELECT to_json([{{'role': 'user', 'content': {text}}}])::VARCHAR AS messages, {text} AS input, "
        f"{answer} AS expected{split_of(held)} FROM ({wrapped(sql, limit)})"
    )


def chat_examples(sql: str, column: Column, limit: int | None = None, held: bool = False) -> str:
    raw = "CAST(messages AS VARCHAR)" if column.type in TEXT_TYPES else "to_json(messages)::VARCHAR"
    prompt = "list_slice(t, 1, len(t) - 1)"
    lines = f"array_to_string(list_transform({prompt}, lambda x: x.role || ': ' || x.content), chr(10))"
    kept = f", {SPLIT_COLUMN}" if held else ""
    return (
        f"WITH parsed AS (SELECT list_filter(from_json(try_cast({raw} AS JSON), {quote_literal(CHAT_SHAPE)}), "
        f"lambda x: x.role <> 'system') AS t{split_of(held)} FROM ({wrapped(sql, limit)})) "
        f"SELECT to_json({prompt})::VARCHAR AS messages, "
        f"CASE WHEN len(t) = 2 THEN t[1].content ELSE {lines} END AS input, "
        f"CASE WHEN t[len(t)].role = 'assistant' THEN t[len(t)].content END AS expected{kept} FROM parsed"
    )


def holds_out(columns: Sequence[Column]) -> bool:
    return any(column.name == SPLIT_COLUMN for column in columns)


def examples_query(sql: str, columns: Sequence[Column], limit: int | None = None, held: bool = False) -> str:
    keep = held and holds_out(columns)
    if shape_of(columns) == CHAT:
        return chat_examples(sql, next(column for column in columns if column.name == MESSAGES_COLUMN), limit, keep)
    return pair_examples(sql, limit, keep)


WHITESPACE = "".join(character for character in map(chr, range(0x3001)) if character.isspace())


def stripped(expression: str) -> str:
    return f"trim({expression}, {quote_literal(WHITESPACE)})"


def usable_examples(examples: str) -> str:
    return (
        f"SELECT * REPLACE ({stripped('input')} AS input, {stripped('expected')} AS expected) FROM ({examples}) "
        f"WHERE coalesce({stripped('input')}, '') <> '' AND coalesce({stripped('expected')}, '') <> ''"
    )


def count_rows(tables: Sequence[Table], sql: str, aliases: dict[str, str] | None = None) -> int:
    query = wrapped(sql)
    with sandbox(tables, aliases) as connection:
        found = connection.execute(f"SELECT count(*) FROM ({query})").fetchone()
    return int(found[0]) if found else 0


LabelCounts = list[tuple[str, int]]


def measured(connection: duckdb.DuckDBPyConnection, examples: str, labels: int = 0) -> tuple[Quality, LabelCounts]:
    found = connection.execute(
        f"WITH everything AS ({examples}), usable AS ({usable_examples(examples)}), "
        "per_label AS (SELECT expected, count(*) AS rows FROM usable GROUP BY expected) "
        "SELECT (SELECT count(*) FROM everything), (SELECT count(*) FROM usable), "
        "(SELECT count(DISTINCT input) FROM usable), (SELECT count(*) FROM per_label), "
        "(SELECT coalesce(min(rows), 0) FROM per_label), (SELECT coalesce(max(rows), 0) FROM per_label), "
        "(SELECT coalesce(avg(length(input)), 0) FROM usable), "
        "(SELECT list(struct_pack(label := expected, rows := rows) ORDER BY rows DESC, expected) "
        f"FROM (SELECT * FROM per_label ORDER BY rows DESC, expected LIMIT {int(labels)}))"
    ).fetchone()
    rows, usable, distinct, kinds, smallest, largest, mean, counted = found or (0, 0, 0, 0, 0, 0, 0.0, [])
    quality = Quality(
        rows=int(rows),
        empty=int(rows) - int(usable),
        duplicates=int(usable) - int(distinct),
        labels=int(kinds),
        smallest_label=int(smallest),
        largest_label=int(largest),
        mean_input_chars=float(mean),
    )
    return quality, [(str(item["label"]), int(item["rows"])) for item in counted or []]


def quality_of(connection: duckdb.DuckDBPyConnection, examples: str) -> Quality:
    return measured(connection, examples)[0]


def label_counts_of(connection: duckdb.DuckDBPyConnection, examples: str, limit: int) -> list[tuple[str, int]]:
    found = connection.execute(
        f"SELECT expected, count(*) AS rows FROM ({usable_examples(examples)}) GROUP BY expected "
        f"ORDER BY rows DESC, expected LIMIT {int(limit)}"
    ).fetchall()
    return [(str(label), int(rows)) for label, rows in found]


def assess(tables: Sequence[Table], sql: str, aliases: dict[str, str] | None = None) -> Quality:
    examples = examples_query(sql, output_columns(tables, sql, aliases))
    with sandbox(tables, aliases) as connection:
        return quality_of(connection, examples)


def label_counts(
    tables: Sequence[Table], sql: str, limit: int, aliases: dict[str, str] | None = None
) -> list[tuple[str, int]]:
    examples = examples_query(sql, output_columns(tables, sql, aliases))
    with sandbox(tables, aliases) as connection:
        return label_counts_of(connection, examples, limit)


SavedQuality = tuple[Quality, LabelCounts]
SAVED_QUALITY: Recent[tuple[str, int], SavedQuality] = Recent(SAVED_FACTS_KEPT)


def measured_saved(location: str, limit: int) -> SavedQuality:
    examples = f"SELECT messages, input, expected FROM read_parquet({quote_literal(location)})"
    with duckdb.connect() as connection:
        register(connection)
        return measured(connection, examples, limit)


def saved_quality(location: str, limit: int) -> SavedQuality:
    return SAVED_QUALITY.get((location, limit), partial(measured_saved, location, limit))


def table_identifier(name: str) -> str:
    plain = re.fullmatch(r"[a-z_][a-z0-9_]*", name) and name not in reserved_words()
    return name if plain else quote_identifier(name)


def union_of(tables: Sequence[str]) -> str:
    if not tables:
        raise SourceError("pick the source the columns come from")
    if len(tables) == 1:
        return table_identifier(tables[0])
    union = "\nUNION ALL BY NAME\n".join(f"SELECT * FROM {table_identifier(table)}" for table in tables)
    return f"({union})"


def select_from(expressions: Sequence[tuple[str, str]], tables: Sequence[str], where: str | None = None) -> str:
    listed = ", ".join(f"{expression} AS {alias}" for expression, alias in expressions)
    query = f"SELECT {listed} FROM {union_of(tables)}"
    return query if where is None else f"{query} WHERE {where}"


def filled(expression: str) -> str:
    return f"{expression} IS NOT NULL AND trim({expression}) <> ''"


def to_text(value: Any) -> str | None:
    return None if value is None else str(value)


ExampleRow = tuple[str | None, str | None, str | None]


def example_rows(
    tables: Sequence[Table], sql: str, aliases: dict[str, str] | None = None, limit: int | None = None
) -> list[ExampleRow]:
    examples = examples_query(sql, output_columns(tables, sql, aliases), limit)
    with sandbox(tables, aliases) as connection:
        found = connection.execute(f"SELECT messages, input, expected FROM ({examples})").fetchall()
    return [(to_text(messages), to_text(text), to_text(expected)) for messages, text, expected in found]


SAMPLE_SEED = 7
PairColumn = Literal["input", "label"]
PAIR_COLUMNS: tuple[PairColumn, ...] = ("input", "label")


Pair = tuple[str | None, str | None]


@dataclass(frozen=True)
class QueryShape:
    rows: int
    missing: list[PairColumn]
    quality: Quality | None
    checked: list[Pair] | None
    labels: list[tuple[str, int]] = field(default_factory=list)
    example: Pair = (None, None)


@dataclass(frozen=True)
class ShapeLimits:
    rows: int
    chars: int
    labels: int


def missing_example_columns(columns: Sequence[Column]) -> list[PairColumn]:
    names = {column.name for column in columns}
    if MESSAGES_COLUMN in names:
        return []
    return [name for name in PAIR_COLUMNS if name not in names]


def rows_to_check(limits: ShapeLimits, mean_chars: float) -> int:
    return max(1, min(limits.rows, int(limits.chars // max(mean_chars, 1.0))))


def first_usable(connection: duckdb.DuckDBPyConnection, examples: str) -> Pair:
    found = connection.execute(f"SELECT messages, expected FROM ({usable_examples(examples)}) LIMIT 1").fetchone()
    return (to_text(found[0]), to_text(found[1])) if found else (None, None)


def query_shape(
    tables: Sequence[Table], sql: str, limits: ShapeLimits, aliases: dict[str, str] | None = None
) -> QueryShape:
    with sandbox(tables, aliases) as connection:
        found = connection.execute(f"DESCRIBE {wrapped(sql, 0)}").fetchall()
        columns = [Column(name=row[0], type=row[1]) for row in found]
        missing = missing_example_columns(columns)
        if missing:
            counted = connection.execute(f"SELECT count(*) FROM ({wrapped(sql)})").fetchone()
            return QueryShape(rows=int(counted[0]) if counted else 0, missing=missing, quality=None, checked=None)
        examples = examples_query(sql, columns)
        quality, labels = measured(connection, examples, limits.labels)
        taken = rows_to_check(limits, quality.mean_input_chars)
        sample = f" USING SAMPLE reservoir({taken} ROWS) REPEATABLE ({SAMPLE_SEED})" if quality.rows > taken else ""
        fetched = connection.execute(f"SELECT input, expected FROM ({examples}){sample}").fetchall()
        example = first_usable(connection, examples)
    checked = [(to_text(text), to_text(expected)) for text, expected in fetched]
    return QueryShape(rows=quality.rows, missing=[], quality=quality, checked=checked, labels=labels, example=example)


@dataclass(frozen=True)
class SavedRows:
    columns: list[tuple[str, str]]
    rows: list[ExampleRow]
    total: int
    example: tuple[str | None, str | None]


SAVED_SHOWN = (("input", "input"), ("expected", "label"))


@dataclass(frozen=True)
class SavedFacts:
    columns: list[tuple[str, str]]
    total: int
    example: Pair


SAVED_FACTS: Recent[str, SavedFacts] = Recent(SAVED_FACTS_KEPT)


def saved_facts(connection: duckdb.DuckDBPyConnection, saved: str) -> SavedFacts:
    types = dict(
        connection.execute(f"SELECT column_name, column_type FROM (DESCRIBE SELECT * FROM {saved})").fetchall()
    )
    counted = connection.execute(f"SELECT count(*) FROM {saved}").fetchone()
    connection.execute("SET threads = 1")
    try:
        first = first_usable(connection, f"SELECT * FROM {saved}")
    finally:
        connection.execute("RESET threads")
    return SavedFacts(
        columns=[(shown, str(types.get(name, "VARCHAR"))) for name, shown in SAVED_SHOWN],
        total=int(counted[0]) if counted else 0,
        example=first,
    )


def saved_rows(location: str, offset: int, limit: int) -> SavedRows:
    saved = f"read_parquet({quote_literal(location)})"
    with duckdb.connect() as connection:
        register(connection)
        facts = SAVED_FACTS.get(location, partial(saved_facts, connection, saved))
        found = connection.execute(
            f"SELECT messages, input, expected FROM {saved} LIMIT {int(limit)} OFFSET {int(offset)}"
        ).fetchall()
    return SavedRows(
        columns=facts.columns,
        rows=[(to_text(messages), to_text(text), to_text(expected)) for messages, text, expected in found],
        total=facts.total,
        example=facts.example,
    )


def saved_values(location: str, column: str, limit: int) -> list[str]:
    value = f"trim(CAST({quote_identifier(column)} AS VARCHAR))"
    with duckdb.connect() as connection:
        register(connection)
        found = connection.execute(
            f"SELECT DISTINCT {value} FROM read_parquet({quote_literal(location)}) "
            f"WHERE coalesce({value}, '') <> '' LIMIT {int(limit)}"
        ).fetchall()
    return [str(row[0]) for row in found]


def matched_values(table: Table, column: str, values: Sequence[str], scan: int) -> int:
    read = f"SELECT trim(CAST({quote_identifier(column)} AS VARCHAR)) AS v FROM {quote_identifier(table.name)}"
    with sandbox([table]) as connection:
        found = connection.execute(
            f"SELECT count(DISTINCT v) FROM ({read} LIMIT {int(scan)}) WHERE v IN (SELECT unnest(?::VARCHAR[]))",
            [list(values)],
        ).fetchone()
    return int(found[0]) if found else 0


NumberedRow = tuple[int, str | None, str | None, str | None]


def numbered(location: str) -> str:
    source = f"read_parquet({quote_literal(location)}, file_row_number = true)"
    return f"(SELECT file_row_number AS n, messages, input, expected FROM {source})"


def rows_matching(location: str, text: str, offset: int, limit: int) -> tuple[list[NumberedRow], int]:
    holds = "contains(lower(CAST({} AS VARCHAR)), lower(?))"
    where = f"WHERE {holds.format('input')} OR {holds.format('expected')}" if text else ""
    found = [text, text] if text else []
    with duckdb.connect() as connection:
        register(connection)
        counted = connection.execute(f"SELECT count(*) FROM {numbered(location)} {where}", found).fetchone()
        rows = connection.execute(
            f"SELECT n, messages, input, expected FROM {numbered(location)} {where} ORDER BY n "
            f"LIMIT {int(limit)} OFFSET {int(offset)}",
            found,
        ).fetchall()
    taken = [(int(n), to_text(messages), to_text(text_), to_text(expected)) for n, messages, text_, expected in rows]
    return taken, int(counted[0]) if counted else 0


def rows_numbered(location: str, numbers: Sequence[int]) -> list[NumberedRow]:
    if not numbers:
        return []
    with duckdb.connect() as connection:
        register(connection)
        rows = connection.execute(
            f"SELECT n, messages, input, expected FROM {numbered(location)} WHERE list_contains(?, n) ORDER BY n",
            [list(numbers)],
        ).fetchall()
    return [(int(n), to_text(messages), to_text(text), to_text(expected)) for n, messages, text, expected in rows]


def copy_rows(
    tables: Sequence[Table], sql: str, target: Path, limit: int, aliases: dict[str, str] | None = None
) -> int:
    columns = output_columns(tables, sql, aliases)
    examples = examples_query(sql, columns, limit + 1, held=True)
    kept = f", {SPLIT_COLUMN}" if holds_out(columns) else ""
    rows = f"SELECT messages, input, expected{kept} FROM ({examples}) ORDER BY ALL"
    with sandbox(tables, aliases, target.parent) as connection:
        connection.execute(
            f"COPY ({rows}) TO {quote_literal(str(target))} (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 100000)"
        )
    with duckdb.connect() as connection:
        found = connection.execute("SELECT count(*) FROM read_parquet(?)", [str(target)]).fetchone()
    return int(found[0]) if found else 0


def write_rows(target: Path, rows: Sequence[ExampleRow], splits: Sequence[str | None] | None = None) -> None:
    columns = {
        name: pa.array([row[index] for row in rows], type=pa.string()) for index, name in enumerate(EXAMPLE_COLUMNS)
    }
    if splits is not None:
        columns[SPLIT_COLUMN] = pa.array(list(splits), type=pa.string())
    with duckdb.connect() as connection:
        connection.register("stepped", pa.table(columns))
        connection.execute(
            f"COPY (SELECT * FROM stepped ORDER BY ALL) TO {quote_literal(str(target))} "
            "(FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 100000)"
        )


def write_parquet(connection: duckdb.DuckDBPyConnection, select_sql: str, target: Path) -> None:
    connection.execute(f"COPY ({select_sql}) TO {quote_literal(str(target))} (FORMAT parquet, COMPRESSION zstd)")


GOLDEN_ROW = "split = 'eval'"
TRAINING_ROW = "split IS DISTINCT FROM 'eval'"


def normal(column: str) -> str:
    return f"lower(regexp_replace(trim({column}), '\\s+', ' ', 'g'))"


FEEDBACK_CHANGES = (
    f"CREATE TABLE changes AS SELECT f.* FROM feedback_rows f WHERE (f.{GOLDEN_ROW} AND EXISTS "
    f"(SELECT 1 FROM dataset d WHERE {normal('d.input')} = {normal('f.input')})) OR (f.{TRAINING_ROW} AND NOT ("
    "EXISTS (SELECT 1 FROM dataset d WHERE trim(d.input) = f.input AND d.expected = f.expected) AND NOT EXISTS "
    "(SELECT 1 FROM dataset d WHERE trim(d.input) = f.input AND d.expected IS DISTINCT FROM f.expected)))"
)
FEEDBACK_MERGED = (
    "SELECT * FROM (SELECT * FROM dataset WHERE input IS NULL OR ("
    f"trim(input) NOT IN (SELECT input FROM changes WHERE {TRAINING_ROW}) AND "
    f"{normal('input')} NOT IN (SELECT {normal('input')} FROM changes WHERE {GOLDEN_ROW})) "
    f"UNION ALL BY NAME SELECT * FROM changes WHERE {TRAINING_ROW}) ORDER BY ALL"
)


FeedbackTuple = tuple[str, str, str, str | None]


@dataclass(frozen=True)
class FeedbackChanges:
    changed: int
    added: int


def counted(connection: duckdb.DuckDBPyConnection, where: str) -> int:
    found = connection.execute(f"SELECT count(*) FROM changes WHERE {where}").fetchone()
    return int(found[0]) if found else 0


def feedback_changes(
    connection: duckdb.DuckDBPyConnection, parquet: str, rows: Sequence[FeedbackTuple]
) -> FeedbackChanges:
    connection.execute(f"CREATE VIEW dataset AS SELECT * FROM read_parquet({quote_literal(parquet)})")
    connection.execute("CREATE TABLE feedback_rows (messages VARCHAR, input VARCHAR, expected VARCHAR, split VARCHAR)")
    connection.executemany("INSERT INTO feedback_rows VALUES (?, ?, ?, ?)", list(rows))
    connection.execute(FEEDBACK_CHANGES)
    return FeedbackChanges(changed=counted(connection, "true"), added=counted(connection, TRAINING_ROW))


def count_feedback_changes(location: str, rows: Sequence[FeedbackTuple]) -> int:
    with duckdb.connect() as connection:
        register(connection)
        return feedback_changes(connection, location, rows).added


def merge_rows(target: Path, rows: Sequence[FeedbackTuple]) -> FeedbackChanges:
    merged = target.with_name(f"merged-{target.name}")
    with duckdb.connect() as connection:
        found = feedback_changes(connection, str(target), rows)
        if found.changed:
            connection.execute(
                f"COPY ({FEEDBACK_MERGED}) TO {quote_literal(str(merged))} "
                "(FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 100000)"
            )
    if found.changed:
        merged.replace(target)
    return found
