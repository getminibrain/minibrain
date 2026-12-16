from datetime import datetime
from typing import Literal, cast
from urllib.parse import urlparse

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from minibrain.api.access import builder
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.schemas import INSIDE_NETWORK, Provider
from minibrain.auth.identity import current_actor
from minibrain.labelling.runs import (
    MOST_ROWS,
    SAMPLES,
    Estimate,
    checked_rows,
    checked_samples,
    cost_of,
    estimate_for,
    plan_for,
    recent_runs,
    runs_for,
    start_run,
)
from minibrain.providers.chat import provider_label
from minibrain.providers.terms import terms_warning
from minibrain.references.store import get_reference, refusal, require_allowed
from minibrain.registry.models import LabellingRun, ReferenceModel
from minibrain.registry.prices import load_prices
from minibrain.registry.service import ConflictError, get_model

router = APIRouter(prefix="/api")

RunStatus = Literal["labelling", "ready", "failed"]
RECENT = 10


class LabellingPlan(BaseModel):
    dataset: str
    unanswered: int = Field(description="Distinct inputs in the dataset without an answer.")
    waiting: int = Field(description="Of those, inputs already in the review queue or accepted.")
    ready: int = Field(description="Inputs a run would send now.")
    most_rows: int = Field(description="The most rows one run sends.")
    samples: list[int] = Field(description="How many times a row can be asked.")
    output: Literal["labels", "json", "text"]
    corrections: int = Field(
        description="Answers people corrected in the review queue or the Playground, newest first, sent with every "
        "row as examples; never test examples."
    )


class LabellingRequest(BaseModel):
    reference_model_id: int
    samples: int = Field(default=1, description="1, or 3 to find the rows the reference model is unsure about.")
    rows: int | None = Field(default=None, description=f"Send at most this many rows; unset sends up to {MOST_ROWS}.")


class LabellingEstimate(BaseModel):
    reference: str
    provider: Provider
    provider_label: str
    provider_model: str
    host: str
    inside_network: bool = Field(description=INSIDE_NETWORK)
    rows: int
    samples: int
    requests: int
    prompt_tokens: int
    completion_tokens: int
    currency: str
    input_price: float
    output_price: float
    total: float = Field(description="The estimated cost at list price.")
    terms_warning: str | None = Field(
        default=None,
        description="Set when the provider's terms forbid training other models on its outputs, as labelled rows are.",
    )


class LabellingCost(BaseModel):
    currency: str
    prompt_tokens: int
    completion_tokens: int
    total: float


class LabellingRunInfo(BaseModel):
    id: int
    model: str
    model_name: str
    reference_model_id: int | None
    name: str
    provider: Provider
    provider_label: str
    provider_model: str
    base_url: str
    inside_network: bool = Field(description="Whether the address was marked inside your network when it ran.")
    dataset: str
    rows: int
    samples: int
    status: RunStatus
    error: str | None
    job_id: int | None
    estimate: float = Field(description="The cost estimated before the run, at list price.")
    cost: LabellingCost | None = Field(description="What the run cost at list price, from the tokens used.")
    labelled: int | None
    uncertain: int | None = Field(description="Rows whose answers disagreed, first in the review queue.")
    failed: int | None
    requested_by: str
    created_at: datetime
    finished_at: datetime | None


class Labelling(BaseModel):
    allowed: bool
    refusal: str | None
    plan: LabellingPlan | None
    plan_refusal: str | None
    runs: list[LabellingRunInfo]


def output_of(labels: bool, schema: bool) -> Literal["labels", "json", "text"]:
    if labels:
        return "labels"
    return "json" if schema else "text"


def run_info(run: LabellingRun) -> LabellingRunInfo:
    outcome = run.outcome or {}
    cost = cost_of(run)
    return LabellingRunInfo(
        id=run.id,
        model=run.model.slug,
        model_name=run.model.name,
        reference_model_id=run.reference_model_id,
        name=run.name,
        provider=cast(Provider, run.provider),
        provider_label=provider_label(run.provider),
        provider_model=run.provider_model,
        base_url=run.base_url,
        inside_network=run.inside_network,
        dataset=run.dataset,
        rows=run.rows,
        samples=run.samples,
        status=cast(RunStatus, run.status),
        error=run.error,
        job_id=run.job_id,
        estimate=float((run.estimate or {}).get("total") or 0.0),
        cost=LabellingCost(**cost.__dict__) if cost is not None else None,
        labelled=outcome.get("labelled"),
        uncertain=outcome.get("uncertain"),
        failed=outcome.get("failed"),
        requested_by=run.requested_by,
        created_at=run.created_at,
        finished_at=run.finished_at,
    )


def estimate_info(estimate: Estimate, reference: ReferenceModel) -> LabellingEstimate:
    return LabellingEstimate(
        reference=reference.name,
        provider=cast(Provider, reference.provider),
        provider_label=provider_label(reference.provider),
        provider_model=reference.model,
        host=urlparse(reference.base_url).hostname or reference.base_url,
        inside_network=reference.inside_network,
        rows=estimate.rows,
        samples=estimate.samples,
        requests=estimate.requests,
        prompt_tokens=estimate.prompt_tokens,
        completion_tokens=estimate.completion_tokens,
        currency=estimate.currency,
        input_price=estimate.input_price,
        output_price=estimate.output_price,
        total=estimate.total,
        terms_warning=terms_warning(reference.provider, reference.model),
    )


@router.get("/models/{name}/labelling", dependencies=[Depends(builder)], summary="Read a model's labelling")
def read_labelling(name: str, session: SessionDep, settings: SettingsDep, store: StoreDep) -> Labelling:
    model = get_model(session, name)
    found = refusal(session)
    try:
        planned = plan_for(session, settings, store, model)
    except ConflictError as error:
        plan, plan_refusal = None, str(error)
    else:
        contract = planned.prompting.contract
        plan = LabellingPlan(
            dataset=planned.dataset.name,
            unanswered=planned.unanswered,
            waiting=planned.waiting,
            ready=min(len(planned.inputs), MOST_ROWS),
            most_rows=MOST_ROWS,
            samples=list(SAMPLES),
            output=output_of(contract.labels is not None, contract.schema is not None),
            corrections=planned.corrections,
        )
        plan_refusal = None
    runs = [run_info(run) for run in runs_for(session, model)]
    return Labelling(allowed=found is None, refusal=found, plan=plan, plan_refusal=plan_refusal, runs=runs)


@router.post(
    "/models/{name}/labelling/estimate",
    dependencies=[Depends(builder)],
    summary="Estimate a labelling run",
    description="What a run would send and cost at list price, before anything is sent.",
)
def estimate_labelling(
    name: str, body: LabellingRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> LabellingEstimate:
    model = get_model(session, name)
    reference = get_reference(session, body.reference_model_id)
    require_allowed(session, reference.base_url)
    samples, rows = checked_samples(body.samples), checked_rows(body.rows)
    plan = plan_for(session, settings, store, model)
    estimate = estimate_for(plan, reference, samples, rows, load_prices(session).currency)
    return estimate_info(estimate, reference)


@router.post(
    "/models/{name}/labelling",
    status_code=201,
    dependencies=[Depends(builder)],
    summary="Label a model's rows without answers with a reference model",
    description=(
        "Sends the rows of the model's dataset that have no answer to the reference model, with the model's "
        "instructions, answer format and the answers people corrected as examples, in a background job. The answers "
        "wait in the review queue."
    ),
)
def add_labelling(
    name: str, body: LabellingRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> LabellingRunInfo:
    model = get_model(session, name)
    run = start_run(session, settings, store, model, body.reference_model_id, body.samples, body.rows, current_actor())
    session.commit()
    return run_info(run)


@router.get(
    "/labelling-runs",
    dependencies=[Depends(builder)],
    summary="List recent labelling runs",
    description="The newest labelling runs across models, running ones included.",
)
def read_recent_runs(session: SessionDep) -> list[LabellingRunInfo]:
    return [run_info(run) for run in recent_runs(session, RECENT)]
