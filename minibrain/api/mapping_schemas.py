from typing import Literal

from pydantic import BaseModel, Field

from minibrain.data.mapping import ColumnMap, Condition, Turns, turns_dict

ConditionOp = Literal["is", "is_not", "contains", "empty", "filled", "at_least", "at_most"]
NAMES_HELP = "Column names, in the order they are read."


class MappingCondition(BaseModel):
    column: str = Field(min_length=1, max_length=256)
    op: ConditionOp = Field(
        description="is, is_not, contains (any case), empty, filled, at_least or at_most; the value is compared "
        "as the column's type."
    )
    value: str = Field(default="", max_length=1000, description="Ignored for empty and filled.")


class MappingTurns(BaseModel):
    conversation: str = Field(min_length=1, description="The column that groups rows into conversations.")
    role: str = Field(min_length=1, description="The column that says who wrote each turn.")
    content: str = Field(min_length=1, description="The column with each turn's text.")
    order: str = Field(min_length=1, description="The column that orders the turns of a conversation.")
    user: str = Field(default="user", min_length=1, description="The role value of the user's turns.")
    assistant: str = Field(default="assistant", min_length=1, description="The role value of the assistant's turns.")


class ColumnMapping(BaseModel):
    inputs: list[str] = Field(
        default_factory=list, max_length=20, description=f"Text the model reads, one line each. {NAMES_HELP}"
    )
    context: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Passages or background added below the input as numbered sources under 'Sources:', '[1] title' "
        "then the text. A value is one source titled by its column; a list, or a JSON list in text, is one source per "
        "item, and an object item takes its title and its text, content or page_content.",
    )
    answers: list[str] = Field(
        default_factory=list,
        max_length=50,
        description="The answer: one column, or several written as one JSON object with a field for each.",
    )
    messages: str | None = Field(default=None, description="A column of chat turns, in place of inputs.")
    turns: MappingTurns | None = Field(default=None, description="One row per turn, grouped into conversations.")
    filters: list[MappingCondition] = Field(
        default_factory=list, max_length=20, description="Keep only rows where every filter matches."
    )
    hold_out: list[MappingCondition] = Field(
        default_factory=list,
        max_length=20,
        description="Rows where every condition matches are always held out for scoring and never trained on.",
    )
    skip_empty: bool = Field(default=True, description="Leave out rows whose answer is empty.")


class MappingReason(BaseModel):
    role: str = Field(description="input, context, answer, messages, conversation, role, content, order or hold_out.")
    columns: list[str]
    text: str = Field(description="One line on why the columns were picked.")


class ProposalRequest(BaseModel):
    source_ids: list[int] = Field(min_length=1, max_length=20)
    preset: str | None = Field(
        default=None, max_length=64, description="The preset to propose for; empty to pick the one the data fits."
    )


class MappingProposal(BaseModel):
    preset: str = Field(description="The preset the proposal is for, or the one the data looks like.")
    mapping: ColumnMapping | None = Field(description="Null when no mapping fits the preset; the note says why.")
    reasons: list[MappingReason]
    note: str | None = None


class MappingSqlInfo(BaseModel):
    sql: str = Field(description="The SQL a dataset saves.")
    preview_sql: str = Field(description="The same SQL keeping the sources' other columns, for the preview.")


class MappingParseRequest(BaseModel):
    sql: str = Field(max_length=200_000)
    dataset: str | None = Field(default=None, description="A dataset whose single source the SQL may call source.")


def condition_of(item: MappingCondition) -> Condition:
    return Condition(column=item.column, op=item.op, value=item.value)


def column_map(mapping: ColumnMapping, cleanup: dict[str, str] | None = None) -> ColumnMap:
    turns = mapping.turns
    return ColumnMap(
        inputs=tuple(mapping.inputs),
        context=tuple(mapping.context),
        answers=tuple(mapping.answers),
        messages=mapping.messages,
        turns=Turns(**turns.model_dump()) if turns is not None else None,
        filters=tuple(condition_of(item) for item in mapping.filters),
        hold_out=tuple(condition_of(item) for item in mapping.hold_out),
        skip_empty=mapping.skip_empty,
        cleanup=dict(cleanup or {}),
    )


def condition_info(item: Condition) -> MappingCondition:
    return MappingCondition.model_validate({"column": item.column, "op": item.op, "value": item.value})


def column_mapping(mapping: ColumnMap) -> ColumnMapping:
    turns = mapping.turns
    return ColumnMapping(
        inputs=list(mapping.inputs),
        context=list(mapping.context),
        answers=list(mapping.answers),
        messages=mapping.messages,
        turns=MappingTurns.model_validate(turns_dict(turns)) if turns is not None else None,
        filters=[condition_info(item) for item in mapping.filters],
        hold_out=[condition_info(item) for item in mapping.hold_out],
        skip_empty=mapping.skip_empty,
    )
