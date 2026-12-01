import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
CHARACTERS_PER_TOKEN = 4
HEADER = "Sources:"


@dataclass(frozen=True)
class Source:
    number: int
    title: str
    document: str
    chunk: int
    text: str
    score: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "title": self.title,
            "document": self.document,
            "chunk": self.chunk,
            "text": self.text,
            "score": self.score,
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Source":
        return Source(
            number=int(data["number"]),
            title=str(data.get("title") or ""),
            document=str(data.get("document") or ""),
            chunk=int(data.get("chunk") or 0),
            text=str(data.get("text") or ""),
            score=float(data.get("score") or 0.0),
        )


def entry(source: Source) -> str:
    return f"[{source.number}] {source.title}\n{source.text}"


def rendered(sources: Sequence[Source]) -> str:
    return "\n\n".join([HEADER, *(entry(source) for source in sources)]) if sources else ""


def cost(source: Source) -> int:
    return -(-len(entry(source)) // CHARACTERS_PER_TOKEN) + 2


def fitted(candidates: Sequence[Source], budget: int, most: int) -> list[Source]:
    kept: list[Source] = []
    spent = 0
    for source in candidates:
        if len(kept) == most:
            break
        if spent + cost(source) > budget:
            continue
        kept.append(Source(len(kept) + 1, source.title, source.document, source.chunk, source.text, source.score))
        spent += cost(source)
    return kept


def cited(answer: str, count: int) -> list[int]:
    found = [int(part) for match in CITATION.finditer(answer) for part in match.group(1).split(",")]
    return sorted({number for number in found if 1 <= number <= count})


def citing_sentences(answer: str, number: int) -> list[str]:
    return [
        sentence
        for sentence in SENTENCE.split(answer)
        if number in {int(part) for match in CITATION.finditer(sentence) for part in match.group(1).split(",")}
    ]


def with_sources(instructions: str, sources: Sequence[Source]) -> str:
    block = rendered(sources)
    return "\n\n".join(part for part in (instructions, block) if part)


def sources_of(records: Sequence[dict[str, Any]] | None) -> tuple[Source, ...]:
    return tuple(Source.from_dict(record) for record in records or ())
