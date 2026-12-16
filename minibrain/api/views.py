import logging
from dataclasses import asdict
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session, object_session

from minibrain.api.general_info import general_info
from minibrain.api.job_facts import job_facts
from minibrain.api.mapping_schemas import column_mapping
from minibrain.api.schemas import (
    AppliedStepInfo,
    AttemptInfo,
    BaseTargetInfo,
    ChangeInfo,
    CheckInfo,
    Cleanup,
    ColumnInfo,
    ConfusionInfo,
    ContractInfo,
    DatasetVersionInfo,
    DecisionInfo,
    DeviceTime,
    EvalCost,
    FieldScoreInfo,
    GeneralAbilityInfo,
    GoldenSetRef,
    GraderConfig,
    HeadlineInfo,
    HeadlineSide,
    JobDetail,
    JobInfo,
    JudgeInfo,
    KeyInfo,
    KeyModel,
    KeyStatus,
    LabelProposal,
    LabelScoreInfo,
    MappingInfo,
    Mistake,
    ModelAvatar,
    ModelDetail,
    ModelSafety,
    PromotionInfo,
    RecogniserInfo,
    RequestBodiesInfo,
    SampleInfo,
    SampleRequest,
    ScoreInfo,
    ServeOnlyInfo,
    SourceInfo,
    SplitScore,
    SqlDatabaseInfo,
    TeardownInfo,
    TeardownKindName,
    TeardownState,
    VersionInfo,
    VersionOrigin,
)
from minibrain.auth.roles import role_of
from minibrain.connections.spec import ConnectionProblem
from minibrain.data.dataset_versions import Changes, Sample, changes_since, short_of_rows, version_number
from minibrain.data.demo_data import is_demo
from minibrain.data.mapping import legacy_template, plain_columns, read_map, shown_as_columns
from minibrain.data.shared import table_of
from minibrain.data.sources import SourceError, describe
from minibrain.jobs.checkpoints import place_of
from minibrain.jobs.removal import kept_by
from minibrain.jobs.side import is_side
from minibrain.ml.methods import label_of
from minibrain.models.deployments import is_deployed
from minibrain.models.registry import base_readiness
from minibrain.models.safety import model_safety
from minibrain.policy import PolicyError, bodies_choice
from minibrain.presets import answer_preset
from minibrain.registry.files import store_for
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    ApiKey,
    BaseModel,
    Dataset,
    DatasetVersion,
    Job,
    JobAttempt,
    JobKind,
    JobStatus,
    Model,
    Teardown,
    TeardownKind,
    TeardownStatus,
    TeardownStep,
    Version,
    VersionKind,
    VersionStatus,
    now,
)
from minibrain.registry.prices import DevicePrices, eval_cost
from minibrain.registry.service import find_version, latest_dataset_version
from minibrain.settings import Settings
from minibrain.tasks.contracts import Contract
from minibrain.tasks.headline import Headline, Side, headline
from minibrain.tasks.judges import JUDGE, judge_choice
from minibrain.tasks.rebase import ServeOnly, Target, other_base, serve_only
from minibrain.tasks.service import (
    contract_of,
    decision,
    default_instructions,
    held_out_score,
    latest_version_of,
    preset_of,
    rule_of,
    shown_graders,
    version_contract,
    version_metric,
    went_live,
)

TEARDOWN_LABELS: dict[tuple[str, str], str] = {
    (TeardownKind.DELETE, TeardownStatus.RUNNING): "Deleting",
    (TeardownKind.DELETE, TeardownStatus.FAILED): "Delete failed",
    (TeardownKind.UNDEPLOY, TeardownStatus.RUNNING): "Stopping",
    (TeardownKind.UNDEPLOY, TeardownStatus.FAILED): "Stop failed",
}
STOPPING_TEXT: dict[str, str] = {
    TeardownKind.DELETE: "Gateways stop routing it and engines unload it once in-flight requests finish; then its "
    "files and records are removed.",
    TeardownKind.UNDEPLOY: "Gateways stop routing it and engines unload it once in-flight requests finish.",
}
TEARDOWN_KINDS: dict[str, TeardownKindName] = {
    TeardownKind.DELETE: "delete",
    TeardownKind.UNDEPLOY: "undeploy",
}
TEARDOWN_STATES: dict[str, TeardownState] = {TeardownStatus.RUNNING: "running", TeardownStatus.FAILED: "failed"}
REMOVING_TEXT: dict[str, str] = {
    TeardownKind.DELETE: "Removing its files and records.",
}


log = logging.getLogger("minibrain.api")


def teardown_text(teardown: Teardown) -> str:
    if teardown.status == TeardownStatus.FAILED:
        return teardown.error or "It stopped without a message."
    waiting = list(teardown.detail.get("waiting") or [])
    if waiting:
        return f"Waiting for {'; '.join(waiting)}."
    if teardown.step == TeardownStep.REMOVING:
        return REMOVING_TEXT.get(teardown.kind, STOPPING_TEXT[teardown.kind])
    return STOPPING_TEXT[teardown.kind]


def teardown_label(teardown: Teardown) -> str:
    jobs = len(teardown.detail.get("jobs") or [])
    if teardown.kind == TeardownKind.DELETE and teardown.status == TeardownStatus.RUNNING and jobs:
        return f"Cancelling {jobs} job{'' if jobs == 1 else 's'}"
    return TEARDOWN_LABELS[(teardown.kind, teardown.status)]


def teardown_info(teardown: Teardown | None, part_of: str | None = None) -> TeardownInfo | None:
    if teardown is None:
        return None
    detail = teardown.detail
    return TeardownInfo(
        kind=TEARDOWN_KINDS[teardown.kind],
        state=TEARDOWN_STATES[teardown.status],
        label=teardown_label(teardown),
        detail=teardown_text(teardown),
        error=teardown.error,
        started_by=teardown.actor,
        started_at=teardown.started_at,
        waiting=list(detail.get("waiting") or []),
        models=list(detail.get("models") or []),
        added=list(detail.get("added") or []),
        jobs=list(detail.get("jobs") or []),
        part_of=part_of,
        cascade=bool(detail.get("cascade")),
        undeploy=bool(detail.get("live")),
    )


def source_info(settings: Settings, model: Model) -> SourceInfo | None:
    dataset = model.dataset
    source = None if dataset is None else dataset.source or next(iter(dataset.sources), None)
    if source is None:
        return None
    try:
        columns, rows = describe(table_of(settings, store_for(settings), source))
    except (SourceError, ConnectionProblem, PolicyError) as error:
        log.warning("could not read the source of %s: %s", model.slug, error)
        return None
    return SourceInfo(
        file=source.filename,
        columns=[ColumnInfo(name=column.name, type=column.type) for column in columns],
        rows=rows,
    )


def mapping_info(dataset: Dataset | None) -> MappingInfo:
    if dataset is None:
        return MappingInfo(input_column=None, label_column=None, sql=None)
    mapping = read_map(dataset.template)
    input_column, label_column = plain_columns(mapping)
    return MappingInfo(
        input_column=input_column,
        label_column=label_column,
        template=legacy_template(mapping),
        skip_empty=mapping.skip_empty if mapping is not None else False,
        cleanup=Cleanup.model_validate(mapping.cleanup if mapping is not None else {}),
        sql=dataset.sql,
        columns=column_mapping(mapping) if mapping is not None and shown_as_columns(mapping) else None,
    )


def dataset_version_info(dataset_version: DatasetVersion, samples: bool = False) -> DatasetVersionInfo:
    users = [
        *dataset_version.model_versions,
        *(version for copy in dataset_version.copies for version in copy.model_versions),
    ]
    return DatasetVersionInfo(
        id=dataset_version.id,
        hash=dataset_version.hash,
        dataset=dataset_version.dataset.slug if dataset_version.dataset is not None else None,
        number=dataset_version.number,
        base_number=dataset_version.base.number if dataset_version.base is not None else None,
        rows=dataset_version.rows or sum(dataset_version.counts.values()),
        size=dataset_version.size,
        counts=dataset_version.counts,
        labels=dataset_version.labels,
        saved=dataset_version.saved,
        versions=sorted({f"{version.model.slug}@{version.number}" for version in users}),
        created_at=dataset_version.created_at,
        taken_at=dataset_version.taken_at,
        taken_by=dataset_version.taken_by,
        checks=check_infos(dataset_version, samples),
        feedback_rows=dataset_version.feedback_rows,
        sample=SampleInfo.model_validate(dataset_version.sample) if dataset_version.sample else None,
        too_few_rows=short_of_rows(dataset_version),
        sql=dataset_version.sql,
        sources=len(dataset_version.fingerprints or {}),
        steps=[AppliedStepInfo.model_validate(item) for item in dataset_version.steps or []],
        recognisers=[RecogniserInfo.model_validate(item) for item in dataset_version.recognisers or []],
    )


def sample_of(request: SampleRequest | None) -> Sample | None:
    return Sample(rows=request.rows, seed=request.seed) if request is not None else None


def check_infos(dataset_version: DatasetVersion, samples: bool = False) -> list[CheckInfo]:
    dismissed = (dataset_version.dataset.dismissed if dataset_version.dataset is not None else None) or {}
    hidden = {} if samples else {"highlights": []}
    return [
        CheckInfo.model_validate(item | {"dismissed": dismissed.get(str(item["check"])) == item["signature"]} | hidden)
        for item in dataset_version.checks or []
    ]


def change_info(changes: Changes | None) -> ChangeInfo | None:
    return None if changes is None else ChangeInfo(data=changes.data, query=changes.query, dataset=changes.dataset)


def model_changes(settings: Settings, model: Model) -> ChangeInfo | None:
    if model.dataset is None:
        return None
    try:
        return change_info(changes_since(settings, model.dataset, latest_dataset_version(model)))
    except SourceError:
        return None


def model_names(model: Model) -> list[str]:
    ready = sorted(version.number for version in model.versions if version.status == VersionStatus.READY)
    names = [model.slug] if is_deployed(model) else []
    return names + [f"{model.slug}@{number}" for number in ready]


def checkpoint_place(job: Job) -> dict[str, Any]:
    lapsed = job.pinned_until is not None and job.pinned_until <= now()
    if job.pinned_node is None or lapsed:
        return {"checkpoint_pool": None, "checkpoint_host": None, "checkpoint_until": None}
    pool, host = place_of(job.pinned_node)
    return {"checkpoint_pool": pool, "checkpoint_host": host, "checkpoint_until": job.pinned_until}


def job_fields(job: Job) -> dict:
    return {
        "id": job.id,
        "model": job.model.slug if job.model else job.model_slug,
        "model_name": job.model.name if job.model else job.model_name,
        "base_model": job.base_model_id or job.base_model_key,
        "version": job.version.number if job.version else job.version_number,
        "deleted": job.owner_deleted,
        "version_deleted": job.version_deleted,
        "kind": job.kind,
        "status": job.status,
        "progress": job.progress,
        "error": job.error,
        "attempt": job.attempt,
        "max_attempts": job.max_attempts,
        "cancel_requested": job.cancel_requested,
        "pause_requested": job.pause_requested,
        "delete_requested": job.delete_requested,
        "delete_refusal": kept_by(job),
        "retry_of": job.retry_of,
        "created_at": job.created_at,
        "run_after": job.run_after,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "trace_id": job.trace_id,
        **checkpoint_place(job),
    } | job_facts(job)


def job_info(job: Job) -> JobInfo:
    return JobInfo(**job_fields(job))


def attempt_info(attempt: JobAttempt) -> AttemptInfo:
    return AttemptInfo(
        number=attempt.number,
        worker=attempt.worker,
        outcome=attempt.outcome,
        error=attempt.error,
        retryable=attempt.retryable,
        log=attempt.log_artifact_id,
        started_at=attempt.started_at,
        finished_at=attempt.finished_at,
    )


def job_detail(job: Job) -> JobDetail:
    return JobDetail(
        **job_fields(job),
        attempts=[attempt_info(attempt) for attempt in job.attempts],
        result=job.result,
        outputs=dict(job.outputs or {}),
    )


def contract_info(contract: Contract) -> ContractInfo:
    labels = contract.labels
    schema = None if labels is not None else contract.schema
    return ContractInfo(kind=contract.kind, json_schema=schema, labels=list(labels) if labels is not None else None)


def grader_infos(configs: list[dict[str, Any]]) -> list[GraderConfig]:
    return [GraderConfig.model_validate(config) for config in configs]


def split_score(metrics: dict | None, key: str) -> SplitScore | None:
    split = (metrics or {}).get(key)
    if not split or "scores" not in split:
        return None
    reports = split.get("reports") or {}
    labelled = reports.get("label_accuracy") or {}
    fields = reports.get("json_field_match") or {}
    return SplitScore(
        examples=int(split.get("examples", 0)),
        invalid_rate=float(split.get("invalid_rate", 0.0)),
        scores=[ScoreInfo.model_validate(item) for item in split["scores"]],
        labels=[LabelScoreInfo.model_validate(item) for item in labelled.get("labels", [])],
        confusion=[ConfusionInfo.model_validate(item) for item in labelled.get("confusion", [])],
        fields=[FieldScoreInfo.model_validate(item) for item in fields.get("fields", [])],
        fields_all_right=fields.get("all_right"),
        judge_pending=int((reports.get("judge") or {}).get("pending", 0)),
    )


SIDE_JOBS = (JobKind.EXPORT, JobKind.GENERAL)


def latest_job(model: Model, version: Version) -> Job | None:
    jobs = [job for job in model.jobs if job.version_id == version.id and job.kind not in SIDE_JOBS]
    return max(jobs, key=lambda job: job.id, default=None)


def run_job(model: Model, version: Version) -> Job | None:
    own = sorted((job for job in model.jobs if job.version_id == version.id), key=lambda job: job.id, reverse=True)
    wanted = JobKind.EVAL if version.kind == VersionKind.PROMPT else JobKind.TRAIN
    made = next((job for job in own if job.kind == wanted), None)
    return made or next((job for job in own if job.kind == JobKind.EVAL), None) or latest_job(model, version)


def cost_info(metrics: dict[str, Any] | None, prices: DevicePrices) -> EvalCost | None:
    found = eval_cost(metrics, prices)
    return None if found is None else EvalCost.model_validate(asdict(found))


def view_of(version: Version) -> str | None:
    contract = version_contract(version)
    current = preset_of(version.model)
    return (current if current.fits(contract) else answer_preset(contract)).view_for(contract)


def version_info(model: Model, version: Version, prices: DevicePrices | None = None) -> VersionInfo:
    metrics = version.metrics or {}
    latency = metrics.get("latency") or {}
    job = latest_job(model, version)
    run = run_job(model, version)
    dataset_version = version.dataset_version
    ready = version.status == VersionStatus.READY
    return VersionInfo(
        number=version.number,
        kind=version.kind,
        status=version.status,
        current=model.current_version == version.number,
        dataset_version_hash=dataset_version.hash if dataset_version is not None else None,
        dataset_version_id=dataset_version.id if dataset_version is not None else None,
        dataset_slug=dataset_version.dataset.slug
        if dataset_version is not None and dataset_version.dataset is not None
        else None,
        dataset_version_number=version_number(dataset_version) if dataset_version is not None else None,
        dataset_version_rows=(dataset_version.rows or sum(dataset_version.counts.values()))
        if dataset_version is not None
        else 0,
        dataset_version_feedback_rows=dataset_version.feedback_rows if dataset_version is not None else 0,
        recipe=version.recipe,
        golden=split_score(metrics, "golden"),
        held_out=split_score(metrics, "eval"),
        latency_p50_ms=latency.get("p50_ms"),
        latency_p95_ms=latency.get("p95_ms"),
        prompt_tokens=metrics.get("prompt_tokens"),
        cost=cost_info(metrics, prices or DevicePrices()),
        mistakes=[Mistake.model_validate(item) for item in (metrics.get("eval") or {}).get("mistakes", [])],
        job=job_info(job) if job is not None else None,
        run=job_info(run) if run is not None else None,
        created_at=version.created_at,
        contract=contract_info(version_contract(version)),
        contract_number=version.contract_number,
        instructions=version.instructions,
        shots=len(version.shots or []),
        graders=grader_infos(version.graders),
        main_metric=version_metric(version),
        score=held_out_score(version),
        promotion=DecisionInfo.model_validate(decision(model, version).as_dict()) if ready else None,
        live_at=version.live_at,
        view=view_of(version),
        duplicated_from=VersionOrigin.model_validate(version.duplicated_from) if version.duplicated_from else None,
        from_version=version.from_version,
        device_time=DeviceTime.model_validate(version.device_time) if version.device_time else None,
        base_model=version.base_model,
        base_refusal=refusal_of(model, version),
        note=version.note,
        method=version.method if version.trained else None,
        method_label=label_of(version.method) if version.trained else None,
        general=general_of(model, version),
        golden_set=golden_ref(version),
        headline=headline_of(model, version, prices or DevicePrices()),
    )


def golden_ref(version: Version) -> GoldenSetRef | None:
    found = version.golden_set
    return GoldenSetRef(number=found.number, examples=found.rows) if found is not None else None


def side_info(side: Side) -> HeadlineSide:
    price = side.price
    return HeadlineSide(
        name=side.name,
        score=side.score,
        per_1m=price.per_1m if price is not None else None,
        currency=price.currency if price is not None else None,
        device_seconds_per_1m=price.device_seconds_per_1m if price is not None else None,
        device=price.device if price is not None else None,
        latency_p50_ms=side.p50_ms,
        latency_p95_ms=side.p95_ms,
    )


def headline_info(found: Headline) -> HeadlineInfo:
    return HeadlineInfo(
        number=found.number,
        metric=found.metric,
        score=found.score,
        target=found.target,
        meets_target=found.meets_target,
        no_training_needed=found.no_training_needed,
        version=side_info(found.version),
        live=side_info(found.live) if found.live is not None else None,
        baseline=side_info(found.baseline) if found.baseline is not None else None,
        reference=side_info(found.reference) if found.reference is not None else None,
        text=found.text,
    )


def headline_of(model: Model, version: Version, prices: DevicePrices) -> HeadlineInfo | None:
    session = object_session(model)
    found = headline(session, model, version, prices) if session is not None else None
    return headline_info(found) if found is not None else None


def general_of(model: Model, version: Version) -> GeneralAbilityInfo | None:
    session = object_session(model)
    return general_info(session, model, version) if session is not None else None


def target_info(target: Target | None) -> BaseTargetInfo | None:
    return BaseTargetInfo(**asdict(target)) if target is not None else None


def serve_only_info(found: ServeOnly | None) -> ServeOnlyInfo | None:
    if found is None:
        return None
    return ServeOnlyInfo(format=found.format, reason=found.reason, switch_to=target_info(found.target))


def refusal_of(model: Model, version: Version) -> str | None:
    session = object_session(model)
    if session is None or version.base_model == model.base_model:
        return None
    return other_base(session, model, version)


def current_score(model: Model) -> float | None:
    if model.current_version is None:
        return None
    version = find_version(model, model.current_version)
    return held_out_score(version) if version is not None else None


def model_metric(model: Model) -> str | None:
    newest = latest_version_of(model)
    return version_metric(newest) if newest is not None else None


def current_contract(model: Model) -> int:
    newest = latest_version_of(model)
    return newest.contract_number if newest is not None else 1


def avatar_of(model: Model) -> ModelAvatar | None:
    return ModelAvatar.model_validate(model.avatar) if model.avatar else None


def bodies_info(model: Model) -> RequestBodiesInfo:
    session = object_session(model)
    kept, lock = bodies_choice(session, model.request_bodies) if session else (model.request_bodies, None)
    return RequestBodiesInfo(kept=kept, locked=lock is not None, source=lock or "model")


def base_name(session: Session, key: str) -> str:
    found = session.get(BaseModel, key)
    return found.name if found is not None else key


def judge_info(session: Session, model: Model, graders: list[dict[str, Any]]) -> JudgeInfo:
    choice = judge_choice(session, model)
    used = next((config for config in graders if config.get("name") == JUDGE), None)
    key = str(used.get("model") or choice.model) if used else choice.model
    rubric = preset_of(model).rubric
    return JudgeInfo(
        model=key,
        name=base_name(session, key),
        source=choice.source if key == choice.model else "model",
        override=model.judge_model,
        used=used is not None,
        rubric=str(used.get("rubric")) if used and used.get("rubric") else rubric,
        default_rubric=rubric,
    )


def safety_info(session: Session, model: Model) -> ModelSafety:
    chosen = model_safety(session, model)
    override = model.safety
    mode = "inherit" if override is None else "model" if override.get("model") else "none"
    return ModelSafety(
        mode=mode,
        model=str(override["model"]) if override and override.get("model") else None,
        answers=bool(override.get("answers")) if override else False,
        effective=chosen.model,
        effective_name=base_name(session, chosen.model) if chosen.model else None,
        effective_answers=chosen.answers if chosen.model else False,
        source="model" if chosen.source == "model" else "install",
    )


def label_proposal(model: Model, current: DatasetVersion | None) -> LabelProposal | None:
    if current is None or not preset_of(model).free_text or len(current.labels) < 2:
        return None
    if current.id in (model.labels_dismissed or []):
        return None
    return LabelProposal(dataset_version_id=current.id, dataset_version_number=current.number, labels=current.labels)


DATA_JOBS = {JobKind.TRAIN: "Training", JobKind.EVAL: "Scoring"}


def busy_data_job(model: Model) -> Job | None:
    busy = [job for job in model.jobs if job.status in ACTIVE_JOB_STATUSES and job.kind in DATA_JOBS]
    return max(busy, key=lambda found: found.id) if busy else None


def data_job_phrase(model: Model, job: Job, owner: str | None = None) -> str:
    number = next((version.number for version in model.versions if version.id == job.version_id), None)
    verb = DATA_JOBS[JobKind(job.kind)]
    what = f"{verb} v{number}" if number is not None else verb
    of = f" of {owner}" if owner else ""
    state = "is queued" if job.status == JobStatus.QUEUED else "is running"
    return f"{what}{of} {state} on this dataset"


def dataset_lock(model: Model) -> str | None:
    job = busy_data_job(model)
    if job is None:
        return None
    return f"{data_job_phrase(model, job)}; change it once that finishes, or cancel the job."


def dataset_delete_lock(dataset: Dataset) -> str | None:
    for model in sorted(dataset.models, key=lambda found: found.name):
        job = busy_data_job(model)
        if job is not None:
            return f"{data_job_phrase(model, job, model.name)}; delete it once that finishes, or cancel the job."
    return None


def database_info(model: Model) -> SqlDatabaseInfo | None:
    found = model.database if preset_of(model).database else None
    if not found:
        return None
    stamp = found.get("read_at")
    return SqlDatabaseInfo(
        connection_id=found.get("connection"),
        demo=found.get("demo"),
        name=str(found.get("name") or ""),
        dialect=str(found.get("dialect") or ""),
        schema_text=str(found.get("schema") or ""),
        tables=int(found.get("tables") or 0),
        shown=int(found.get("shown") or 0),
        read_at=datetime.fromisoformat(stamp) if isinstance(stamp, str) else None,
    )


def detail(settings: Settings, model: Model) -> ModelDetail:
    current = latest_dataset_version(model)
    session = object_session(model)
    if session is None:
        raise RuntimeError(f"{model.slug} is not attached to a session")
    graders = shown_graders(session, model)
    return ModelDetail(
        kind="custom",
        slug=model.slug,
        name=model.name,
        preset=model.preset,
        base_model=model.base_model,
        current_version=model.current_version,
        deployed=is_deployed(model),
        main_metric=model_metric(model),
        current_score=current_score(model),
        versions=len(model.versions),
        active_jobs=sum(job.status in ACTIVE_JOB_STATUSES and not is_side(job) for job in model.jobs)
        + int(base_readiness(session, model.base_model) == "pending"),
        avatar=avatar_of(model),
        source=source_info(settings, model),
        mapping=mapping_info(model.dataset),
        dataset=model.dataset.slug if model.dataset else None,
        dataset_name=model.dataset.name if model.dataset else None,
        dataset_demo=model.dataset is not None and is_demo(model.dataset),
        dataset_version=dataset_version_info(current) if current is not None else None,
        dataset_lock=dataset_lock(model),
        changed=model_changes(settings, model),
        models=model_names(model),
        request_bodies=bodies_info(model),
        teardown=teardown_info(model.teardown),
        contract=contract_info(contract_of(model)),
        contract_number=current_contract(model),
        instructions=model.instructions or "",
        default_instructions=default_instructions(model, contract_of(model)),
        trained_instructions=default_instructions(model, contract_of(model), trained=True),
        graders=grader_infos(graders),
        graders_default=not model.graders,
        judge=judge_info(session, model, graders),
        safety=safety_info(session, model),
        promotion=PromotionInfo.model_validate(rule_of(model).as_dict()),
        went_live=went_live(model),
        label_proposal=label_proposal(model, current),
        serve_only=serve_only_info(serve_only(session, settings, model.base_model)),
        database=database_info(model),
    )


def key_models(session: Session, key: ApiKey) -> list[KeyModel]:
    found: list[KeyModel] = []
    for scope in key.scopes:
        if scope.model is not None:
            found.append(KeyModel(kind="custom", key=scope.model.slug, name=scope.model.name))
        elif scope.base_model_id is not None:
            model = session.get(BaseModel, scope.base_model_id)
            found.append(
                KeyModel(kind="base", key=scope.base_model_id, name=model.name if model else scope.base_model_id)
            )
        elif scope.upstream_route is not None:
            found.append(KeyModel(kind="route", key=scope.upstream_route.name, name=scope.upstream_route.name))
    return found


def key_status(key: ApiKey, models: list[KeyModel]) -> KeyStatus:
    if key.expires_at is not None and key.expires_at <= now():
        return "expired"
    if not key.all_models and not models:
        return "no_access"
    return "active"


def key_info(session: Session, key: ApiKey) -> KeyInfo:
    models = key_models(session, key)
    return KeyInfo(
        id=key.id,
        name=key.name,
        prefix=key.prefix,
        created_at=key.created_at,
        created_by=key.created_by,
        last_used_at=key.last_used_at,
        expires_at=key.expires_at,
        all_models=key.all_models,
        models=models,
        status=key_status(key, models),
        role=role_of(key.role),
        all_documents=key.all_documents,
        access_groups=list(key.access_groups or []),
    )
