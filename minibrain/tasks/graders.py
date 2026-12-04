import hashlib
import json
import re
import statistics
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from minibrain.serve.structured import same, violation
from minibrain.sql.results import Comparison, Outcome, compare
from minibrain.sql.statements import normalized_sql, ordered, query_key
from minibrain.tasks.contracts import TEXT, Contract, answer_of, parse_json, parse_label
from minibrain.tasks.examples import Example
from minibrain.tasks.sources import Source, cited, citing_sentences

MISTAKES = 20
WORD = re.compile(r"\w+")
SUPPORT_SHARE = 0.5
CONTENT_WORD = 4


class GraderError(ValueError):
    pass


@dataclass(frozen=True)
class Scored:
    example: Example
    answer: str
    scores: dict[str, float]


@dataclass(frozen=True)
class Summary:
    metrics: dict[str, float]
    report: dict[str, Any] = field(default_factory=dict)


class Grader(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def version(self) -> int: ...

    @property
    def metrics(self) -> tuple[str, ...]: ...

    def score(self, answer: str, example: Example) -> dict[str, float]: ...

    def summarize(self, scored: Sequence[Scored]) -> Summary: ...


def mean_of(values: Sequence[float]) -> float:
    return statistics.mean(values) if values else 0.0


def latency(seconds: Sequence[float]) -> dict[str, float]:
    milliseconds = [value * 1000 for value in seconds]
    if len(milliseconds) < 2:
        value = milliseconds[0] if milliseconds else 0.0
        return {"p50_ms": value, "p95_ms": value}
    return {
        "p50_ms": statistics.median(milliseconds),
        "p95_ms": statistics.quantiles(milliseconds, n=20, method="inclusive")[-1],
    }


def mean_summary(metrics: Sequence[str], scored: Sequence[Scored]) -> Summary:
    found = {name: [row.scores[name] for row in scored if name in row.scores] for name in metrics}
    return Summary({name: statistics.mean(values) for name, values in found.items() if values})


@dataclass(frozen=True)
class ExactMatch:
    name: str = "exact_match"
    version: int = 1
    metrics: tuple[str, ...] = ("exact_match",)

    def score(self, answer: str, example: Example) -> dict[str, float]:
        return {"exact_match": float(answer.strip() == example.expected.strip())}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        return mean_summary(self.metrics, scored)


def label_f1(label: str, pairs: Sequence[tuple[str, str | None]]) -> float:
    true_positive = sum(gold == label and predicted == label for gold, predicted in pairs)
    false_positive = sum(gold != label and predicted == label for gold, predicted in pairs)
    false_negative = sum(gold == label and predicted != label for gold, predicted in pairs)
    denominator = 2 * true_positive + false_positive + false_negative
    return 2 * true_positive / denominator if denominator else 0.0


def ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def label_scores(labels: Sequence[str], pairs: Sequence[tuple[str, str | None]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for label in sorted(set(labels) | {gold for gold, _ in pairs}):
        support = sum(gold == label for gold, _ in pairs)
        predicted = sum(guess == label for _, guess in pairs)
        correct = sum(gold == label and guess == label for gold, guess in pairs)
        found.append(
            {
                "label": label,
                "support": support,
                "predicted": predicted,
                "correct": correct,
                "precision": ratio(correct, predicted),
                "recall": ratio(correct, support),
                "f1": ratio(2 * correct, support + predicted),
            }
        )
    return found


def confusion(pairs: Sequence[tuple[str, str | None]]) -> list[dict[str, Any]]:
    counts = Counter((gold, guess) for gold, guess in pairs if gold != guess)
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0][0], item[0][1] or ""))
    return [{"gold": gold, "predicted": guess, "count": count} for (gold, guess), count in ordered]


@dataclass(frozen=True)
class LabelAccuracy:
    labels: tuple[str, ...]
    name: str = "label_accuracy"
    version: int = 1
    metrics: tuple[str, ...] = ("label_accuracy", "macro_f1")

    def score(self, answer: str, example: Example) -> dict[str, float]:
        return {"label_accuracy": float(parse_label(answer, self.labels) == example.expected)}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        pairs = [(row.example.expected, parse_label(row.answer, self.labels)) for row in scored]
        seen = {gold for gold, _ in pairs} | {label for _, label in pairs if label is not None}
        accuracy = sum(gold == label for gold, label in pairs) / len(pairs) if pairs else 0.0
        macro = statistics.mean(label_f1(label, pairs) for label in seen) if seen else 0.0
        report = {"labels": label_scores(self.labels, pairs), "confusion": confusion(pairs)}
        return Summary({"label_accuracy": accuracy, "macro_f1": macro}, report)


@dataclass(frozen=True)
class JsonValid:
    schema: dict[str, Any] | None = None
    name: str = "json_valid"
    version: int = 1
    metrics: tuple[str, ...] = ("json_valid",)

    def score(self, answer: str, example: Example) -> dict[str, float]:
        parsed, value = parse_json(answer)
        matches = parsed and (self.schema is None or violation(self.schema, value) is None)
        return {"json_valid": float(matches)}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        return mean_summary(self.metrics, scored)


def json_object(text: str) -> dict[str, Any] | None:
    parsed, value = parse_json(text)
    return value if parsed and isinstance(value, dict) else None


@dataclass(frozen=True)
class FieldCheck:
    field: str
    expected: Any
    answer: Any
    right: bool


def schema_fields(contract: Contract) -> tuple[str, ...]:
    if contract.labels is not None or not isinstance(contract.schema, dict):
        return ()
    properties = contract.schema.get("properties")
    return tuple(str(name) for name in properties) if isinstance(properties, dict) else ()


@dataclass(frozen=True)
class JsonFieldMatch:
    fields: tuple[str, ...] = ()
    name: str = "json_field_match"
    version: int = 2
    metrics: tuple[str, ...] = ("json_field_match",)

    def compared(self, expected: dict[str, Any]) -> tuple[str, ...]:
        return self.fields or tuple(sorted(expected))

    def checks(self, answer: str, example: Example) -> list[FieldCheck]:
        expected = json_object(example.expected) or {}
        found = json_object(answer)
        return [
            FieldCheck(
                name,
                expected.get(name),
                None if found is None else found.get(name),
                found is not None and same(found.get(name), expected.get(name)),
            )
            for name in self.compared(expected)
        ]

    def matches(self, answer: str, example: Example) -> dict[str, bool]:
        return {check.field: check.right for check in self.checks(answer, example)}

    def score(self, answer: str, example: Example) -> dict[str, float]:
        matched = self.matches(answer, example)
        return {"json_field_match": mean_of([float(value) for value in matched.values()]) if matched else 0.0}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        per_field: dict[str, list[float]] = {}
        all_right: list[float] = []
        for row in scored:
            matched = self.matches(row.answer, row.example)
            all_right.append(float(bool(matched) and all(matched.values())))
            for name, right in matched.items():
                per_field.setdefault(name, []).append(float(right))
        ordered = per_field.items() if self.fields else sorted(per_field.items())
        report = {
            "fields": [{"field": name, "accuracy": mean_of(values)} for name, values in ordered],
            "all_right": mean_of(all_right),
        }
        return Summary(mean_summary(self.metrics, scored).metrics, report)


def words(text: str) -> list[str]:
    return WORD.findall(text.lower())


def token_f1(answer: str, expected: str) -> float:
    found, wanted = Counter(words(answer)), Counter(words(expected))
    if not found and not wanted:
        return 1.0
    common = sum((found & wanted).values())
    if not common:
        return 0.0
    precision, recall = common / sum(found.values()), common / sum(wanted.values())
    return 2 * precision * recall / (precision + recall)


@dataclass(frozen=True)
class TextSimilarity:
    name: str = "text_similarity"
    version: int = 1
    metrics: tuple[str, ...] = ("text_similarity",)

    def score(self, answer: str, example: Example) -> dict[str, float]:
        return {"text_similarity": token_f1(answer, example.expected)}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        return mean_summary(self.metrics, scored)


@dataclass(frozen=True)
class SqlMatch:
    name: str = "sql_match"
    version: int = 1
    metrics: tuple[str, ...] = ("sql_match",)

    def score(self, answer: str, example: Example) -> dict[str, float]:
        return {"sql_match": float(normalized_sql(answer) == normalized_sql(example.expected))}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        return mean_summary(self.metrics, scored)


@dataclass(frozen=True)
class SqlCheck:
    matched: bool
    expected: Outcome
    answer: Outcome
    note: str | None = None


@dataclass(frozen=True)
class ExecutionMatch:
    database: Mapping[str, Any]
    runs: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    name: str = "execution_match"
    version: int = 1
    metrics: tuple[str, ...] = ("execution_match",)

    def check(self, answer: str, example: Example) -> SqlCheck | None:
        expected, given = self.runs.get(query_key(example.expected)), self.runs.get(query_key(answer))
        if expected is None or given is None:
            return None
        wanted, found = Outcome.from_dict(dict(expected)), Outcome.from_dict(dict(given))
        compared: Comparison = compare(wanted, found, ordered(example.expected))
        return SqlCheck(compared.matched, wanted, found, compared.note)

    def score(self, answer: str, example: Example) -> dict[str, float]:
        found = self.check(answer, example)
        return {} if found is None else {"execution_match": float(found.matched)}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        ran = [row for row in scored if "execution_match" in row.scores]
        checks = [found for row in ran if (found := self.check(row.answer, row.example)) is not None]
        report = {
            "ran": len(ran),
            "pending": len(scored) - len(ran),
            "failed": sum(not found.answer.ran for found in checks),
            "expected_failed": sum(not found.expected.ran for found in checks),
        }
        return Summary(mean_summary(self.metrics, ran).metrics, report)


def content_words(text: str) -> set[str]:
    return {word for word in words(text) if len(word) >= CONTENT_WORD or word.isdigit()}


def supports(answer: str, source: Source) -> bool:
    claimed = set().union(*(content_words(sentence) for sentence in citing_sentences(answer, source.number)))
    if not claimed:
        return False
    return len(claimed & content_words(f"{source.title} {source.text}")) / len(claimed) >= SUPPORT_SHARE


@dataclass(frozen=True)
class Citations:
    name: str = "citations"
    version: int = 1
    metrics: tuple[str, ...] = ("citation_support", "cited")

    def score(self, answer: str, example: Example) -> dict[str, float]:
        if not example.sources:
            return {}
        numbers = cited(answer, len(example.sources))
        if not numbers:
            return {"citation_support": 0.0, "cited": 0.0}
        backed = [float(supports(answer, example.sources[number - 1])) for number in numbers]
        return {"citation_support": mean_of(backed), "cited": 1.0}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        checked = [row for row in scored if row.scores]
        summary = mean_summary(self.metrics, checked)
        return Summary(summary.metrics, {"checked": len(checked), "without_sources": len(scored) - len(checked)})


def digest(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def answer_hash(example: Example, answer: str) -> str:
    found = {"messages": example.messages(), "expected": example.expected, "answer": answer}
    if example.sources:
        found["sources"] = [source.as_dict() for source in example.sources]
    return digest(found)


def judge_key(answer_digest: str, rubric: str, model: str, model_version: str, instructions: str = "") -> str:
    return digest([answer_digest, rubric, model, model_version, instructions])


@dataclass(frozen=True)
class Judge:
    rubric: str
    model: str
    model_version: str = ""
    found: Mapping[str, float] = field(default_factory=dict)
    instructions: str = ""
    name: str = "judge"
    version: int = 2
    metrics: tuple[str, ...] = ("judge",)

    def key(self, answer: str, example: Example) -> str:
        digest_of = answer_hash(example, answer)
        return judge_key(digest_of, self.rubric, self.model, self.model_version, self.instructions)

    def score(self, answer: str, example: Example) -> dict[str, float]:
        value = self.found.get(self.key(answer, example))
        return {} if value is None else {"judge": value}

    def summarize(self, scored: Sequence[Scored]) -> Summary:
        judged = [row for row in scored if "judge" in row.scores]
        summary = mean_summary(self.metrics, judged)
        return Summary(summary.metrics, {"judged": len(judged), "pending": len(scored) - len(judged)})


@dataclass(frozen=True)
class GraderInfo:
    name: str
    label: str
    description: str
    contracts: tuple[str, ...]
    metrics: tuple[str, ...]
    presets: tuple[str, ...] = ()


CATALOGUE: tuple[GraderInfo, ...] = (
    GraderInfo(
        "label_accuracy",
        "Label accuracy",
        "Share of answers that are the expected label, with macro F1 and a confusion matrix.",
        ("labels",),
        ("label_accuracy", "macro_f1"),
    ),
    GraderInfo(
        "exact_match",
        "Exact match",
        "Share of answers identical to the expected one.",
        ("text", "json", "labels"),
        ("exact_match",),
    ),
    GraderInfo(
        "json_valid", "JSON valid", "Share of answers that parse and match the schema.", ("json",), ("json_valid",)
    ),
    GraderInfo(
        "json_field_match",
        "JSON field match",
        "Share of the schema's fields the answer gets right, per field; a missing field matches null.",
        ("json",),
        ("json_field_match",),
    ),
    GraderInfo(
        "text_similarity",
        "Text similarity",
        "Word overlap with the expected answer (token F1).",
        ("text", "json"),
        ("text_similarity",),
    ),
    GraderInfo(
        "citations",
        "Citations",
        "Share of answers that cite a source they were given, an index chunk or a passage from the data, and of "
        "cited sources that hold the citing sentence's words.",
        ("text",),
        ("citation_support", "cited"),
    ),
    GraderInfo(
        "judge",
        "Judge model",
        "A model on this install scores each answer against your rubric, as its own job.",
        ("text", "json"),
        ("judge",),
    ),
    GraderInfo(
        "execution_match",
        "Execution match",
        "Runs the expected query and the answer on the model's database, read-only, and compares the rows; row "
        "order counts only when the expected query has ORDER BY.",
        ("text",),
        ("execution_match",),
        ("sql",),
    ),
    GraderInfo(
        "sql_match",
        "SQL match",
        "Share of answers that are the expected query, apart from whitespace and case.",
        ("text",),
        ("sql_match",),
        ("sql",),
    ),
)
BY_NAME = {info.name: info for info in CATALOGUE}
NONE = GraderInfo("", "", "", (), ())

Builder = Callable[[dict[str, Any], Contract, Mapping[str, float]], Grader]


def option(config: dict[str, Any], key: str) -> str:
    value = config.get(key)
    if not isinstance(value, str) or not value.strip():
        raise GraderError(f"the {config.get('name')} grader needs {key}")
    return value.strip()


def labelled(config: dict[str, Any], contract: Contract, _found: Mapping[str, float]) -> Grader:
    if contract.labels is None:
        raise GraderError("label accuracy needs a label set contract")
    return LabelAccuracy(labels=contract.labels)


def judged(config: dict[str, Any], _contract: Contract, found: Mapping[str, float]) -> Grader:
    version, instructions = config.get("model_version"), config.get("instructions")
    return Judge(option(config, "rubric"), option(config, "model"), str(version or ""), found, str(instructions or ""))


def executed(config: dict[str, Any], contract: Contract, runs: Mapping[str, Mapping[str, Any]]) -> Grader:
    database = config.get("database")
    if not isinstance(database, dict) or not database:
        raise GraderError("execution match needs the model's database: pick one")
    if contract.kind != TEXT:
        raise GraderError("execution match needs answers in free text, one SQL query each")
    return ExecutionMatch(dict(database), runs)


BUILDERS: dict[str, Builder] = {
    "label_accuracy": labelled,
    "exact_match": lambda _config, _contract, _found: ExactMatch(),
    "json_valid": lambda _config, contract, _found: JsonValid(contract.schema),
    "json_field_match": lambda config, contract, _found: JsonFieldMatch(
        tuple(config.get("fields") or ()) or schema_fields(contract)
    ),
    "text_similarity": lambda _config, _contract, _found: TextSimilarity(),
    "citations": lambda _config, _contract, _found: Citations(),
    "judge": judged,
    "sql_match": lambda _config, _contract, _found: SqlMatch(),
}
EXECUTION = "execution_match"


def build(
    config: dict[str, Any],
    contract: Contract,
    found: Mapping[str, float] | None = None,
    runs: Mapping[str, Mapping[str, Any]] | None = None,
) -> Grader:
    if config.get("name") == EXECUTION:
        return executed(config, contract, runs or {})
    builder = BUILDERS.get(str(config.get("name")))
    if builder is None:
        raise GraderError(f"no grader called {config.get('name')}")
    return builder(config, contract, found or {})


def check_configs(configs: Sequence[dict[str, Any]], contract: Contract) -> None:
    if not configs:
        raise GraderError("pick at least one grader")
    names = [str(config.get("name")) for config in configs]
    if len(set(names)) != len(names):
        raise GraderError("each grader can be picked once")
    for config in configs:
        build(config, contract)


def metrics_of(configs: Sequence[dict[str, Any]]) -> list[str]:
    found = [metric for config in configs for metric in BY_NAME.get(str(config.get("name")), NONE).metrics]
    return list(dict.fromkeys(found))


def main_metric(configs: Sequence[dict[str, Any]]) -> str | None:
    if not configs:
        return None
    info = BY_NAME.get(str(configs[0].get("name")))
    return info.metrics[0] if info else None


def mistakes(graders: Sequence[Grader], examples: Sequence[Example], answers: Sequence[str]) -> list[dict[str, str]]:
    if not graders:
        return []
    main, metric = graders[0], graders[0].metrics[0]
    wrong: list[dict[str, str]] = []
    for example, answer in zip(examples, answers, strict=True):
        scores = main.score(answer, example)
        if metric in scores and scores[metric] < 1:
            wrong.append({"input": example.input, "gold": example.expected, "output": answer})
        if len(wrong) == MISTAKES:
            break
    return wrong


def grade(
    graders: Sequence[Grader], contract: Contract, examples: Sequence[Example], answers: Sequence[str]
) -> dict[str, Any]:
    scores: list[dict[str, Any]] = []
    reports: dict[str, Any] = {}
    for grader in graders:
        scored = [
            Scored(example, answer, grader.score(answer, example))
            for example, answer in zip(examples, answers, strict=True)
        ]
        summary = grader.summarize(scored)
        scores += [
            {"grader": grader.name, "version": grader.version, "metric": name, "value": value}
            for name, value in summary.metrics.items()
        ]
        if summary.report:
            reports[grader.name] = summary.report
    invalid = [not answer_of(contract, answer).valid for answer in answers]
    return {
        "examples": len(examples),
        "invalid_rate": sum(invalid) / len(invalid) if invalid else 0.0,
        "scores": scores,
        "reports": reports,
        "mistakes": mistakes(graders, examples, answers),
    }


def metric_values(split: dict[str, Any] | None) -> dict[str, float]:
    return {str(item["metric"]): float(item["value"]) for item in (split or {}).get("scores", [])}
