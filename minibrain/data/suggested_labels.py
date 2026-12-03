from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.data.feedback import ORIGIN_LABELLING, input_key, suggestion
from minibrain.registry.models import Feedback, FeedbackStatus, Model, Version, VersionStatus
from minibrain.tasks.contracts import parse_label

MODEL = "model"
REFERENCE = "reference"
CONFUSED = "confused"
SENT = "sent"
COMMON = "common"
FIRST = "first"
SPLITS = ("eval", "golden")


@dataclass(frozen=True)
class Suggested:
    label: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Row:
    answer: str | None = None
    reference: str | None = None
    sent: str | None = None


def reference_answer(session: Session, model_id: int, text: str) -> str | None:
    query = (
        select(Feedback.correction)
        .where(
            Feedback.model_id == model_id,
            Feedback.input_key == input_key(text),
            Feedback.origin == ORIGIN_LABELLING,
            Feedback.status != FeedbackStatus.REJECTED,
            Feedback.correction.is_not(None),
        )
        .order_by(Feedback.id.desc())
        .limit(1)
    )
    return session.scalar(query)


def feedback_row(session: Session, item: Feedback) -> Row:
    if item.origin == ORIGIN_LABELLING:
        return Row(reference=item.correction, sent=suggestion(item))
    reference = reference_answer(session, item.model_id, item.input)
    return Row(answer=item.output, reference=reference, sent=suggestion(item))


def label_report(version: Version, split: str) -> dict[str, Any]:
    return (((version.metrics or {}).get(split) or {}).get("reports") or {}).get("label_accuracy") or {}


def evaluated(version: Version) -> bool:
    return version.status == VersionStatus.READY and any(label_report(version, split) for split in SPLITS)


def latest_evaluation(model: Model) -> Version | None:
    return max((version for version in model.versions if evaluated(version)), key=lambda v: v.number, default=None)


def confusions(version: Version) -> Counter[tuple[str, str]]:
    counts: Counter[tuple[str, str]] = Counter()
    for split in SPLITS:
        for item in label_report(version, split).get("confusion") or []:
            gold, predicted = item.get("gold"), item.get("predicted")
            if gold and predicted:
                counts[(str(gold), str(predicted))] += int(item.get("count") or 0)
    return counts


def ranked(counts: Counter[str]) -> list[str]:
    return [label for label, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]


def most_confused(version: Version, anchor: str, allowed: set[str]) -> str | None:
    together: Counter[str] = Counter()
    for (gold, predicted), count in confusions(version).items():
        if predicted == anchor:
            together[gold] += count
        elif gold == anchor:
            together[predicted] += count
    return next((label for label in ranked(together) if label in allowed), None)


def most_common(version: Version | None, known: set[str]) -> str | None:
    if version is None:
        return None
    support: Counter[str] = Counter()
    for split in SPLITS:
        for item in label_report(version, split).get("labels") or []:
            support[str(item.get("label"))] += int(item.get("support") or 0)
    return next((label for label in ranked(+support) if label in known), None)


def known_label(text: str | None, labels: Sequence[str]) -> str | None:
    return parse_label(text, labels) if text else None


def suggested_labels(model: Model, labels: Sequence[str], row: Row) -> list[Suggested]:
    if not labels:
        return []
    found: dict[str, list[str]] = {}

    def add(label: str | None, source: str) -> None:
        if label is not None:
            found.setdefault(label, []).append(source)

    answer = known_label(row.answer, labels)
    reference = known_label(row.reference, labels)
    add(answer, MODEL)
    add(reference, REFERENCE)
    evaluation = latest_evaluation(model)
    anchor = answer or reference
    if evaluation is not None and anchor is not None:
        add(most_confused(evaluation, anchor, set(labels) - set(found)), CONFUSED)
    if not found:
        add(known_label(row.sent, labels), SENT)
    if not found:
        add(most_common(evaluation, set(labels)), COMMON)
    if not found:
        add(labels[0], FIRST)
    return [Suggested(label=label, sources=tuple(sources)) for label, sources in found.items()]
