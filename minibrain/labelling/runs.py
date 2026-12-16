import json
import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any

import duckdb
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.feedback import (
    DOWN,
    ORIGIN_API,
    ORIGIN_LABELLING,
    ORIGIN_PLAYGROUND,
    UP,
    cleaned,
    example_of,
    golden_keys,
    input_key,
    refresh_group,
)
from minibrain.data.golden_rows import normalized
from minibrain.data.mapping import PAIR, ColumnMap, mapping_sql, read_map
from minibrain.data.shared import dataset_sql, dataset_tables
from minibrain.data.sources import SourceError, Table, quote_identifier, sandbox
from minibrain.data.splits import HELD_OUT
from minibrain.jobs.queue import enqueue
from minibrain.labelling.job import PER_MINUTE
from minibrain.labelling.queries import answer_length_sql, unanswered_sql
from minibrain.presets import preset
from minibrain.providers.terms import terms_warning
from minibrain.references.store import ReferenceProblem, get_reference, key_problem, require_allowed
from minibrain.registry.models import (
    AuditEvent,
    Dataset,
    Feedback,
    FeedbackStatus,
    Job,
    JobKind,
    LabellingRun,
    Model,
    ReferenceModel,
    Version,
    VersionKind,
    now,
)
from minibrain.registry.prices import load_prices
from minibrain.registry.service import ConflictError
from minibrain.serve.structured import unfenced
from minibrain.settings import Settings
from minibrain.tasks.contracts import Contract
from minibrain.tasks.examples import Example
from minibrain.tasks.prompting import Prompting
from minibrain.tasks.service import contract_of, instructions_for, prompting_of

LABELLING = "labelling"
READY = "ready"
FAILED = "failed"
RUN = "labelling_run"
MOST_ROWS = 2_000
SAMPLES = (1, 3)
CHARS_PER_TOKEN = 4
MESSAGE_TOKENS = 8
LABEL_TOKENS = 12
JSON_TOKENS = 200
TEXT_TOKENS = 300
PER_TOKENS = 1_000_000
COMMENT_CHARACTERS = 2_000
OTHERS_SHOWN = 3
CORRECTIONS_SHOWN = 10
ANSWERED_BY_MACHINE = (ORIGIN_API, ORIGIN_PLAYGROUND, ORIGIN_LABELLING)
NO_DATASET = "{name} has no dataset yet: give it data first"
CHAT_DATA = (
    "labelling fills in answers for an input column; {name}'s dataset maps a messages column, so its rows are "
    "conversations that already end in an answer"
)
NOTHING = "every row of {dataset} has an answer, or is already waiting for review"
RUNNING = "{name} is already being labelled; wait for that run to finish"


@dataclass(frozen=True)
class Found:
    inputs: list[str]
    unanswered: int
    answer_chars: float | None


@dataclass(frozen=True)
class Plan:
    dataset: Dataset
    prompting: Prompting
    inputs: list[str]
    unanswered: int
    waiting: int
    answer_chars: float | None
    corrections: int


@dataclass(frozen=True)
class Estimate:
    rows: int
    samples: int
    requests: int
    prompt_tokens: int
    completion_tokens: int
    currency: str
    input_price: float
    output_price: float

    @property
    def total(self) -> float:
        return (self.prompt_tokens * self.input_price + self.completion_tokens * self.output_price) / PER_TOKENS

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {"total": self.total}


def tokens_of(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN) + MESSAGE_TOKENS


def labelling_map(model: Model, dataset: Dataset) -> ColumnMap | None:
    mapping = read_map(dataset.template)
    if mapping is not None and mapping.kind != PAIR:
        raise ConflictError(CHAT_DATA.format(name=model.name))
    return mapping


def column_types(connection: duckdb.DuckDBPyConnection, tables: Sequence[Table]) -> dict[str, str]:
    described = (connection.execute(f"DESCRIBE {quote_identifier(table.name)}").fetchall() for table in tables)
    return {str(row[0]): str(row[1]) for rows in described for row in rows}


def labelling_sql(dataset: Dataset, mapping: ColumnMap | None, types: dict[str, str]) -> str:
    if mapping is None:
        return dataset_sql(dataset)
    return mapping_sql(replace(mapping, skip_empty=False), [source.table_name for source in dataset.sources], types)


def dedupe(texts: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for text in texts:
        seen.setdefault(input_key(text), text)
    return list(seen.values())


def found_rows(settings: Settings, store: ArtifactStore, model: Model, dataset: Dataset) -> Found:
    mapping = labelling_map(model, dataset)
    tables, aliases = dataset_tables(settings, store, dataset)
    try:
        with sandbox(tables, aliases) as connection:
            sql = labelling_sql(dataset, mapping, column_types(connection, tables) if mapping else {})
            texts = connection.execute(unanswered_sql(sql)).fetchall()
            mean = connection.execute(answer_length_sql(sql)).fetchone()
    except SourceError as error:
        raise ConflictError(f"could not read the rows of {dataset.name}: {error}") from error
    inputs = dedupe([str(row[0]).strip() for row in texts])
    answer_chars = float(mean[0]) if mean and mean[0] is not None else None
    return Found(inputs=inputs, unanswered=len(inputs), answer_chars=answer_chars)


def waiting_keys(session: Session, model: Model) -> set[str]:
    query = select(Feedback.input_key).where(Feedback.model_id == model.id, Feedback.status != FeedbackStatus.REJECTED)
    return set(session.scalars(query))


def newest_prompt(model: Model) -> Version | None:
    prompts = [version for version in model.versions if version.kind == VersionKind.PROMPT]
    return max(prompts, key=lambda version: version.number, default=None)


def machine_answer(item: Feedback) -> str | None:
    return cleaned(item.correction if item.origin == ORIGIN_LABELLING else item.output)


def corrected(item: Feedback) -> bool:
    machine = machine_answer(item)
    if machine is None:
        return item.rating == DOWN
    return machine.split() != (item.label or "").split()


def corrections_of(session: Session, model: Model) -> list[Example]:
    query = select(Feedback).where(
        Feedback.model_id == model.id,
        Feedback.status == FeedbackStatus.ACCEPTED,
        Feedback.label.is_not(None),
        Feedback.origin.in_(ANSWERED_BY_MACHINE),
        or_(Feedback.split.is_(None), Feedback.split != HELD_OUT),
    )
    seen = golden_keys(session, model)
    found: list[Example] = []
    for item in session.scalars(query.order_by(Feedback.reviewed_at.desc(), Feedback.id.desc())):
        example = example_of(item)
        if example is None or normalized(example.input) in seen:
            continue
        seen.add(normalized(example.input))
        if corrected(item):
            found.append(example)
        if len(found) == CORRECTIONS_SHOWN:
            break
    return found[::-1]


def prompting_for(model: Model, corrections: list[Example]) -> Prompting:
    contract = contract_of(model)
    newest = newest_prompt(model)
    taken = {normalized(example.input) for example in corrections}
    shots = [
        shot
        for shot in (prompting_of(newest).shots if newest is not None else ())
        if normalized(shot.input) not in taken
    ]
    return Prompting(instructions_for(model, contract, VersionKind.PROMPT), contract, (*shots, *corrections))


def plan_for(session: Session, settings: Settings, store: ArtifactStore, model: Model) -> Plan:
    dataset = model.dataset
    if dataset is None:
        raise ConflictError(NO_DATASET.format(name=model.name))
    found = found_rows(settings, store, model, dataset)
    taken = waiting_keys(session, model)
    inputs = [text for text in found.inputs if input_key(text) not in taken]
    corrections = corrections_of(session, model)
    return Plan(
        dataset=dataset,
        prompting=prompting_for(model, corrections),
        inputs=inputs,
        unanswered=found.unanswered,
        waiting=found.unanswered - len(inputs),
        answer_chars=found.answer_chars,
        corrections=len(corrections),
    )


def answer_tokens(contract: Contract, answer_chars: float | None) -> int:
    if answer_chars is not None:
        wrapped = answer_chars + 12 if contract.labels is not None else answer_chars
        return math.ceil(wrapped / CHARS_PER_TOKEN) + 1
    if contract.labels is not None:
        return LABEL_TOKENS
    return JSON_TOKENS if contract.schema is not None else TEXT_TOKENS


def prompt_overhead(prompting: Prompting) -> int:
    messages = prompting.messages([{"role": "user", "content": "."}])
    schema = json.dumps(prompting.contract.schema) if prompting.contract.schema is not None else ""
    return sum(tokens_of(str(message.get("content") or "")) for message in messages) + tokens_of(schema)


def estimate_for(plan: Plan, reference: ReferenceModel, samples: int, rows: int, currency: str) -> Estimate:
    chosen = plan.inputs[:rows]
    overhead = prompt_overhead(plan.prompting)
    prompt = sum(overhead + tokens_of(text) for text in chosen) * samples
    completion = answer_tokens(plan.prompting.contract, plan.answer_chars) * len(chosen) * samples
    return Estimate(
        rows=len(chosen),
        samples=samples,
        requests=len(chosen) * samples,
        prompt_tokens=prompt,
        completion_tokens=completion,
        currency=currency,
        input_price=reference.input_price,
        output_price=reference.output_price,
    )


def checked_samples(samples: int) -> int:
    if samples not in SAMPLES:
        raise ReferenceProblem("ask each row once, or three times to find the uncertain rows")
    return samples


def checked_rows(rows: int | None) -> int:
    chosen = MOST_ROWS if rows is None else rows
    if chosen < 1 or chosen > MOST_ROWS:
        raise ReferenceProblem(f"label between 1 and {MOST_ROWS} rows in one run")
    return chosen


def active_run(session: Session, model: Model) -> LabellingRun | None:
    query = select(LabellingRun).where(LabellingRun.model_id == model.id, LabellingRun.status == LABELLING)
    return session.scalars(query).first()


def runs_for(session: Session, model: Model) -> list[LabellingRun]:
    query = select(LabellingRun).where(LabellingRun.model_id == model.id).order_by(LabellingRun.id.desc())
    return list(session.scalars(query))


def teacher_terms_warning(session: Session, dataset: Dataset) -> str | None:
    query = (
        select(LabellingRun.provider, LabellingRun.provider_model)
        .join(Model, LabellingRun.model_id == Model.id)
        .where(Model.dataset_id == dataset.id, LabellingRun.status != FAILED)
        .distinct()
    )
    warnings = (terms_warning(provider, model) for provider, model in session.execute(query))
    return next((found for found in warnings if found is not None), None)


def recent_runs(session: Session, limit: int) -> list[LabellingRun]:
    return list(session.scalars(select(LabellingRun).order_by(LabellingRun.id.desc()).limit(limit)))


def run_params(model: Model, run: LabellingRun, plan: Plan, inputs: list[str], region: str | None) -> dict[str, Any]:
    return {
        "slug": model.slug,
        RUN: run.id,
        "reference_model": run.reference_model_id,
        "name": run.name,
        "provider": run.provider,
        "base_url": run.base_url,
        "region": region,
        "provider_model": run.provider_model,
        "rows": len(inputs),
        "samples": run.samples,
        "per_minute": PER_MINUTE,
        "inputs": inputs,
        "prompting": plan.prompting.as_dict(),
        "answer_tokens": preset(model.preset).answer_tokens,
    }


def audit_run(session: Session, actor: str, model: Model, run: LabellingRun, plan: Plan, estimate: Estimate) -> None:
    detail = {
        "name": model.name,
        "reference": run.name,
        "provider": run.provider,
        "provider_model": run.provider_model,
        "address": run.base_url,
        "inside_network": run.inside_network,
        "dataset": run.dataset,
        "rows": run.rows,
        "samples": run.samples,
        "corrections": plan.corrections,
        "requests": estimate.requests,
        "estimate": round(estimate.total, 4),
        "currency": estimate.currency,
        "job": run.job_id,
    }
    session.add(AuditEvent(actor=actor, action="model.label", target=model.slug, detail=detail))


def start_run(
    session: Session,
    settings: Settings,
    store: ArtifactStore,
    model: Model,
    reference_id: int,
    samples: int,
    rows: int | None,
    actor: str,
) -> LabellingRun:
    chosen_samples, most = checked_samples(samples), checked_rows(rows)
    reference = get_reference(session, reference_id)
    require_allowed(session, reference.base_url)
    problem = key_problem(settings, reference)
    if problem is not None:
        raise ReferenceProblem(problem)
    if active_run(session, model) is not None:
        raise ConflictError(RUNNING.format(name=model.name))
    plan = plan_for(session, settings, store, model)
    inputs = plan.inputs[:most]
    if not inputs:
        raise ConflictError(NOTHING.format(dataset=plan.dataset.name))
    currency = load_prices(session).currency
    estimate = estimate_for(plan, reference, chosen_samples, most, currency)
    run = LabellingRun(
        model_id=model.id,
        reference_model_id=reference.id,
        name=reference.name,
        provider=reference.provider,
        provider_model=reference.model,
        base_url=reference.base_url,
        input_price=reference.input_price,
        output_price=reference.output_price,
        currency=currency,
        dataset=plan.dataset.name,
        rows=len(inputs),
        samples=chosen_samples,
        estimate=estimate.as_dict(),
        status=LABELLING,
        requested_by=actor,
        inside_network=reference.inside_network,
    )
    session.add(run)
    session.flush()
    params = run_params(model, run, plan, inputs, reference.region)
    job = enqueue(session, JobKind.LABEL, params, model.id, None, f"label:{run.id}")
    run.job_id = job.id
    audit_run(session, actor, model, run, plan, estimate)
    return run


def run_of(session: Session, job: Job) -> LabellingRun | None:
    found = job.params.get(RUN)
    return session.get(LabellingRun, int(found)) if isinstance(found, int) else None


def normal(contract: Contract, text: str) -> str:
    cleaned = text.strip()
    if contract.schema is not None and contract.labels is None:
        try:
            return json.dumps(json.loads(unfenced(cleaned)), sort_keys=True, separators=(",", ":"))
        except json.JSONDecodeError:
            return cleaned
    return " ".join(cleaned.split()).casefold()


@dataclass(frozen=True)
class Labelled:
    input: str
    answer: str
    agreement: float
    others: tuple[str, ...]


def labelled_row(contract: Contract, text: str, answers: list[str], samples: int) -> Labelled | None:
    given = [answer for answer in answers if answer.strip()]
    if not given:
        return None
    votes = Counter(normal(contract, answer) for answer in given)
    top, count = votes.most_common(1)[0]
    answer = next(answer.strip() for answer in given if normal(contract, answer) == top)
    others = tuple(dict.fromkeys(item.strip() for item in given if normal(contract, item) != top))
    return Labelled(input=text, answer=answer, agreement=count / samples, others=others)


def comment_of(row: Labelled, samples: int) -> str | None:
    if samples == 1:
        return None
    matched = round(row.agreement * samples)
    if matched == samples:
        return f"Asked {samples} times; every answer matched."
    said = f"Asked {samples} times; {matched} of the answers matched this one."
    if row.others:
        said += " Other answers: " + "; ".join(row.others[:OTHERS_SHOWN])
    return said[:COMMENT_CHARACTERS]


def answers_of(job: Job) -> list[list[str]]:
    found = (job.result or {}).get("answers") or []
    return [[str(answer) for answer in group] for group in found if isinstance(group, list)]


def labelled(session: Session, job: Job) -> None:
    run = run_of(session, job)
    if run is None:
        return
    model = run.model
    contract = Contract.from_dict(job.params.get("prompting", {}).get("contract"))
    inputs = [str(text) for text in job.params.get("inputs") or []]
    rows = [
        labelled_row(contract, text, answers, run.samples)
        for text, answers in zip(inputs, answers_of(job), strict=False)
    ]
    taken = waiting_keys(session, model)
    kept = [row for row in rows if row is not None and input_key(row.input) not in taken]
    moment = now()
    for row in sorted(kept, key=lambda item: -item.agreement):
        session.add(
            Feedback(
                model_id=model.id,
                origin=ORIGIN_LABELLING,
                rating=UP,
                input=row.input,
                input_key=input_key(row.input),
                correction=row.answer,
                comment=comment_of(row, run.samples),
                status=FeedbackStatus.PENDING,
                sent_by=run.name,
                agreement=row.agreement,
                created_at=moment,
                updated_at=moment,
            )
        )
    session.flush()
    for row in kept:
        refresh_group(session, model.id, input_key(row.input))
    run.usage = dict((job.result or {}).get("usage") or {})
    run.outcome = {
        "labelled": len(kept),
        "uncertain": sum(1 for row in kept if row.agreement < 1),
        "failed": sum(1 for row in rows if row is None),
    }
    run.job_id = job.id
    finished(run, READY)


def finished(run: LabellingRun, status: str, error: str | None = None) -> None:
    run.status = status
    run.error = error
    run.finished_at = now()


def failed(session: Session, job: Job) -> None:
    run = run_of(session, job)
    if run is not None and run.status == LABELLING:
        finished(run, FAILED, job.error or "the run failed")


def retried(session: Session, job: Job) -> None:
    run = run_of(session, job)
    if run is None:
        return
    run.status = LABELLING
    run.error = None
    run.finished_at = None
    run.job_id = job.id


@dataclass(frozen=True)
class Cost:
    currency: str
    prompt_tokens: int
    completion_tokens: int
    total: float


def cost_of(run: LabellingRun) -> Cost | None:
    usage = run.usage or {}
    if not usage.get("requests"):
        return None
    prompt, completion = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
    total = (prompt * run.input_price + completion * run.output_price) / PER_TOKENS
    return Cost(currency=run.currency, prompt_tokens=prompt, completion_tokens=completion, total=total)
