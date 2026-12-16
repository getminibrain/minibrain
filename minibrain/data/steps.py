import json
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from minibrain.data.fakes import Faker
from minibrain.data.near import DEFAULT_THRESHOLD, repeats
from minibrain.data.personal import (
    CUSTOM_NAME,
    NAME_ENTITIES,
    UNCHECKED_ENTITY,
    Recogniser,
    Span,
    counted,
    mask_of,
    replaced,
    scanner,
)
from minibrain.data.sources import ExampleRow, SourceError
from minibrain.tasks.examples import USER, Turn, encode_turns, turns_of
from minibrain.wording import plural

STRIP_HTML = "strip_html"
CHUNK = "chunk"
PII_SCRUB = "pii_scrub"
DEDUPE_NEAR = "dedupe_near"
ORDER = (STRIP_HTML, PII_SCRUB, CHUNK, DEDUPE_NEAR)
KEEP = "keep"
MASK = "mask"
FAKE = "fake"
DROP = "drop"
ACTIONS = (KEEP, MASK, FAKE, DROP)
STRENGTH = {MASK: 1, FAKE: 1, DROP: 2}
CHUNK_SIZE = 2_000
CHUNK_OVERLAP = 200
SIZES = (200, 100_000)
THRESHOLDS = (0.5, 1.0)
CONFIG_KEYS = ("step", "size", "overlap", "actions", "threshold")
MARKUP = re.compile(r"<[A-Za-z!/][^>]*>|&(?:#\d+|#x[0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);")
BLOCKS = frozenset(
    {"p", "div", "br", "li", "tr", "td", "th", "ul", "ol", "table", "section", "article", "blockquote", "pre", "hr"}
    | {f"h{level}" for level in range(1, 7)}
)
SKIPPED = frozenset({"script", "style", "noscript", "template", "head"})
SEPARATORS = ("\n\n", "\n", ". ", " ")
NAMES_UNSEEN = "Names and places are not looked for: no names model is downloaded under Settings, Data."

Step = dict[str, Any]


def whole(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise SourceError(f"{name} takes a whole number from {low:,} to {high:,}")
    return value


def checked_chunk(item: Mapping[str, Any]) -> Step:
    size = whole(item.get("size", CHUNK_SIZE), "The chunk size", *SIZES)
    overlap = whole(item.get("overlap", CHUNK_OVERLAP), "The chunk overlap", 0, size // 2)
    return {"step": CHUNK, "size": size, "overlap": overlap}


def checked_actions(item: Mapping[str, Any]) -> Step:
    actions = item.get("actions") or {}
    if not isinstance(actions, Mapping):
        raise SourceError("pii_scrub takes an action per kind of personal data")
    found: dict[str, str] = {}
    for entity, action in actions.items():
        if not CUSTOM_NAME.fullmatch(str(entity)):
            raise SourceError(f"{entity!r} is not a kind of personal data, such as PERSON or EMAIL_ADDRESS")
        if action not in ACTIONS:
            raise SourceError(f"The action for {entity} is one of {', '.join(ACTIONS)}")
        found[str(entity)] = str(action)
    return {"step": PII_SCRUB, "actions": dict(sorted(found.items()))}


def checked_threshold(item: Mapping[str, Any]) -> Step:
    value = item.get("threshold", DEFAULT_THRESHOLD)
    low, high = THRESHOLDS
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        raise SourceError(f"The near-duplicate threshold is a share from {low:g} to {high:g}")
    return {"step": DEDUPE_NEAR, "threshold": round(float(value), 2)}


CHECKERS: dict[str, Callable[[Mapping[str, Any]], Step]] = {
    STRIP_HTML: lambda _item: {"step": STRIP_HTML},
    CHUNK: checked_chunk,
    PII_SCRUB: checked_actions,
    DEDUPE_NEAR: checked_threshold,
}


def checked_steps(items: Sequence[Mapping[str, Any]] | None) -> list[Step]:
    found: dict[str, Step] = {}
    for item in items or []:
        name = item.get("step")
        if name not in CHECKERS:
            raise SourceError(f"{name!r} is not a built-in step; pick from {', '.join(ORDER)}")
        if name in found:
            raise SourceError(f"{name} is listed twice")
        found[str(name)] = CHECKERS[str(name)](item)
    return [found[name] for name in ORDER if name in found]


def config_of(item: Mapping[str, Any]) -> Step:
    return {key: item[key] for key in CONFIG_KEYS if key in item}


@dataclass(frozen=True)
class Effect:
    step: str
    rows_in: int
    rows_out: int
    changed: int
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Row:
    turns: tuple[Turn, ...] | None
    input: str | None
    expected: str | None
    raw: ExampleRow
    changed_by: tuple[str, ...] = ()
    rebuilt: bool = False

    def encoded(self) -> ExampleRow:
        if not self.changed_by and not self.rebuilt:
            return self.raw
        messages = encode_turns(self.turns) if self.turns is not None else None
        return (messages, self.input, self.expected)

    def marked(self, step: str) -> "Row":
        return self if step in self.changed_by else replace(self, changed_by=(*self.changed_by, step))


def input_of(turns: Sequence[Turn]) -> str:
    if len(turns) == 1:
        return turns[0].content
    return "\n".join(f"{turn.role}: {turn.content}" for turn in turns)


def row_of(raw: ExampleRow) -> Row:
    messages, text, expected = raw
    return Row(turns=turns_of(messages) if messages else None, input=text, expected=expected, raw=raw)


def rewritten(row: Row, change: Callable[[str], str], answer: Callable[[str], str] | None = None) -> Row:
    turns = tuple(Turn(turn.role, change(turn.content)) for turn in row.turns) if row.turns is not None else None
    text = input_of(turns) if turns else (change(row.input) if row.input else row.input)
    expected = (answer or change)(row.expected) if row.expected else row.expected
    return replace(row, turns=turns, input=text, expected=expected)


def same_text(left: Row, right: Row) -> bool:
    return (left.turns, left.input, left.expected) == (right.turns, right.input, right.expected)


class PlainText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIPPED:
            self.skipping += 1
        elif tag in BLOCKS:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED:
            self.skipping = max(0, self.skipping - 1)
        elif tag in BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.parts.append(data)


def without_html(text: str) -> str:
    if not MARKUP.search(text):
        return text
    parser = PlainText()
    parser.feed(text)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).split("\n")]
    kept = [line for index, line in enumerate(lines) if line or (index > 0 and lines[index - 1])]
    return "\n".join(kept).strip()


def is_json(text: str) -> bool:
    try:
        return isinstance(json.loads(text), dict | list)
    except ValueError:
        return False


def answer_without_html(text: str) -> str:
    return text if is_json(text) else without_html(text)


def strip_html(rows: list[Row], _config: Step, _context: "Context") -> tuple[list[Row], str]:
    out = []
    for row in rows:
        found = rewritten(row, without_html, answer_without_html)
        out.append(row if same_text(found, row) else found.marked(STRIP_HTML))
    changed = sum(1 for row in out if STRIP_HTML in row.changed_by)
    detail = f"Removed HTML from {plural(changed, 'row')}." if changed else "No HTML found."
    return out, detail


def boundary(text: str, start: int, end: int) -> int:
    floor = start + (end - start) // 2
    for separator in SEPARATORS:
        found = text.rfind(separator, floor, end)
        if found >= 0:
            return found + len(separator)
    return end


def next_start(text: str, start: int, end: int, overlap: int) -> int:
    if overlap <= 0:
        return end
    begin = max(start + 1, end - overlap)
    space = text.find(" ", begin, end)
    return space + 1 if space >= 0 else begin


def pieces(text: str, size: int, overlap: int) -> list[str]:
    if len(text) <= size:
        return [text]
    found: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            end = boundary(text, start, end)
        piece = text[start:end].strip()
        if piece:
            found.append(piece)
        if end >= len(text):
            break
        start = next_start(text, start, end, overlap)
    return found


def chunked(row: Row, size: int, overlap: int) -> list[Row]:
    if not row.turns or row.turns[-1].role != USER:
        return [row]
    split = pieces(row.turns[-1].content, size, overlap)
    if len(split) <= 1:
        return [row]
    return [
        replace(row, turns=(turns := (*row.turns[:-1], Turn(USER, piece))), input=input_of(turns)).marked(CHUNK)
        for piece in split
    ]


def chunk(rows: list[Row], config: Step, _context: "Context") -> tuple[list[Row], str]:
    out: list[Row] = []
    split = 0
    for row in rows:
        found = chunked(row, int(config["size"]), int(config["overlap"]))
        split += len(found) > 1
        out += found
    if not split:
        return out, f"No input is longer than {int(config['size']):,} characters."
    return out, (
        f"Split {plural(split, 'input')} longer than {int(config['size']):,} characters; "
        f"{plural(len(rows), 'row')} became {len(out):,}."
    )


def texts_of(row: Row) -> list[str]:
    turns = [turn.content for turn in row.turns] if row.turns is not None else []
    text = [row.input] if not row.turns and row.input else []
    return [*turns, *text, *([row.expected] if row.expected else [])]


@dataclass
class Scrubbing:
    actions: dict[str, str]
    faker: Faker
    counted: Counter[tuple[str, str]]
    real: set[str]

    def value(self, span: Span, found: str) -> str:
        action = self.actions[span.entity]
        self.counted[(span.entity, action)] += 1
        return mask_of(span.entity) if action == MASK else self.faker.fake(span.entity, found, self.real)


def scrubbed_row(row: Row, spans: list[list[Span]], scrubbing: Scrubbing) -> Row | None:
    acted = [[span for span in found if span.entity in scrubbing.actions] for found in spans]
    dropping = [span for found in acted for span in found if scrubbing.actions[span.entity] == DROP]
    if dropping:
        for span in dropping:
            scrubbing.counted[(span.entity, DROP)] += 1
        return None
    if not any(acted):
        return row
    remaining = iter(acted)

    def change(text: str) -> str:
        return replaced(text, next(remaining), scrubbing.value)

    return rewritten(row, change).marked(PII_SCRUB)


def rebuilt(row: Row) -> Row:
    return replace(row, input=input_of(row.turns) if row.turns else row.input, rebuilt=True)


def scrub_summary(found: Counter[tuple[str, str]], dropped: int, unseen: bool) -> str:
    parts = []
    for (entity, action), times in sorted(found.items()):
        if action == FAKE:
            parts.append(f"replaced {counted(times, entity)} with fakes")
        elif action == MASK:
            parts.append(f"masked {counted(times, entity)}")
    if dropped:
        parts.append(f"dropped {plural(dropped, 'row')}")
    text = (", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]) if parts else ""
    summary = f"{text[:1].upper()}{text[1:]}." if text else "Found nothing to scrub."
    return f"{summary} {NAMES_UNSEEN}" if unseen else summary


def pii_scrub(rows: list[Row], config: Step, context: "Context") -> tuple[list[Row], str]:
    actions = {entity: action for entity, action in config["actions"].items() if action != KEEP}
    if not actions:
        return rows, "Every kind of personal data is kept."
    names = any(entity in NAME_ENTITIES for entity in actions)
    custom = [item for item in context.recognisers if item.name in actions]
    actions.setdefault(UNCHECKED_ENTITY, DROP if DROP in actions.values() else MASK)
    found = scanner(custom, names=names, home=context.home)
    texts = [texts_of(row) for row in rows]
    every = [text for group in texts for text in group]
    flat = found.scan(every, rank={entity: STRENGTH[action] for entity, action in actions.items()}).spans
    real = {text[span.start : span.end] for text, spans in zip(every, flat, strict=True) for span in spans}
    scrubbing = Scrubbing(actions=actions, faker=context.faker, counted=Counter(), real=real)
    out: list[Row] = []
    position = 0
    for row, group in zip(rows, texts, strict=True):
        spans = flat[position : position + len(group)]
        position += len(group)
        kept = scrubbed_row(row, spans, scrubbing)
        if kept is not None:
            out.append(rebuilt(kept))
    unseen = names and found.finder is None
    return out, scrub_summary(scrubbing.counted, len(rows) - len(out), unseen)


def scrubbed_counts(
    counts: Sequence[tuple[str, int]], steps: Sequence[Step], context: "Context"
) -> list[tuple[str, int]]:
    scrubs = [step for step in steps if step["step"] == PII_SCRUB]
    if not scrubs:
        return list(counts)
    applied = apply_steps([(None, label, None) for label, _ in counts], scrubs, context)
    kept = {source[1]: row[1] or "" for source, row in zip(applied.sources, applied.rows, strict=True)}
    found: Counter[str] = Counter()
    for label, rows in counts:
        if label in kept:
            found[kept[label]] += rows
    return sorted(found.items(), key=lambda item: (-item[1], item[0]))


def dedupe_near(rows: list[Row], config: Step, _context: "Context") -> tuple[list[Row], str]:
    threshold = float(config["threshold"])
    matched = repeats([row.input or "" for row in rows], threshold)
    out = [row for row, match in zip(rows, matched, strict=True) if match is None]
    dropped = len(rows) - len(out)
    if not dropped:
        return out, f"No near duplicates at {threshold:.0%} alike."
    return out, f"Dropped {plural(dropped, 'row')} that nearly repeat an earlier one, {threshold:.0%} alike or more."


@dataclass(frozen=True)
class Context:
    faker: Faker
    recognisers: tuple[Recogniser, ...] = ()
    home: Path | None = None


RUNNERS: dict[str, Callable[[list[Row], Step, Context], tuple[list[Row], str]]] = {
    STRIP_HTML: strip_html,
    CHUNK: chunk,
    PII_SCRUB: pii_scrub,
    DEDUPE_NEAR: dedupe_near,
}


@dataclass(frozen=True)
class Applied:
    rows: list[ExampleRow]
    effects: list[Effect]
    changed_by: list[tuple[str, ...]]
    sources: list[ExampleRow]

    def recorded(self, steps: Sequence[Step]) -> list[dict[str, Any]]:
        return [config_of(step) | effect.as_dict() for step, effect in zip(steps, self.effects, strict=True)]


def apply_steps(raw: Sequence[ExampleRow], steps: Sequence[Step], context: Context) -> Applied:
    rows = [row_of(item) for item in raw]
    effects: list[Effect] = []
    for step in steps:
        before = len(rows)
        rows, detail = RUNNERS[step["step"]](rows, step, context)
        changed = sum(1 for row in rows if step["step"] in row.changed_by)
        effects.append(Effect(step["step"], before, len(rows), changed, detail))
    return Applied(
        rows=[row.encoded() for row in rows],
        effects=effects,
        changed_by=[row.changed_by for row in rows],
        sources=[row.raw for row in rows],
    )
