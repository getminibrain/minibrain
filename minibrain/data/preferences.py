import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from minibrain.data.feedback import example_of
from minibrain.data.splits import HELD_OUT
from minibrain.ml.methods import MIN_PAIRS
from minibrain.registry.models import Feedback, FeedbackStatus, Model
from minibrain.tasks.examples import Example, Turn


@dataclass(frozen=True)
class Pair:
    example: Example
    rejected: str

    @property
    def chosen(self) -> str:
        return self.example.expected

    def as_dict(self) -> dict[str, Any]:
        return {"messages": self.example.messages(), "chosen": self.chosen, "rejected": self.rejected}

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Pair":
        turns = tuple(Turn(str(turn["role"]), str(turn["content"])) for turn in data["messages"])
        return Pair(Example(turns=turns, expected=str(data["chosen"])), str(data["rejected"]))


def same_answer(left: str, right: str) -> bool:
    return " ".join(left.split()).casefold() == " ".join(right.split()).casefold()


def pair_of(item: Feedback) -> Pair | None:
    example = example_of(item)
    rejected = (item.output or "").strip()
    if example is None or not rejected or same_answer(example.expected, rejected):
        return None
    return Pair(example, rejected)


def reviewed_feedback(session: Session, model: Model) -> list[Feedback]:
    query = (
        select(Feedback)
        .where(
            Feedback.model_id == model.id,
            Feedback.status == FeedbackStatus.ACCEPTED,
            Feedback.label.is_not(None),
            or_(Feedback.split.is_(None), Feedback.split != HELD_OUT),
        )
        .order_by(Feedback.reviewed_at, Feedback.id)
    )
    return list(session.scalars(query))


def preference_pairs(session: Session, model: Model) -> list[Pair]:
    latest: dict[tuple[Turn, ...], Pair | None] = {}
    for item in reviewed_feedback(session, model):
        example = example_of(item)
        if example is not None:
            latest[example.turns] = pair_of(item)
    return [pair for pair in latest.values() if pair is not None]


def pairs_digest(pairs: list[Pair]) -> str:
    payload = json.dumps([pair.as_dict() for pair in pairs], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def pairs_refusal(model: Model, found: int) -> str | None:
    if found >= MIN_PAIRS:
        return None
    have = "no preference pairs" if found == 0 else f"{found} preference {'pair' if found == 1 else 'pairs'}"
    return (
        f"Preference tuning needs at least {MIN_PAIRS} preference pairs, and {model.name} has {have}. A pair is "
        "accepted feedback whose right answer differs from the model's answer: correct answers in the Playground, "
        "or accept thumbs-down feedback with the right answer on the Feedback page."
    )
