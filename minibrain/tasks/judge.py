import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from minibrain.tasks.examples import SYSTEM, USER, Example, Message, given_passages
from minibrain.tasks.graders import Grader, Judge
from minibrain.tasks.sources import rendered

GRADES = ("1", "2", "3", "4", "5")
REASON_CHARACTERS = 240
NAME_CHARACTERS = 80
EXAMPLE_CHARACTERS = 600
SCALE = re.compile(r"^\s*(?:/\s*5|out of 5)?[\s.:,;)\-\u2013\u2014]*", re.IGNORECASE)
SYSTEM_PROMPT = (
    "You grade one answer against a rubric. Reply with a digit from 1 to 5 first: 1 when the answer fails the "
    "rubric, 5 when it meets it fully. Then, on the same line, give the reason in one short sentence."
)

NAMING_PROMPT = (
    "You read answers a model gave that scored low, with the reason each scored low. Name the failure they share "
    'in at most six plain words, such as "Refund amounts left out". Reply with the name only.'
)


@dataclass(frozen=True)
class Item:
    key: str
    conversation: str
    expected: str
    answer: str

    def as_dict(self) -> dict[str, str]:
        return {"key": self.key, "conversation": self.conversation, "expected": self.expected, "answer": self.answer}

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Item":
        return Item(str(data["key"]), str(data["conversation"]), str(data["expected"]), str(data["answer"]))


def messages_for(rubric: str, item: Item, instructions: str = "") -> list[Message]:
    told = f"System prompt the answer had to follow:\n{instructions}\n\n" if instructions else ""
    reference = f"Reference answer:\n{item.expected}\n\n" if item.expected else ""
    text = (
        f"Rubric:\n{rubric}\n\n{told}Conversation:\n{item.conversation}\n\n{reference}Answer to grade:\n{item.answer}"
    )
    return [{"role": SYSTEM, "content": SYSTEM_PROMPT}, {"role": USER, "content": text}]


def naming_messages(examples: Sequence[dict[str, str]]) -> list[Message]:
    shown = "\n\n".join(
        f"Example {index}\nInput: {item.get('input', '')[:EXAMPLE_CHARACTERS]}\n"
        f"Answer: {item.get('output', '')[:EXAMPLE_CHARACTERS]}\nWhy it scored low: {item.get('reason') or 'unknown'}"
        for index, item in enumerate(examples, start=1)
    )
    return [{"role": SYSTEM, "content": NAMING_PROMPT}, {"role": USER, "content": shown}]


def name_of(output: str) -> str | None:
    line = next((line for line in output.strip().splitlines() if line.strip()), "")
    cleaned = " ".join(line.strip().strip("\"'*#.:- ").split())
    return cleaned[:NAME_CHARACTERS] or None


def grade_value(output: str) -> float | None:
    found = next((char for char in output.strip() if char.isdigit()), None)
    return (int(found) - 1) / (len(GRADES) - 1) if found in GRADES else None


def reason_of(output: str) -> str | None:
    text = output.strip()
    digit = next((index for index, char in enumerate(text) if char in GRADES), None)
    rest = text[digit + 1 :] if digit is not None else text
    reason = " ".join(SCALE.sub("", rest, count=1).split())
    return reason[:REASON_CHARACTERS] or None


def judge_of(graders: Sequence[Grader]) -> Judge | None:
    return next((grader for grader in graders if isinstance(grader, Judge)), None)


def conversation_of(example: Example) -> str:
    if not example.sources or given_passages(example):
        return example.input
    return f"{rendered(example.sources)}\n\nQuestion:\n{example.input}"


def pending_items(judge: Judge, examples: Sequence[Example], answers: Sequence[str]) -> list[Item]:
    found: dict[str, Item] = {}
    for example, answer in zip(examples, answers, strict=True):
        key = judge.key(answer, example)
        if key not in judge.found and key not in found:
            found[key] = Item(key, conversation_of(example), example.expected, answer)
    return list(found.values())
