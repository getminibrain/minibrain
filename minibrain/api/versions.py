import json
from functools import partial
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import builder, sees_rows, viewer
from minibrain.api.deps import LocalNodeDep, QueueDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.jobs import canceller, retry
from minibrain.api.placing import audit_deploy, place_custom
from minibrain.api.schemas import (
    AnswerSide,
    AnswerSource,
    ExampleAnswer,
    FieldAnswer,
    JobInfo,
    ModelDetail,
    PackedFileInfo,
    PromoteRequest,
    QueryRunInfo,
    ScoreInfo,
    SqlAnswer,
    TurnInfo,
    VersionAnswers,
    VersionCreate,
    VersionFiles,
    VersionInfo,
    VersionNoteEdit,
    VersionTest,
    VersionTestResult,
)
from minibrain.api.training_plan import refuse, require_trainable, training_plan
from minibrain.api.views import detail, job_info, version_info
from minibrain.artifacts import ArtifactStore
from minibrain.auth.identity import current_actor
from minibrain.data.dataset_versions import require_splits, training_dataset_version
from minibrain.data.golden import snapshot
from minibrain.gateway.chat import conformed, prompting, run
from minibrain.gateway.config import GatewayConfig, Route
from minibrain.gateway.errors import OpenAIError
from minibrain.jobs.queue import enqueue
from minibrain.jobs.specs import eval_params, train_params
from minibrain.ml.completion import Completion
from minibrain.ml.methods import method_of
from minibrain.ml.planner import Plan
from minibrain.models.deployments import current_pool, is_deployed
from minibrain.models.health import base_changed
from minibrain.models.placement import Asked
from minibrain.models.registry import base_hash, base_readiness, require_usable
from minibrain.models.usage import touch
from minibrain.presets import presets
from minibrain.registry.files import packed_files
from minibrain.registry.models import (
    Artifact,
    AuditEvent,
    BaseModel,
    DatasetVersion,
    Job,
    JobKind,
    Model,
    Version,
    VersionKind,
    VersionStatus,
    now,
)
from minibrain.registry.prices import load_prices
from minibrain.registry.service import ConflictError, get_model, get_version, latest_dataset_version
from minibrain.retrieval.scoring import index_ready
from minibrain.serve.backend import ServingBackend
from minibrain.settings import Settings
from minibrain.sql.results import Outcome
from minibrain.tasks.answers import Side, compared
from minibrain.tasks.contracts import answer_of
from minibrain.tasks.examples import Example, given_passages, turns_of
from minibrain.tasks.general_jobs import queue_general
from minibrain.tasks.graders import GraderError, supports
from minibrain.tasks.promotion import Decision
from minibrain.tasks.rebase import other_base
from minibrain.tasks.rebasing import adopt_rebuilt
from minibrain.tasks.rescore import RESCORE
from minibrain.tasks.service import decision, graders_of, new_version, version_contract
from minibrain.tasks.sources import cited, passages_in
from minibrain.tasks.training_methods import MethodInputs, kind_for, require_runnable
from minibrain.teardown import (
    a_job_running,
    cancel_stop,
    remove_version,
    require_idle,
    stop_jobs,
    uncancelled,
    undeploy_custom,
    version_jobs,
)

router = APIRouter(prefix="/api")

DEFAULT_ANSWER_TOKENS = 256
ANSWER_TOKENS = {key: item.answer_tokens for key, item in presets().items()}


def audit_version(session: Session, model: Model, number: int, action: str, **detail: Any) -> None:
    target = f"{model.slug}@{number}"
    session.add(AuditEvent(actor=current_actor(), action=action, target=target, detail={"name": model.name, **detail}))


def start_version(
    session: Session,
    settings: Settings,
    store: ArtifactStore,
    model: Model,
    kind: VersionKind,
    dataset_version: DatasetVersion | None,
    recipe: dict[str, Any] | None = None,
    breaking: bool = False,
    pool: str | None = None,
    from_version: int | None = None,
    inputs: MethodInputs | None = None,
    base_model: str | None = None,
    origin: dict[str, Any] | None = None,
) -> Version:
    golden = snapshot(session, settings, store, model)
    version = new_version(session, store, model, kind, dataset_version, recipe, breaking, base_model, golden)
    version.from_version = from_version
    version.method = method_of(recipe) if version.trained else None
    audit_version(
        session,
        model,
        number=version.number,
        action="version.create",
        kind=str(kind),
        dataset_version=dataset_version.hash if dataset_version is not None else None,
        golden_set=golden.number if golden is not None else None,
        recipe=dict(version.recipe),
        contract=version.contract_number,
        **({"from_version": from_version} if from_version is not None else {}),
        **(origin or {}),
    )
    if version.trained:
        version.base_hash = base_hash(session, version.base_model)
        params = train_params(session, settings, version, inputs)
        enqueue(session, JobKind.TRAIN, params, model.id, version.id, f"train:{version.id}", pool=pool)
    elif version.status == VersionStatus.EVALUATING:
        if base_readiness(session, version.base_model) != "ready" or not index_ready(session, version):
            version.status = VersionStatus.READY
            return version
        params = eval_params(session, settings, version)
        enqueue(session, JobKind.EVAL, params, model.id, version.id, f"eval:{version.id}")
    return version


def require_base_present(session: Session, settings: Settings, key: str) -> None:
    readiness = base_readiness(session, key)
    if readiness == "pending":
        raise ConflictError(f"{key} is still being imported or downloaded; try once it is available")
    if readiness == "missing":
        raise ConflictError(f"{key} is no longer on this install")
    require_usable(session, settings, key)


def job_pool(body: VersionCreate, found: Plan) -> str | None:
    if body.pool is not None:
        return body.pool
    if body.machine is not None and found.machine is not None:
        return found.machine.pool
    return None


def save_instructions(session: Session, model: Model, instructions: str | None) -> None:
    if instructions is None:
        return
    wanted = instructions.strip() or None
    if wanted == model.instructions:
        return
    model.instructions = wanted
    model.updated_at = now()
    session.add(
        AuditEvent(actor=current_actor(), action="model.instructions", target=model.slug, detail={"name": model.name})
    )


def needs_no_data(model: Model, body: VersionCreate) -> bool:
    return body.dataset_version_id is None and latest_dataset_version(model) is None


@router.get("/models/{name}/versions", dependencies=[Depends(viewer)], summary="List a custom model's versions")
def list_versions(name: str, session: SessionDep) -> list[VersionInfo]:
    model = get_model(session, name)
    versions = sorted(model.versions, key=lambda version: version.number, reverse=True)
    prices = load_prices(session)
    found = [version_info(model, version, prices) for version in versions]
    return found if sees_rows() else [info.model_copy(update={"mistakes": []}) for info in found]


@router.get("/models/{name}/versions/{number}/files", dependencies=[Depends(viewer)], summary="List a version's files")
def version_files(name: str, number: int, session: SessionDep, store: StoreDep) -> VersionFiles:
    version = get_version(get_model(session, name), number)
    artifact = session.get(Artifact, version.adapter_artifact_id) if version.adapter_artifact_id else None
    if artifact is None:
        return VersionFiles(number=number, artifact_id=version.adapter_artifact_id, size=None, files=[])
    packed = packed_files(store, artifact)
    files = [PackedFileInfo(path=item.path, size=item.size, sha256=item.sha256) for item in packed]
    return VersionFiles(number=number, artifact_id=artifact.id, size=artifact.size, files=files)


def shown_value(value: Any) -> str | None:
    if value is None:
        return None
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def field_answers(side: Side) -> list[FieldAnswer]:
    return [
        FieldAnswer(
            field=check.field, expected=shown_value(check.expected), answer=shown_value(check.answer), right=check.right
        )
        for check in side.fields
    ]


def run_info(outcome: Outcome) -> QueryRunInfo:
    return QueryRunInfo(
        rows=outcome.rows,
        columns=outcome.columns,
        truncated=outcome.truncated,
        error=outcome.error,
        seconds=outcome.seconds,
    )


def sql_answer(side: Side) -> SqlAnswer | None:
    found = side.sql
    if found is None:
        return None
    return SqlAnswer(
        matched=found.matched, expected=run_info(found.expected), answer=run_info(found.answer), note=found.note
    )


def source_answers(side: Side) -> list[AnswerSource]:
    used = set(cited(side.answer, len(side.sources)))
    return [
        AnswerSource(
            number=source.number,
            title=source.title,
            document=source.document,
            chunk=source.chunk,
            page=source.page,
            text=source.text,
            score=source.score,
            cited=source.number in used,
            supports=supports(side.answer, source) if source.number in used else None,
        )
        for source in side.sources
    ]


def side_info(side: Side) -> AnswerSide:
    return AnswerSide(
        answer=side.answer,
        scores=side.scores,
        reason=side.reason,
        fields=field_answers(side),
        sql=sql_answer(side),
        sources=source_answers(side),
    )


def answer_side(side: Side | None) -> AnswerSide | None:
    return None if side is None else side_info(side)


def asked_turns(example: Example) -> list[TurnInfo]:
    found = [TurnInfo(role=turn.role, content=turn.content) for turn in example.turns]
    if found and given_passages(example):
        found[-1] = found[-1].model_copy(update={"content": passages_in(found[-1].content)[0]})
    return found


@router.get(
    "/models/{name}/versions/{number}/answers",
    dependencies=[Depends(builder)],
    summary="List the answers a version was scored on",
)
def version_answers(
    name: str, number: int, session: SessionDep, store: StoreDep, against: int | None = None
) -> VersionAnswers:
    model = get_model(session, name)
    other = get_version(model, against) if against is not None else None
    found = compared(session, store, model, get_version(model, number), other)
    return VersionAnswers(
        number=found.number,
        live=found.live,
        metric=found.metric,
        examples=[
            ExampleAnswer(
                messages=asked_turns(row.example),
                expected=row.example.expected,
                version=side_info(row.mine),
                live=answer_side(row.live),
                worse=row.worse,
            )
            for row in found.rows
        ],
    )


@router.post(
    "/models/{name}/versions",
    status_code=201,
    dependencies=[Depends(builder)],
    summary="Add a version: prompt-only or trained",
)
def add_version(
    name: str,
    body: VersionCreate,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    node: LocalNodeDep,
) -> VersionInfo:
    model = get_model(session, name)
    require_idle(model.teardown, model.name)
    base = session.get(BaseModel, model.base_model)
    if base is not None:
        require_idle(base.teardown, base.name)
    kind = VersionKind.PROMPT if body.kind == VersionKind.PROMPT else kind_for(body.method)
    require_base_present(session, settings, model.base_model)
    if kind != VersionKind.PROMPT:
        require_trainable(session, settings, model)
    if body.from_version is not None:
        get_version(model, body.from_version)
    save_instructions(session, model, body.instructions)
    if kind == VersionKind.PROMPT and needs_no_data(model, body):
        version = start_version(session, settings, store, model, kind, None, {}, body.breaking, None, body.from_version)
        session.commit()
        return version_info(model, version)
    dataset_version = training_dataset_version(session, settings, model, body.dataset_version_id)
    require_splits(dataset_version)
    recipe: dict[str, Any] = {}
    pool: str | None = None
    inputs: MethodInputs | None = None
    if kind != VersionKind.PROMPT:
        planned = training_plan(session, settings, node, model, dataset_version, body)
        require_runnable(planned.inputs)
        refuse(planned.plan)
        inputs = planned.inputs
        recipe = planned.plan.recipe() | inputs.recipe()
        pool = job_pool(body, planned.plan)
    version = start_version(
        session, settings, store, model, kind, dataset_version, recipe, body.breaking, pool, body.from_version, inputs
    )
    session.commit()
    return version_info(model, version)


@router.delete(
    "/models/{name}/versions/{number}",
    status_code=204,
    response_model=None,
    responses={
        202: {
            "model": VersionInfo,
            "description": "Its cancelled jobs or its model's undeploy are stopping; it goes once they end",
        }
    },
    dependencies=[Depends(builder)],
    summary="Delete a version",
    description="With undeploy, a live version's model is undeployed first and the version goes once its engines "
    "have stopped serving it; with cancel_jobs, its running jobs are cancelled.",
)
def delete_version(
    name: str,
    number: int,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    queue: QueueDep,
    cancel_jobs: bool = False,
    undeploy: bool = False,
) -> Response:
    model = get_model(session, name)
    version = get_version(model, number)
    if number == 0:
        raise ConflictError(f"{name}@0 is the baseline every version is scored against; delete the model instead")
    jobs = version_jobs(session, version)
    refusal = a_job_running(f"{name}@{number}", uncancelled(jobs))
    cancel = canceller(session, queue, cancel_jobs)
    if version.status == VersionStatus.DELETING:
        if cancel is not None:
            stop_jobs(jobs, cancel, refusal)
            session.commit()
        return deleting(model, version)
    live = is_deployed(model) and model.current_version == number
    if live and not undeploy:
        raise ConflictError(f"{name}@{number} is live; pass undeploy=true to undeploy {model.name} and delete it")
    stop_jobs(jobs, cancel, refusal)
    if live:
        undeploy_custom(session, model, current_actor())
    if model.current_version == number:
        model.current_version = None
    facts: dict[str, Any] = {"name": model.name, "kind": version.kind, "status": version.status}
    if jobs:
        facts["jobs"] = [job.id for job in jobs]
    if live:
        facts["undeploy"] = True
    session.add(AuditEvent(actor=current_actor(), action="version.delete", target=f"{name}@{number}", detail=facts))
    if version_jobs(session, version) or model.teardown is not None:
        version.status = VersionStatus.DELETING
        session.commit()
        request.app.state.teardowns.wake()
        return deleting(model, version)
    remove_version(session, settings, version)
    session.commit()
    return Response(status_code=204)


def failed_step(version: Version) -> JobKind:
    untrained = version.trained and version.adapter_artifact_id is None
    return JobKind.TRAIN if untrained else JobKind.EVAL


def last_run(session: Session, version: Version, kind: JobKind) -> Job | None:
    query = select(Job).where(Job.version_id == version.id, Job.kind == kind).order_by(Job.id.desc())
    return next((job for job in session.scalars(query) if RESCORE not in job.params), None)


@router.post(
    "/models/{name}/versions/{number}/retry",
    status_code=201,
    dependencies=[Depends(builder)],
    summary="Retry a failed version",
    description="Trains it again when its training failed, otherwise scores it again.",
)
def retry_version(name: str, number: int, session: SessionDep, settings: SettingsDep, queue: QueueDep) -> JobInfo:
    model = get_model(session, name)
    version = get_version(model, number)
    if version.status != VersionStatus.FAILED:
        raise ConflictError(f"{name}@{number} has not failed ({version.status})")
    step = failed_step(version)
    job = last_run(session, version, step)
    if job is not None:
        again = retry(session, queue, job)
    elif step == JobKind.TRAIN:
        raise ConflictError(f"{name}@{number}'s training job was deleted; train a new version instead")
    else:
        version.status = VersionStatus.EVALUATING
        session.flush()
        again = enqueue(session, JobKind.EVAL, eval_params(session, settings, version), model.id, version.id)
        audit_version(session, model, number=number, action="version.rescore", job=again.id)
    session.commit()
    return job_info(again)


@router.post(
    "/models/{name}/versions/{number}/general",
    dependencies=[Depends(builder)],
    summary="Score a version's general ability",
    description="Runs the fixed general set on the version, and on its base when that has no score yet, each as its "
    "own job. A version already scored on this release's set is left as it is.",
)
def score_general(name: str, number: int, session: SessionDep, settings: SettingsDep) -> VersionInfo:
    model = get_model(session, name)
    version = get_version(model, number)
    if version.status != VersionStatus.READY:
        raise ConflictError(f"{name}@{number} is {version.status}; score its general ability once it is ready")
    if base_readiness(session, version.base_model) != "ready":
        raise ConflictError(f"{version.base_model} is not ready on this install")
    job = queue_general(session, settings, version)
    audit_version(session, model, number=number, action="version.general", job=job.id if job is not None else None)
    session.commit()
    return version_info(model, version, load_prices(session))


def one_line(text: str) -> str:
    return " ".join(text.split())


@router.put(
    "/models/{name}/versions/{number}/note",
    dependencies=[Depends(builder)],
    summary="Edit a version's note",
    description="One line on why the version exists. It shows on the version page and in the model card.",
)
def edit_note(name: str, number: int, body: VersionNoteEdit, session: SessionDep) -> VersionInfo:
    model = get_model(session, name)
    version = get_version(model, number)
    before = version.note or ""
    after = one_line(body.note)
    if after != before:
        version.note = after or None
        audit_version(session, model, number=number, action="version.note", **{"from": before, "to": after})
        session.commit()
    return version_info(model, version, load_prices(session))


def deleting(model: Model, version: Version) -> JSONResponse:
    return JSONResponse(status_code=202, content=version_info(model, version).model_dump(mode="json"))


def rule_refusal(name: str, version: Version, found: Decision) -> str:
    text = f"{name} does not meet the deploy rule: {found.reason()}"
    return text if version.metrics is not None else f"{text}. Add test examples or pick a dataset to score it."


@router.post(
    "/models/{name}/versions/{number}/promote",
    dependencies=[Depends(builder)],
    summary="Make a version live",
    description="Deploys the version on the model's pool, or on the pool given (auto picks where it fits).",
)
def promote_version(
    name: str,
    number: int,
    session: SessionDep,
    settings: SettingsDep,
    node: LocalNodeDep,
    body: PromoteRequest | None = None,
) -> ModelDetail:
    model = get_model(session, name)
    version = get_version(model, number)
    already = is_deployed(model) and model.current_version == number
    refusal = other_base(session, model, version)
    if refusal is not None and not already:
        raise ConflictError(refusal)
    require_base_present(session, settings, version.base_model)
    mismatch = base_changed(
        f"{name}@{number}", version.base_model, version.base_hash, base_hash(session, version.base_model)
    )
    if mismatch is not None:
        raise ConflictError(mismatch)
    if version.status != VersionStatus.READY:
        raise ConflictError(f"{name}@{number} is not ready")
    if version.live_at is None:
        found = decision(model, version)
        if not found.passed:
            raise ConflictError(rule_refusal(f"{name}@{number}", version, found))
    previous, was_deployed = model.current_version, is_deployed(model)
    cancel_stop(session, model.teardown, model.name)
    if (previous, was_deployed) != (number, True):
        adopt_rebuilt(session, model, version, current_actor(), previous if was_deployed else None)
    model.current_version = version.number
    asked = Asked(body.pool, body.replicas) if body is not None else Asked()
    facts = place_custom(session, model, node, asked)
    version.live_at = version.live_at or now()
    model.first_live_at = model.first_live_at or version.live_at
    if (previous, was_deployed) != (number, True):
        placed = facts or {"pool": current_pool(model)}
        audit_version(
            session,
            model,
            number=number,
            action="version.promote",
            previous=previous,
            was_deployed=was_deployed,
            **placed,
        )
    elif facts is not None:
        audit_deploy(session, model, facts)
    session.commit()
    return detail(settings, model)


def routed(config: GatewayConfig, model: Model, number: int | None) -> Route:
    name = model.slug if number is None else f"{model.slug}@{number}"
    route = config.routes.get(name)
    if route is None:
        raise ConflictError("no ready version to run; score or train one first")
    return route


def answer_text(route: Route, output: str) -> tuple[str | None, bool]:
    found = prompting(route)
    if found is None:
        return output.strip(), True
    answer = answer_of(found.contract, output)
    shown = answer.value if isinstance(answer.value, str) or answer.value is None else output.strip()
    return shown, answer.valid


def answered(
    backend: ServingBackend, config: GatewayConfig, route: Route, messages: list[dict[str, str]], tokens: int | None
) -> Completion:
    found = prompting(route)
    budget = tokens or (DEFAULT_ANSWER_TOKENS if found is None else ANSWER_TOKENS.get(route.preset, 256))
    completion = run(backend, config, route, messages, budget)
    try:
        return conformed(None, completion, route)
    except OpenAIError:
        return completion


def test_scores(version: Version, output: str, expected: str | None, messages: list[dict[str, str]]) -> list[ScoreInfo]:
    turns = turns_of(messages)
    if expected is None or not turns:
        return []
    example = Example(turns=turns, expected=expected.strip())
    try:
        graders = graders_of(version)
    except GraderError:
        return []
    return [
        ScoreInfo(grader=grader.name, version=grader.version, metric=metric, value=value)
        for grader in graders
        for metric, value in grader.score(output, example).items()
    ]


@router.post(
    "/models/{name}/versions/{number}/test", dependencies=[Depends(viewer)], summary="Send a prompt to a version"
)
async def test_version(name: str, number: int, body: VersionTest, request: Request) -> VersionTestResult:
    return await request.app.state.playground.queued(partial(version_test, name, number, body, request))


def version_test(name: str, number: int, body: VersionTest, request: Request) -> VersionTestResult:
    with request.app.state.sessions() as session:
        return tested(session, request, name, number, body)


def tested(session: Session, request: Request, name: str, number: int, body: VersionTest) -> VersionTestResult:
    model = get_model(session, name)
    version = get_version(model, number)
    config = request.app.state.gateway_config.current()
    route = routed(config, model, number)
    messages = [message.model_dump() for message in body.messages]
    completion = answered(request.app.state.backend, config, route, messages, body.max_tokens)
    touch(session, version.base_model)
    session.commit()
    answer = answer_of(version_contract(version), completion.text)
    shown, _ = answer_text(route, completion.text)
    return VersionTestResult(
        output=completion.text,
        answer=shown,
        valid=answer.valid,
        scores=test_scores(version, completion.text, body.expected, messages),
        latency_ms=completion.seconds * 1000,
        prompt_tokens=completion.prompt_tokens,
        completion_tokens=completion.completion_tokens,
    )
