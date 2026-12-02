import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from minibrain.data.cleanup import CLEANUP_KEYS, checked_cleanup, cleaned_sql
from minibrain.data.sources import SourceError, filled, quote_identifier, quote_literal, union_of
from minibrain.data.splits import HELD_OUT
from minibrain.tasks.sources import CLOSE, GAP, HEADER, LINE, OPEN

PLACEHOLDER = re.compile(r"\{([^{}\n]+)\}")
NESTED_TYPE = re.compile(r"^(STRUCT|MAP|UNION)\(|\[\d*\]$")
MESSAGES = "messages"
INPUT = "input"
LABEL = "label"
SPLIT = "split"
OUTPUT_NAMES = (INPUT, LABEL, MESSAGES, SPLIT)
USER_ROLE = "user"
ASSISTANT_ROLE = "assistant"
PAIR = "pair"
CHAT = "chat"
TURNS = "turns"
TITLE_FIELD = "title"
TEXT_FIELDS = ("text", "content", "page_content")

IS = "is"
IS_NOT = "is_not"
CONTAINS = "contains"
EMPTY = "empty"
FILLED = "filled"
AT_LEAST = "at_least"
AT_MOST = "at_most"
OPS = (IS, IS_NOT, CONTAINS, EMPTY, FILLED, AT_LEAST, AT_MOST)
VALUELESS = (EMPTY, FILLED)
COMPARISONS = {IS: "=", IS_NOT: "<>", AT_LEAST: ">=", AT_MOST: "<="}

Types = Mapping[str, str]


@dataclass(frozen=True)
class Condition:
    column: str
    op: str
    value: str = ""


@dataclass(frozen=True)
class Turns:
    conversation: str
    role: str
    content: str
    order: str
    user: str = USER_ROLE
    assistant: str = ASSISTANT_ROLE


@dataclass(frozen=True)
class ColumnMap:
    inputs: tuple[str, ...] = ()
    context: tuple[str, ...] = ()
    answers: tuple[str, ...] = ()
    messages: str | None = None
    turns: Turns | None = None
    user: str | None = None
    assistant: str | None = None
    filters: tuple[Condition, ...] = ()
    hold_out: tuple[Condition, ...] = ()
    skip_empty: bool = False
    cleanup: dict[str, str] = field(default_factory=dict)

    @property
    def kind(self) -> str:
        if self.messages:
            return CHAT
        return TURNS if self.turns else PAIR

    @property
    def templated(self) -> bool:
        return bool(self.user or self.assistant)


def pair_map(input_column: str, label_column: str, skip_empty: bool = False) -> ColumnMap:
    return ColumnMap(inputs=(input_column,), answers=(label_column,), skip_empty=skip_empty)


def chat_map(column: str = MESSAGES) -> ColumnMap:
    return ColumnMap(messages=column)


def columns_in(text: str) -> list[str]:
    return [match.group(1) for match in PLACEHOLDER.finditer(text)]


def single_column(text: str | None) -> str | None:
    found = PLACEHOLDER.fullmatch((text or "").strip())
    return found.group(1) if found else None


def condition_dict(condition: Condition) -> dict[str, str]:
    found = {"column": condition.column, "op": condition.op}
    return found | {"value": condition.value} if condition.op not in VALUELESS else found


def turns_dict(turns: Turns) -> dict[str, str]:
    return {
        "conversation": turns.conversation,
        "role": turns.role,
        "content": turns.content,
        "order": turns.order,
        "user": turns.user,
        "assistant": turns.assistant,
    }


def stored(mapping: ColumnMap) -> dict[str, Any]:
    found: dict[str, Any] = {
        "inputs": list(mapping.inputs),
        "context": list(mapping.context),
        "answers": list(mapping.answers),
        "messages": mapping.messages,
        "turns": turns_dict(mapping.turns) if mapping.turns else None,
        "user": mapping.user,
        "assistant": mapping.assistant,
        "filters": [condition_dict(item) for item in mapping.filters],
        "hold_out": [condition_dict(item) for item in mapping.hold_out],
        "skip_empty": mapping.skip_empty,
        "cleanup": dict(mapping.cleanup),
    }
    return {key: value for key, value in found.items() if value}


def text_list(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value else ()
    return tuple(str(item) for item in value or () if str(item))


def conditions(value: Any) -> tuple[Condition, ...]:
    return tuple(
        Condition(
            column=str(item.get("column") or ""), op=str(item.get("op") or ""), value=str(item.get("value") or "")
        )
        for item in value or ()
        if isinstance(item, dict)
    )


def read_turns(value: Any) -> Turns | None:
    if not isinstance(value, dict):
        return None
    return Turns(
        conversation=str(value.get("conversation") or ""),
        role=str(value.get("role") or ""),
        content=str(value.get("content") or ""),
        order=str(value.get("order") or ""),
        user=str(value.get("user") or USER_ROLE),
        assistant=str(value.get("assistant") or ASSISTANT_ROLE),
    )


def flag(value: Any) -> bool:
    return value is True or str(value).lower() == "true"


def read_map(saved: Mapping[str, Any] | None) -> ColumnMap | None:
    if not saved:
        return None
    nested = saved.get("cleanup") if isinstance(saved.get("cleanup"), dict) else {}
    cleanup = {key: str(value) for key, value in {**saved, **(nested or {})}.items() if key in CLEANUP_KEYS}
    return ColumnMap(
        inputs=text_list(saved.get("inputs") or saved.get("input_column")),
        context=text_list(saved.get("context")),
        answers=text_list(saved.get("answers") or saved.get("label_column")),
        messages=str(saved["messages"]) if saved.get("messages") else None,
        turns=read_turns(saved.get("turns")),
        user=str(saved["user"]) if saved.get("user") else None,
        assistant=str(saved["assistant"]) if saved.get("assistant") else None,
        filters=conditions(saved.get("filters")),
        hold_out=conditions(saved.get("hold_out")),
        skip_empty=flag(saved.get("skip_empty")),
        cleanup=cleanup,
    )


def plain_columns(mapping: ColumnMap | None) -> tuple[str | None, str | None]:
    if mapping is None or mapping.kind != PAIR:
        return None, None
    if mapping.templated:
        return single_column(mapping.user), single_column(mapping.assistant)
    single_input = mapping.inputs[0] if len(mapping.inputs) == 1 and not mapping.context else None
    return single_input, mapping.answers[0] if len(mapping.answers) == 1 else None


def legacy_template(mapping: ColumnMap | None) -> dict[str, str] | None:
    if mapping is None or mapping.filters or mapping.hold_out or mapping.turns is not None:
        return None
    if mapping.kind == CHAT:
        return {MESSAGES: mapping.messages or ""}
    if mapping.templated:
        return {"user": mapping.user or "", "assistant": mapping.assistant or ""}
    input_column, label_column = plain_columns(mapping)
    return {"input_column": input_column, "label_column": label_column} if input_column and label_column else None


def shown_as_columns(mapping: ColumnMap | None) -> bool:
    return mapping is not None and not mapping.templated


def condition_columns(mapping: ColumnMap) -> list[str]:
    return [item.column for item in (*mapping.filters, *mapping.hold_out)]


def role_columns(mapping: ColumnMap) -> list[str]:
    if mapping.kind == CHAT:
        return [mapping.messages or ""]
    if mapping.turns is not None:
        turns = mapping.turns
        return [turns.conversation, turns.role, turns.content, turns.order]
    if mapping.templated:
        return [*columns_in(mapping.user or ""), *columns_in(mapping.assistant or "")]
    return [*mapping.inputs, *mapping.context, *mapping.answers]


def mapped_columns(mapping: ColumnMap) -> list[str]:
    return list(dict.fromkeys([*role_columns(mapping), *condition_columns(mapping)]))


def missing_columns(mapping: ColumnMap, columns: Sequence[str]) -> list[str]:
    known = set(columns)
    return [name for name in mapped_columns(mapping) if name not in known]


def checked_condition(condition: Condition) -> Condition:
    if not condition.column:
        raise SourceError("each filter names a column")
    if condition.op not in OPS:
        raise SourceError(f"a filter's comparison is one of {', '.join(OPS)}")
    if condition.op in VALUELESS:
        return replace(condition, value="")
    if condition.value == "":
        raise SourceError(f"the filter on {condition.column} needs a value")
    return condition


def checked_turns(turns: Turns) -> Turns:
    named = [turns.conversation, turns.role, turns.content, turns.order]
    if not all(named):
        raise SourceError("turns name the conversation, role, text and order columns")
    if len(set(named)) != len(named):
        raise SourceError("the conversation, role, text and order columns are four different columns")
    if not turns.user or not turns.assistant or turns.user == turns.assistant:
        raise SourceError("turns name two different role values, one for the user and one for the assistant")
    return turns


def checked_pair(mapping: ColumnMap) -> ColumnMap:
    if mapping.templated:
        for slot, text in (("user", mapping.user), ("assistant", mapping.assistant)):
            if not text or not columns_in(text):
                raise SourceError(f"the {slot} message names at least one column, such as {{text}}")
        return replace(mapping, inputs=(), context=(), answers=())
    if not mapping.inputs or not mapping.answers:
        raise SourceError("a column mapping names the input column and the label column")
    used = [*mapping.inputs, *mapping.context, *mapping.answers]
    if len(set(used)) != len(used):
        raise SourceError("a column is the input, context or answer, never two of them")
    return mapping


def checked(mapping: ColumnMap) -> ColumnMap:
    filters = tuple(checked_condition(item) for item in mapping.filters)
    hold_out = tuple(checked_condition(item) for item in mapping.hold_out)
    found = replace(mapping, filters=filters, hold_out=hold_out)
    if found.messages is not None:
        if not found.messages.strip():
            raise SourceError("a chat mapping names the column that holds the messages")
        return ColumnMap(messages=found.messages.strip(), filters=filters, hold_out=hold_out)
    if found.turns is not None:
        if hold_out:
            raise SourceError("conversations made of turns cannot hold rows out by a filter yet")
        return ColumnMap(turns=checked_turns(found.turns), filters=filters)
    return replace(checked_pair(found), cleanup=checked_cleanup(found.cleanup))


def nested_of(types: Types) -> frozenset[str]:
    return frozenset(name for name, kind in types.items() if NESTED_TYPE.search(kind))


def column_text(column: str, nested: frozenset[str] = frozenset()) -> str:
    value = f"to_json({quote_identifier(column)})" if column in nested else quote_identifier(column)
    return f"CAST({value} AS VARCHAR)"


def template_text(text: str) -> str:
    parts: list[str] = []
    position = 0
    for match in PLACEHOLDER.finditer(text):
        if match.start() > position:
            parts.append(quote_literal(text[position : match.start()]))
        parts.append(f"coalesce(CAST({quote_identifier(match.group(1))} AS VARCHAR), '')")
        position = match.end()
    if position < len(text):
        parts.append(quote_literal(text[position:]))
    if not PLACEHOLDER.search(text):
        raise SourceError("each template names at least one column, such as {text}")
    return " || ".join(parts) if len(parts) > 1 else parts[0]


def slot_text(text: str, nested: frozenset[str]) -> str:
    column = single_column(text)
    return column_text(column, nested) if column is not None and text.strip() == text else template_text(text)


def literal_sql(text: str) -> str:
    parts = text.split(LINE)
    pieces = [quote_literal(parts[0]), *(piece for part in parts[1:] for piece in ("chr(10)", quote_literal(part)))]
    return " || ".join(piece for piece in pieces if piece != quote_literal(""))


def json_of(column: str) -> str:
    name = quote_identifier(column)
    return (
        f"CASE WHEN json_type(to_json({name})) = 'VARCHAR' AND json_type(try_cast(CAST({name} AS VARCHAR) AS JSON)) "
        f"= 'ARRAY' THEN CAST(CAST({name} AS VARCHAR) AS JSON) ELSE to_json({name}) END"
    )


def items_sql(column: str) -> str:
    return (
        f"flatten(list_transform([{json_of(column)}], lambda j: CASE WHEN json_type(j) = 'ARRAY' "
        "THEN json_extract(j, '$[*]') ELSE [j] END))"
    )


def passage_sql(column: str) -> str:
    title = f"trim(regexp_replace(json_extract_string(x, {quote_literal(TITLE_FIELD)}), '\\s+', ' ', 'g'))"
    fields = ", ".join(f"json_extract_string(x, {quote_literal(name)})" for name in TEXT_FIELDS)
    return (
        f"list_transform({items_sql(column)}, lambda x: {{'title': coalesce(nullif({title}, ''), "
        f"{quote_literal(column)}), 'text': CASE WHEN json_type(x) = 'OBJECT' THEN coalesce({fields}) "
        "ELSE json_extract_string(x, '$') END})"
    )


def passages_sql(columns: Sequence[str]) -> str:
    found = f"flatten([{', '.join(passage_sql(column) for column in columns)}])"
    return f"list_filter({found}, lambda p: coalesce(trim(p.text), '') <> '')"


def sources_sql(columns: Sequence[str]) -> str:
    entry = f"{literal_sql(OPEN)} || i || {literal_sql(CLOSE)} || p.title || {literal_sql(LINE)} || p.text"
    listed = f"list_transform({passages_sql(columns)}, lambda p, i: {entry})"
    header = literal_sql(HEADER)
    return f"nullif(array_to_string(list_concat([{header}], {listed}), {literal_sql(GAP)}), {header})"


def inputs_sql(mapping: ColumnMap, nested: frozenset[str]) -> str:
    parts = [column_text(column, nested) for column in mapping.inputs]
    return parts[0] if len(parts) == 1 else f"concat_ws(chr(10), {', '.join(parts)})"


def input_sql(mapping: ColumnMap, nested: frozenset[str]) -> str:
    if mapping.user:
        return slot_text(mapping.user, nested)
    if not mapping.context:
        return inputs_sql(mapping, nested)
    return f"concat_ws({literal_sql(GAP)}, {inputs_sql(mapping, nested)}, {sources_sql(mapping.context)})"


def answer_sql(mapping: ColumnMap, nested: frozenset[str]) -> str:
    if mapping.assistant:
        return slot_text(mapping.assistant, nested)
    if len(mapping.answers) == 1:
        return column_text(mapping.answers[0], nested)
    fields = ", ".join(f"{quote_literal(column)}: {quote_identifier(column)}" for column in mapping.answers)
    return f"CAST(to_json({{{fields}}}) AS VARCHAR)"


def answered_sql(mapping: ColumnMap, label: str) -> str:
    if len(mapping.answers) > 1 and not mapping.assistant:
        return "(" + " OR ".join(f"{quote_identifier(column)} IS NOT NULL" for column in mapping.answers) + ")"
    return filled(label)


def condition_sql(condition: Condition) -> str:
    column = quote_identifier(condition.column)
    text = f"CAST({column} AS VARCHAR)"
    if condition.op == CONTAINS:
        return f"contains(lower({text}), {quote_literal(condition.value.lower())})"
    if condition.op == EMPTY:
        return f"coalesce(trim({text}), '') = ''"
    if condition.op == FILLED:
        return f"coalesce(trim({text}), '') <> ''"
    return f"{column} {COMPARISONS[condition.op]} {quote_literal(condition.value)}"


def split_sql(hold_out: Sequence[Condition]) -> str:
    when = " AND ".join(condition_sql(item) for item in hold_out)
    return f"CASE WHEN {when} THEN {quote_literal(HELD_OUT)} END"


def query_text(items: Sequence[str], tables: Sequence[str], where: Sequence[str], group: str | None = None) -> str:
    lines = ["SELECT", ",\n".join(f"  {item}" for item in items), f"FROM {union_of(tables)}"]
    if where:
        lines.append("WHERE " + "\n  AND ".join(where))
    if group:
        lines.append(f"GROUP BY {group}")
    return "\n".join(lines)


def role_sql(turns: Turns) -> str:
    text = f"CAST({quote_identifier(turns.role)} AS VARCHAR)"
    if turns.user == USER_ROLE and turns.assistant == ASSISTANT_ROLE:
        return text
    return (
        f"CASE WHEN {text} = {quote_literal(turns.user)} THEN {quote_literal(USER_ROLE)} "
        f"WHEN {text} = {quote_literal(turns.assistant)} THEN {quote_literal(ASSISTANT_ROLE)} END"
    )


def turns_sql(turns: Turns, tables: Sequence[str], where: Sequence[str]) -> str:
    message = f"{{'role': {role_sql(turns)}, 'content': {column_text(turns.content)}}}"
    item = f"list({message} ORDER BY {quote_identifier(turns.order)}) AS {MESSAGES}"
    return query_text([item], tables, where, quote_identifier(turns.conversation))


def kept_columns(mapping: ColumnMap, keep: Sequence[str]) -> list[str]:
    taken = {*OUTPUT_NAMES, *role_columns(mapping)}
    return [quote_identifier(column) for column in dict.fromkeys(keep) if column not in taken]


def mapping_sql(mapping: ColumnMap, tables: Sequence[str], types: Types | None = None, keep: Sequence[str] = ()) -> str:
    found = checked(mapping)
    nested = nested_of(types or {})
    where = [condition_sql(item) for item in found.filters]
    if found.turns is not None:
        return turns_sql(found.turns, tables, where)
    split = [f"{split_sql(found.hold_out)} AS {SPLIT}"] if found.hold_out else []
    extra = kept_columns(found, keep)
    if found.messages is not None:
        return query_text([f"{quote_identifier(found.messages)} AS {MESSAGES}", *split, *extra], tables, where)
    label = answer_sql(found, nested)
    items = [f"{input_sql(found, nested)} AS {INPUT}", f"{label} AS {LABEL}", *split, *extra]
    skip = [answered_sql(found, label)] if found.skip_empty else []
    return cleaned_sql(query_text(items, tables, [*where, *skip]), found.cleanup)
