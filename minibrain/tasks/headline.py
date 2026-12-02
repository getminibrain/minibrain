from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.numbers import percent_text
from minibrain.models.deployments import live_version
from minibrain.references.runs import READY, cost_of
from minibrain.registry.models import Model, ReferenceRun, Version, VersionKind, VersionStatus
from minibrain.registry.prices import DevicePrices, eval_cost
from minibrain.tasks.graders import main_metric, metric_values
from minibrain.tasks.promotion import meets_target
from minibrain.tasks.promotion import percent as target_percent
from minibrain.tasks.service import held_out, rule_of, version_metric

MINUS = "\u2212"
TIMES = "\u00d7"
SAME_BAND = 1.05
FRACTION_FROM = 10


@dataclass(frozen=True)
class Price:
    per_1m: float | None
    currency: str | None
    device_seconds_per_1m: float | None = None
    device: str | None = None


@dataclass(frozen=True)
class Side:
    name: str
    score: float
    price: Price | None
    p50_ms: float | None
    p95_ms: float | None


@dataclass(frozen=True)
class Headline:
    number: int
    metric: str
    score: float
    target: float | None
    meets_target: bool | None
    no_training_needed: bool
    version: Side
    live: Side | None
    baseline: Side | None
    reference: Side | None
    text: str


def percent(value: float) -> str:
    return percent_text(value)


def points(value: float) -> str:
    shown = percent_text(abs(value)).removesuffix("%")
    return f"{'+' if value >= 0 else MINUS}{shown} pts"


def money(amount: float, currency: str) -> str:
    shown = f"{amount:.2f}" if amount >= 1 else f"{amount:.3g}"
    return f"{shown} {currency}"


def milliseconds(value: float) -> str:
    return f"{round(value):,} ms"


def version_side(version: Version, metric: str, prices: DevicePrices) -> Side | None:
    score = (held_out(version) or {}).get(metric)
    if score is None or version.status != VersionStatus.READY:
        return None
    metrics = version.metrics or {}
    cost = eval_cost(metrics, prices)
    price = Price(cost.per_1m, cost.currency, cost.device_seconds_per_1m, cost.device) if cost is not None else None
    latency = metrics.get("latency") or {}
    return Side(f"v{version.number}", score, price, latency.get("p50_ms"), latency.get("p95_ms"))


def run_side(run: ReferenceRun, metric: str) -> Side | None:
    metrics = run.metrics or {}
    split = metrics.get("eval") or {}
    if run.status != READY or not split.get("scores") or main_metric(run.graders) != metric:
        return None
    score = metric_values(split).get(metric)
    if score is None:
        return None
    cost = cost_of(run)
    price = Price(cost.per_1m, cost.currency) if cost is not None else None
    latency = metrics.get("latency") or {}
    return Side(run.name, score, price, latency.get("p50_ms"), latency.get("p95_ms"))


def best_reference(session: Session, model: Model, metric: str) -> Side | None:
    runs = session.scalars(select(ReferenceRun).where(ReferenceRun.model_id == model.id).order_by(ReferenceRun.id))
    sides = [side for side in (run_side(run, metric) for run in runs) if side is not None]
    return max(sides, key=lambda side: side.score, default=None)


def baseline_of(model: Model, version: Version) -> Version | None:
    if version.number == 0:
        return None
    return next((item for item in model.versions if item.number == 0 and item.kind == VersionKind.PROMPT), None)


def live_of(model: Model, version: Version) -> Version | None:
    live = live_version(model)
    return live if live is not None and live.id != version.id else None


def compared(theirs: float, ours: float, noun: str) -> str | None:
    if theirs <= 0 or ours <= 0:
        return None
    ratio = theirs / ours
    if ratio >= FRACTION_FROM:
        return f"1/{round(ratio)} of {noun}"
    if ratio >= SAME_BAND:
        return f"{round(100 / ratio)}% of {noun}"
    if ratio > 1 / SAME_BAND:
        return f"about {noun}"
    return f"{f'{1 / ratio:.1f}'.removesuffix('.0')}{TIMES} {noun}"


def money_relation(theirs: Price | None, mine: Price | None) -> str | None:
    if theirs is None or mine is None or theirs.per_1m is None or mine.per_1m is None:
        return None
    if theirs.currency != mine.currency:
        return None
    return compared(theirs.per_1m, mine.per_1m, "its cost")


def target_clause(score: float, target: float | None, no_training: bool) -> str:
    if target is None:
        return ""
    goal = f"the {target_percent(target)} target"
    if meets_target(score, target):
        return f", meets {goal}" + (": no training needed" if no_training else "")
    return f", {points(target - score).removeprefix('+')} short of {goal}"


def versus_clause(mine: Side, live: Side | None, base: Side | None) -> str | None:
    if live is not None:
        return f"{points(mine.score - live.score)} vs live {live.name}"
    if base is not None:
        return f"{points(mine.score - base.score)} vs {base.name}"
    return None


def cost_text(reference: Side, mine: Side) -> str | None:
    relation = money_relation(reference.price, mine.price)
    if relation:
        return f"at {relation}"
    price = reference.price
    if price is not None and price.per_1m is not None and price.currency:
        return f"({money(price.per_1m, price.currency)} per 1M tokens)"
    return None


def latency_text(reference: Side, mine: Side) -> str | None:
    if reference.p50_ms is None or mine.p50_ms is None:
        return None
    return f"p50 {milliseconds(mine.p50_ms)} against {milliseconds(reference.p50_ms)}"


def reference_clause(reference: Side, mine: Side) -> str:
    text = f"{points(mine.score - reference.score)} vs {reference.name}"
    cost = cost_text(reference, mine)
    speed = latency_text(reference, mine)
    if cost:
        text = f"{text} {cost}"
    return f"{text}, {speed}" if speed else text


def headline(session: Session, model: Model, version: Version, prices: DevicePrices) -> Headline | None:
    metric = version_metric(version)
    if metric is None:
        return None
    mine = version_side(version, metric, prices)
    if mine is None:
        return None
    target = rule_of(model).target
    meets = None if target is None else meets_target(mine.score, target)
    no_training = bool(meets) and version.kind == VersionKind.PROMPT
    live_version_found = live_of(model, version)
    live = version_side(live_version_found, metric, prices) if live_version_found is not None else None
    base_version = baseline_of(model, version)
    base = version_side(base_version, metric, prices) if base_version is not None else None
    reference = best_reference(session, model, metric)
    parts = [f"{mine.name} {percent(mine.score)}{target_clause(mine.score, target, no_training)}"]
    against = versus_clause(mine, live, base)
    if against:
        parts.append(against)
    if reference is not None:
        parts.append(reference_clause(reference, mine))
    return Headline(
        number=version.number,
        metric=metric,
        score=mine.score,
        target=target,
        meets_target=meets,
        no_training_needed=no_training,
        version=mine,
        live=live,
        baseline=base,
        reference=reference,
        text="; ".join(parts),
    )
