import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass

from minibrain.data.near import DEFAULT_THRESHOLD, normalized, repeats
from minibrain.data.personal import Part, Scanner, counted, highlighted, label_of, masked_text, within
from minibrain.data.splits import MIN_ROWS, STEADY_ROWS
from minibrain.tasks.examples import Example

CHECKS = ("duplicates", "conflicts", "balance", "leakage", "length", "personal_data", "near_duplicates")
QUICK_CHECKS = ("duplicates", "conflicts", "balance", "length", "personal_data")
HARD_STOPS = ("empty", "single_label")
LONG_TOKENS = 2048
CHARS_PER_TOKEN = 4
EXAMPLES = 5
TABLE_ROWS = 8
QUICK_TEXT_CHARS = 10_000_000
NAME_CHARS = 200_000
HIGHLIGHTS = 8
SAMPLES_PER_KIND = 2
NEAR_THRESHOLD = DEFAULT_THRESHOLD
NOT_A_GUARANTEE = "Detection reduces risk and is not a guarantee."

Rows = Sequence[tuple[str | None, str | None]]


@dataclass(frozen=True)
class CheckLimits:
    off: tuple[str, ...] = ()
    majority_share: float = 0.9
    min_label_rows: int = 10


@dataclass(frozen=True)
class Finding:
    check: str
    status: str
    title: str
    detail: str
    count: int = 0
    examples: tuple[str, ...] = ()
    rows: int = 0
    handled: bool = False
    columns: tuple[str, ...] = ()
    table: tuple[tuple[str, ...], ...] = ()
    entities: tuple[tuple[str, int, int], ...] = ()
    highlights: tuple[tuple[Part, ...], ...] = ()

    @property
    def signature(self) -> str:
        payload = json.dumps([self.check, self.status, self.count, list(self.examples)])
        return hashlib.sha256(payload.encode(), usedforsecurity=False).hexdigest()[:16]

    def as_dict(self) -> dict[str, object]:
        return asdict(self) | {
            "examples": list(self.examples),
            "columns": list(self.columns),
            "table": [list(row) for row in self.table],
            "entities": [
                {"entity": entity, "label": label_of(entity), "rows": rows, "values": values}
                for entity, rows, values in self.entities
            ],
            "highlights": [[asdict(part) for part in parts] for parts in self.highlights],
            "signature": self.signature,
        }


def clip(text: str, limit: int = 120) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else f"{flat[: limit - 1]}…"


def usable(rows: Rows) -> list[tuple[str, str]]:
    return [(text.strip(), label.strip()) for text, label in rows if text and label and text.strip() and label.strip()]


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}"


def agree(count: int, one: str, many: str) -> str:
    return one if count == 1 else many


def rows_to_train_on(rows: list[tuple[str, str]], examples: int) -> Finding:
    if not rows:
        return Finding(
            "empty",
            "blocked",
            "No rows to train on",
            "No row has both an input and an answer. Check the query's input and label columns, or its messages.",
        )
    if examples < MIN_ROWS:
        return Finding(
            "empty",
            "blocked",
            "Too few rows to train on",
            f"{plural(examples, 'row')} {agree(examples, 'is', 'are')} left after removing empty and repeated "
            f"inputs; training and scoring need at least {MIN_ROWS:,}.",
            count=examples,
        )
    if examples < STEADY_ROWS:
        return Finding(
            "empty",
            "warning",
            "Few rows to train on",
            f"{plural(examples, 'row')} with an input and an answer. Training works, but scores on so few "
            f"held-out rows are rough; {STEADY_ROWS:,} or more give steadier scores.",
            count=examples,
        )
    return Finding("empty", "ok", "Rows to train on", f"{plural(examples, 'row')} with an input and an answer.")


def label_rows(rows: list[tuple[str, str]], counted: Mapping[str, int] | None) -> Counter[str]:
    return Counter(counted) if counted is not None else Counter(label for _, label in rows)


def hard_stops(
    rows: list[tuple[str, str]], labelled: bool, examples: int, counted: Mapping[str, int] | None = None
) -> list[Finding]:
    labels = label_rows(rows, counted)
    empty = rows_to_train_on(rows, examples)
    if not labelled:
        return [empty]
    single = Finding("single_label", "ok", "More than one label", f"{plural(len(labels), 'label')}.")
    if len(labels) == 1:
        only = next(iter(labels))
        single = Finding(
            "single_label",
            "blocked",
            "Only one label",
            f"Every row has the label {only!r}; a model needs at least two labels to learn a choice.",
            count=1,
            examples=(only,),
        )
    return [empty, single]


def duplicates(rows: list[tuple[str, str]], _limits: CheckLimits, _splits: object) -> Finding:
    counts = Counter(text for text, _ in rows)
    repeated = [(text, times) for text, times in counts.most_common() if times > 1]
    extra = sum(times - 1 for _, times in repeated)
    if not repeated:
        return Finding("duplicates", "ok", "No repeated inputs", "Every input appears once.")
    return Finding(
        "duplicates",
        "warning",
        "Repeated inputs",
        f"{plural(extra, 'row')} {agree(extra, 'repeats', 'repeat')} an earlier input; "
        "training keeps the first of each.",
        count=extra,
        examples=tuple(f"{clip(text)} (x{times})" for text, times in repeated[:EXAMPLES]),
        rows=sum(times for _, times in repeated),
        handled=True,
        columns=("Input", "Rows"),
        table=tuple((clip(text), f"{times:,}") for text, times in repeated[:TABLE_ROWS]),
    )


def conflicts(rows: list[tuple[str, str]], _limits: CheckLimits, _splits: object) -> Finding:
    labels: dict[str, set[str]] = defaultdict(set)
    for text, label in rows:
        labels[text].add(label)
    clashing = [(text, sorted(found)) for text, found in labels.items() if len(found) > 1]
    if not clashing:
        return Finding("conflicts", "ok", "No conflicting labels", "Repeated inputs always carry the same label.")
    clashed = {text for text, _ in clashing}
    listed = sorted(clashing)
    return Finding(
        "conflicts",
        "warning",
        "Same input, different labels",
        f"{plural(len(clashing), 'input')} {agree(len(clashing), 'carries', 'carry')} more than one label, "
        "which teaches a model to guess.",
        count=len(clashing),
        examples=tuple(f"{clip(text)} → {', '.join(found)}" for text, found in listed[:EXAMPLES]),
        rows=sum(1 for text, _ in rows if text in clashed),
        columns=("Input", "Labels"),
        table=tuple((clip(text), ", ".join(found)) for text, found in listed[:TABLE_ROWS]),
    )


def balance(
    rows: list[tuple[str, str]],
    limits: CheckLimits,
    _splits: object,
    labelled: bool = True,
    counted: Mapping[str, int] | None = None,
) -> Finding:
    if not labelled:
        return Finding("balance", "skipped", "Label balance", "Not checked: the answers are not a set of labels.")
    counts = label_rows(rows, counted)
    if not counts:
        return Finding("balance", "ok", "Label balance", "No labels yet.")
    top, top_rows = counts.most_common(1)[0]
    share = top_rows / sum(counts.values())
    rare = sorted((label, size) for label, size in counts.items() if size < limits.min_label_rows)
    problems = []
    if share > limits.majority_share and len(counts) > 1:
        problems.append(f"{top!r} is {share:.0%} of rows, above the {limits.majority_share:.0%} limit")
    if rare:
        problems.append(
            f"{plural(len(rare), 'label')} {agree(len(rare), 'has', 'have')} fewer than {limits.min_label_rows} rows"
        )
    if not problems:
        return Finding(
            "balance",
            "ok",
            "Labels are balanced",
            f"The largest label is {share:.0%} of rows; every label has {limits.min_label_rows} rows or more.",
        )
    majority = share > limits.majority_share and len(counts) > 1
    listed = sorted(rare, key=lambda item: (item[1], item[0]))
    shown = [(top, top_rows)] if majority else []
    return Finding(
        "balance",
        "warning",
        "Unbalanced labels",
        sentence("; ".join(problems)) + ". A model learns rare labels poorly.",
        count=len(rare) + (1 if majority else 0),
        examples=tuple(f"{label}: {size}" for label, size in rare[:EXAMPLES]),
        rows=sum(size for _, size in rare) if rare else top_rows,
        columns=("Label", "Rows"),
        table=tuple((label, f"{size:,}") for label, size in [*shown, *listed][:TABLE_ROWS]),
    )


def leakage(_rows: list[tuple[str, str]], _limits: CheckLimits, splits: dict[str, list[Example]] | None) -> Finding:
    if splits is None:
        return Finding("leakage", "skipped", "Train and test overlap", "Not checked: too few rows to split.")
    trained = {normalized(example.input) for example in splits["train"] + splits["shots"]}
    tested = [example.input for example in splits["golden"] + splits["eval"] if normalized(example.input) in trained]
    if not tested:
        return Finding(
            "leakage", "ok", "No train and test overlap", "No test or held-out input also appears in training."
        )
    return Finding(
        "leakage",
        "warning",
        "Test rows also in training",
        f"{plural(len(tested), 'test or held-out input')} also {agree(len(tested), 'appears', 'appear')} in training "
        "after ignoring case, spacing and punctuation, so scores read higher than they are.",
        count=len(tested),
        examples=tuple(clip(text) for text in tested[:EXAMPLES]),
        rows=len(tested),
        columns=("Input",),
        table=tuple((clip(text),) for text in tested[:TABLE_ROWS]),
    )


def length(rows: list[tuple[str, str]], _limits: CheckLimits, _splits: object, raw: Rows = ()) -> Finding:
    empty = sum(1 for text, label in raw if label and label.strip() and not (text and text.strip()))
    long = [text for text, _ in rows if len(text) / CHARS_PER_TOKEN > LONG_TOKENS]
    if not empty and not long:
        return Finding("length", "ok", "Input lengths", f"Every input fits in about {LONG_TOKENS:,} tokens.")
    parts = []
    if empty:
        parts.append(
            f"{plural(empty, 'row')} {agree(empty, 'has', 'have')} a label but an empty input and "
            f"{agree(empty, 'is', 'are')} left out"
        )
    if long:
        parts.append(
            f"{plural(len(long), 'input')} {agree(len(long), 'runs', 'run')} past about {LONG_TOKENS:,} tokens "
            f"(estimated at {CHARS_PER_TOKEN} characters a token); training fits its sequence length to the longest "
            "example, so long ones raise the memory every step needs, and anything past the base model's context is cut"
        )
    longest = sorted(long, key=len, reverse=True)[:TABLE_ROWS]
    return Finding(
        "length",
        "warning",
        "Long inputs" if long and not empty else "Empty inputs" if empty and not long else "Empty or long inputs",
        sentence("; ".join(parts)) + ".",
        count=empty + len(long),
        examples=tuple(clip(text) for text in long[:EXAMPLES]),
        rows=empty + len(long),
        handled=not long,
        columns=("Input", "Tokens") if long else (),
        table=tuple((clip(text), f"~{round(len(text) / CHARS_PER_TOKEN):,}") for text in longest),
    )


def scanned_with(scan: Scanner, named: int, total: int, later: bool) -> str:
    patterns = "emails, phone numbers, card numbers and IBANs"
    if scan.model is not None:
        where = "every row" if named >= total else f"the first {named:,} of {total:,} rows"
        found = f"Names and places found with Presidio ({scan.model}) in {where}; {patterns} by pattern in every row."
    elif later:
        found = f"Pattern-based as you type: it finds {patterns}; names and places are looked for when it is saved."
    else:
        found = f"Pattern-based: it finds {patterns}, and can miss names and addresses."
    custom = f" Your patterns: {', '.join(item.name for item in scan.recognisers)}." if scan.recognisers else ""
    return f"{found}{custom} {NOT_A_GUARANTEE}"


def fakes_note(found: Sequence[str], faked: Sequence[str]) -> str:
    kinds = [kind for kind in found if kind in faked]
    if not kinds:
        return ""
    names = [counted(2, kind).split(" ", 1)[1] for kind in kinds]
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    return f" The {listed} are fakes the scrub step put in; the check cannot tell them from real ones."


def personal_data(
    rows: list[tuple[str, str]],
    _limits: CheckLimits,
    _splits: object,
    scan: Scanner | None = None,
    later: bool = False,
    faked: Sequence[str] = (),
) -> Finding:
    scan = scan or Scanner()
    texts = [text for text, _ in rows]
    found = scan.scan(texts, name_chars=NAME_CHARS)
    entity_rows: Counter[str] = Counter()
    entity_values: Counter[str] = Counter()
    sampled: Counter[str] = Counter()
    hits: list[str] = []
    table: list[tuple[str, str]] = []
    highlights: list[tuple[Part, ...]] = []
    rows_hit = 0
    for text, spans in zip(texts, found.spans, strict=True):
        if not spans:
            continue
        rows_hit += 1
        kinds = sorted({span.entity for span in spans}, key=label_of)
        entity_rows.update(kinds)
        entity_values.update(span.entity for span in spans)
        if len(hits) < EXAMPLES:
            hits.append(clip(masked_text(text, spans)))
        if len(table) < TABLE_ROWS:
            table.append((clip(masked_text(text, spans)), ", ".join(label_of(kind) for kind in kinds)))
        if len(highlights) < HIGHLIGHTS and any(sampled[kind] < SAMPLES_PER_KIND for kind in kinds):
            highlights.append(highlighted(text, spans))
            sampled.update(kinds)
    caveat = scanned_with(scan, found.named, len(texts), later)
    if not rows_hit:
        return Finding("personal_data", "ok", "No personal data found", caveat)
    ordered = sorted(entity_rows, key=lambda kind: (-entity_rows[kind], label_of(kind)))
    summary = ", ".join(counted(entity_rows[kind], kind) for kind in ordered)
    return Finding(
        "personal_data",
        "warning",
        "Possible personal data",
        f"{plural(rows_hit, 'row')} {agree(rows_hit, 'contains', 'contain')} {summary}."
        f"{fakes_note(ordered, faked)} {caveat}",
        count=rows_hit,
        examples=tuple(hits),
        rows=rows_hit,
        columns=("Input", "Found"),
        table=tuple(table),
        entities=tuple((kind, entity_rows[kind], entity_values[kind]) for kind in ordered),
        highlights=tuple(highlights),
    )


def near_duplicates(rows: list[tuple[str, str]], _limits: CheckLimits, _splits: object) -> Finding:
    texts = [text for text, _ in rows]
    taken = within(texts, QUICK_TEXT_CHARS)
    matched = repeats(texts[:taken], NEAR_THRESHOLD)
    pairs = [
        (texts[index], texts[other])
        for index, other in enumerate(matched)
        if other is not None and normalized(texts[index]) != normalized(texts[other])
    ]
    partial = f" Checked on the first {taken:,} of {len(texts):,} rows." if taken < len(texts) else ""
    if not pairs:
        return Finding(
            "near_duplicates",
            "ok",
            "No near-duplicate inputs",
            f"No input is {NEAR_THRESHOLD:.0%} alike or more to an earlier one.{partial}",
        )
    return Finding(
        "near_duplicates",
        "warning",
        "Near-duplicate inputs",
        f"{plural(len(pairs), 'row')} nearly {agree(len(pairs), 'repeats', 'repeat')} an earlier input, "
        f"{NEAR_THRESHOLD:.0%} alike or more once case and punctuation are ignored. Near copies add little to "
        "training and can land on both sides of the training and test split; Remove near duplicates in the "
        f"dataset's steps drops them.{partial}",
        count=len(pairs),
        examples=tuple(f"{clip(text)} ≈ {clip(other)}" for text, other in pairs[:EXAMPLES]),
        rows=len(pairs),
        columns=("Input", "Nearly repeats"),
        table=tuple((clip(text), clip(other)) for text, other in pairs[:TABLE_ROWS]),
    )


RUNNERS: dict[str, Callable[..., Finding]] = {
    "duplicates": duplicates,
    "conflicts": conflicts,
    "balance": balance,
    "leakage": leakage,
    "length": length,
    "personal_data": personal_data,
    "near_duplicates": near_duplicates,
}

TITLES = {
    "duplicates": "Repeated inputs",
    "conflicts": "Conflicting labels",
    "balance": "Label balance",
    "leakage": "Train and test overlap",
    "length": "Empty or long inputs",
    "personal_data": "Personal data",
    "near_duplicates": "Near-duplicate inputs",
}


TOO_MUCH_TEXT = "Checked when the version is saved: these rows hold too much text to scan as you type."


def run_checks(
    raw: Rows,
    splits: dict[str, list[Example]] | None,
    limits: CheckLimits,
    labelled: bool = True,
    examples: int | None = None,
    only: Sequence[str] = CHECKS,
    text_budget: int | None = None,
    label_counts: Mapping[str, int] | None = None,
    scan: Scanner | None = None,
    names_later: bool = False,
    faked: Sequence[str] = (),
) -> list[Finding]:
    rows = usable(raw)
    kept = examples if examples is not None else len({text for text, _ in rows})
    findings = hard_stops(rows, labelled, kept, label_counts)
    too_much = text_budget is not None and sum(len(text) for text, _ in rows) > text_budget
    for name in CHECKS:
        if name not in only:
            continue
        if name in limits.off:
            findings.append(Finding(name, "off", TITLES[name], "Turned off under Settings, Data."))
        elif name == "personal_data" and too_much:
            findings.append(Finding(name, "skipped", TITLES[name], TOO_MUCH_TEXT))
        elif name == "length":
            findings.append(length(rows, limits, splits, raw))
        elif name == "balance":
            findings.append(balance(rows, limits, splits, labelled, label_counts))
        elif name == "personal_data":
            findings.append(personal_data(rows, limits, splits, scan, names_later, faked))
        else:
            findings.append(RUNNERS[name](rows, limits, splits))
    return findings


def blocks_saving(finding: Finding) -> bool:
    too_few = finding.check == "empty" and finding.count > 0
    return finding.status == "blocked" and not too_few


def blocking(findings: Sequence[Finding]) -> Finding | None:
    return next((finding for finding in findings if blocks_saving(finding)), None)
