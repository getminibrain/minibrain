import csv
import io
import json
from dataclasses import dataclass, field
from typing import Any

from minibrain.tasks.examples import ASSISTANT, USER, Example, Turn, from_chat, turns_of, well_formed

INPUT_KEYS = ("input", "text", "message", "question", "query", "prompt", "utterance", "body", "content", "draft")
EXPECTED_KEYS = (
    "expected",
    "answer",
    "label",
    "category",
    "intent",
    "class",
    "response",
    "output",
    "completion",
    "reply",
    "fields",
    "sql",
)
MAX_EXAMPLES = 2000
MAX_PROBLEMS = 20


@dataclass
class Parsed:
    examples: list[Example] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    skipped: int = 0

    def refuse(self, where: str, reason: str) -> None:
        self.skipped += 1
        if len(self.problems) < MAX_PROBLEMS:
            self.problems.append(f"{where}: {reason}")


def first_key(row: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    lowered = {str(key).strip().lower(): key for key in row}
    return next((lowered[key] for key in keys if key in lowered), None)


def text_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False)
    found = str(value).strip()
    return found or None


def chat_example(messages: Any, expected: Any) -> Example | None:
    if expected is None:
        return from_chat(messages)
    turns = turns_of(messages)
    answer = text_value(expected)
    if not turns or answer is None or not well_formed([*turns, Turn(ASSISTANT, answer)]):
        return None
    return Example(turns=turns, expected=answer)


def row_example(row: dict[str, Any]) -> Example | str:
    expected_key = first_key(row, EXPECTED_KEYS)
    expected = row.get(expected_key) if expected_key is not None else None
    messages_key = first_key(row, ("messages",))
    if messages_key is not None:
        found = chat_example(row[messages_key], expected)
        return found or "messages are user and assistant turns that end with the expected answer, or with expected"
    input_key = first_key(row, INPUT_KEYS)
    text = text_value(row.get(input_key)) if input_key is not None else None
    answer = text_value(expected)
    if text is None:
        return "no input: name it input, question or prompt"
    if answer is None:
        return "no expected answer: name it expected, answer or label"
    return Example(turns=(Turn(USER, text),), expected=answer)


def take(parsed: Parsed, where: str, row: Any) -> None:
    if len(parsed.examples) >= MAX_EXAMPLES:
        parsed.refuse(where, f"a golden set holds at most {MAX_EXAMPLES:,} examples")
        return
    if not isinstance(row, dict):
        parsed.refuse(where, "not an object")
        return
    found = row_example(row)
    if isinstance(found, str):
        parsed.refuse(where, found)
    else:
        parsed.examples.append(found)


def json_lines(text: str, parsed: Parsed) -> None:
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            parsed.refuse(f"line {number}", f"not JSON ({error.msg})")
            continue
        take(parsed, f"line {number}", row)


def json_array(text: str, parsed: Parsed) -> None:
    try:
        rows = json.loads(text)
    except json.JSONDecodeError as error:
        parsed.refuse("the file", f"not JSON ({error.msg} at line {error.lineno})")
        return
    if not isinstance(rows, list):
        parsed.refuse("the file", "a JSON file holds a list of examples")
        return
    for number, row in enumerate(rows, start=1):
        take(parsed, f"example {number}", row)


def table(text: str, parsed: Parsed) -> None:
    head = text.splitlines()[0] if text.strip() else ""
    delimiter = "\t" if head.count("\t") > head.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    for number, row in enumerate(reader, start=2):
        take(parsed, f"row {number}", {key: value for key, value in row.items() if key is not None})


def parse_examples(text: str) -> Parsed:
    parsed = Parsed()
    body = text.lstrip("\ufeff").strip()
    if not body:
        parsed.refuse("the file", "it is empty")
    elif body.startswith("["):
        json_array(body, parsed)
    elif body.startswith("{"):
        json_lines(body, parsed)
    else:
        table(body, parsed)
    return parsed
