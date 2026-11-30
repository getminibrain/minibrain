import hashlib
import json
import re
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from minibrain.tasks.examples import USER, Message
from minibrain.tasks.instruction_checks import followed

FOLDER = Path(__file__).parent / "general"
LETTERS = ("A", "B", "C", "D")
NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
ANSWER_LINE = re.compile(r"answer\s*[:=]\s*\$?\s*(-?\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
LETTER = re.compile(r"\b([ABCD])\b")
DROP_WARNING = 0.02
MATHS_PROMPT = (
    "Solve this maths word problem. Work it out step by step, then end with a last line of the form "
    '"Answer: <number>".\n\n{question}'
)
KNOWLEDGE_PROMPT = (
    "Answer this multiple-choice question with the letter of the right option only."
    "\n\n{question}\n\n{options}\n\nAnswer:"
)


@dataclass(frozen=True)
class Suite:
    key: str
    label: str
    source: str
    licence: str
    answer_tokens: int
    choices: tuple[str, ...] = ()


SUITES: tuple[Suite, ...] = (
    Suite("instructions", "Instruction following", "IFEval", "Apache-2.0", 640),
    Suite("maths", "Maths word problems", "GSM8K", "MIT", 384),
    Suite("knowledge", "General knowledge", "MMLU", "MIT", 2, LETTERS),
)
BY_KEY = {suite.key: suite for suite in SUITES}


class GeneralSuiteError(ValueError):
    pass


def suite_path(key: str) -> Path:
    return FOLDER / f"{key}.jsonl"


@cache
def suite_rows(key: str) -> tuple[dict[str, Any], ...]:
    lines = suite_path(key).read_text(encoding="utf-8").splitlines()
    return tuple(json.loads(line) for line in lines if line.strip())


@cache
def suite_digest() -> str:
    digest = hashlib.sha256()
    for suite in SUITES:
        digest.update(suite.key.encode())
        digest.update(suite_path(suite.key).read_bytes())
    return digest.hexdigest()


def options_text(choices: Sequence[str]) -> str:
    return "\n".join(f"{letter}. {choice}" for letter, choice in zip(LETTERS, choices, strict=False))


def prompt_of(key: str, row: Mapping[str, Any]) -> str:
    if key == "maths":
        return MATHS_PROMPT.format(question=row["prompt"])
    if key == "knowledge":
        return KNOWLEDGE_PROMPT.format(question=row["prompt"], options=options_text(row["choices"]))
    return str(row["prompt"])


def messages_of(key: str, row: Mapping[str, Any]) -> list[Message]:
    return [{"role": USER, "content": prompt_of(key, row)}]


def number_in(text: str) -> float | None:
    found = ANSWER_LINE.findall(text)
    candidates = found or NUMBER.findall(text)
    if not candidates:
        return None
    try:
        return float(candidates[-1].replace(",", ""))
    except ValueError:
        return None


def letter_in(text: str) -> str | None:
    body = text.strip()
    if body[:1].upper() in LETTERS and (len(body) == 1 or not body[1].isalpha()):
        return body[0].upper()
    found = LETTER.search(body)
    return found.group(1) if found else None


def right(key: str, row: Mapping[str, Any], answer: str) -> bool:
    if key == "maths":
        value = number_in(answer)
        return value is not None and abs(value - float(row["answer"])) < 1e-6
    if key == "knowledge":
        return letter_in(answer) == row["answer"]
    return all(followed(answer, check) for check in row["checks"])


def instructions_followed(rows: Sequence[Mapping[str, Any]], answers: Sequence[str]) -> float:
    results = [followed(answer, check) for row, answer in zip(rows, answers, strict=True) for check in row["checks"]]
    return sum(results) / len(results) if results else 0.0


def suite_result(suite: Suite, answers: Sequence[str]) -> dict[str, Any]:
    rows = suite_rows(suite.key)
    if len(answers) != len(rows):
        raise GeneralSuiteError(f"{suite.label} has {len(rows)} rows and {len(answers)} answers came back")
    correct = sum(right(suite.key, row, answer) for row, answer in zip(rows, answers, strict=True))
    found: dict[str, Any] = {"score": correct / len(rows) if rows else 0.0, "rows": len(rows), "right": correct}
    if suite.key == "instructions":
        found["instructions"] = instructions_followed(rows, answers)
    return found


def graded(answers: Mapping[str, Sequence[str]]) -> dict[str, Any]:
    suites = {suite.key: suite_result(suite, answers.get(suite.key, ())) for suite in SUITES}
    return {
        "score": statistics.mean(item["score"] for item in suites.values()),
        "suites": suites,
        "suite": suite_digest(),
    }


def drop_of(score: float | None, base: float | None) -> float | None:
    return None if score is None or base is None else base - score


def dropped(score: float | None, base: float | None, allowed: float) -> bool:
    drop = drop_of(score, base)
    return drop is not None and drop > allowed + 1e-9
