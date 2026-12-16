from collections import Counter
from datetime import UTC, datetime
from typing import Any

import duckdb
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from minibrain.api.card_schemas import (
    CardBaseModel,
    CardCheck,
    CardComparison,
    CardConfusion,
    CardCost,
    CardData,
    CardEvaluation,
    CardEvent,
    CardGeneral,
    CardGeneralMix,
    CardGeneralSuite,
    CardGoldenSet,
    CardHeadline,
    CardHeadlineSide,
    CardLabelRows,
    CardLabelScore,
    CardLimit,
    CardLimits,
    CardOrigin,
    CardPurpose,
    CardRecipe,
    CardRun,
    CardScore,
    CardSource,
    CardSplits,
    CardTarget,
    CardTraining,
    CardUse,
    CardVersion,
    DeploymentKind,
    ModelCard,
    VersionState,
)
from minibrain.api.general_info import general_info
from minibrain.api.numbers import half_up, percent_text
from minibrain.artifacts import ArtifactError
from minibrain.base_models import BASE_MODELS
from minibrain.data.dataset_versions import version_number
from minibrain.data.splits import SPLITS, DatasetVersionError, read_split
from minibrain.ml.methods import label_of, method_of
from minibrain.models.deployments import live_version
from minibrain.models.health import content_hash
from minibrain.models.rules import LICENCES, licence_use, publisher_of
from minibrain.registry.compute import pool_of_host
from minibrain.registry.files import MissingArtifactError, dataset_version_location, store_for
from minibrain.registry.models import (
    AttemptOutcome,
    AuditEvent,
    BaseModel,
    BaseModelStatus,
    DatasetVersion,
    Job,
    JobKind,
    JobStatus,
    Model,
    Source,
    Version,
    VersionKind,
    VersionStatus,
    Worker,
)
from minibrain.registry.prices import DevicePrices, eval_cost, load_prices, optional_float
from minibrain.settings import Settings
from minibrain.tasks.examples import Example
from minibrain.tasks.graders import metric_values
from minibrain.tasks.headline import Headline, Side, headline
from minibrain.tasks.promotion import meets_target
from minibrain.tasks.promotion import percent as target_percent
from minibrain.tasks.service import decision, rule_of, version_contract, version_metric

CARD_ACTIONS = ("version.create", "version.promote", "model.deploy", "model.undeploy")
FEW_TRAINING_ROWS = 10
LOW_RECALL = 0.5
SMALL_HELD_OUT = 200
DIGITS = 4
RECIPE_INTS = ("max_rows", "micro_batch", "grad_accum", "seq_len", "rank", "alpha")


def stamp(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def rounded(value: Any, digits: int = DIGITS) -> float | None:
    return None if value is None else float(half_up(float(value), digits))


def whole(value: Any) -> int | None:
    return None if value is None else int(value)


def card_events(session: Session, model: Model) -> list[AuditEvent]:
    targets = or_(AuditEvent.target == model.slug, AuditEvent.target.startswith(f"{model.slug}@", autoescape=True))
    query = (
        select(AuditEvent)
        .where(AuditEvent.action.in_(CARD_ACTIONS), targets, AuditEvent.at >= model.created_at)
        .order_by(AuditEvent.id)
    )
    return list(session.scalars(query))


def history_entry(event: AuditEvent, kind: DeploymentKind, summary: str) -> CardEvent:
    return CardEvent(
        audit_id=event.id,
        at=stamp(event.at) or "",
        actor=event.actor,
        action=event.action,
        kind=kind,
        summary=summary,
    )


def promoted_entry(event: AuditEvent, number: int) -> CardEvent:
    previous = event.detail.get("previous")
    replacing = previous is not None and previous != number and event.detail.get("was_deployed")
    summary = f"Deployed v{number}, replacing v{previous}" if replacing else f"Deployed v{number}"
    return history_entry(event, "deployed", summary)


def history_of(events: list[AuditEvent], model: Model, number: int) -> list[CardEvent]:
    target = f"{model.slug}@{number}"
    found: list[CardEvent] = []
    for event in events:
        detail = event.detail or {}
        if event.action == "version.promote" and event.target == target:
            found.append(promoted_entry(event, number))
        elif event.action == "version.promote" and detail.get("previous") == number and detail.get("was_deployed"):
            found.append(history_entry(event, "replaced", f"Replaced by v{event.target.rsplit('@', 1)[-1]}"))
        elif event.target == model.slug and detail.get("version") == number:
            if event.action == "model.deploy":
                found.append(history_entry(event, "deployed", f"Deployed v{number} again"))
            elif event.action == "model.undeploy":
                found.append(history_entry(event, "undeployed", f"Undeployed v{number}"))
    return found


def creator_of(events: list[AuditEvent], model: Model, number: int) -> str | None:
    target = f"{model.slug}@{number}"
    return next((e.actor for e in events if e.action == "version.create" and e.target == target), None)


def licence_key(licence: str | None) -> str | None:
    return licence.strip().lower() if licence else None


def base_card(session: Session, model: Model, version: Version) -> CardBaseModel:
    key = version.base_model
    base = session.get(BaseModel, key)
    builtin = BASE_MODELS.get(key)
    repo = base.repo if base is not None else builtin.repo if builtin is not None else None
    revision = base.revision if base is not None else builtin.revision if builtin is not None else None
    licence = base.license if base is not None else builtin.license if builtin is not None else None
    current = None
    if base is not None and base.status == BaseModelStatus.AVAILABLE:
        current = content_hash(base.files)
    elif builtin is not None:
        current = builtin.content_hash
    variant = base.variant if base is not None else None
    publisher = variant.model.provider if variant is not None else publisher_of(repo)
    found = licence_key(licence)
    return CardBaseModel(
        key=key,
        name=base.name if base is not None else key,
        publisher=publisher,
        repo=repo,
        revision=revision,
        content_hash=version.base_hash or current,
        content_hash_recorded=version.base_hash is not None,
        licence=licence,
        licence_name=LICENCES[found][0] if found in LICENCES else None,
        licence_use=licence_use(found) if found else "unknown",
        licence_accepted_by=base.license_ack_by if base is not None else None,
        licence_accepted_at=stamp(base.license_ack_at) if base is not None else None,
    )


def dataset_version_splits(
    session: Session, settings: Settings, dataset_version: DatasetVersion
) -> dict[str, list[Example]] | None:
    try:
        path = dataset_version_location(session, store_for(settings), dataset_version)
        return {name: read_split(path, name) for name in SPLITS}
    except (MissingArtifactError, ArtifactError, DatasetVersionError, OSError, duckdb.Error):
        return None


def label_balance(splits: dict[str, list[Example]]) -> list[CardLabelRows]:
    per_split = {name: Counter(example.expected for example in examples) for name, examples in splits.items()}
    total = Counter[str]()
    for counts in per_split.values():
        total.update(counts)
    rows = sum(total.values()) or 1
    ordered = sorted(total.items(), key=lambda item: (-item[1], item[0]))
    return [
        CardLabelRows(
            label=label,
            rows=count,
            share=float(half_up(count / rows, DIGITS)),
            train=per_split["train"][label],
            held_out=per_split["eval"][label],
            test=per_split["golden"][label],
        )
        for label, count in ordered
    ]


def source_card(session: Session, table: str, fingerprint: str) -> CardSource:
    source = session.scalar(select(Source).where(Source.table_name == table))
    return CardSource(
        table=table,
        name=source.name if source is not None else None,
        kind=source.kind if source is not None else None,
        fingerprint=fingerprint,
    )


def check_card(item: dict[str, Any]) -> CardCheck:
    return CardCheck(
        check=str(item.get("check", "")),
        status=str(item.get("status", "")),
        title=str(item.get("title", "")),
        detail=str(item.get("detail", "")),
        count=int(item.get("count", 0) or 0),
    )


def data_card(session: Session, dataset_version: DatasetVersion, splits: dict[str, list[Example]] | None) -> CardData:
    counts = dataset_version.counts or {}
    checks = [check_card(item) for item in dataset_version.checks or []]
    dataset = dataset_version.dataset
    return CardData(
        dataset_slug=dataset.slug if dataset is not None else None,
        dataset_name=dataset.name if dataset is not None else None,
        dataset_version=version_number(dataset_version),
        dataset_version_feedback_rows=dataset_version.feedback_rows,
        dataset_version_hash=dataset_version.hash,
        dataset_version_rows=dataset_version.rows or sum(counts.values()),
        dataset_version_taken_at=stamp(dataset_version.taken_at or dataset_version.created_at) or "",
        query=dataset_version.sql,
        splits=CardSplits(
            train=int(counts.get("train", 0)),
            held_out=int(counts.get("eval", 0)),
            test=int(counts.get("golden", 0)),
            few_shot=int(counts.get("shots", 0)),
        ),
        label_balance=label_balance(splits) if splits is not None else None,
        sources=[
            source_card(session, table, value) for table, value in sorted((dataset_version.fingerprints or {}).items())
        ],
        checks=checks,
        personal_data=next((check for check in checks if check.check == "personal_data"), None),
    )


def version_job(model: Model, version: Version, kind: JobKind) -> Job | None:
    jobs = [job for job in model.jobs if job.version_id == version.id and job.kind == kind]
    done = [job for job in jobs if job.status == JobStatus.SUCCEEDED]
    return max(done or jobs, key=lambda job: job.id, default=None)


def machine_of(session: Session, job: Job) -> str | None:
    attempts = [attempt for attempt in job.attempts if attempt.outcome == AttemptOutcome.SUCCEEDED] or job.attempts
    if not attempts:
        return None
    worker = session.get(Worker, attempts[-1].worker)
    return worker.host if worker is not None else None


def run_pool(session: Session, machine: str | None) -> str | None:
    return pool_of_host(session, machine) if machine else None


def run_card(session: Session, job: Job | None, device: Any) -> CardRun | None:
    if job is None:
        return None
    duration = None
    machine = machine_of(session, job)
    if job.started_at is not None and job.finished_at is not None:
        duration = round((job.finished_at - job.started_at).total_seconds(), 1)
    return CardRun(
        job_id=job.id,
        started_at=stamp(job.started_at),
        finished_at=stamp(job.finished_at),
        duration_seconds=duration,
        device=str(device) if device else None,
        machine=machine,
        pool=run_pool(session, machine),
    )


def recipe_card(recipe: dict[str, Any]) -> CardRecipe:
    ints = {key: whole(recipe.get(key)) for key in RECIPE_INTS}
    plan = recipe.get("plan")
    label = plan.get("label") if isinstance(plan, dict) else None
    return CardRecipe(
        strategy=str(label) if label else None,
        max_rows=ints["max_rows"],
        epochs=rounded(recipe.get("epochs")),
        micro_batch=ints["micro_batch"],
        grad_accum=ints["grad_accum"],
        seq_len=ints["seq_len"],
        rank=ints["rank"],
        alpha=ints["alpha"],
        learning_rate=None if recipe.get("learning_rate") is None else float(recipe["learning_rate"]),
        warmup=None if recipe.get("warmup") is None else float(recipe["warmup"]),
        scheduler=str(recipe["scheduler"]) if recipe.get("scheduler") else None,
        dropout=None if recipe.get("dropout") is None else float(recipe["dropout"]),
        weight_decay=None if recipe.get("weight_decay") is None else float(recipe["weight_decay"]),
        general_share=None if recipe.get("general_share") is None else float(recipe["general_share"]),
    )


def general_mix_card(recipe: dict[str, Any]) -> CardGeneralMix | None:
    found = recipe.get("general_mix")
    if not isinstance(found, dict):
        return None
    share = found.get("share")
    return CardGeneralMix(
        name=str(found["name"]),
        version=int(found["version"]),
        sha256=str(found["sha256"]),
        source=str(found["source"]) if found.get("source") else None,
        licence=str(found["licence"]) if found.get("licence") else None,
        share=None if share is None else float(share),
        rows=int(found.get("rows") or 0),
    )


def origin_card(version: Version) -> CardOrigin | None:
    found = version.duplicated_from
    if not found:
        return None
    return CardOrigin(slug=str(found["slug"]), name=str(found["name"]), number=int(found["number"]))


def training_job(session: Session, model: Model, version: Version) -> Job | None:
    job = version_job(model, version, JobKind.TRAIN)
    copied = (version.duplicated_from or {}).get("job")
    if job is None and copied is not None:
        return session.get(Job, int(copied))
    return job


def training_card(session: Session, model: Model, version: Version) -> CardTraining:
    origin = origin_card(version)
    if not version.trained:
        shots = len(version.shots or [])
        return CardTraining(
            method="prompt",
            recipe=None,
            examples=None,
            few_shot_examples=shots,
            train_loss=None,
            run=None,
            duplicated_from=origin,
            started_from=version.from_version,
        )
    job = training_job(session, model, version)
    recipe = dict((job.params.get("recipe") if job is not None else None) or {}) | dict(version.recipe or {})
    method = version.method or method_of(recipe)
    return CardTraining(
        method=method,
        method_label=label_of(method),
        weights="full" if version.kind == VersionKind.FULL else "adapter",
        preference_pairs=whole(recipe.get("pairs")),
        preference_pairs_sha256=str(recipe["pairs_sha256"]) if recipe.get("pairs_sha256") else None,
        rewards=[str(name) for name in recipe.get("rewards") or []],
        continued_from=whole(recipe.get("start_version")),
        recipe=recipe_card(recipe),
        examples=whole(recipe.get("examples")),
        general_mix=general_mix_card(recipe),
        few_shot_examples=None,
        train_loss=rounded(recipe.get("train_loss")),
        run=run_card(session, job, recipe.get("device")),
        duplicated_from=origin,
        started_from=version.from_version,
    )


def main_of(split: dict[str, Any] | None, metric: str | None) -> float | None:
    values = metric_values(split)
    return None if metric is None or metric not in values else values[metric]


def score_card(split: dict[str, Any] | None, metric: str | None) -> CardScore | None:
    if not split or "scores" not in split:
        return None
    values = metric_values(split)
    return CardScore(
        examples=int(split.get("examples", 0)),
        accuracy=optional_float(main_of(split, metric)) or 0.0,
        macro_f1=optional_float(values.get("macro_f1")),
        invalid_rate=optional_float(split.get("invalid_rate", 0.0)) or 0.0,
    )


def label_report(split: dict[str, Any] | None) -> dict[str, Any]:
    return ((split or {}).get("reports") or {}).get("label_accuracy") or {}


def label_score(item: dict[str, Any]) -> CardLabelScore:
    return CardLabelScore(
        label=str(item["label"]),
        support=int(item.get("support", 0)),
        predicted=int(item.get("predicted", 0)),
        correct=int(item.get("correct", 0)),
        precision=optional_float(item.get("precision")),
        recall=optional_float(item.get("recall")),
        f1=optional_float(item.get("f1")),
    )


def confusion_card(item: dict[str, Any]) -> CardConfusion:
    predicted = item.get("predicted")
    return CardConfusion(
        expected=str(item["gold"]),
        predicted=None if predicted is None else str(predicted),
        count=int(item.get("count", 0)),
    )


def held_out(version: Version) -> dict[str, Any] | None:
    return (version.metrics or {}).get("eval") or None


def is_scored(version: Version) -> bool:
    return version.status == VersionStatus.READY and bool((held_out(version) or {}).get("scores"))


def accuracy_of(version: Version) -> float | None:
    return main_of(held_out(version), version_metric(version))


def cost_card(metrics: dict[str, Any] | None, prices: DevicePrices) -> CardCost | None:
    found = eval_cost(metrics, prices)
    if found is None:
        return None
    return CardCost(
        source=found.source,
        pool=found.pool,
        device=found.device,
        device_name=found.device_name,
        batch_size=found.batch_size,
        requests=found.requests,
        device_seconds_per_1m=rounded(found.device_seconds_per_1m, 3) or 0.0,
        prompt_tokens=rounded(found.prompt_tokens, 1),
        completion_tokens=rounded(found.completion_tokens, 1),
        hourly_price=rounded(found.hourly_price),
        currency=found.currency,
        per_1m=rounded(found.per_1m, 6),
    )


def comparison(version: Version, other: Version, prices: DevicePrices) -> CardComparison:
    metrics = other.metrics or {}
    mine, theirs = accuracy_of(version), accuracy_of(other)
    change = None if mine is None or theirs is None else optional_float(mine - theirs)
    return CardComparison(
        number=other.number,
        kind=other.kind,
        same_data=other.dataset_version_id == version.dataset_version_id,
        held_out_accuracy=optional_float(theirs),
        held_out_macro_f1=optional_float(metric_values(held_out(other)).get("macro_f1")),
        test_accuracy=optional_float(main_of(metrics.get("golden"), version_metric(other))),
        latency_p50_ms=rounded((metrics.get("latency") or {}).get("p50_ms"), 1),
        accuracy_change=change,
        latency_p95_ms=rounded((metrics.get("latency") or {}).get("p95_ms"), 1),
        cost=cost_card(metrics, prices),
    )


def general_card(session: Session, model: Model, version: Version) -> CardGeneral | None:
    found = general_info(session, model, version)
    if found.score is None:
        return None
    return CardGeneral(
        score=rounded(found.score, 4),
        base_score=rounded(found.base_score, 4),
        change=rounded(found.change, 4),
        warning=found.warning,
        threshold=found.threshold,
        suites=[
            CardGeneralSuite(
                key=item.key,
                label=item.label,
                source=item.source,
                licence=item.licence,
                rows=item.rows,
                score=rounded(item.score, 4),
                base_score=rounded(item.base_score, 4),
            )
            for item in found.suites
        ],
    )


def prompt_baseline(model: Model, version: Version) -> Version | None:
    if version.kind == VersionKind.PROMPT:
        return None
    earlier = [
        other
        for other in model.versions
        if other.kind == VersionKind.PROMPT and other.number < version.number and is_scored(other)
    ]
    return max(
        earlier, key=lambda other: (other.dataset_version_id == version.dataset_version_id, other.number), default=None
    )


def previous_version(model: Model, version: Version) -> Version | None:
    earlier = [other for other in model.versions if other.number < version.number and is_scored(other)]
    return max(earlier, key=lambda other: other.number, default=None)


def evaluation_card(session: Session, model: Model, version: Version) -> CardEvaluation:
    metrics = version.metrics or {}
    split = held_out(version)
    latency = metrics.get("latency") or {}
    baseline = prompt_baseline(model, version)
    previous = previous_version(model, version)
    labels = label_report(split).get("labels")
    confusions = label_report(split).get("confusion")
    prices = load_prices(session)
    metric = version_metric(version)
    return CardEvaluation(
        scored=is_scored(version),
        metric=metric,
        held_out=score_card(split, metric),
        test_set=score_card(metrics.get("golden"), metric),
        latency_p50_ms=rounded(latency.get("p50_ms"), 1),
        latency_p95_ms=rounded(latency.get("p95_ms"), 1),
        per_label=None if labels is None else [label_score(item) for item in labels],
        confusion=None if confusions is None else [confusion_card(item) for item in confusions],
        run=run_card(session, version_job(model, version, JobKind.EVAL), metrics.get("device")),
        prompt_only=comparison(version, baseline, prices) if baseline is not None else None,
        previous=comparison(version, previous, prices) if previous is not None else None,
        cost=cost_card(metrics, prices),
        general=general_card(session, model, version),
        golden_set=golden_card(version),
        target=target_card(model, version),
        headline=headline_card(headline(session, model, version, prices)),
    )


def golden_card(version: Version) -> CardGoldenSet | None:
    found = version.golden_set
    return CardGoldenSet(number=found.number, examples=found.rows) if found is not None else None


def rows_text(version: Version) -> str:
    split = held_out(version) or {}
    golden = version.golden_set.rows if version.golden_set is not None else 0
    total = int(split.get("examples") or 0)
    if golden and total > golden:
        return f"on {golden:,} golden examples and {total - golden:,} held-out rows"
    if golden:
        return f"on {golden:,} golden examples"
    return f"on {total:,} held-out rows"


def target_text(version: Version, metric: str | None, target: float, score: float | None) -> str:
    goal = f"the {target_percent(target)} target"
    if score is None:
        return f"Not scored yet against {goal}."
    scored = f"v{version.number} scores {percent_text(score)} on {metric} {rows_text(version)}"
    if not meets_target(score, target):
        return f"{scored}, {percent_text(target - score).removesuffix('%')} points short of {goal}."
    if version.kind == VersionKind.PROMPT:
        return f"{scored}, which meets {goal} without training: no training is needed."
    return f"{scored}, which meets {goal}."


def target_card(model: Model, version: Version) -> CardTarget | None:
    rule = rule_of(model)
    if rule.target is None:
        return None
    metric = version_metric(version)
    score = accuracy_of(version) if is_scored(version) else None
    met = None if score is None else meets_target(score, rule.target)
    return CardTarget(
        min_score=rule.target,
        metric=metric,
        required=rule.requires_target,
        met=met,
        no_training_needed=bool(met) and version.kind == VersionKind.PROMPT,
        text=target_text(version, metric, rule.target, score),
    )


def headline_side(side: Side | None) -> CardHeadlineSide | None:
    if side is None:
        return None
    price = side.price
    return CardHeadlineSide(
        name=side.name,
        score=side.score,
        per_1m=rounded(price.per_1m, 6) if price is not None else None,
        currency=price.currency if price is not None else None,
        device_seconds_per_1m=rounded(price.device_seconds_per_1m, 3) if price is not None else None,
        latency_p50_ms=rounded(side.p50_ms, 1),
        latency_p95_ms=rounded(side.p95_ms, 1),
    )


def headline_card(found: Headline | None) -> CardHeadline | None:
    if found is None:
        return None
    version = headline_side(found.version)
    if version is None:
        return None
    return CardHeadline(
        text=found.text,
        version=version,
        live=headline_side(found.live),
        baseline=headline_side(found.baseline),
        reference=headline_side(found.reference),
    )


def few_rows_limit(data: CardData) -> CardLimit | None:
    rare = [row for row in data.label_balance or [] if row.train < FEW_TRAINING_ROWS]
    if not rare:
        return None
    rare.sort(key=lambda row: (row.train, row.label))
    noun = "label has" if len(rare) == 1 else "labels have"
    return CardLimit(
        kind="few_training_rows",
        text=f"{len(rare)} {noun} fewer than {FEW_TRAINING_ROWS} training rows: "
        + ", ".join([f"{row.label} ({row.train})" for row in rare])
        + ".",
        labels=[row.label for row in rare],
    )


def label_limits(evaluation: CardEvaluation) -> list[CardLimit]:
    scores = evaluation.per_label or []
    found: list[CardLimit] = []
    missing = [score.label for score in scores if score.support == 0]
    if missing:
        found.append(
            CardLimit(
                kind="unmeasured_labels",
                text=f"Not measured, with no held-out rows: {', '.join(missing)}.",
                labels=missing,
            )
        )
    weak = [score for score in scores if score.support > 0 and (score.recall or 0.0) < LOW_RECALL]
    if weak:
        weak.sort(key=lambda score: (score.recall or 0.0, score.label))
        found.append(
            CardLimit(
                kind="low_recall",
                text=f"Held-out recall is below {LOW_RECALL:.0%} for "
                + ", ".join([f"{score.label} ({score.correct} of {score.support})" for score in weak])
                + ".",
                labels=[score.label for score in weak],
            )
        )
    return found


def score_limits(evaluation: CardEvaluation) -> list[CardLimit]:
    split = evaluation.held_out
    if split is None:
        return []
    found: list[CardLimit] = []
    if split.invalid_rate > 0:
        found.append(
            CardLimit(
                kind="invalid_outputs",
                text=f"{percent_text(split.invalid_rate)} of held-out answers were not one of the labels.",
            )
        )
    if 0 < split.examples < SMALL_HELD_OUT:
        found.append(
            CardLimit(
                kind="small_held_out",
                text=f"The held-out set has {split.examples} rows from the same data as training: one row moves "
                f"accuracy by {100 / split.examples:.1f} points, and inputs unlike the training data are not measured.",
            )
        )
    baseline = evaluation.prompt_only
    if baseline is not None and baseline.accuracy_change is not None and baseline.accuracy_change < 0:
        data = "on the same data" if baseline.same_data else "on other data"
        found.append(
            CardLimit(
                kind="below_prompt_only",
                text=f"Prompt-only v{baseline.number} scores higher on held-out rows {data}: "
                f"{percent_text(baseline.held_out_accuracy or 0.0)} against {percent_text(split.accuracy)}.",
            )
        )
    return found


def unscored_reason(version: Version, data: CardData | None) -> str:
    if data is None and version.golden_set is None:
        return "the version has no data yet"
    if version.status == VersionStatus.CANCELLED:
        return "it was cancelled"
    return "scoring failed" if version.status == VersionStatus.FAILED else "scoring has not finished"


def data_limits(data: CardData | None) -> list[CardLimit]:
    if data is None:
        return []
    found: list[CardLimit] = []
    rare = few_rows_limit(data)
    if rare is not None:
        found.append(rare)
    return found


def leak_limits(data: CardData | None) -> list[CardLimit]:
    checks = data.checks if data is not None else []
    leak = next((check for check in checks if check.check == "leakage" and check.status == "warning"), None)
    return [] if leak is None else [CardLimit(kind="train_test_overlap", text=leak.detail)]


def derived_limits(version: Version, data: CardData | None, evaluation: CardEvaluation) -> list[CardLimit]:
    found: list[CardLimit] = []
    if not evaluation.scored:
        reason = unscored_reason(version, data)
        found.append(CardLimit(kind="not_scored", text=f"Nothing on this card is measured yet: {reason}."))
    found += data_limits(data)
    found += label_limits(evaluation)
    found += score_limits(evaluation)
    return found + leak_limits(data)


IN_PROGRESS: dict[str, VersionState] = {
    VersionStatus.TRAINING: "training",
    VersionStatus.EVALUATING: "scoring",
    VersionStatus.FAILED: "failed",
    VersionStatus.CANCELLED: "cancelled",
    VersionStatus.DELETING: "deleting",
}


def deployable(model: Model, version: Version) -> bool:
    same_base = version.base_model == model.base_model
    return version.status == VersionStatus.READY and same_base and decision(model, version).passed


def state_of(model: Model, version: Version) -> VersionState:
    live = live_version(model)
    if live is not None and live.id == version.id:
        return "live"
    if version.status in IN_PROGRESS:
        return IN_PROGRESS[version.status]
    return "ready_to_deploy" if deployable(model, version) else "not_deployed"


def card_labels(version: Version) -> list[str]:
    labels = version_contract(version).labels
    if labels is None:
        return []
    if version.dataset_version is not None:
        return sorted(version.dataset_version.labels)
    return sorted(labels)


def card_data_of(session: Session, settings: Settings, version: Version) -> CardData | None:
    found = version.dataset_version
    if found is None:
        return None
    labelled = version_contract(version).labels is not None
    return data_card(session, found, dataset_version_splits(session, settings, found) if labelled else None)


def build_card(session: Session, settings: Settings, model: Model, version: Version, owner: str) -> ModelCard:
    events = card_events(session, model)
    history = history_of(events, model, version.number)
    creator = creator_of(events, model, version.number)
    data = card_data_of(session, settings, version)
    evaluation = evaluation_card(session, model, version)
    return ModelCard(
        version=CardVersion(
            id=f"{model.slug}@{version.number}",
            slug=model.slug,
            name=model.name,
            number=version.number,
            kind=version.kind,
            status=version.status,
            state=state_of(model, version),
            created_at=stamp(version.created_at) or "",
            created_by=creator,
            note=version.note or "",
        ),
        purpose=CardPurpose(description=model.description, task=model.preset, labels=card_labels(version)),
        base_model=base_card(session, model, version),
        training_data=data,
        training=training_card(session, model, version),
        evaluation=evaluation,
        limits=CardLimits(derived=derived_limits(version, data, evaluation), known_limits=version.known_limits or ""),
        use=CardUse(intended_use=version.intended_use or "", owner=creator or owner),
        approvals=[entry for entry in history if entry.kind == "deployed"],
        deployments=history,
    )
