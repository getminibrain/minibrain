import json
from collections.abc import Callable, Sequence
from functools import lru_cache
from typing import Any

from minibrain.data.checks import EXAMPLES, TABLE_ROWS, Finding, clip
from minibrain.data.near import normalized
from minibrain.data.splits import read_split
from minibrain.serve.structured import violation
from minibrain.tasks.contracts import JSON, TEXT, Contract, parse_json
from minibrain.tasks.examples import Example
from minibrain.tasks.graders import json_object, schema_fields
from minibrain.wording import agree, plural

SPLITS = ("golden", "eval", "shots", "train")
CHECKED_ROWS = 50_000
FIELD_ROWS = 40
CACHED = 32

Check = Callable[[Contract, Sequence[Example]], Finding]


def holds_fields(contract: Contract) -> bool:
    return contract.kind == JSON and contract.labels is None and contract.schema is not None


def schema_break(contract: Contract, expected: str) -> str | None:
    parsed, value = parse_json(expected)
    if not parsed:
        return "not valid JSON"
    if not isinstance(value, dict):
        return "not a JSON object"
    return violation(contract.schema, value)


def answers_match_schema(contract: Contract, examples: Sequence[Example]) -> Finding:
    title = "Expected answers match the schema"
    if not holds_fields(contract):
        return Finding("answers_match_schema", "skipped", title, "Not checked: the answers are not held to a schema.")
    broken = [(example, problem) for example in examples if (problem := schema_break(contract, example.expected))]
    if not broken:
        return Finding(
            "answers_match_schema", "ok", title, "Every expected answer is a JSON object that matches the schema."
        )
    count = len(broken)
    return Finding(
        "answers_match_schema",
        "warning",
        "Expected answers that break the schema",
        f"{plural(count, 'row')} {agree(count, 'has', 'have')} an expected answer that does not match the schema. "
        "A model trained on them learns answers apps cannot use, and scores on them mislead. Fix the data, or "
        "widen the schema.",
        count=count,
        examples=tuple(f"{clip(example.input, 60)} → {problem}" for example, problem in broken[:EXAMPLES]),
        rows=count,
        columns=("Input", "Problem"),
        table=tuple((clip(example.input), problem) for example, problem in broken[:TABLE_ROWS]),
    )


def filled(value: Any) -> bool:
    return value not in (None, "", [], {})


def share(part: int, whole: int) -> str:
    return f"{part / whole:.0%}" if whole else "0%"


def fields_filled(contract: Contract, examples: Sequence[Example]) -> Finding:
    title = "Fields with values"
    names = schema_fields(contract)
    objects = [found for example in examples if (found := json_object(example.expected)) is not None]
    if not names or not objects:
        reason = "the schema names no fields" if not names else "no expected answer is a JSON object"
        return Finding("fields_filled", "skipped", title, f"Not checked: {reason}.")
    counts = {name: sum(1 for item in objects if filled(item.get(name))) for name in names}
    never = [name for name in names if counts[name] == 0]
    extra = sorted({key for item in objects for key in item} - set(names))
    total = len(objects)
    table = tuple((name, f"{counts[name]:,} of {total:,} ({share(counts[name], total)})") for name in names)
    if not never and not extra:
        lowest = min(names, key=lambda name: counts[name])
        return Finding(
            "fields_filled",
            "ok",
            title,
            f"Every field has a value in some rows; the emptiest, {lowest}, in {share(counts[lowest], total)} of them.",
            columns=("Field", "Rows with a value"),
            table=table[:FIELD_ROWS],
        )
    problems = []
    if never:
        problems.append(
            f"{', '.join(never)} never {agree(len(never), 'has', 'have')} a value, so no version can learn "
            f"{agree(len(never), 'it', 'them')}"
        )
    if extra:
        problems.append(f"the answers also hold {', '.join(extra[:EXAMPLES])}, which the schema leaves out")
    return Finding(
        "fields_filled",
        "warning",
        "Fields without values",
        "; ".join(problems).capitalize() + ".",
        count=len(never) + len(extra),
        examples=tuple([*never, *extra][:EXAMPLES]),
        columns=("Field", "Rows with a value"),
        table=table[:FIELD_ROWS],
    )


def rewrites_differ(contract: Contract, examples: Sequence[Example]) -> Finding:
    title = "Rewrites differ from their inputs"
    if contract.kind != TEXT:
        return Finding("rewrites_differ", "skipped", title, "Not checked: the answers are not free text.")
    same = [example for example in examples if normalized(example.input) == normalized(example.expected)]
    if not same:
        return Finding("rewrites_differ", "ok", title, "Every expected answer changes its input.")
    count = len(same)
    return Finding(
        "rewrites_differ",
        "warning",
        "Rewrites that copy their input",
        f"{plural(count, 'row')} {agree(count, 'expects', 'expect')} the input back unchanged, apart from case, "
        "spacing and punctuation. They teach the model to copy rather than rewrite; drop them, or rewrite them in "
        "the house style.",
        count=count,
        examples=tuple(clip(example.input) for example in same[:EXAMPLES]),
        rows=count,
        columns=("Input",),
        table=tuple((clip(example.input),) for example in same[:TABLE_ROWS]),
    )


CHECKS: dict[str, Check] = {
    "answers_match_schema": answers_match_schema,
    "fields_filled": fields_filled,
    "rewrites_differ": rewrites_differ,
}


def run_answer_checks(names: Sequence[str], contract: Contract, examples: Sequence[Example]) -> list[Finding]:
    return [CHECKS[name](contract, examples) for name in names if name in CHECKS]


def answer_checks_of(names: Sequence[str], contract: Contract, location: str) -> tuple[int, list[Finding]]:
    known = tuple(name for name in names if name in CHECKS)
    if not known:
        return 0, []
    return cached_checks(known, json.dumps(contract.as_dict(), sort_keys=True), location)


@lru_cache(maxsize=CACHED)
def cached_checks(names: tuple[str, ...], contract: str, location: str) -> tuple[int, list[Finding]]:
    examples = [example for name in SPLITS for example in read_split(location, name)][:CHECKED_ROWS]
    return len(examples), run_answer_checks(names, Contract.from_dict(json.loads(contract)), examples)
