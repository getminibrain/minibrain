import json
import re
import statistics
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import permutations

from minibrain.data.mapping import IS, ColumnMap, Condition, Turns
from minibrain.data.sources import Table, run_query, union_of
from minibrain.presets import FREE_TEXT_KIND, JSON_KIND, LABEL_SET
from minibrain.presets import preset as preset_named
from minibrain.sql.statements import reads_as_sql
from minibrain.tasks.contracts import MAX_LABELS
from minibrain.tasks.graders import token_f1
from minibrain.tasks.rewrites import OVERLAP

SAMPLE_ROWS = 200
SCANNED_ROWS = 2_000
SAMPLE_SEED = 7
LABEL_CHARS = 40
MOSTLY = 0.8
FILLED_ENOUGH = 0.5
FIELD_FILLED = 0.3
REWRITE_LENGTH = 20
REWRITE_RATIO = 2.0
SHOWN_VALUES = 3

INPUT_NAMES = frozenset(
    {
        "text",
        "input",
        "message",
        "question",
        "query",
        "prompt",
        "utterance",
        "body",
        "content",
        "description",
        "ticket",
        "request",
        "review",
        "comment",
        "email",
        "document",
        "instruction",
        "complaint",
        "note",
    }
)
TITLE_NAMES = frozenset({"subject", "title", "headline", "heading", "summary"})
LABEL_NAMES = frozenset(
    {
        "label",
        "labels",
        "category",
        "categories",
        "intent",
        "class",
        "target",
        "topic",
        "tag",
        "sentiment",
        "priority",
        "team",
        "department",
        "outcome",
        "type",
        "kind",
    }
)
ANSWER_NAMES = frozenset(
    {"answer", "response", "output", "completion", "reply", "expected", "result", "resolution", "solution"}
)
JSON_NAMES = frozenset(
    {"fields", "json", "extracted", "extraction", "entities", "output", "result", "data", "record", "structured"}
)
SQL_NAMES = frozenset({"sql", "query", "statement"})
QUESTION_NAMES = frozenset({"question", "prompt", "request", "utterance", "ask", "nl", "instruction"})
CONTEXT_NAMES = frozenset(
    {
        "context",
        "contexts",
        "passage",
        "passages",
        "document",
        "documents",
        "chunks",
        "retrieved",
        "schema",
        "ddl",
        "background",
        "reference",
        "references",
    }
)
SOURCE_NAMES = frozenset({"original", "source", "draft", "before", "raw", "input", "text"})
TARGET_NAMES = frozenset(
    {
        "rewritten",
        "rewrite",
        "after",
        "edited",
        "final",
        "output",
        "target",
        "polished",
        "improved",
        "corrected",
        "styled",
    }
)
CONVERSATION_NAMES = frozenset({"conversation", "thread", "session", "chat", "dialog", "dialogue", "ticket"})
ROLE_NAMES = frozenset({"role", "speaker", "author", "sender", "from"})
ORDER_NAMES = frozenset(
    {
        "turn",
        "position",
        "seq",
        "sequence",
        "index",
        "order",
        "step",
        "created",
        "timestamp",
        "time",
        "sent",
        "at",
        "number",
    }
)
HOLD_OUT_NAMES = frozenset({"split", "set", "fold", "partition", "subset"})
ID_NAMES = frozenset({"id", "uuid", "key", "hash", "guid"})
TEST_VALUES = ("test", "eval", "evaluation", "validation", "valid", "dev", "holdout", "held_out", "heldout")
USER_VALUES = ("user", "human", "customer", "client", "prompter", "question")
ASSISTANT_VALUES = ("assistant", "agent", "bot", "gpt", "ai", "model", "support", "answer")
ROLE_VALUES = frozenset((*USER_VALUES, *ASSISTANT_VALUES, "system", "tool", "function"))
TEXT_TYPES = ("VARCHAR", "JSON", "TEXT", "STRING")
NUMBER_TYPES = re.compile(r"^(U?(TINY|SMALL|BIG|HUGE)?INT(EGER)?|INT\d*|FLOAT|DOUBLE|REAL|DECIMAL|NUMERIC)")
TIME_TYPES = re.compile(r"^(DATE|TIMESTAMP|TIME)")
CHAT_TYPE = re.compile(r"^STRUCT\((?=.*\brole\b)(?=.*\bcontent\b).*\)\[\]$", re.IGNORECASE)
WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")
UUID = re.compile(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}", re.IGNORECASE)

CLASSIFY = "classify"
EXTRACT = "extract"
REWRITE = "rewrite"
SQL = "sql"
GENERAL = "general"
CUSTOM = "custom"


@dataclass(frozen=True)
class Profile:
    name: str
    type: str
    values: tuple[str | None, ...]

    @cached_property
    def words(self) -> frozenset[str]:
        return frozenset(word.lower() for word in WORDS.findall(self.name)) | {self.name.lower()}

    @cached_property
    def present(self) -> tuple[str, ...]:
        return tuple(value.strip() for value in self.values if value is not None and value.strip())

    @cached_property
    def filled(self) -> float:
        return len(self.present) / len(self.values) if self.values else 0.0

    @cached_property
    def average(self) -> float:
        return statistics.fmean(len(value) for value in self.present) if self.present else 0.0

    @cached_property
    def distinct(self) -> int:
        return len(set(self.present))

    @cached_property
    def texty(self) -> bool:
        return self.type.upper().startswith(TEXT_TYPES)

    @cached_property
    def numeric(self) -> bool:
        return bool(NUMBER_TYPES.match(self.type.upper()))

    @cached_property
    def timed(self) -> bool:
        return bool(TIME_TYPES.match(self.type.upper()))

    def named(self, names: frozenset[str]) -> bool:
        return bool(self.words & names)

    def share(self, test: Callable[[str], bool]) -> float:
        return sum(1 for value in self.present if test(value)) / len(self.present) if self.present else 0.0

    def common(self, count: int = SHOWN_VALUES) -> list[str]:
        return [value for value, _ in Counter(self.present).most_common(count)]


@dataclass(frozen=True)
class Reason:
    role: str
    columns: tuple[str, ...]
    text: str


@dataclass(frozen=True)
class Proposal:
    preset: str
    mapping: ColumnMap | None
    reasons: tuple[Reason, ...] = ()
    note: str | None = None
    confident: bool = True


Profiles = Sequence[Profile]


def listed(items: Sequence[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def clipped(value: str, limit: int = 24) -> str:
    return value if len(value) <= limit else f"{value[: limit - 1]}…"


def percent(share: float) -> str:
    return f"{round(share * 100)}%"


def id_like(profile: Profile) -> bool:
    return profile.named(ID_NAMES) or (
        bool(profile.present) and profile.share(lambda value: UUID.fullmatch(value) is not None) >= MOSTLY
    )


def label_like(profile: Profile) -> bool:
    short = profile.average <= LABEL_CHARS
    named = profile.named(LABEL_NAMES) and profile.distinct < len(profile.present)
    repeats = profile.distinct * 2 <= len(profile.present) or named
    return short and 2 <= profile.distinct <= MAX_LABELS and repeats


def parsed_json(value: str) -> object:
    try:
        return json.loads(value)
    except ValueError:
        return None


def json_object(profile: Profile) -> bool:
    if profile.type.upper().startswith(("STRUCT", "MAP")) and not profile.type.endswith("]"):
        return True
    return bool(profile.present) and profile.share(lambda value: isinstance(parsed_json(value), dict)) >= MOSTLY


def chat_turns(value: str) -> bool:
    found = parsed_json(value)
    return (
        isinstance(found, list)
        and len(found) >= 2
        and all(isinstance(turn, dict) and "role" in turn and "content" in turn for turn in found)
    )


def chat_column(profile: Profile) -> bool:
    if CHAT_TYPE.match(profile.type):
        return True
    return bool(profile.present) and profile.share(chat_turns) >= MOSTLY


def sql_column(profile: Profile) -> bool:
    return profile.texty and bool(profile.present) and profile.share(reads_as_sql) >= MOSTLY


def first(found: Sequence[Profile]) -> Profile | None:
    return found[0] if found else None


def usable(profiles: Profiles, taken: Sequence[Profile | None]) -> list[Profile]:
    used = {profile.name for profile in taken if profile is not None}
    return [profile for profile in profiles if profile.name not in used and profile.filled > 0]


def text_columns(profiles: Profiles, taken: Sequence[Profile | None] = ()) -> list[Profile]:
    return [
        profile
        for profile in usable(profiles, taken)
        if profile.texty and not id_like(profile) and profile.filled >= FILLED_ENOUGH and profile.average > 0
    ]


def best_text(
    profiles: Profiles, taken: Sequence[Profile | None] = (), names: frozenset[str] = INPUT_NAMES
) -> Profile | None:
    found = text_columns(profiles, taken)
    long = [profile for profile in found if not label_like(profile)] or found
    return max(long, key=lambda profile: (profile.named(names), profile.average), default=None)


def hold_out_column(profiles: Profiles) -> tuple[Profile, str] | None:
    for profile in profiles:
        values = {value.lower(): value for value in profile.present}
        test = next((values[value] for value in TEST_VALUES if value in values), None)
        if test is not None and 2 <= profile.distinct <= 10 and (profile.named(HOLD_OUT_NAMES) or label_like(profile)):
            return profile, test
    return None


def with_hold_out(proposal: Proposal, profiles: Profiles) -> Proposal:
    found = hold_out_column(profiles)
    if proposal.mapping is None or found is None or proposal.mapping.turns is not None:
        return proposal
    column, value = found
    mapping = replace(proposal.mapping, hold_out=(Condition(column.name, IS, value),))
    reason = Reason("hold_out", (column.name,), f"rows marked {value} are held out for scoring and never trained on")
    return replace(proposal, mapping=mapping, reasons=(*proposal.reasons, reason))


def split_column(profiles: Profiles) -> Profile | None:
    found = hold_out_column(profiles)
    return found[0] if found else None


def input_reason(profile: Profile, why: str | None = None) -> Reason:
    detail = why or f"the longest text, {round(profile.average):,} characters on average"
    return Reason("input", (profile.name,), detail)


def with_title(profiles: Profiles, text: Profile, taken: Sequence[Profile | None]) -> tuple[list[Profile], Reason]:
    title = next(
        (
            profile
            for profile in text_columns(profiles, [text, *taken])
            if profile.named(TITLE_NAMES) and profile.average < text.average
        ),
        None,
    )
    if title is None:
        return [text], input_reason(text)
    return [title, text], Reason("input", (title.name, text.name), "the title and the text, read together")


def label_column(profiles: Profiles, taken: Sequence[Profile | None] = ()) -> Profile | None:
    found = [profile for profile in usable(profiles, taken) if label_like(profile) and not id_like(profile)]
    return min(
        found, key=lambda profile: (not profile.named(LABEL_NAMES | ANSWER_NAMES), profile.distinct), default=None
    )


def classify(profiles: Profiles) -> Proposal:
    split = split_column(profiles)
    answer = label_column(profiles, [split])
    text = best_text(profiles, [answer, split])
    if text is None:
        return Proposal(CLASSIFY, None, note="No column holds text for the model to read.")
    inputs, reason = with_title(profiles, text, [answer, split])
    if answer is None:
        return Proposal(
            CLASSIFY,
            None,
            (reason,),
            "No column has a few short values that repeat, so none looks like a label. Pick the answer below.",
        )
    detail = f"{answer.distinct} short values that repeat, such as {listed([clipped(v) for v in answer.common()])}"
    mapping = ColumnMap(inputs=tuple(item.name for item in inputs), answers=(answer.name,), skip_empty=True)
    return Proposal(CLASSIFY, mapping, (reason, Reason("answer", (answer.name,), detail)))


def json_keys(profile: Profile) -> list[str]:
    found = (parsed_json(value) for value in profile.present)
    keys = Counter(key for value in found if isinstance(value, dict) for key in value)
    return [key for key, _ in keys.most_common(SHOWN_VALUES)]


def json_column(profiles: Profiles, taken: Sequence[Profile | None]) -> Profile | None:
    found = [profile for profile in usable(profiles, taken) if json_object(profile)]
    return max(found, key=lambda profile: (profile.named(JSON_NAMES), profile.filled), default=None)


def appears_in(field: Profile, text: Profile) -> float:
    pairs = [
        (value.strip().lower(), source.lower())
        for value, source in zip(field.values, text.values, strict=True)
        if value and value.strip() and source
    ]
    return sum(1 for value, source in pairs if value in source) / len(pairs) if pairs else 0.0


def field_columns(profiles: Profiles, taken: Sequence[Profile | None]) -> list[Profile]:
    return [
        profile
        for profile in usable(profiles, taken)
        if profile.filled >= FIELD_FILLED and not id_like(profile) and not chat_column(profile)
    ]


def quoted_fields(profiles: Profiles, text: Profile, taken: Sequence[Profile | None]) -> list[Profile]:
    return [
        profile for profile in field_columns(profiles, [text, *taken]) if appears_in(profile, text) >= FILLED_ENOUGH
    ]


def extract(profiles: Profiles) -> Proposal:
    split = split_column(profiles)
    found = json_column(profiles, [split])
    text = best_text(profiles, [found, split])
    if text is None:
        return Proposal(EXTRACT, None, note="No column holds text for the model to read.")
    reason = input_reason(text)
    if found is not None:
        keys = json_keys(found)
        detail = f"JSON objects with keys such as {listed(keys)}" if keys else "JSON objects"
        mapping = ColumnMap(inputs=(text.name,), answers=(found.name,), skip_empty=True)
        return Proposal(EXTRACT, mapping, (reason, Reason("answer", (found.name,), detail)))
    quoted = quoted_fields(profiles, text, [split])
    fields = quoted if len(quoted) >= 2 else field_columns(profiles, [text, split])
    if len(fields) < 2:
        note = "No column holds JSON, and fewer than two other columns could be fields. Pick the answer below."
        return Proposal(EXTRACT, None, (reason,), note)
    names = tuple(field.name for field in fields)
    detail = (
        f"their values appear in {text.name}, so they become the fields of one JSON object"
        if fields is quoted
        else "the other columns, written as one JSON object with a field for each"
    )
    mapping = ColumnMap(inputs=(text.name,), answers=names, skip_empty=True)
    return Proposal(EXTRACT, mapping, (reason, Reason("answer", names, detail)), confident=fields is quoted)


def overlap(source: Profile, target: Profile) -> float:
    pairs = [
        (text.strip(), answer.strip())
        for text, answer in zip(source.values, target.values, strict=True)
        if text and answer and text.strip() and answer.strip()
    ]
    return statistics.median(token_f1(answer, text) for text, answer in pairs) if pairs else 0.0


def direction(left: Profile, right: Profile) -> int:
    return int(right.named(TARGET_NAMES)) + int(left.named(SOURCE_NAMES)) - int(left.named(TARGET_NAMES))


def similar_length(left: Profile, right: Profile) -> bool:
    return max(left.average, right.average) <= REWRITE_RATIO * min(left.average, right.average)


def rewrite_pair(profiles: Profiles) -> tuple[Profile, Profile, float] | None:
    long = [profile for profile in text_columns(profiles) if profile.average >= REWRITE_LENGTH]
    pairs = [(left, right) for left, right in permutations(long, 2) if similar_length(left, right)]
    scored = [(left, right, overlap(left, right)) for left, right in pairs]
    return max(
        scored,
        key=lambda item: (round(item[2], 2), direction(item[0], item[1]), -profiles.index(item[0])),
        default=None,
    )


def rewrite(profiles: Profiles) -> Proposal:
    found = rewrite_pair(profiles)
    if found is None:
        return Proposal(REWRITE, None, note="Rewrite needs two text columns: the original and its rewrite.")
    source, target, shared = found
    mapping = ColumnMap(inputs=(source.name,), answers=(target.name,), skip_empty=True)
    reasons = (
        Reason("input", (source.name,), "the original text"),
        Reason(
            "answer", (target.name,), f"shares {percent(shared)} of its words with {source.name}, so it rewrites it"
        ),
    )
    note = None if shared >= OVERLAP else "The two texts share few words; check that one rewrites the other."
    return Proposal(REWRITE, mapping, reasons, note, confident=note is None)


def holds_list(profile: Profile) -> bool:
    return profile.type.endswith("]") and profile.filled >= FILLED_ENOUGH


def context_column(profiles: Profiles, taken: Sequence[Profile | None]) -> Profile | None:
    texts = text_columns(profiles, taken)
    found = [*texts, *(profile for profile in usable(profiles, taken) if holds_list(profile) and profile not in texts)]
    return first([profile for profile in found if profile.named(CONTEXT_NAMES)])


def question_text(profiles: Profiles, taken: Sequence[Profile | None]) -> Profile | None:
    found = text_columns(profiles, taken)
    return max(
        found,
        key=lambda profile: (
            profile.named(QUESTION_NAMES),
            profile.share(lambda value: value.endswith("?")),
            profile.average,
        ),
        default=None,
    )


def question_reason(profile: Profile) -> Reason:
    asked = profile.share(lambda value: value.endswith("?"))
    if asked >= FILLED_ENOUGH:
        return Reason("input", (profile.name,), f"{percent(asked)} of its values end in a question mark")
    if profile.named(QUESTION_NAMES | INPUT_NAMES):
        return Reason("input", (profile.name,), "named like a question or request")
    return input_reason(profile)


def with_context(
    mapping: ColumnMap, reasons: tuple[Reason, ...], context: Profile | None
) -> tuple[ColumnMap, tuple[Reason, ...]]:
    if context is None:
        return mapping, reasons
    reason = Reason(
        "context",
        (context.name,),
        "named like passages or background the model needs, added below the input as sources",
    )
    return replace(mapping, context=(context.name,)), (*reasons, reason)


def sql(profiles: Profiles) -> Proposal:
    split = split_column(profiles)
    answer = first(
        sorted((p for p in usable(profiles, [split]) if sql_column(p)), key=lambda p: not p.named(SQL_NAMES))
    )
    if answer is None:
        return Proposal(SQL, None, note="No column holds SQL queries to use as answers.")
    question = question_text(profiles, [answer, split])
    if question is None:
        return Proposal(SQL, None, note="No column holds the questions the queries answer.")
    context = context_column(profiles, [answer, question, split])
    detail = f"{percent(answer.share(reads_as_sql))} of its values read as SQL queries"
    mapping, reasons = with_context(
        ColumnMap(inputs=(question.name,), answers=(answer.name,), skip_empty=True),
        (question_reason(question), Reason("answer", (answer.name,), detail)),
        context,
    )
    return Proposal(SQL, mapping, reasons)


def role_column(profiles: Profiles) -> tuple[Profile, str, str] | None:
    for profile in profiles:
        values = {value.lower(): value for value in profile.present}
        user = next((values[value] for value in USER_VALUES if value in values), None)
        assistant = next((values[value] for value in ASSISTANT_VALUES if value in values), None)
        roles = set(values) <= ROLE_VALUES
        if user and assistant and (roles or profile.named(ROLE_NAMES)) and profile.distinct <= 6:
            return profile, user, assistant
    return None


def conversation_column(profiles: Profiles, taken: Sequence[Profile | None]) -> Profile | None:
    found = [
        profile
        for profile in usable(profiles, taken)
        if 2 <= profile.distinct <= len(profile.present) // 2 and profile.filled >= MOSTLY
    ]
    return max(found, key=lambda profile: (profile.named(CONVERSATION_NAMES), profile.named(ID_NAMES)), default=None)


def order_column(profiles: Profiles, taken: Sequence[Profile | None]) -> Profile | None:
    found = [
        profile for profile in usable(profiles, taken) if profile.numeric or profile.timed or profile.named(ORDER_NAMES)
    ]
    return max(found, key=lambda profile: (profile.named(ORDER_NAMES), profile.numeric or profile.timed), default=None)


def turns(profiles: Profiles) -> Proposal | None:
    found = role_column(profiles)
    if found is None:
        return None
    role, user, assistant = found
    content = best_text(profiles, [role])
    conversation = conversation_column(profiles, [role, content])
    order = order_column(profiles, [role, content, conversation])
    if content is None or conversation is None or order is None:
        return None
    mapping = ColumnMap(turns=Turns(conversation.name, role.name, content.name, order.name, user, assistant))
    reasons = (
        Reason(
            "conversation", (conversation.name,), f"groups the rows into {conversation.distinct} conversations here"
        ),
        Reason("role", (role.name,), f"says who wrote each turn: {user} is the user, {assistant} the assistant"),
        Reason("content", (content.name,), "holds the text of each turn"),
        Reason("order", (order.name,), "puts the turns of a conversation in order"),
    )
    return Proposal(GENERAL, mapping, reasons)


def messages(profiles: Profiles) -> Proposal | None:
    found = first([profile for profile in profiles if chat_column(profile)])
    if found is None:
        return None
    reason = Reason("messages", (found.name,), "lists of user and assistant turns, as in OpenAI's chat format")
    return Proposal(GENERAL, ColumnMap(messages=found.name), (reason,))


def answer_text(profiles: Profiles, taken: Sequence[Profile | None]) -> Profile | None:
    named = [profile for profile in text_columns(profiles, taken) if profile.named(ANSWER_NAMES)]
    return max(named, key=lambda profile: profile.average, default=None)


def named_label(profiles: Profiles, taken: Sequence[Profile | None]) -> Profile | None:
    found = label_column(profiles, taken)
    return found if found is not None and found.named(LABEL_NAMES) else None


def label_answer(profiles: Profiles, preset: str) -> Proposal | None:
    split = split_column(profiles)
    if answer_text(profiles, [split]) is not None or named_label(profiles, [split]) is None:
        return None
    return replace(classify(profiles), preset=preset)


def rewrite_answer(profiles: Profiles, preset: str) -> Proposal | None:
    found = rewrite_pair(profiles)
    if found is None or found[2] < OVERLAP:
        return None
    return replace(rewrite(profiles), preset=preset)


def question_answer(profiles: Profiles, preset: str = GENERAL) -> Proposal:
    shaped = label_answer(profiles, preset) or rewrite_answer(profiles, preset)
    if shaped is not None:
        return shaped
    split = split_column(profiles)
    answer = answer_text(profiles, [split])
    question = question_text(profiles, [answer, split])
    if question is not None and answer is None:
        answer = best_text(profiles, [question, split], ANSWER_NAMES)
        if answer is not None and REWRITE_LENGTH <= answer.average < question.average:
            question, answer = answer, question
    if question is None or answer is None:
        return Proposal(preset, None, note="Pick a column the model reads and one with the answer it should give.")
    context = context_column(profiles, [question, answer, split])
    named = answer.named(ANSWER_NAMES)
    detail = "named like an answer" if named else f"the longest text, {round(answer.average):,} characters on average"
    mapping, reasons = with_context(
        ColumnMap(inputs=(question.name,), answers=(answer.name,), skip_empty=True),
        (question_reason(question), Reason("answer", (answer.name,), detail)),
        context,
    )
    return Proposal(preset, mapping, reasons, confident=named)


def chat(profiles: Profiles, preset: str = GENERAL) -> Proposal:
    found = messages(profiles) or turns(profiles) or question_answer(profiles, preset)
    return replace(found, preset=preset)


def detected(profiles: Profiles) -> Proposal:
    conversation = messages(profiles) or turns(profiles)
    if conversation is not None:
        return conversation
    for build in (sql, extract_detected, classify_detected, rewrite_detected):
        found = build(profiles)
        if found is not None and found.mapping is not None and found.note is None:
            return found
    return question_answer(profiles)


def extract_detected(profiles: Profiles) -> Proposal | None:
    split = split_column(profiles)
    if json_column(profiles, [split]) is not None:
        return extract(profiles)
    text = best_text(profiles, [split])
    labelled = answer_text(profiles, [split]) or named_label(profiles, [split])
    quoted = quoted_fields(profiles, text, [split]) if text is not None and labelled is None else []
    return extract(profiles) if len(quoted) >= 2 else None


def classify_detected(profiles: Profiles) -> Proposal | None:
    split = split_column(profiles)
    if answer_text(profiles, [split]) is not None:
        return None
    return classify(profiles) if label_column(profiles, [split]) is not None else None


def rewrite_detected(profiles: Profiles) -> Proposal | None:
    found = rewrite_pair(profiles)
    if found is None or found[2] < OVERLAP:
        return None
    return rewrite(profiles)


STRATEGIES: dict[str, Callable[[Profiles], Proposal]] = {
    CLASSIFY: classify,
    EXTRACT: extract,
    REWRITE: rewrite,
    SQL: sql,
    GENERAL: chat,
    CUSTOM: lambda profiles: chat(profiles, CUSTOM),
}


def strategy(preset: str) -> Callable[[Profiles], Proposal]:
    if preset in STRATEGIES:
        return STRATEGIES[preset]
    found = preset_named(preset)
    if "messages" in found.mapping:
        return lambda profiles: chat(profiles, preset)
    if found.database:
        return lambda profiles: replace(sql(profiles), preset=preset)
    by_contract = {LABEL_SET: classify, JSON_KIND: extract, FREE_TEXT_KIND: question_answer}
    chosen = by_contract.get(found.contract, question_answer)
    return lambda profiles: replace(chosen(profiles), preset=preset)


def propose(profiles: Profiles, preset: str | None = None) -> Proposal:
    found = detected(profiles) if preset is None else strategy(preset)(profiles)
    return with_hold_out(found, profiles)


def sample_sql(tables: Sequence[str]) -> str:
    return (
        f"SELECT * FROM (SELECT * FROM {union_of(tables)} LIMIT {SCANNED_ROWS}) "
        f"USING SAMPLE reservoir({SAMPLE_ROWS} ROWS) REPEATABLE ({SAMPLE_SEED})"
    )


def profiles_of(tables: Sequence[Table]) -> list[Profile]:
    result = run_query(tables, sample_sql([table.name for table in tables]), None, as_text=True)
    return [
        Profile(
            name=name,
            type=result.types[index] if index < len(result.types) else "VARCHAR",
            values=tuple(None if row[index] is None else str(row[index]) for row in result.rows),
        )
        for index, name in enumerate(result.columns)
    ]
