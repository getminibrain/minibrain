from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from minibrain.sql.statements import StatementRefused, code_tokens

SCHEMA_CHARACTERS = 6000
NAME_CHARACTERS = 1200
TABLE_COLUMNS = 40
SCHEMA_PLACEHOLDER = "{database}"
DIALECT_PLACEHOLDER = "{dialect}"
APPENDED = "Tables ({dialect}):\n{database}"


@dataclass(frozen=True)
class TableSchema:
    name: str
    columns: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class RenderedSchema:
    text: str
    tables: int
    shown: int


def short_name(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower()


def mentioned(queries: Iterable[str]) -> set[str]:
    found: set[str] = set()
    for sql in queries:
        try:
            words = code_tokens(sql)
        except StatementRefused:
            continue
        found |= {token.lowered for token in words if token.kind == "word"}
        found |= {token.text[1:-1].lower() for token in words if token.kind == "quoted" and token.text[0] in '"`'}
    return found


def table_line(table: TableSchema) -> str:
    shown = [f"{name} {kind}".strip() for name, kind in table.columns[:TABLE_COLUMNS]]
    more = len(table.columns) - TABLE_COLUMNS
    if more > 0:
        shown.append(f"… {more} more columns")
    return f"{table.name}({', '.join(shown)})"


def ordered_tables(tables: Sequence[TableSchema], names: set[str]) -> list[TableSchema]:
    used = [table for table in tables if short_name(table.name) in names or table.name.lower() in names]
    return used + [table for table in tables if table not in used]


def rest_line(rest: Sequence[TableSchema]) -> str:
    names: list[str] = []
    length = 0
    for table in rest:
        length += len(table.name) + 2
        if length > NAME_CHARACTERS:
            break
        names.append(table.name)
    left = len(rest) - len(names)
    tail = f" and {left:,} more" if left else ""
    listed = f": {', '.join(names)}{tail}" if names else ""
    return f"… {len(rest):,} more tables, columns not shown{listed}"


def rendered_schema(tables: Sequence[TableSchema], queries: Iterable[str] = ()) -> RenderedSchema:
    lines: list[str] = []
    length = 0
    ordered = ordered_tables(tables, mentioned(queries))
    for index, table in enumerate(ordered):
        line = table_line(table)
        if lines and length + len(line) > SCHEMA_CHARACTERS:
            lines.append(rest_line(ordered[index:]))
            return RenderedSchema("\n".join(lines), len(tables), index)
        lines.append(line)
        length += len(line) + 1
    return RenderedSchema("\n".join(lines), len(tables), len(tables))


def placeholders(database: dict[str, Any] | None) -> dict[str, str]:
    if not database:
        return {}
    return {
        SCHEMA_PLACEHOLDER: str(database.get("schema") or "(no tables found)"),
        DIALECT_PLACEHOLDER: str(database.get("dialect") or "SQL"),
    }


def with_schema(template: str, database: dict[str, Any] | None) -> str:
    if not database or SCHEMA_PLACEHOLDER in template:
        return template
    return f"{template.rstrip()}\n\n{APPENDED}"
