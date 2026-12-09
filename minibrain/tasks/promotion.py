import operator
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

TOLERANCE = 1e-9
OPERATORS: dict[str, Callable[[float, float], bool]] = {
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "==": lambda left, right: abs(left - right) < TOLERANCE,
}
GENERAL_ABILITY = "general_ability"
WRITTEN = re.compile(r"^\s*([A-Za-z_][\w.]*)\s*(>=|<=|==|>|<)\s*(-?\d+(?:\.\d+)?)\s*$")


class RuleError(ValueError):
    pass


@dataclass(frozen=True)
class Threshold:
    metric: str
    op: str
    value: float

    def __post_init__(self) -> None:
        if self.op not in OPERATORS:
            raise RuleError(f"a threshold compares with one of {', '.join(OPERATORS)}")
        if not re.fullmatch(r"[A-Za-z_][\w.]*", self.metric):
            raise RuleError("a threshold names a metric such as label_accuracy")

    def holds(self, actual: float) -> bool:
        return OPERATORS[self.op](actual, self.value)

    def text(self) -> str:
        return f"{self.metric} {self.op} {self.value:g}"

    def as_dict(self) -> dict[str, Any]:
        return {"metric": self.metric, "op": self.op, "value": self.value}

    @staticmethod
    def parse(item: Any) -> "Threshold":
        if isinstance(item, dict):
            return Threshold(str(item.get("metric", "")), str(item.get("op", "")), float(item.get("value", 0)))
        found = WRITTEN.match(str(item))
        if found is None:
            raise RuleError(f"{item!r} is not a threshold such as label_accuracy >= 0.85")
        return Threshold(found.group(1), found.group(2), float(found.group(3)))


def allowed_drop(value: Any) -> float | None:
    if value is None:
        return None
    drop = float(value)
    if not 0 <= drop <= 1:
        raise RuleError("the general ability drop is a share between 0 and 1, such as 0.02 for 2 points")
    return drop


def allowed_target(value: Any) -> float | None:
    if value is None:
        return None
    target = float(value)
    if not 0 <= target <= 1:
        raise RuleError("the target is a score between 0 and 1, such as 0.85 for 85%")
    return target


@dataclass(frozen=True)
class Rule:
    thresholds: tuple[Threshold, ...] = ()
    beats_live: bool = True
    general_drop: float | None = None
    target: float | None = None
    requires_target: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "thresholds": [item.as_dict() for item in self.thresholds],
            "beats_live": self.beats_live,
            "general_drop": self.general_drop,
            "target": self.target,
            "requires_target": self.requires_target,
        }

    @property
    def gates_target(self) -> bool:
        return self.target is not None and self.requires_target

    @staticmethod
    def from_dict(data: Mapping[str, Any] | None) -> "Rule":
        if not data:
            return Rule()
        items: Sequence[Any] = data.get("thresholds") or ()
        return Rule(
            tuple(Threshold.parse(item) for item in items),
            bool(data.get("beats_live", True)),
            allowed_drop(data.get("general_drop")),
            allowed_target(data.get("target")),
            bool(data.get("requires_target", True)),
        )


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str
    actual: float | None = None
    metric: str | None = None
    op: str | None = None
    target: float | None = None
    live: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "detail": self.detail,
            "actual": self.actual,
            "metric": self.metric,
            "op": self.op,
            "target": self.target,
            "live": self.live,
        }


@dataclass(frozen=True)
class Live:
    number: int
    metrics: Mapping[str, float] | None
    same_rows: bool = True


@dataclass(frozen=True)
class General:
    score: float | None
    base: float | None


@dataclass(frozen=True)
class Decision:
    passed: bool
    checks: tuple[Check, ...] = field(default_factory=tuple)
    scored: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "scored": self.scored, "checks": [check.as_dict() for check in self.checks]}

    def reason(self) -> str:
        return "; ".join(f"{check.name}: {check.detail}" for check in self.checks if not check.passed)


def listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def unknown_metrics(rule: Rule, known: Collection[str]) -> list[str]:
    return list(dict.fromkeys(item.metric for item in rule.thresholds if item.metric not in known))


def unknown_text(unknown: Sequence[str], known: Sequence[str]) -> str:
    verb, pronoun = ("is not a metric", "it") if len(unknown) == 1 else ("are not metrics", "them")
    choices = f"pick one of {', '.join(known)}" if known else "pick graders first"
    return f"{listed(unknown)} {verb} this model's graders produce, so no version could meet {pronoun}; {choices}"


def invalid_text(metric: str, known: Sequence[str]) -> str:
    choices = f"use one of {', '.join(known)}" if known else "pick graders first"
    return f"{metric} is not a metric this model's graders produce; change the deploy rule to {choices}"


def check_metrics(rule: Rule, known: Sequence[str]) -> None:
    unknown = unknown_metrics(rule, known)
    if unknown:
        raise RuleError(unknown_text(unknown, known))


def threshold_check(
    threshold: Threshold, metrics: Mapping[str, float] | None, known: Sequence[str] | None = None
) -> Check:
    name = threshold.text()
    facts = {"metric": threshold.metric, "op": threshold.op, "target": threshold.value}
    if known is not None and threshold.metric not in known:
        return Check(name, False, invalid_text(threshold.metric, known), **facts)
    if metrics is None:
        return Check(name, False, "not scored yet", **facts)
    actual = metrics.get(threshold.metric)
    if actual is None:
        return Check(name, False, f"this version has no {threshold.metric} score", **facts)
    return Check(name, threshold.holds(actual), f"{threshold.metric} is {actual:.4g}", actual, **facts)


def live_check(main: str | None, metrics: Mapping[str, float] | None, live: Live | None) -> Check:
    name = "beats the live version"
    if live is None:
        return Check(name, True, "no version is live yet")
    if main is None:
        return Check(name, True, "no main metric to compare")
    if not live.same_rows:
        detail = f"v{live.number} was scored on other test examples; score them again to compare"
        return Check(name, False, detail, metric=main, live=live.number)
    theirs = (live.metrics or {}).get(main)
    if theirs is None:
        return Check(name, True, f"v{live.number} has no {main} score", metric=main, live=live.number)
    mine = (metrics or {}).get(main)
    facts = {"metric": main, "op": ">=", "target": theirs, "live": live.number}
    if mine is None:
        return Check(name, False, f"this version has no {main} score", **facts)
    return Check(name, mine >= theirs, f"{main} {mine:.4g} against {theirs:.4g} for v{live.number}", mine, **facts)


def percent(value: float) -> str:
    return f"{value * 100:.1f}".removesuffix(".0") + "%"


def meets_target(score: float, target: float) -> bool:
    return score >= target - TOLERANCE


def target_verdict(target: float | None, score: float | None) -> str | None:
    if target is None or score is None:
        return None
    return f"target {percent(target)} {'met' if meets_target(score, target) else 'not met'}"


def target_check(target: float, main: str | None, metrics: Mapping[str, float] | None) -> Check:
    name = f"meets the {percent(target)} target"
    facts = {"metric": main, "op": ">=", "target": target}
    if main is None:
        return Check(name, False, "this version has no main metric", **facts)
    mine = (metrics or {}).get(main)
    if mine is None:
        return Check(name, False, "not scored yet" if metrics is None else f"this version has no {main} score", **facts)
    return Check(name, meets_target(mine, target), f"{main} is {mine:.4g}", mine, **facts)


def points(value: float) -> str:
    return f"{value * 100:.1f}".removesuffix(".0")


def general_check(drop: float, general: General | None) -> Check:
    name = f"general ability at most {points(drop)} points below v0"
    if general is None or general.score is None:
        return Check(name, False, "general ability not scored yet", metric=GENERAL_ABILITY, op=">=")
    if general.base is None:
        detail = "v0's general ability is not scored yet"
        return Check(name, False, detail, general.score, metric=GENERAL_ABILITY, op=">=")
    target = general.base - drop
    detail = f"general ability {points(general.score)} against {points(general.base)} for v0"
    passed = general.score >= target - TOLERANCE
    return Check(name, passed, detail, general.score, metric=GENERAL_ABILITY, op=">=", target=target)


def decide(
    rule: Rule,
    metrics: Mapping[str, float] | None,
    main: str | None,
    live: Live | None,
    general: General | None = None,
    known: Sequence[str] | None = None,
) -> Decision:
    checks = [threshold_check(threshold, metrics, known) for threshold in rule.thresholds]
    if rule.gates_target and rule.target is not None:
        checks.append(target_check(rule.target, main, metrics))
    if rule.beats_live:
        checks.append(live_check(main, metrics, live))
    if rule.general_drop is not None:
        checks.append(general_check(rule.general_drop, general))
    return Decision(all(check.passed for check in checks), tuple(checks), metrics is not None)
