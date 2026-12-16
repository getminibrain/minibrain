import logging
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import regex

from minibrain.data.names_models import names_model
from minibrain.data.patterns import UNCHECKED, matches
from minibrain.data.sources import SourceError

PATTERN_ENTITIES = {
    "email address": "EMAIL_ADDRESS",
    "phone number": "PHONE_NUMBER",
    "card number": "CREDIT_CARD",
    "IBAN": "IBAN_CODE",
    "street address": "STREET_ADDRESS",
    "postcode": "POSTCODE",
    UNCHECKED: "PERSONAL_DATA",
}
NAME_ENTITIES = ("PERSON", "LOCATION")
UNCHECKED_ENTITY = PATTERN_ENTITIES[UNCHECKED]
LABELS = {
    "PERSON": "name",
    "LOCATION": "place",
    "EMAIL_ADDRESS": "email address",
    "PHONE_NUMBER": "phone number",
    "CREDIT_CARD": "card number",
    "IBAN_CODE": "IBAN",
    "STREET_ADDRESS": "street address",
    "POSTCODE": "postcode",
    "PERSONAL_DATA": "personal data",
}
BUILT_IN = tuple(LABELS)
LANGUAGE = "en"
OLDER_PIPELINE = r"\[W095\]"
UNUSED_PIPES = ["parser", "lemmatizer", "tagger", "attribute_ruler", "senter", "morphologizer"]
NAME_SCORE = 0.5
BATCH = 64
CUSTOM_NAME = regex.compile(r"[A-Z][A-Z0-9_]{1,39}")
PATTERN_CHARS = 500
MOST_RECOGNISERS = 20
MATCH_SECONDS = 0.5
WINDOW = 160
LEAD = 40

log = logging.getLogger("minibrain.data")


@dataclass(frozen=True, order=True)
class Span:
    start: int
    end: int
    entity: str


@dataclass(frozen=True)
class Recogniser:
    name: str
    pattern: str


def label_of(entity: str) -> str:
    return LABELS.get(entity) or entity.lower().replace("_", " ")


def counted(count: int, entity: str) -> str:
    label = label_of(entity)
    many = label if label.endswith("data") else f"{label}es" if label.endswith("s") else f"{label}s"
    return f"{count:,} {label if count == 1 else many}"


def mask_of(entity: str) -> str:
    return f"[{label_of(entity)}]"


@cache
def compiled(pattern: str) -> regex.Pattern[str]:
    try:
        return regex.compile(pattern)
    except regex.error as error:
        raise SourceError(f"The pattern {pattern!r} is not a valid regular expression: {error}") from error


def custom_name(name: str) -> str:
    return "_".join(name.strip().upper().split())


def checked_recogniser(item: Mapping[str, str], taken: set[str]) -> Recogniser:
    name = custom_name(str(item.get("name") or ""))
    pattern = str(item.get("pattern") or "")
    if not CUSTOM_NAME.fullmatch(name):
        raise SourceError(
            "Name a pattern with 2 to 40 letters, digits or underscores, starting with a letter, such as CUSTOMER_ID"
        )
    if name in BUILT_IN:
        raise SourceError(f"{name} is found already; name your pattern something else")
    if name in taken:
        raise SourceError(f"Two patterns are called {name}")
    if not pattern or len(pattern) > PATTERN_CHARS:
        raise SourceError(f"The pattern for {name} takes 1 to {PATTERN_CHARS} characters")
    if compiled(pattern).match("") is not None:
        raise SourceError(f"The pattern for {name} matches empty text; make it match at least one character")
    taken.add(name)
    return Recogniser(name=name, pattern=pattern)


def checked_recognisers(items: Iterable[Mapping[str, str]]) -> tuple[Recogniser, ...]:
    listed = list(items)
    if len(listed) > MOST_RECOGNISERS:
        raise SourceError(f"A dataset takes at most {MOST_RECOGNISERS} patterns")
    taken: set[str] = set()
    return tuple(checked_recogniser(item, taken) for item in listed)


def stored_recognisers(items: Iterable[Mapping[str, str]] | None) -> list[dict[str, str]]:
    return [{"name": item.name, "pattern": item.pattern} for item in checked_recognisers(items or [])]


def recognisers_of(items: Iterable[Mapping[str, Any]] | None) -> tuple[Recogniser, ...]:
    return tuple(Recogniser(name=str(item["name"]), pattern=str(item["pattern"])) for item in items or [])


def pattern_spans(text: str) -> list[Span]:
    return [Span(found.start, found.end, PATTERN_ENTITIES[name]) for name, found in matches(text)]


def custom_spans(text: str, recognisers: Sequence[Recogniser]) -> list[Span]:
    found: list[Span] = []
    for recogniser in recognisers:
        try:
            hits = list(compiled(recogniser.pattern).finditer(text, timeout=MATCH_SECONDS))
        except TimeoutError as error:
            raise SourceError(f"The pattern for {recogniser.name} takes too long on a row; make it simpler") from error
        found += [Span(hit.start(), hit.end(), recogniser.name) for hit in hits if hit.end() > hit.start()]
    return found


def merged(spans: Iterable[Span], rank: Mapping[str, int] | None = None) -> list[Span]:
    kept: list[Span] = []
    for span in sorted(spans, key=lambda item: (item.start, item.start - item.end)):
        if not kept or span.start >= kept[-1].end:
            kept.append(span)
            continue
        last = kept[-1]
        stronger = rank is not None and rank.get(span.entity, 0) > rank.get(last.entity, 0)
        kept[-1] = Span(last.start, max(last.end, span.end), span.entity if stronger else last.entity)
    return kept


def pipeline(path: Path) -> Any:
    import spacy

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=OLDER_PIPELINE)
        return spacy.load(path, exclude=UNUSED_PIPES)


class NameFinder:
    def __init__(self, path: Path) -> None:
        from presidio_analyzer import AnalyzerEngine, BatchAnalyzerEngine, RecognizerRegistry
        from presidio_analyzer.nlp_engine import SpacyNlpEngine
        from presidio_analyzer.predefined_recognizers import SpacyRecognizer

        model = path.name
        engine = SpacyNlpEngine(models=[{"lang_code": LANGUAGE, "model_name": model}])
        engine.nlp = {LANGUAGE: pipeline(path)}
        registry = RecognizerRegistry(supported_languages=[LANGUAGE])
        registry.add_recognizer(SpacyRecognizer(supported_entities=list(NAME_ENTITIES)))
        analyzer = AnalyzerEngine(nlp_engine=engine, registry=registry, supported_languages=[LANGUAGE])
        self.model = model
        self.batch = BatchAnalyzerEngine(analyzer)

    def spans(self, texts: Sequence[str]) -> list[list[Span]]:
        found = self.batch.analyze_iterator(
            list(texts),
            language=LANGUAGE,
            batch_size=BATCH,
            entities=list(NAME_ENTITIES),
            score_threshold=NAME_SCORE,
        )
        return [[Span(item.start, item.end, item.entity_type) for item in results] for results in found]


@cache
def finder_at(path: Path) -> NameFinder | None:
    try:
        return NameFinder(path)
    except (ImportError, OSError, ValueError) as error:
        log.warning(
            "Presidio could not load the spaCy model in %s, so names and places are not looked for: %s", path, error
        )
        return None


def name_finder(home: Path | None) -> NameFinder | None:
    found = names_model(home)
    return finder_at(found.path) if found is not None else None


@dataclass(frozen=True)
class Scan:
    spans: list[list[Span]]
    named: int


@dataclass(frozen=True)
class Scanner:
    recognisers: tuple[Recogniser, ...] = ()
    finder: NameFinder | None = None

    @property
    def model(self) -> str | None:
        return self.finder.model if self.finder is not None else None

    def scan(self, texts: Sequence[str], name_chars: int | None = None, rank: Mapping[str, int] | None = None) -> Scan:
        named = len(texts) if name_chars is None else within(texts, name_chars)
        names = self.finder.spans(texts[:named]) if self.finder is not None and named else []
        names += [[] for _ in range(len(texts) - len(names))]
        spans = [
            merged(
                [
                    span
                    for span in [*pattern_spans(text), *custom_spans(text, self.recognisers), *found]
                    if rank is None or span.entity in rank
                ],
                rank,
            )
            for text, found in zip(texts, names, strict=True)
        ]
        return Scan(spans=spans, named=named if self.finder is not None else 0)

    def spans(self, texts: Sequence[str]) -> list[list[Span]]:
        return self.scan(texts).spans


def within(texts: Sequence[str], chars: int) -> int:
    total = 0
    for index, text in enumerate(texts):
        total += len(text)
        if total > chars:
            return index
    return len(texts)


def scanner(recognisers: Sequence[Recogniser] = (), names: bool = True, home: Path | None = None) -> Scanner:
    return Scanner(tuple(recognisers), name_finder(home) if names else None)


def replaced(text: str, spans: Sequence[Span], value: Any) -> str:
    pieces: list[str] = []
    position = 0
    for span in sorted(spans):
        if span.start < position:
            continue
        pieces += [text[position : span.start], str(value(span, text[span.start : span.end]))]
        position = span.end
    pieces.append(text[position:])
    return "".join(pieces)


def masked_text(text: str, spans: Sequence[Span]) -> str:
    return replaced(text, spans, lambda span, _found: mask_of(span.entity))


@dataclass(frozen=True)
class Part:
    text: str
    entity: str | None = None


def flat(text: str) -> str:
    return text.replace("\r", " ").replace("\n", " ").replace("\t", " ")


def highlighted(text: str, spans: Sequence[Span]) -> tuple[Part, ...]:
    first = spans[0]
    start = max(0, first.start - LEAD)
    end = min(len(text), max(start + WINDOW, first.end))
    parts: list[Part] = [Part("…")] if start > 0 else []
    position = start
    for span in spans:
        if span.start < position or span.end > end:
            continue
        if span.start > position:
            parts.append(Part(flat(text[position : span.start])))
        parts.append(Part(flat(text[span.start : span.end]), span.entity))
        position = span.end
    if position < end:
        parts.append(Part(flat(text[position:end])))
    if end < len(text):
        parts.append(Part("…"))
    return tuple(parts)
