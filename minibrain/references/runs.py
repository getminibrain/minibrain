import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.golden import golden_location
from minibrain.data.golden_rows import scoring_splits
from minibrain.jobs.queue import enqueue
from minibrain.jobs.specs import golden_set_ref, scored_data_ref
from minibrain.models.registry import resolve_spec
from minibrain.models.usage import touch
from minibrain.presets import preset
from minibrain.providers.chat import PROVIDER_LABELS
from minibrain.references.job import SPLITS
from minibrain.references.store import ReferenceProblem, get_reference, key_problem, require_allowed
from minibrain.registry.files import dataset_version_location, store_for
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    SYSTEM_ACTOR,
    AuditEvent,
    Job,
    JobKind,
    Model,
    ReferenceModel,
    ReferenceRun,
    Version,
    VersionKind,
    VersionStatus,
    now,
)
from minibrain.registry.prices import load_prices
from minibrain.registry.service import ConflictError
from minibrain.settings import Settings
from minibrain.sql.runs import finished_sql_jobs, merged_runs
from minibrain.sql.scoring import queued_queries
from minibrain.tasks.contracts import FREE_TEXT, Contract
from minibrain.tasks.examples import Example
from minibrain.tasks.graders import EXECUTION, Grader, Judge, build, grade
from minibrain.tasks.judge import Item, judge_of, pending_items
from minibrain.tasks.service import judge_scores, model_graders, prompting_of, told

SCORING = "scoring"
JUDGING = "judging"
READY = "ready"
FAILED = "failed"
ACTIVE = (SCORING, JUDGING)
RUN = "reference_run"
PER_TOKENS = 1_000_000


@dataclass(frozen=True)
class Plan:
    baseline: Version
    test_rows: int
    held_out_rows: int
    examples: int

    @property
    def rows(self) -> int:
        return self.test_rows + self.held_out_rows


@dataclass(frozen=True)
class Cost:
    currency: str
    input_price: float
    output_price: float
    requests: int
    prompt_tokens: int
    completion_tokens: int

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def total(self) -> float:
        return (self.prompt_tokens * self.input_price + self.completion_tokens * self.output_price) / PER_TOKENS

    @property
    def per_1m(self) -> float | None:
        return self.total / self.tokens * PER_TOKENS if self.tokens else None


def held_out_counts(version: Version) -> tuple[int, int]:
    counts = version.dataset_version.counts if version.dataset_version is not None else {}
    golden = version.golden_set.rows if version.golden_set is not None else 0
    return int(counts.get("golden", 0)), int(counts.get("eval", 0)) + golden


def has_rows(version: Version) -> bool:
    return sum(held_out_counts(version)) > 0 and version.status != VersionStatus.DELETING


def baseline_of(model: Model) -> Version | None:
    prompt_only = sorted(
        (version for version in model.versions if version.kind == VersionKind.PROMPT and has_rows(version)),
        key=lambda version: version.number,
    )
    return prompt_only[0] if prompt_only else None


def plan_for(model: Model) -> Plan:
    baseline = baseline_of(model)
    if baseline is None:
        raise ConflictError(f"{model.name} has no held-out rows yet: give it data or a golden set first")
    test_rows, held_out_rows = held_out_counts(baseline)
    return Plan(baseline, test_rows, held_out_rows, len(baseline.shots or []))


def runs_for(session: Session, model: Model) -> list[ReferenceRun]:
    query = select(ReferenceRun).where(ReferenceRun.model_id == model.id).order_by(ReferenceRun.id.desc())
    return list(session.scalars(query))


def active_run(session: Session, model: Model, reference: ReferenceModel) -> ReferenceRun | None:
    query = select(ReferenceRun).where(
        ReferenceRun.model_id == model.id,
        ReferenceRun.reference_model_id == reference.id,
        ReferenceRun.status.in_(ACTIVE),
    )
    return session.scalars(query).first()


def run_params(session: Session, model: Model, run: ReferenceRun, plan: Plan, region: str | None) -> dict[str, Any]:
    return {
        "slug": model.slug,
        RUN: run.id,
        "reference_model": run.reference_model_id,
        "name": run.name,
        "provider": run.provider,
        "base_url": run.base_url,
        "region": region,
        "provider_model": run.provider_model,
        "rows": run.rows,
        "dataset_version": scored_data_ref(session, plan.baseline),
        "golden_set": golden_set_ref(session, plan.baseline.golden_set),
        "prompting": prompting_of(plan.baseline).as_dict(),
        "answer_tokens": preset(model.preset).answer_tokens,
    }


def audit_run(session: Session, actor: str, model: Model, run: ReferenceRun, plan: Plan) -> None:
    detail = {
        "name": model.name,
        "reference": run.name,
        "provider": run.provider,
        "provider_model": run.provider_model,
        "address": run.base_url,
        "inside_network": run.inside_network,
        "rows": run.rows,
        "examples": plan.examples,
        "baseline": plan.baseline.number,
        "dataset_version": plan.baseline.dataset_version.hash if plan.baseline.dataset_version else None,
        "golden_set": plan.baseline.golden_set.number if plan.baseline.golden_set else None,
        "job": run.job_id,
    }
    session.add(AuditEvent(actor=actor, action="model.reference_score", target=model.slug, detail=detail))


def start_run(
    session: Session, settings: Settings, model: Model, reference: ReferenceModel, plan: Plan, actor: str
) -> ReferenceRun:
    running = active_run(session, model, reference)
    if running is not None:
        return running
    require_allowed(session, reference.base_url)
    problem = key_problem(settings, reference)
    if problem is not None:
        raise ReferenceProblem(problem)
    baseline = plan.baseline
    run = ReferenceRun(
        model_id=model.id,
        reference_model_id=reference.id,
        dataset_version_id=baseline.dataset_version_id,
        golden_set_id=baseline.golden_set_id,
        baseline=baseline.number,
        name=reference.name,
        provider=reference.provider,
        provider_model=reference.model,
        base_url=reference.base_url,
        input_price=reference.input_price,
        output_price=reference.output_price,
        currency=load_prices(session).currency,
        contract=dict(baseline.contract or {}),
        instructions=baseline.instructions or "",
        graders=[dict(config) for config in baseline.graders],
        rows=plan.rows,
        status=SCORING,
        requested_by=actor,
        inside_network=reference.inside_network,
    )
    session.add(run)
    session.flush()
    params = run_params(session, model, run, plan, reference.region)
    job = enqueue(session, JobKind.REFERENCE, params, model.id, None, f"reference:{run.id}")
    run.job_id = job.id
    audit_run(session, actor, model, run, plan)
    return run


def start_runs(
    session: Session, settings: Settings, model: Model, reference_ids: Sequence[int], actor: str
) -> list[ReferenceRun]:
    if not reference_ids:
        raise ReferenceProblem("pick at least one reference model")
    plan = plan_for(model)
    references = [get_reference(session, reference_id) for reference_id in dict.fromkeys(reference_ids)]
    return [start_run(session, settings, model, reference, plan, actor) for reference in references]


def contract_of(run: ReferenceRun) -> Contract:
    return Contract.from_dict(run.contract) if run.contract else FREE_TEXT


def graders_of(
    run: ReferenceRun, found: Mapping[str, float] | None = None, runs: Mapping[str, Mapping[str, Any]] | None = None
) -> list[Grader]:
    contract = contract_of(run)
    return [build(config, contract, found, runs) for config in run.graders]


def execution_of(run: ReferenceRun) -> dict[str, Any] | None:
    return next((dict(config) for config in run.graders if config.get("name") == EXECUTION), None)


def sql_runs(session: Session, run: ReferenceRun) -> dict[str, dict[str, Any]]:
    if execution_of(run) is None:
        return {}
    jobs = finished_sql_jobs(session, model_id=run.model_id)
    return merged_runs([job for job in jobs if job.params.get(RUN) == run.id])


def examples_of(session: Session, store: ArtifactStore, run: ReferenceRun) -> dict[str, list[Example]]:
    data = run.dataset_version
    location = dataset_version_location(session, store, data) if data is not None and data.counts else None
    golden = golden_location(session, store, run.golden_set) if run.golden_set is not None else None
    if location is None and golden is None:
        return {}
    return scoring_splits(location, golden)


def judge_keys(
    judge: Judge | None, examples: dict[str, list[Example]], answers: Mapping[str, Sequence[str]]
) -> list[str]:
    if judge is None:
        return []
    return [
        judge.key(answer, example)
        for name, rows in examples.items()
        for example, answer in zip(rows, answers.get(name, []), strict=True)
    ]


def found_scores(
    session: Session, run: ReferenceRun, examples: dict[str, list[Example]], answers: Mapping[str, Sequence[str]]
) -> dict[str, float]:
    return judge_scores(session, judge_keys(judge_of(graders_of(run)), examples, answers))


def graded(
    run: ReferenceRun,
    found: Mapping[str, float],
    examples: dict[str, list[Example]],
    answers: Mapping[str, Sequence[str]],
    runs: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    graders = graders_of(run, found, runs)
    contract = contract_of(run)
    return {name: grade(graders, contract, rows, list(answers.get(name, []))) for name, rows in examples.items()}


def judge_params(
    session: Session, settings: Settings, run: ReferenceRun, judge: Judge, items: list[Item]
) -> dict[str, Any]:
    touch(session, judge.model)
    return {
        "slug": run.model.slug,
        "number": run.baseline,
        "base_model": judge.model,
        "base_spec": resolve_spec(session, settings, judge.model).as_dict(),
        "rubric": judge.rubric,
        "judge": judge.model,
        "judge_version": judge.model_version,
        "instructions": judge.instructions,
        "items": [item.as_dict() for item in items],
        RUN: run.id,
    }


def judge_key(run: ReferenceRun) -> str:
    digest = hashlib.sha256(json.dumps(run.graders, sort_keys=True).encode(), usedforsecurity=False).hexdigest()
    return f"reference-judge:{run.id}:{digest[:16]}"


def sql_key(run: ReferenceRun) -> str:
    digest = hashlib.sha256(json.dumps(run.graders, sort_keys=True).encode(), usedforsecurity=False).hexdigest()
    return f"reference-sql:{run.id}:{digest[:16]}"


def queue_sql(
    session: Session, run: ReferenceRun, examples: dict[str, list[Example]], answers: Mapping[str, Sequence[str]]
) -> bool:
    config = execution_of(run)
    if config is None or not examples:
        return False
    database = dict(config.get("database") or {})
    queries = queued_queries(examples, answers)
    params: dict[str, Any] = {
        "slug": run.model.slug,
        "number": run.baseline,
        "database": database,
        "queries": [{"key": key, "sql": sql} for key, sql in queries.items()],
        RUN: run.id,
    }
    if isinstance(database.get("connection"), int):
        params["connection_id"] = database["connection"]
    enqueue(session, JobKind.SQL, params, run.model_id, None, sql_key(run))
    return True


def settle(session: Session, settings: Settings, run: ReferenceRun, ran_sql: bool = False) -> None:
    answers = run.answers or {}
    examples = examples_of(session, store_for(settings), run)
    found = found_scores(session, run, examples, answers)
    kept = {name: value for name, value in (run.metrics or {}).items() if name not in SPLITS}
    run.metrics = kept | graded(run, found, examples, answers, sql_runs(session, run))
    if not ran_sql and queue_sql(session, run, examples, answers):
        run.status = SCORING
        return
    judge = judge_of(graders_of(run, found))
    items = [
        item
        for name, rows in examples.items()
        for item in (pending_items(judge, rows, answers.get(name, [])) if judge is not None else [])
    ]
    if judge is None or not items:
        finished(run, READY)
        return
    unique = list({item.key: item for item in items}.values())
    params = judge_params(session, settings, run, judge, unique)
    enqueue(session, JobKind.JUDGE, params, run.model_id, None, judge_key(run))
    run.status = JUDGING


def finished(run: ReferenceRun, status: str, error: str | None = None) -> None:
    run.status = status
    run.error = error
    run.finished_at = now()


def run_of(session: Session, job: Job) -> ReferenceRun | None:
    found = job.params.get(RUN)
    return session.get(ReferenceRun, int(found)) if isinstance(found, int) else None


def scored(session: Session, settings: Settings, job: Job) -> None:
    run = run_of(session, job)
    if run is None:
        return
    result = job.result or {}
    run.answers = {name: [str(answer) for answer in result.get("answers", {}).get(name, [])] for name in SPLITS}
    run.metrics = {"usage": dict(result.get("usage") or {}), "latency": dict(result.get("latency") or {})}
    run.job_id = job.id
    settle(session, settings, run)


def judged(session: Session, settings: Settings, job: Job) -> None:
    run = run_of(session, job)
    if run is None or run.answers is None:
        return
    examples = examples_of(session, store_for(settings), run)
    found = found_scores(session, run, examples, run.answers)
    run.metrics = dict(run.metrics or {}) | graded(run, found, examples, run.answers, sql_runs(session, run))
    finished(run, READY)


def sql_ran(session: Session, settings: Settings, job: Job) -> None:
    run = run_of(session, job)
    if run is None or run.answers is None:
        return
    settle(session, settings, run, ran_sql=True)


def failed(session: Session, job: Job) -> None:
    run = run_of(session, job)
    if run is None or run.status not in ACTIVE:
        return
    if job.kind in (JobKind.JUDGE, JobKind.SQL):
        finished(run, READY)
        return
    finished(run, FAILED, job.error or "the run failed")


def retried(session: Session, job: Job) -> None:
    run = run_of(session, job)
    if run is None:
        return
    run.status = JUDGING if job.kind == JobKind.JUDGE else SCORING
    run.error = None
    run.finished_at = None
    if job.kind == JobKind.REFERENCE:
        run.job_id = job.id


def regraded_configs(session: Session, model: Model, run: ReferenceRun) -> list[dict[str, Any]] | None:
    try:
        configs = model_graders(session, model, contract_of(run))
    except ConflictError:
        return None
    return [told(config, run.instructions) for config in configs]


def regrade(session: Session, settings: Settings, model: Model) -> list[ReferenceRun]:
    done: list[ReferenceRun] = []
    for run in runs_for(session, model):
        configs = regraded_configs(session, model, run)
        if configs is None or run.status != READY or run.answers is None:
            continue
        run.graders = configs
        settle(session, settings, run)
        done.append(run)
    return done


def cost_of(run: ReferenceRun) -> Cost | None:
    usage = (run.metrics or {}).get("usage") or {}
    requests = int(usage.get("requests") or 0)
    if not requests:
        return None
    return Cost(
        currency=run.currency,
        input_price=run.input_price,
        output_price=run.output_price,
        requests=requests,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
    )


def provider_label(provider: str) -> str:
    return PROVIDER_LABELS.get(provider, provider)


def delete_run(session: Session, model: Model, run: ReferenceRun, actor: str) -> None:
    job = run.job
    if run.status in ACTIVE and job is not None and job.status in ACTIVE_JOB_STATUSES:
        raise ConflictError(f"{run.name} is still being scored; cancel its job first")
    detail = {"name": model.name, "reference": run.name, "run": run.id}
    session.add(AuditEvent(actor=actor, action="model.reference_remove", target=model.slug, detail=detail))
    session.delete(run)


def sent(session: Session, job: Job, reference: ReferenceModel) -> None:
    detail = {
        "model": job.params.get("slug"),
        "purpose": job.kind,
        "run": job.params.get(RUN) or job.params.get("labelling_run"),
        "job": job.id,
        "attempt": job.attempt,
        "rows": job.params.get("rows"),
        "address": reference.base_url,
        "provider_model": reference.model,
    }
    session.add(
        AuditEvent(
            actor=SYSTEM_ACTOR, action="reference_model.send", target=f"reference_model:{reference.id}", detail=detail
        )
    )
