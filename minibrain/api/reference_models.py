from datetime import datetime
from typing import Literal, cast

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from minibrain.api.access import admin, builder, viewer
from minibrain.api.deps import SessionDep, SettingsDep
from minibrain.api.schemas import INSIDE_NETWORK, Provider, SplitScore
from minibrain.api.views import split_score
from minibrain.auth.identity import current_actor
from minibrain.policy import PolicyError
from minibrain.providers.chat import ChatRequest, ProviderError, provider_label, with_retries
from minibrain.providers.clients import client_for
from minibrain.providers.terms import terms_warning
from minibrain.references.runs import (
    Plan,
    cost_of,
    delete_run,
    plan_for,
    runs_for,
    start_runs,
)
from minibrain.references.store import (
    Draft,
    ReferenceProblem,
    blocked,
    create_reference,
    delete_reference,
    draft_endpoint,
    draft_of,
    drafted,
    get_reference,
    given_secret,
    key_problem,
    list_references,
    refusal,
    runs_of,
    update_reference,
)
from minibrain.registry.models import AuditEvent, ReferenceModel, ReferenceRun
from minibrain.registry.prices import load_prices
from minibrain.registry.service import ConflictError, NotFoundError, get_model
from minibrain.settings import Settings
from minibrain.tasks.graders import main_metric, metric_values

router = APIRouter(prefix="/api")

Auth = Literal["api_key", "access_key"]
RunStatus = Literal["scoring", "judging", "ready", "failed"]
PROBE = "Reply with the word OK."
PROBE_TOKENS = 64
PROBE_ATTEMPTS = 2


class ReferenceModelBody(BaseModel):
    name: str
    provider: Provider
    base_url: str | None = Field(
        default=None,
        description=(
            "Empty for the provider's own API; required for OpenAI-compatible. For Amazon Bedrock, the endpoint "
            "to call instead of https://bedrock-mantle.<region>.api.aws, such as a VPC or on-premises endpoint."
        ),
    )
    model: str = Field(description="The provider's model ID, such as gpt-5-mini or anthropic.claude-opus-5-5.")
    input_price: float = Field(default=0.0, description="List price per 1M input tokens, in the install's currency.")
    output_price: float = Field(default=0.0, description="List price per 1M output tokens.")
    region: str | None = Field(default=None, description="Amazon Bedrock only: the AWS region, such as us-east-1.")
    auth: Auth = Field(
        default="api_key",
        description=(
            "api_key sends key as a bearer token. access_key signs each request with AWS Signature Version 4 "
            "(Amazon Bedrock only)."
        ),
    )
    key: str | None = Field(default=None, description="Write-only. Empty keeps the saved key.")
    access_key_id: str | None = Field(default=None, description="Write-only, with auth access_key.")
    secret_access_key: str | None = Field(default=None, description="Write-only, with auth access_key.")
    session_token: str | None = Field(
        default=None, description="Write-only and optional, with auth access_key: for temporary credentials."
    )
    inside_network: bool = Field(default=False, description=INSIDE_NETWORK)


class ReferenceModelTest(ReferenceModelBody):
    id: int | None = Field(default=None, description="A saved reference model whose key to test with.")


class ReferenceModelInfo(BaseModel):
    id: int
    name: str
    provider: Provider
    provider_label: str
    base_url: str
    model: str
    input_price: float
    output_price: float
    region: str | None
    auth: Auth
    inside_network: bool = Field(description=INSIDE_NETWORK)
    key_set: bool
    problem: str | None
    terms_warning: str | None = Field(
        default=None,
        description="Set when the provider's terms forbid training other models on its outputs; unset ones are "
        "recommended for labelling.",
    )
    runs: int
    created_at: datetime
    updated_at: datetime


class ReferenceModels(BaseModel):
    allowed: bool = Field(description="Whether the reference models policy is on.")
    refusal: str | None = Field(description="Why reference models are off, when they are.")
    currency: str
    models: list[ReferenceModelInfo]


class ReferenceCheck(BaseModel):
    ok: bool
    message: str


class ReferenceCost(BaseModel):
    source: Literal["list_price"] = "list_price"
    currency: str
    input_price: float
    output_price: float
    requests: int
    prompt_tokens: int
    completion_tokens: int
    total: float = Field(description="What this run cost at list price.")
    per_1m: float | None = Field(description="List price per 1M tokens, prompt and output, on this run's mix.")


class ReferenceRunInfo(BaseModel):
    id: int
    reference_model_id: int | None
    name: str
    provider: Provider
    provider_label: str
    provider_model: str
    base_url: str
    inside_network: bool = Field(description="Whether the address was marked inside your network when it ran.")
    baseline: int
    rows: int
    status: RunStatus
    error: str | None
    job_id: int | None
    main_metric: str | None
    score: float | None
    golden: SplitScore | None
    held_out: SplitScore | None
    cost: ReferenceCost | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    failed_rows: int
    requested_by: str
    created_at: datetime
    finished_at: datetime | None


class ReferencePlan(BaseModel):
    baseline: int
    dataset_version_number: int | None
    test_rows: int
    held_out_rows: int
    rows: int
    examples: int = Field(description="Few-shot examples from v0's prompt, sent with every row.")


class ReferenceRuns(BaseModel):
    allowed: bool
    refusal: str | None
    plan: ReferencePlan | None
    plan_refusal: str | None
    runs: list[ReferenceRunInfo]


class ReferenceRunStart(BaseModel):
    reference_model_ids: list[int] = Field(min_length=1)


def info_of(session: Session, settings: Settings, reference: ReferenceModel) -> ReferenceModelInfo:
    missing = key_problem(settings, reference)
    return ReferenceModelInfo(
        id=reference.id,
        name=reference.name,
        provider=cast(Provider, reference.provider),
        provider_label=provider_label(reference.provider),
        base_url=reference.base_url,
        model=reference.model,
        input_price=reference.input_price,
        output_price=reference.output_price,
        region=reference.region,
        auth=cast(Auth, reference.auth),
        inside_network=reference.inside_network,
        key_set=missing is None,
        problem=blocked(session, reference.base_url) or missing,
        terms_warning=terms_warning(reference.provider, reference.model),
        runs=runs_of(session, reference),
        created_at=reference.created_at,
        updated_at=reference.updated_at,
    )


def draft_from(body: ReferenceModelBody) -> Draft:
    return drafted(
        body.name,
        body.provider,
        body.base_url,
        body.model,
        body.input_price,
        body.output_price,
        body.region,
        body.auth,
        body.inside_network,
    )


def secret_from(body: ReferenceModelBody) -> str | None:
    return given_secret(body.auth, body.key, body.access_key_id, body.secret_access_key, body.session_token)


@router.get("/reference-models", dependencies=[Depends(builder)], summary="List reference models")
def read_references(session: SessionDep, settings: SettingsDep) -> ReferenceModels:
    found = refusal(session)
    return ReferenceModels(
        allowed=found is None,
        refusal=found,
        currency=load_prices(session).currency,
        models=[info_of(session, settings, reference) for reference in list_references(session)],
    )


@router.post("/reference-models", status_code=201, dependencies=[Depends(admin)], summary="Add a reference model")
def add_reference(body: ReferenceModelBody, session: SessionDep, settings: SettingsDep) -> ReferenceModelInfo:
    reference = create_reference(session, settings, draft_from(body), secret_from(body), current_actor())
    session.commit()
    return info_of(session, settings, reference)


@router.put("/reference-models/{reference_id}", dependencies=[Depends(admin)], summary="Change a reference model")
def change_reference(
    reference_id: int, body: ReferenceModelBody, session: SessionDep, settings: SettingsDep
) -> ReferenceModelInfo:
    reference = get_reference(session, reference_id)
    update_reference(session, settings, reference, draft_from(body), secret_from(body), current_actor())
    session.commit()
    return info_of(session, settings, reference)


@router.delete(
    "/reference-models/{reference_id}",
    status_code=204,
    dependencies=[Depends(admin)],
    summary="Remove a reference model",
)
def remove_reference(reference_id: int, session: SessionDep) -> None:
    delete_reference(session, get_reference(session, reference_id), current_actor())
    session.commit()


def probe(session: Session, settings: Settings, draft: Draft, key: str | None, saved: int | None) -> ReferenceCheck:
    try:
        endpoint = draft_endpoint(session, settings, draft, key, saved)
        client = client_for(endpoint)
        try:
            request = ChatRequest(messages=({"role": "user", "content": PROBE},), max_tokens=PROBE_TOKENS)
            answer = with_retries(lambda: client.chat(request), attempts=PROBE_ATTEMPTS)
        finally:
            client.close()
    except (ProviderError, ReferenceProblem, PolicyError, NotFoundError) as error:
        return ReferenceCheck(ok=False, message=str(error))
    tokens = f"{answer.prompt_tokens} tokens in, {answer.completion_tokens} out"
    return ReferenceCheck(ok=True, message=f"{endpoint.model} answered in {answer.seconds:.1f} s ({tokens})")


def tested(session: Session, target: str, draft: Draft, check: ReferenceCheck, saved: bool) -> None:
    detail = {"name": draft.name, "provider": draft.provider, "model": draft.model, "address": draft.base_url}
    detail |= {"region": draft.region, "auth": draft.auth}
    detail |= {"saved_key": saved, "ok": check.ok}
    session.add(AuditEvent(actor=current_actor(), action="reference_model.test", target=target, detail=detail))
    session.commit()


@router.post("/reference-models/test", dependencies=[Depends(admin)], summary="Test reference model settings")
def test_reference(body: ReferenceModelTest, session: SessionDep, settings: SettingsDep) -> ReferenceCheck:
    draft, secret = draft_from(body), secret_from(body)
    check = probe(session, settings, draft, secret, body.id)
    target = f"reference_model:{body.id}" if body.id is not None else "reference_model"
    tested(session, target, draft, check, secret is None)
    return check


@router.post(
    "/reference-models/{reference_id}/test", dependencies=[Depends(admin)], summary="Test a saved reference model"
)
def test_saved_reference(reference_id: int, session: SessionDep, settings: SettingsDep) -> ReferenceCheck:
    reference = get_reference(session, reference_id)
    saved = draft_of(reference)
    draft = drafted(
        saved.name,
        saved.provider,
        saved.base_url,
        saved.model,
        saved.input_price,
        saved.output_price,
        saved.region,
        saved.auth,
        saved.inside_network,
    )
    check = probe(session, settings, draft, None, reference.id)
    tested(session, f"reference_model:{reference.id}", draft, check, True)
    return check


def cost_info(run: ReferenceRun) -> ReferenceCost | None:
    found = cost_of(run)
    if found is None:
        return None
    return ReferenceCost(
        currency=found.currency,
        input_price=found.input_price,
        output_price=found.output_price,
        requests=found.requests,
        prompt_tokens=found.prompt_tokens,
        completion_tokens=found.completion_tokens,
        total=found.total,
        per_1m=found.per_1m,
    )


def run_info(run: ReferenceRun) -> ReferenceRunInfo:
    metrics = run.metrics or {}
    latency = metrics.get("latency") or {}
    metric = main_metric(run.graders)
    held_out = metric_values(metrics.get("eval")) if (metrics.get("eval") or {}).get("scores") else {}
    return ReferenceRunInfo(
        id=run.id,
        reference_model_id=run.reference_model_id,
        name=run.name,
        provider=cast(Provider, run.provider),
        provider_label=provider_label(run.provider),
        provider_model=run.provider_model,
        base_url=run.base_url,
        inside_network=run.inside_network,
        baseline=run.baseline,
        rows=run.rows,
        status=cast(RunStatus, run.status),
        error=run.error,
        job_id=run.job_id,
        main_metric=metric,
        score=held_out.get(metric) if metric else None,
        golden=split_score(metrics, "golden"),
        held_out=split_score(metrics, "eval"),
        cost=cost_info(run),
        latency_p50_ms=latency.get("p50_ms"),
        latency_p95_ms=latency.get("p95_ms"),
        failed_rows=int((metrics.get("usage") or {}).get("failed") or 0),
        requested_by=run.requested_by,
        created_at=run.created_at,
        finished_at=run.finished_at,
    )


def plan_info(plan: Plan) -> ReferencePlan:
    data = plan.baseline.dataset_version
    return ReferencePlan(
        baseline=plan.baseline.number,
        dataset_version_number=data.number if data is not None else None,
        test_rows=plan.test_rows,
        held_out_rows=plan.held_out_rows,
        rows=plan.rows,
        examples=plan.examples,
    )


@router.get(
    "/models/{name}/reference-runs", dependencies=[Depends(viewer)], summary="List a model's reference model scores"
)
def read_runs(name: str, session: SessionDep) -> ReferenceRuns:
    model = get_model(session, name)
    found = refusal(session)
    try:
        plan, plan_refusal = plan_info(plan_for(model)), None
    except ConflictError as error:
        plan, plan_refusal = None, str(error)
    runs = [run_info(run) for run in runs_for(session, model)]
    return ReferenceRuns(allowed=found is None, refusal=found, plan=plan, plan_refusal=plan_refusal, runs=runs)


@router.post(
    "/models/{name}/reference-runs",
    status_code=201,
    dependencies=[Depends(builder)],
    summary="Score reference models on a model's held-out rows",
)
def add_runs(name: str, body: ReferenceRunStart, session: SessionDep, settings: SettingsDep) -> list[ReferenceRunInfo]:
    model = get_model(session, name)
    runs = start_runs(session, settings, model, body.reference_model_ids, current_actor())
    session.commit()
    return [run_info(run) for run in runs]


@router.delete(
    "/models/{name}/reference-runs/{run_id}",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Remove a reference model's score",
)
def remove_run(name: str, run_id: int, session: SessionDep) -> None:
    model = get_model(session, name)
    run = session.get(ReferenceRun, run_id)
    if run is None or run.model_id != model.id:
        raise NotFoundError(f"{model.name} has no reference score {run_id}")
    delete_run(session, model, run, current_actor())
    session.commit()
