import difflib
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from minibrain.data.mapping import PLACEHOLDER, ColumnMap, Condition, columns_in
from minibrain.data.sources import SourceError, Table, columns_of, quote_identifier, reserved_words, serialized_sql
from minibrain.wording import listed

Shape = dict[str, list[list[str]]]
Usage = dict[str, str | None]

INPUT = "input"
CONTEXT = "context"
ANSWER = "answer"
LABEL = "label"
MESSAGES = "messages"
TURNS = "turns"
FILTER = "filter"
HELD_OUT = "held_out"
ADDED = "added"
REMOVED = "removed"
RETYPED = "retyped"

ALIAS_ROLES = {"input": INPUT, "label": LABEL, "messages": MESSAGES, "split": HELD_OUT}
SUBJECTS = {
    INPUT: "the input",
    CONTEXT: "the context",
    ANSWER: "the answer",
    LABEL: "the label",
    MESSAGES: "the chat turns",
    TURNS: "the turns",
    FILTER: "a filter",
    HELD_OUT: "the held-out rule",
}
PLACES = {
    INPUT: "as the input",
    CONTEXT: "as context",
    ANSWER: "as the answer",
    LABEL: "as the label",
    MESSAGES: "as the chat turns",
    TURNS: "in the turns",
    FILTER: "in the filter",
    HELD_OUT: "in the held-out rule",
}
AFFECTED = {INPUT: "inputs", CONTEXT: "inputs", ANSWER: "labels", LABEL: "labels"}
SYNONYMS = (
    frozenset(
        {"text", "body", "content", "message", "description", "question", "prompt", "input", "query", "comment"}
        | {"review", "document", "passage", "subject", "title", "summary", "details", "ticket"}
    ),
    frozenset({"label", "category", "intent", "class", "target", "topic", "tag", "type", "kind", "sentiment"}),
    frozenset({"answer", "response", "output", "completion", "reply", "expected", "solution", "result"}),
)
WORD = re.compile(r"[a-z0-9]+")
NAME_RATIO = 0.6
VALUE_SHARE = 0.5
WHOLE = re.compile(r"^U?(TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT)$|^INT\d*$")
DECIMAL = re.compile(r"^(FLOAT|DOUBLE|REAL|DECIMAL|NUMERIC)")
NESTED = re.compile(r"^(STRUCT|MAP|UNION)")
PLAIN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
TRAILING_REVERSED = re.compile(rb'"(?:[^"]|"")*"|[A-Za-z0-9_$]*[A-Za-z_]')
NO_LOCATION = 2**63


@dataclass(frozen=True)
class ColumnChange:
    table: str
    column: str
    change: str
    before: str | None
    after: str | None
    used: bool = False
    role: str | None = None


@dataclass(frozen=True)
class Swap:
    table: str
    column: str
    replacement: str
    role: str | None

    @property
    def question(self) -> str:
        return f"Use {self.replacement} {place(self.role)}?"

    @property
    def instruction(self) -> str:
        return f"Use {self.replacement} {place(self.role)}, or put {self.column} back in {self.table}."


@dataclass(frozen=True)
class SchemaChange:
    since: int | None
    changes: tuple[ColumnChange, ...]
    swaps: tuple[Swap, ...]
    title: str
    message: str
    refusal: str
    tone: str

    @property
    def missing(self) -> tuple[ColumnChange, ...]:
        return tuple(change for change in self.changes if change.change == REMOVED and change.used)

    @property
    def blocking(self) -> bool:
        return bool(self.missing)


ValueShare = Callable[[ColumnChange, ColumnChange], float]


def type_word(kind: str | None) -> str:
    name = (kind or "").strip().upper()
    if name.endswith("]"):
        return "lists"
    if name == "JSON" or NESTED.match(name):
        return "JSON"
    if name in ("BOOLEAN", "BOOL"):
        return "yes or no"
    if WHOLE.match(name):
        return "whole numbers"
    if DECIMAL.match(name):
        return "numbers"
    if name == "DATE":
        return "dates"
    if name.startswith("TIMESTAMP") or name == "DATETIME":
        return "dates and times"
    if name.startswith("TIME"):
        return "times"
    if name == "INTERVAL":
        return "durations"
    if name == "UUID":
        return "IDs"
    if name == "BLOB":
        return "binary"
    if name.startswith("VARCHAR") or name in ("TEXT", "STRING"):
        return "text"
    return (kind or "").lower()


def shape_of(tables: Sequence[Table]) -> Shape:
    return {table.name: [[column.name, column.type] for column in columns_of(table)] for table in tables}


def parsed(sql: str) -> list[Any] | None:
    try:
        tree = serialized_sql(sql)
    except SourceError:
        return None
    statements = tree.get("statements")
    return None if tree.get("error") or not isinstance(statements, list) else statements


def nodes(node: Any, kind: str, key: str = "class") -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        if node.get(key) == kind:
            yield node
        for value in node.values():
            yield from nodes(value, kind, key)
    elif isinstance(node, list):
        for value in node:
            yield from nodes(value, kind, key)


def column_refs(node: Any) -> Iterator[dict[str, Any]]:
    return nodes(node, "COLUMN_REF")


def ref_name(ref: dict[str, Any]) -> str | None:
    names = ref.get("column_names") or []
    return str(names[-1]) if names else None


def sql_usage(sql: str) -> Usage:
    statements = parsed(sql) if sql.strip() else None
    if statements is None:
        return {}
    found: Usage = {}
    for ref in column_refs(statements):
        name = ref_name(ref)
        if name is not None:
            found.setdefault(name.lower(), None)
    for select in nodes(statements, "SELECT_NODE", "type"):
        for item in select.get("select_list") or []:
            role = ALIAS_ROLES.get(str(item.get("alias") or "").lower())
            for ref in column_refs(item) if role is not None else ():
                name = ref_name(ref)
                if name is not None and found.get(name.lower()) is None:
                    found[name.lower()] = role
    return found


def mapping_usage(mapping: ColumnMap) -> Usage:
    found: Usage = {}

    def note(columns: Sequence[str], role: str) -> None:
        for column in columns:
            if column:
                found.setdefault(column.lower(), role)

    note([mapping.messages or ""], MESSAGES)
    turns = mapping.turns
    note([turns.conversation, turns.role, turns.content, turns.order] if turns else [], TURNS)
    note(columns_in(mapping.user or ""), INPUT)
    note(columns_in(mapping.assistant or ""), ANSWER)
    note(mapping.inputs, INPUT)
    note(mapping.context, CONTEXT)
    note(mapping.answers, ANSWER)
    note([item.column for item in mapping.filters], FILTER)
    note([item.column for item in mapping.hold_out], HELD_OUT)
    return found


def usage_of(sql: str | None, mapping: ColumnMap | None) -> Usage:
    found = sql_usage(sql or "")
    return found | mapping_usage(mapping) if mapping is not None else found


def matching(shape: Mapping[str, Sequence[Sequence[str]]], table: str) -> Sequence[Sequence[str]] | None:
    return next((columns for name, columns in shape.items() if name.lower() == table.lower()), None)


def table_changes(
    table: str, before: Sequence[Sequence[str]], after: Sequence[Sequence[str]], usage: Usage
) -> list[ColumnChange]:
    old = {str(name).lower(): (str(name), str(kind)) for name, kind in before}
    new = {str(name).lower(): (str(name), str(kind)) for name, kind in after}
    found: list[ColumnChange] = []
    for key, (name, kind) in old.items():
        if key not in new:
            found.append(ColumnChange(table, name, REMOVED, kind, None, key in usage, usage.get(key)))
        elif kind.upper() != new[key][1].upper():
            found.append(ColumnChange(table, new[key][0], RETYPED, kind, new[key][1], key in usage, usage.get(key)))
    for key, (name, kind) in new.items():
        if key not in old:
            found.append(ColumnChange(table, name, ADDED, None, kind, key in usage, usage.get(key)))
    return found


def column_changes(before: Mapping[str, Any], after: Mapping[str, Any], usage: Usage) -> list[ColumnChange]:
    found: list[ColumnChange] = []
    for table, columns in after.items():
        earlier = matching(before, table)
        if earlier is not None:
            found += table_changes(table, earlier, columns, usage)
    return found


def similar_names(left: str, right: str) -> bool:
    first, second = left.lower(), right.lower()
    if first in second or second in first:
        return True
    if difflib.SequenceMatcher(None, first, second).ratio() >= NAME_RATIO:
        return True
    words, others = set(WORD.findall(first)), set(WORD.findall(second))
    return any(words & group and others & group for group in SYNONYMS)


def likely(gone: ColumnChange, added: Sequence[ColumnChange], values: ValueShare | None) -> ColumnChange | None:
    named = [change for change in added if similar_names(gone.column, change.column)]
    if len(named) == 1:
        return named[0]
    pool = named or list(added)
    if values is None or not pool:
        return None
    shares = [(values(gone, change), change) for change in pool]
    share, best = max(shares, key=lambda pair: pair[0])
    return best if share >= VALUE_SHARE else None


def swaps_of(changes: Sequence[ColumnChange], values: ValueShare | None) -> list[Swap]:
    missing = [change for change in changes if change.change == REMOVED and change.used]
    taken: set[str] = set()
    found: list[Swap] = []
    for gone in missing:
        added = [
            change
            for change in changes
            if change.change == ADDED
            and change.table == gone.table
            and not change.used
            and change.column.lower() not in taken
            and type_word(change.after) == type_word(gone.before)
        ]
        alone = len(added) == 1 and sum(change.table == gone.table for change in missing) == 1
        pick = added[0] if alone else likely(gone, added, values)
        if pick is not None:
            taken.add(pick.column.lower())
            found.append(Swap(gone.table, gone.column, pick.column, gone.role))
    return found


def place(role: str | None) -> str:
    return PLACES.get(role or "", "in its place")


def subject(role: str | None) -> str:
    return SUBJECTS.get(role or "", "the query")


def table_summary(changes: Sequence[ColumnChange]) -> str | None:
    gone = [change.column for change in changes if change.change == REMOVED]
    new = [change.column for change in changes if change.change == ADDED]
    parts = [
        f"{listed(names)} {'is' if len(names) == 1 else 'are'} {state}"
        for names, state in ((gone, "gone"), (new, "new"))
        if names
    ]
    return " and ".join(parts) or None


def summaries(changes: Sequence[ColumnChange], tables: int) -> list[str]:
    found: list[str] = []
    for table in dict.fromkeys(change.table for change in changes):
        text = table_summary([change for change in changes if change.table == table])
        if text is not None:
            found.append(f"{text}." if tables == 1 else f"In {table}, {text}.")
    return found


def fix_of(change: ColumnChange, columns_mode: bool) -> str:
    how = "pick another column for it" if columns_mode else "change the query to read another column"
    who = subject(change.role)
    return f"{who[0].upper()}{who[1:]} reads {change.column}: {how}, or put {change.column} back in {change.table}."


def type_warnings(changes: Sequence[ColumnChange]) -> list[str]:
    return [
        f"{change.column} was {type_word(change.before)}, now {type_word(change.after)}: "
        f"{AFFECTED.get(change.role or '', 'rows')} may not match earlier versions."
        for change in changes
        if change.change == RETYPED and change.used and type_word(change.before) != type_word(change.after)
    ]


def compared(
    since: int | None,
    before: Mapping[str, Any] | None,
    after: Shape,
    usage: Usage,
    columns_mode: bool = False,
    values: ValueShare | None = None,
) -> SchemaChange | None:
    if not before:
        return None
    changes = column_changes(before, after, usage)
    told = summaries(changes, len(after))
    warnings = type_warnings(changes)
    if not told and not warnings:
        return None
    swaps = swaps_of(changes, values)
    swapped = {(swap.table, swap.column): swap for swap in swaps}
    missing = [change for change in changes if change.change == REMOVED and change.used]
    asks, fixes = [], []
    for change in missing:
        swap = swapped.get((change.table, change.column))
        asks.append(swap.question if swap else fix_of(change, columns_mode))
        fixes.append(swap.instruction if swap else fix_of(change, columns_mode))
    title = f"The {'source' if len(after) == 1 else 'sources'} changed" + (f" since v{since}" if since else "")
    tone = "destructive" if missing else "warning" if warnings else "info"
    return SchemaChange(
        since=since,
        changes=tuple(changes),
        swaps=tuple(swaps),
        title=title,
        message=" ".join([*told, *asks, *warnings]),
        refusal=f"{title}: " + " ".join([*told, *fixes]),
        tone=tone,
    )


def identifier(name: str) -> str:
    return name if PLAIN.fullmatch(name) and name.lower() not in reserved_words() else quote_identifier(name)


def unquoted(text: str) -> str:
    return text[1:-1].replace('""', '"') if text.startswith('"') else text


def trailing_name(text: bytes) -> tuple[int, str] | None:
    found = TRAILING_REVERSED.match(text[::-1])
    return None if found is None else (len(text) - found.end(), found.group()[::-1].decode())


def swapped_sql(sql: str, column: str, replacement: str) -> str:
    statements = parsed(sql)
    if statements is None:
        return sql
    raw = sql.encode()
    spans: set[tuple[int, int]] = set()
    for ref in column_refs(statements):
        start, length = ref.get("query_location"), ref.get("query_location_length")
        name = ref_name(ref)
        if name is None or name.lower() != column.lower() or not isinstance(start, int) or not length:
            continue
        if start >= NO_LOCATION or start + length > len(raw):
            continue
        found = trailing_name(raw[start : start + length])
        if found is not None and unquoted(found[1]).lower() == column.lower():
            spans.add((start + found[0], start + length))
    for begin, end in sorted(spans, reverse=True):
        raw = raw[:begin] + identifier(replacement).encode() + raw[end:]
    return raw.decode()


def swapped_map(mapping: ColumnMap, column: str, replacement: str) -> ColumnMap:
    def swap(name: str) -> str:
        return replacement if name.lower() == column.lower() else name

    def text(value: str | None) -> str | None:
        return PLACEHOLDER.sub(lambda found: "{" + swap(found.group(1)) + "}", value) if value else value

    def conditions(items: Sequence[Condition]) -> tuple[Condition, ...]:
        return tuple(replace(item, column=swap(item.column)) for item in items)

    turns = mapping.turns
    return replace(
        mapping,
        inputs=tuple(swap(name) for name in mapping.inputs),
        context=tuple(swap(name) for name in mapping.context),
        answers=tuple(swap(name) for name in mapping.answers),
        messages=swap(mapping.messages) if mapping.messages else mapping.messages,
        turns=replace(
            turns,
            conversation=swap(turns.conversation),
            role=swap(turns.role),
            content=swap(turns.content),
            order=swap(turns.order),
        )
        if turns
        else None,
        user=text(mapping.user),
        assistant=text(mapping.assistant),
        filters=conditions(mapping.filters),
        hold_out=conditions(mapping.hold_out),
    )
