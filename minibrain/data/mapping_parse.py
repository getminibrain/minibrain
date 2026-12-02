import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import duckdb

from minibrain.data.cleanup import CHOICES, CLEANUP_KEYS, STEP_BUILDERS
from minibrain.data.mapping import (
    ASSISTANT_ROLE,
    AT_LEAST,
    AT_MOST,
    CONTAINS,
    EMPTY,
    FILLED,
    INPUT,
    IS,
    IS_NOT,
    LABEL,
    MESSAGES,
    OUTPUT_NAMES,
    SPLIT,
    USER_ROLE,
    ColumnMap,
    Condition,
    Turns,
    answer_sql,
    answered_sql,
    mapping_sql,
)
from minibrain.data.sources import SourceError
from minibrain.data.splits import HELD_OUT

Node = dict[str, Any]
LOCATIONS = frozenset({"query_location", "query_location_length", "qualified_name"})
TEXT_TYPES = frozenset({"VARCHAR", "TEXT", "STRING"})
NULL_KIND = "NULL_LITERAL"
COMPARED = {
    "COMPARE_EQUAL": IS,
    "COMPARE_NOTEQUAL": IS_NOT,
    "COMPARE_GREATERTHANOREQUALTO": AT_LEAST,
    "COMPARE_LESSTHANOREQUALTO": AT_MOST,
}
BLANK = {"COMPARE_EQUAL": EMPTY, "COMPARE_NOTEQUAL": FILLED}
BASE = "base"

UNREADABLE = "the SQL has an error, so it cannot be shown as columns"
COMPUTED_INPUT = "the input is computed from more than columns"
COMPUTED_ANSWER = "the answer is computed from more than columns"
COMPLEX_FILTER = "a filter is more than a column compared with a value"
NO_OUTPUT = "it returns no input and label columns, and no messages column"
GROUPED = "it groups rows in a way other than turns into conversations"
DOES_MORE = "it does more than picked columns, filters and held-out rows can show"


class Unmappable(Exception):
    pass


@dataclass(frozen=True)
class Parsed:
    mapping: ColumnMap | None
    tables: tuple[str, ...] = ()
    reason: str | None = None


def serialized(sql: str) -> Node | None:
    with duckdb.connect(config={"enable_external_access": False}) as connection:
        found = connection.execute("SELECT json_serialize_sql(?)", [sql.strip().rstrip(";")]).fetchone()
    parsed = json.loads(found[0]) if found else {}
    statements = parsed.get("statements") or []
    return None if parsed.get("error") or len(statements) != 1 else statements[0]["node"]


def arguments(node: Node) -> list[Node]:
    return [item["expression"] for item in node.get("arguments") or []]


def is_function(node: Any, name: str) -> bool:
    return isinstance(node, dict) and node.get("class") == "FUNCTION" and node.get("function_name") == name


def is_column(node: Any) -> bool:
    return isinstance(node, dict) and node.get("class") == "COLUMN_REF" and len(node.get("column_names") or []) == 1


def text_cast(node: Node) -> bool:
    kind = node.get("type_expr") or {}
    return (
        not node.get("try_cast") and str(kind.get("type_name", "")).upper() in TEXT_TYPES and not kind.get("children")
    )


def aliased(node: Node, alias: Any) -> Node:
    return node | {"alias": alias or ""}


def simplified(node: Node) -> Node:
    kind = node.get("class")
    if kind == "COLUMN_REF":
        return node | {"column_names": [str(name).lower() for name in node.get("column_names") or []]}
    if node.get("type") == "BASE_TABLE":
        return node | {"table_name": str(node.get("table_name", "")).lower()}
    if kind == "FUNCTION":
        node = node | {"function_name": str(node.get("function_name", "")).lower()}
        found = arguments(node)
        if node["function_name"] == "to_json" and len(found) == 1 and is_column(found[0]):
            return aliased(found[0], node.get("alias"))
    if kind == "CAST" and text_cast(node):
        child = node.get("child") or {}
        if is_column(child) or is_function(child, "to_json"):
            return aliased(child, node.get("alias"))
    if kind == "CONSTANT" and node.get("literal", {}).get("kind") != NULL_KIND:
        return node | {"literal": {"kind": "VALUE", "text": node["literal"].get("text")}}
    return node


def normal(node: Any) -> Any:
    if isinstance(node, list):
        return [normal(item) for item in node]
    if not isinstance(node, dict):
        return node
    return simplified({key: normal(value) for key, value in node.items() if key not in LOCATIONS})


def normal_sql(sql: str) -> Node | None:
    found = serialized(sql)
    return normal(found) if found is not None else None


def column_of(node: Any) -> str | None:
    return str(node["column_names"][0]) if is_column(node) else None


def constant_of(node: Any) -> str | None:
    if not isinstance(node, dict) or node.get("class") != "CONSTANT":
        return None
    literal = node.get("literal") or {}
    return None if literal.get("kind") == NULL_KIND else str(literal.get("text", ""))


def is_null(node: Any) -> bool:
    return (
        isinstance(node, dict) and node.get("class") == "CONSTANT" and node.get("literal", {}).get("kind") == NULL_KIND
    )


def conjuncts(node: Any) -> list[Node]:
    if not node:
        return []
    if node.get("class") == "CONJUNCTION" and node.get("type") == "CONJUNCTION_AND":
        return [part for child in node.get("children") or [] for part in conjuncts(child)]
    return [node]


class Columns:
    def __init__(self, names: Sequence[str]) -> None:
        self.names = {name.lower(): name for name in names}

    def real(self, lowered: str | None) -> str:
        if lowered is None or lowered not in self.names:
            raise Unmappable(f"it reads a column the sources do not have: {lowered}")
        return self.names[lowered]


def blank_condition(node: Node, columns: Columns) -> Condition | None:
    left, right = node.get("left"), node.get("right")
    coalesced = isinstance(left, dict) and left.get("type") == "OPERATOR_COALESCE"
    if node.get("type") not in BLANK or not coalesced or constant_of(right) != "":
        return None
    found = left.get("children") or [] if isinstance(left, dict) else []
    if len(found) != 2 or constant_of(found[1]) != "" or not is_function(found[0], "trim"):
        return None
    inner = arguments(found[0])
    if len(inner) != 1 or not is_column(inner[0]):
        return None
    return Condition(columns.real(column_of(inner[0])), BLANK[str(node["type"])])


def contains_condition(node: Node, columns: Columns) -> Condition | None:
    found = arguments(node)
    if len(found) != 2 or not is_function(found[0], "lower") or constant_of(found[1]) is None:
        return None
    inner = arguments(found[0])
    if len(inner) != 1 or not is_column(inner[0]):
        return None
    return Condition(columns.real(column_of(inner[0])), CONTAINS, constant_of(found[1]) or "")


def read_condition(node: Node, columns: Columns) -> Condition:
    if is_function(node, "contains"):
        found = contains_condition(node, columns)
    elif node.get("class") == "COMPARISON":
        found = blank_condition(node, columns)
        value = constant_of(node.get("right"))
        if found is None and node.get("type") in COMPARED and is_column(node.get("left")) and value is not None:
            found = Condition(columns.real(column_of(node.get("left"))), COMPARED[str(node["type"])], value)
    else:
        found = None
    if found is None:
        raise Unmappable(COMPLEX_FILTER)
    return found


def select_all_tables(node: Node) -> list[str]:
    if node.get("type") == "SET_OPERATION_NODE":
        if node.get("setop_type") != "UNION_BY_NAME" or not node.get("setop_all") or node.get("modifiers"):
            raise Unmappable("it combines rows in a way other than UNION ALL BY NAME of whole sources")
        return [table for child in node.get("children") or [] for table in select_all_tables(child)]
    if node.get("type") != "SELECT_NODE":
        raise Unmappable("it reads from a subquery, not straight from sources")
    star = node.get("select_list") or []
    plain = len(star) == 1 and star[0].get("class") == "STAR" and not star[0].get("exclude_list")
    source = node.get("from_table") or {}
    if not plain or source.get("type") != "BASE_TABLE" or node.get("where_clause"):
        raise Unmappable("it reads from a subquery, not straight from sources")
    return [str(source["table_name"])]


def from_tables(node: Node) -> list[str]:
    kind = node.get("type")
    if kind == "BASE_TABLE":
        if node.get("schema_name") or node.get("catalog_name") or node.get("sample"):
            raise Unmappable("it reads a source in a way columns cannot show")
        return [str(node["table_name"])]
    if kind == "JOIN":
        raise Unmappable("it joins tables")
    if kind == "SUBQUERY":
        return select_all_tables(node["subquery"]["node"])
    raise Unmappable("it reads from a subquery or a function, not straight from sources")


def refuse_extras(node: Node) -> None:
    if node.get("type") != "SELECT_NODE":
        raise Unmappable("it combines the rows of several queries")
    if node.get("modifiers"):
        raise Unmappable("it sorts, limits or removes repeated rows")
    if node.get("sample") or (node.get("from_table") or {}).get("sample"):
        raise Unmappable("it samples rows")
    if node.get("having") or node.get("qualify"):
        raise Unmappable("it filters with HAVING or QUALIFY")


def output_items(select_list: Sequence[Node]) -> tuple[dict[str, Node], list[str]]:
    named: dict[str, Node] = {}
    extra: list[str] = []
    for item in select_list:
        if item.get("class") == "STAR":
            raise Unmappable("it selects every column with *")
        column = column_of(item)
        name = str(item.get("alias") or column or "")
        if name in OUTPUT_NAMES:
            named[name] = item
        elif column is not None and name.lower() == column:
            extra.append(column)
        else:
            raise Unmappable(f"it computes the column {name or 'without a name'}")
    return named, extra


def line_break(node: Node) -> bool:
    found = arguments(node)
    return (is_function(node, "chr") and len(found) == 1 and constant_of(found[0]) == "10") or constant_of(node) == "\n"


def blank_line(node: Node) -> bool:
    found = arguments(node)
    return is_function(node, "||") and len(found) == 2 and all(line_break(part) for part in found)


def column_refs(node: Any) -> list[str]:
    if isinstance(node, list):
        return [name for item in node for name in column_refs(item)]
    if not isinstance(node, dict) or node.get("class") == "LAMBDA":
        return []
    own = [str(column_of(node))] if is_column(node) else []
    return own + [name for value in node.values() for name in column_refs(value)]


def read_inputs(node: Node, columns: Columns) -> tuple[str, ...]:
    if is_column(node):
        return (columns.real(column_of(node)),)
    found = arguments(node) if is_function(node, "concat_ws") else []
    if len(found) < 3 or not line_break(found[0]) or not all(is_column(part) for part in found[1:]):
        raise Unmappable(COMPUTED_INPUT)
    return tuple(columns.real(column_of(part)) for part in found[1:])


def read_input(node: Node, columns: Columns) -> tuple[tuple[str, ...], tuple[str, ...]]:
    found = arguments(node) if is_function(node, "concat_ws") else []
    if len(found) != 3 or not blank_line(found[0]) or not is_function(found[2], "nullif"):
        return read_inputs(node, columns), ()
    context = tuple(columns.real(name) for name in dict.fromkeys(column_refs(found[2])))
    if not context:
        raise Unmappable(COMPUTED_INPUT)
    return read_inputs(found[1], columns), context


def read_answer(node: Node, columns: Columns) -> tuple[str, ...]:
    if is_column(node):
        return (columns.real(column_of(node)),)
    packed = arguments(node) if is_function(node, "to_json") else []
    fields = node_arguments(packed[0]) if len(packed) == 1 and is_function(packed[0], "struct_pack") else []
    found = tuple(
        columns.real(column_of(expression)) for name, expression in fields if column_of(expression) == name.lower()
    )
    if len(found) < 2 or len(found) != len(fields):
        raise Unmappable(COMPUTED_ANSWER)
    return found


def node_arguments(node: Node) -> list[tuple[str, Node]]:
    return [(str(item.get("name") or ""), item["expression"]) for item in node.get("arguments") or []]


def read_split(node: Node | None, columns: Columns) -> tuple[Condition, ...]:
    if node is None:
        return ()
    checks = node.get("case_checks") or []
    if node.get("class") != "CASE" or len(checks) != 1 or not is_null(node.get("else_expr")):
        raise Unmappable("the split column is more than rows held out where a filter matches")
    if constant_of(checks[0].get("then_expr")) != HELD_OUT:
        raise Unmappable(f"the split column marks held-out rows with a value other than {HELD_OUT}")
    return tuple(read_condition(part, columns) for part in conjuncts(checks[0].get("when_expr")))


def where_clause(sql: str) -> list[Node]:
    found = normal_sql(f"SELECT 1 WHERE {sql}")
    return conjuncts(found.get("where_clause")) if found else []


def skipped(mapping: ColumnMap, found: list[Node]) -> tuple[bool, list[Node]]:
    skip = where_clause(answered_sql(mapping, answer_sql(mapping, frozenset())))
    if not skip or not all(part in found for part in skip):
        return False, found
    rest = list(found)
    for part in skip:
        rest.remove(part)
    return True, rest


def read_pair(named: dict[str, Node], found: list[Node], columns: Columns) -> ColumnMap:
    if INPUT not in named or LABEL not in named:
        raise Unmappable(NO_OUTPUT)
    inputs, context = read_input(named[INPUT], columns)
    mapping = ColumnMap(inputs=inputs, context=context, answers=read_answer(named[LABEL], columns))
    skip, rest = skipped(mapping, found)
    return replace(
        mapping,
        skip_empty=skip,
        filters=tuple(read_condition(part, columns) for part in rest),
        hold_out=read_split(named.get(SPLIT), columns),
    )


def read_chat(named: dict[str, Node], found: list[Node], columns: Columns) -> ColumnMap:
    column = column_of(named[MESSAGES])
    if column is None:
        raise Unmappable("the messages column is computed")
    return ColumnMap(
        messages=columns.real(column),
        filters=tuple(read_condition(part, columns) for part in found),
        hold_out=read_split(named.get(SPLIT), columns),
    )


def role_values(node: Node, columns: Columns) -> tuple[str, str, str]:
    if is_column(node):
        return columns.real(column_of(node)), USER_ROLE, ASSISTANT_ROLE
    checks = node.get("case_checks") or [] if node.get("class") == "CASE" else []
    values: dict[str, str] = {}
    role = None
    for check in checks:
        when = check.get("when_expr") or {}
        target = constant_of(check.get("then_expr"))
        if when.get("type") != "COMPARE_EQUAL" or not is_column(when.get("left")) or target is None:
            raise Unmappable("the role is computed from more than one column")
        role = columns.real(column_of(when.get("left")))
        values[target] = constant_of(when.get("right")) or ""
    if role is None or set(values) != {USER_ROLE, ASSISTANT_ROLE} or not is_null(node.get("else_expr")):
        raise Unmappable("the role is computed from more than one column")
    return role, values[USER_ROLE], values[ASSISTANT_ROLE]


def read_turns(node: Node, named: dict[str, Node], found: list[Node], columns: Columns) -> ColumnMap:
    groups = node.get("group_expressions") or []
    item = named.get(MESSAGES)
    packed = arguments(item) if item is not None and is_function(item, "list") else []
    orders = ((item or {}).get("order_bys") or {}).get("orders") or []
    fields = dict(node_arguments(packed[0])) if len(packed) == 1 and is_function(packed[0], "struct_pack") else {}
    if len(groups) != 1 or set(named) != {MESSAGES} or set(fields) != {"role", "content"} or len(orders) != 1:
        raise Unmappable(GROUPED)
    role, user, assistant = role_values(fields["role"], columns)
    turns = Turns(
        conversation=columns.real(column_of(groups[0])),
        role=role,
        content=columns.real(column_of(fields["content"])),
        order=columns.real(column_of(orders[0].get("expression"))),
        user=user,
        assistant=assistant,
    )
    return ColumnMap(turns=turns, filters=tuple(read_condition(part, columns) for part in found))


def step_values(key: str, node: Node) -> list[str]:
    if key in CHOICES:
        return list(CHOICES[key])
    return list(dict.fromkeys(value for value in numbers_in(node) if value.isdecimal()))


def numbers_in(node: Any) -> list[str]:
    if isinstance(node, list):
        return [value for item in node for value in numbers_in(item)]
    if not isinstance(node, dict):
        return []
    own = [constant_of(node)] if node.get("class") == "CONSTANT" and constant_of(node) else []
    return [value for value in own if value] + [value for item in node.values() for value in numbers_in(item)]


def matched_step(node: Node, previous: str, remaining: Sequence[str]) -> tuple[str, str]:
    for key in remaining:
        for value in step_values(key, node):
            if normal_sql(STEP_BUILDERS[key](value)(previous)) == node:
                return key, value
    raise Unmappable("it uses a WITH clause other than the clean-up steps")


def unwrapped(node: Node) -> tuple[Node, dict[str, str]]:
    ctes = (node.get("cte_map") or {}).get("map") or []
    if not ctes:
        return node, {}
    names = [str(item["key"]) for item in ctes]
    expected = [BASE, *(f"step_{index}" for index in range(1, len(names)))]
    outer = node | {"cte_map": {"map": []}}
    if names != expected or len(names) < 2 or outer != normal_sql(f"SELECT * FROM {names[-1]}"):
        raise Unmappable("it uses a WITH clause other than the clean-up steps")
    cleanup: dict[str, str] = {}
    remaining: list[str] = list(CLEANUP_KEYS)
    for index, item in enumerate(ctes[1:]):
        key, value = matched_step(item["value"]["query_node"], names[index], remaining)
        cleanup[key] = value
        remaining = remaining[remaining.index(key) + 1 :]
    return ctes[0]["value"]["query_node"], cleanup


def table_columns(tables: Sequence[str], known: Mapping[str, Sequence[str]]) -> Columns:
    names: list[str] = []
    for table in tables:
        if table not in known:
            raise Unmappable(f"it reads {table}, which is not a source")
        names += known[table]
    return Columns(names)


def read_statement(node: Node, known: Mapping[str, Sequence[str]]) -> tuple[ColumnMap, list[str], list[str]]:
    base, cleanup = unwrapped(node)
    refuse_extras(base)
    tables = from_tables(base.get("from_table") or {})
    columns = table_columns(tables, known)
    listed = base.get("select_list") or []
    if base.get("group_expressions") and [item.get("alias") for item in listed] != [MESSAGES]:
        raise Unmappable(GROUPED)
    named, extra = output_items(listed)
    found = conjuncts(base.get("where_clause"))
    if base.get("group_expressions"):
        mapping = read_turns(base, named, found, columns)
    elif MESSAGES in named:
        mapping = read_chat(named, found, columns)
    else:
        mapping = read_pair(named, found, columns)
    return replace(mapping, cleanup=cleanup), tables, [columns.real(column) for column in extra]


def parse_mapping(sql: str, known: Mapping[str, Sequence[str]], aliases: Mapping[str, str] | None = None) -> Parsed:
    found = serialized(sql)
    if found is None:
        return Parsed(None, reason=UNREADABLE)
    named = {table.lower(): columns for table, columns in known.items()}
    for alias, table in (aliases or {}).items():
        if table.lower() in named:
            named.setdefault(alias.lower(), named[table.lower()])
    original = normal(found)
    try:
        mapping, tables, extra = read_statement(original, named)
        if normal_sql(mapping_sql(mapping, tables, keep=extra)) != original:
            raise Unmappable(DOES_MORE)
    except (Unmappable, SourceError) as error:
        return Parsed(None, reason=str(error))
    resolved = {alias.lower(): table for alias, table in (aliases or {}).items()}
    return Parsed(mapping, tuple(resolved.get(table, table) for table in tables))
