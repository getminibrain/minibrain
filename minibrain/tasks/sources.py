import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
CHARACTERS_PER_TOKEN = 4
HEADER = "Sources:"
GAP = "\n\n"
LINE = "\n"
OPEN = "["
CLOSE = "] "
OPENING = f"{GAP}{HEADER}{GAP}"


@dataclass(frozen=True)
class Source:
    number: int
    title: str
    document: str
    chunk: int
    text: str
    score: float = 0.0
    page: int | None = None

    def as_dict(self) -> dict[str, Any]:
        found: dict[str, Any] = {
            "number": self.number,
            "title": self.title,
            "document": self.document,
            "chunk": self.chunk,
            "text": self.text,
            "score": self.score,
        }
        return found if self.page is None else found | {"page": self.page}

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Source":
        return Source(
            number=int(data["number"]),
            title=str(data.get("title") or ""),
            document=str(data.get("document") or ""),
            chunk=int(data.get("chunk") or 0),
            text=str(data.get("text") or ""),
            score=float(data.get("score") or 0.0),
            page=int(data["page"]) if isinstance(data.get("page"), int) else None,
        )


def label(number: int) -> str:
    return f"{OPEN}{number}{CLOSE}"


def entry(source: Source) -> str:
    return f"{label(source.number)}{source.title}{LINE}{source.text}"


def rendered(sources: Sequence[Source]) -> str:
    return GAP.join([HEADER, *(entry(source) for source in sources)]) if sources else ""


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
        kept.append(replace(source, number=len(kept) + 1))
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


def with_sources(text: str, sources: Sequence[Source]) -> str:
    block = rendered(sources)
    return GAP.join(part for part in (text, block) if part)


def passage(number: int, part: str) -> Source:
    title, _, text = part[len(label(number)) :].partition(LINE)
    return Source(number, title, "", 0, text)


def passages_in(text: str) -> tuple[str, tuple[Source, ...]]:
    start = text.find(f"{OPENING}{label(1)}")
    if start <= 0:
        return text, ()
    question, rest = text[:start], text[start + len(OPENING) :]
    found: list[Source] = []
    while rest:
        number = len(found) + 1
        end = rest.find(f"{GAP}{label(number + 1)}")
        part, rest = (rest, "") if end < 0 else (rest[:end], rest[end + len(GAP) :])
        found.append(passage(number, part))
    sources = tuple(found)
    return (question, sources) if with_sources(question, sources) == text else (text, ())


def sources_of(records: Sequence[dict[str, Any]] | None) -> tuple[Source, ...]:
    return tuple(Source.from_dict(record) for record in records or ())
