import time
from dataclasses import replace
from functools import partial
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel as PydanticModel
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.api.access import admin, viewer
from minibrain.api.deps import (
    LocalNodeDep,
    SessionDep,
    SettingsDep,
    get_local_node,
)
from minibrain.api.engine_failures import deployment_failures
from minibrain.api.model_health import HealthContext, health_context
from minibrain.api.model_rows import EngineHealth, all_rows, base_row, model_job
from minibrain.api.placing import place_base
from minibrain.api.playground import audit_block
from minibrain.api.schemas import (
    BaseModelDetail,
    FileState,
    FitInfo,
    ImportCheck,
    ImportRequest,
    InspectRequest,
    LocationRequest,
    ModelFile,
    ModelRow,
    ModelUpdate,
    TestRequest,
    TestResponse,
)
from minibrain.api.training_plan import base_train_fit
from minibrain.artifacts import ArtifactStore
from minibrain.auth.identity import current_actor
from minibrain.base_models import BaseModelSpec
from minibrain.gateway.chat import answer, plan, response_id, safety_of
from minibrain.gateway.config import base_route_for
from minibrain.gateway.schema import ChatCompletionRequest
from minibrain.ml.context import FinalError
from minibrain.models.copies import BUCKET
from minibrain.models.deployments import is_deployed
from minibrain.models.engine_waits import EngineWait, EngineWaits
from minibrain.models.hardware import NodeReport, pool_fit
from minibrain.models.health import CORRUPT, LOAD_PROBLEMS, content_hash, file_states, set_health
from minibrain.models.inspect import inspect_location, source_type_of
from minibrain.models.on_demand import load_seconds
from minibrain.models.placement import Asked, PoolEngines, pool_engines
from minibrain.models.registry import (
    missing_bases,
    missing_files,
    model_folder,
    relocate,
    require_usable,
    resolve_spec,
    retry,
    start_import,
    start_reimport,
    start_repair,
    start_verify,
    store_label,
)
from minibrain.models.safety import install_safety
from minibrain.models.train_facts import base_facts, config_base, trainer_machines
from minibrain.models.usage import touch
from minibrain.policy import PolicyError
from minibrain.registry.compute import find_pool, pools
from minibrain.registry.engine_failures import failure_index
from minibrain.registry.models import AuditEvent, BaseModel, BaseModelStatus, CatalogModel, Model, now
from minibrain.registry.service import ConflictError, NotFoundError, check_rename, no_model
from minibrain.retrieval.embedders import is_embedder
from minibrain.serve.backend import EngineUnavailableError, ServingBackend
from minibrain.settings import Settings
from minibrain.tags import merged_tags, user_tags
from minibrain.teardown import cancel_stop, require_idle, undeploy_base

router = APIRouter(prefix="/api")


class PoolHealth:
    def __init__(self, sessions: sessionmaker[Session], waits: EngineWaits) -> None:
        self.sessions = sessions
        self.waits = waits
        self.found: dict[str, PoolEngines] = {}
        self.loads: dict[str, float] | None = None

    def __call__(self, key: str, pool: str) -> str | None:
        if pool not in self.found:
            with self.sessions() as session:
                self.found[pool] = pool_engines(session, pool)
        return self.found[pool].health(key)

    def wait(self, key: str, pool: str) -> EngineWait | None:
        return self.waits.of(pool, key)

    def load_seconds(self, name: str) -> float | None:
        if self.loads is None:
            with self.sessions() as session:
                self.loads = load_seconds(session)
        return self.loads.get(name)


def health_for(request: Request) -> EngineHealth:
    return PoolHealth(request.app.state.sessions, request.app.state.engine_waits)


def get_base_model(session: Session, key: str) -> BaseModel:
    model = session.get(BaseModel, key)
    if model is None and session.scalar(select(Model.id).where(Model.slug == key)) is not None:
        raise NotFoundError(f"{key} is a custom model; this needs a base model")
    if model is None:
        raise no_model(session, key)
    return model


def idle_base_model(session: Session, key: str) -> BaseModel:
    model = get_base_model(session, key)
    require_idle(model.teardown, model.name)
    return model


def context_for(session: Session, settings: Settings, request: Request) -> HealthContext:
    return health_context(session, settings, get_local_node(request))


def row_of(session: Session, settings: Settings, request: Request, model: BaseModel) -> ModelRow:
    context = context_for(session, settings, request)
    job = model_job(session, model.id)
    failures = deployment_failures(failure_index(session))
    return base_row(
        model, job, settings, health_for(request), context=context, teardown=model.teardown, failures=failures
    )


def model_row(
    request: Request, session: Session, settings: Settings, store: ArtifactStore, kind: str, key: str
) -> ModelRow:
    rows = all_rows(session, settings, store, health_for(request), context_for(session, settings, request))
    found = next((row for row in rows if row.kind == kind and row.key == key), None)
    if found is None:
        raise no_model(session, key)
    return found


def wake_teardowns(request: Request) -> None:
    request.app.state.teardowns.wake()


def file_rows(settings: Settings, model: BaseModel) -> list[ModelFile]:
    sizes = missing_files(settings, model) if model.status == BaseModelStatus.AVAILABLE else {}
    flagged = file_states(model) if model.health == CORRUPT else {}
    checked = model.verified_at is not None
    rows: list[ModelFile] = []
    for entry in model.files:
        path = str(entry["path"])
        state: FileState = "ok" if checked and entry.get("sha256") else "unchecked"
        found = sizes.get(path) or flagged.get(path)
        if found in ("corrupt", "missing", "wrong_size"):
            state = found
        rows.append(ModelFile(path=path, size=int(entry["size"]), sha256=entry.get("sha256"), state=state))
    return rows


def size_facts(session: Session, settings: Settings, model: BaseModel) -> tuple[int | None, int | None]:
    if model.status != BaseModelStatus.AVAILABLE:
        return None, None
    facts = base_facts(session, settings, model.id)
    return round(facts.params) or None, facts.context


def detail_of(session: Session, settings: Settings, request: Request, model: BaseModel) -> BaseModelDetail:
    row = row_of(session, settings, request, model)
    entry = session.get(CatalogModel, model.catalog_id) if model.catalog_id else None
    parameters, context = size_facts(session, settings, model)
    return BaseModelDetail(
        **row.model_dump(),
        source=model.source,
        repo=model.repo,
        latest_revision=model.variant.latest_revision if model.variant else None,
        source_path=model.source_path,
        storage_path=str(model_folder(settings, model)),
        store="s3" if model.store == BUCKET else "folder",
        store_label=store_label(session, model),
        files=file_rows(settings, model),
        license=model.license,
        license_name=entry.license_name if entry else None,
        license_url=entry.license_url if entry else None,
        license_ack_by=model.license_ack_by,
        license_ack_at=model.license_ack_at,
        variant_id=model.variant_id,
        deployed=is_deployed(model),
        verified=model.verified,
        verified_at=model.verified_at,
        content_hash=content_hash(model.files),
        relocated=model.path is not None,
        parameters=parameters,
        context_tokens=context,
    )


@router.post(
    "/models/inspect", dependencies=[Depends(admin)], summary="Check a folder or bucket before importing a base model"
)
def inspect(body: InspectRequest, session: SessionDep, settings: SettingsDep, node: LocalNodeDep) -> ImportCheck:
    found = inspect_location(session, settings, body.location, body.connection_id)
    config = found.pop("config", None)
    if config is not None:
        weights = found["weights_bytes"]
        pool = find_pool(pools(session, node), None)
        base = config_base(found["name"], config, weights, found["quantized"])
        found |= {
            "fit": FitInfo(**pool_fit(weights, {}, pool.machines())),
            "train_fit": base_train_fit(base, trainer_machines([pool])),
        }
    return ImportCheck(**found)


@router.post(
    "/models/import",
    status_code=202,
    dependencies=[Depends(admin)],
    summary="Import a base model from a folder or bucket",
)
def import_model(body: ImportRequest, request: Request, session: SessionDep, settings: SettingsDep) -> ModelRow:
    tags = user_tags(body.tags)
    try:
        kind = body.source_type or source_type_of(body.location)
    except FinalError as error:
        raise ConflictError(str(error)) from error
    model = start_import(
        session,
        settings,
        body.name,
        kind,
        body.location.strip(),
        body.description,
        tags,
        body.variant_id,
        body.connection_id,
        body.api_name,
    )
    audit(session, "model.import", model, source=body.location.strip(), kind=kind)
    session.commit()
    return row_of(session, settings, request, model)


def update_base(session: Session, model: BaseModel, body: ModelUpdate) -> None:
    if body.name is not None:
        check_rename(session, model.name, body.name)
        model.name = body.name.strip()
    if body.description is not None:
        model.description = body.description.strip()
    if body.tags is not None:
        model.tags = merged_tags(model.tags, body.tags)
    model.updated_at = now()


def audit(session: Session, action: str, model: BaseModel, **detail: Any) -> None:
    session.add(
        AuditEvent(actor=current_actor(), action=action, target=model.id, detail={"name": model.name, **detail})
    )


@router.post(
    "/models/{name}/verify", status_code=202, dependencies=[Depends(admin)], summary="Verify a base model's files"
)
def verify_base(name: str, request: Request, session: SessionDep, settings: SettingsDep) -> BaseModelDetail:
    model = idle_base_model(session, name)
    job = start_verify(session, settings, model)
    audit(session, "model.verify", model, job=job.id, files=len(model.files))
    session.commit()
    return detail_of(session, settings, request, model)


class SkippedBase(PydanticModel):
    key: str
    name: str
    reason: str = Field(description="Why its files cannot be downloaded again, in one line.")


class MissingDownloads(PydanticModel):
    started: list[str] = Field(description="Base models whose missing files are downloading again.")
    skipped: list[SkippedBase] = Field(description="Base models with missing files that cannot be downloaded.")


@router.post(
    "/models/download-missing",
    status_code=202,
    dependencies=[Depends(admin)],
    summary="Download every base model's missing files again",
    description="One download job per base model whose files are missing, such as after restoring a backup made "
    "without base models; each fetches only its missing files from the model hub at its pinned revision.",
)
def download_missing(session: SessionDep, settings: SettingsDep) -> MissingDownloads:
    started: list[str] = []
    skipped: list[SkippedBase] = []
    for model in missing_bases(session, settings):
        try:
            require_idle(model.teardown, model.name)
            job = start_repair(session, settings, model)
        except (ConflictError, PolicyError) as error:
            skipped.append(SkippedBase(key=model.id, name=model.name, reason=str(error)))
            continue
        audit(session, "model.repair", model, job=job.id, source=f"{model.repo}@{model.revision}")
        started.append(model.id)
    session.commit()
    return MissingDownloads(started=started, skipped=skipped)


@router.post(
    "/models/{name}/repair",
    status_code=202,
    dependencies=[Depends(admin)],
    summary="Download a base model's missing or damaged files again",
)
def repair_base(name: str, request: Request, session: SessionDep, settings: SettingsDep) -> BaseModelDetail:
    model = idle_base_model(session, name)
    job = start_repair(session, settings, model)
    audit(session, "model.repair", model, job=job.id, source=f"{model.repo}@{model.revision}")
    session.commit()
    return detail_of(session, settings, request, model)


@router.post(
    "/models/{name}/reimport",
    status_code=202,
    dependencies=[Depends(admin)],
    summary="Import a base model's files again from another location",
)
def reimport_base(
    name: str, body: LocationRequest, request: Request, session: SessionDep, settings: SettingsDep
) -> BaseModelDetail:
    model = idle_base_model(session, name)
    job = start_reimport(session, settings, model, body.location, body.connection_id)
    audit(session, "model.reimport", model, job=job.id, source=body.location.strip())
    session.commit()
    return detail_of(session, settings, request, model)


@router.post("/models/{name}/relocate", dependencies=[Depends(admin)], summary="Point a base model at files that moved")
def relocate_base(
    name: str, body: LocationRequest, request: Request, session: SessionDep, settings: SettingsDep
) -> BaseModelDetail:
    model = idle_base_model(session, name)
    before = str(model_folder(settings, model))
    job = relocate(session, settings, model, body.location)
    audit(session, "model.relocate", model, job=job.id, **{"from": before, "to": str(model_folder(settings, model))})
    session.commit()
    return detail_of(session, settings, request, model)


@router.post("/models/{name}/recheck", dependencies=[Depends(admin)], summary="Clear a base model's start-up failure")
def recheck_base(name: str, request: Request, session: SessionDep, settings: SettingsDep) -> BaseModelDetail:
    model = get_base_model(session, name)
    if model.health not in LOAD_PROBLEMS:
        raise ConflictError(f"{model.name} has no start-up failure to clear")
    set_health(model, None)
    session.commit()
    return detail_of(session, settings, request, model)


@router.post(
    "/models/{name}/retry",
    status_code=202,
    dependencies=[Depends(admin)],
    summary="Retry a base model's failed download or import",
)
def retry_base(name: str, request: Request, session: SessionDep, settings: SettingsDep) -> BaseModelDetail:
    model = retry(session, settings, idle_base_model(session, name))
    session.commit()
    return detail_of(session, settings, request, model)


def deploy_base(
    session: Session, settings: Settings, model: BaseModel, deployed: bool, local: NodeReport, asked: Asked
) -> bool:
    if not deployed:
        return undeploy_base(session, model, current_actor()) is not None
    if model.status != BaseModelStatus.AVAILABLE:
        raise ConflictError(f"{model.name} is {model.status}; deploy it once its files are available")
    if is_embedder(model.repo):
        raise ConflictError(f"{model.name} is an embedding model: it runs inside minibrain for model indexes")
    require_usable(session, settings, model.id)
    cancel_stop(session, model.teardown, model.name)
    place_base(session, model, local, asked, settings)
    model.updated_at = now()
    return False


@router.post("/models/{name}/test", dependencies=[Depends(viewer)], summary="Send a prompt to a base model")
async def test_base(name: str, body: TestRequest, request: Request) -> TestResponse:
    return await request.app.state.playground.queued(partial(base_test, name, body, request))


def base_spec(session: Session, settings: Settings, name: str) -> BaseModelSpec:
    model = get_base_model(session, name)
    if model.status != BaseModelStatus.AVAILABLE:
        raise ConflictError(f"{model.name} is {model.status}; test it once its files are available")
    require_usable(session, settings, model.id)
    touch(session, model.id)
    session.commit()
    return resolve_spec(session, settings, name)


def base_test(name: str, body: TestRequest, request: Request) -> TestResponse:
    config = request.app.state.gateway_config.current()
    with request.app.state.sessions() as session:
        spec = base_spec(session, request.app.state.settings, name)
        guarded = install_safety(session).as_route()
    deployed = config.routes.get(name)
    pool = deployed.pool if deployed is not None and deployed.model_id is None else None
    route = replace(base_route_for(name), safety=guarded, pool=pool)
    asked = ChatCompletionRequest.model_validate(
        {"model": name, "messages": [{"role": "user", "content": body.text}], "max_tokens": body.max_tokens}
    )
    chat = plan(asked, route, spec, None, safety_of(asked, route, config))
    backend: ServingBackend = request.app.state.backend
    started = time.monotonic()
    try:
        completion = answer(backend, chat)
    except EngineUnavailableError as error:
        raise ConflictError(str(error)) from error
    audit_block(request, current_actor(), route, response_id(), chat.verdict)
    return TestResponse(
        model=name,
        output=completion.text or completion.refusal or "",
        latency_ms=(time.monotonic() - started) * 1000,
        prompt_tokens=completion.prompt_tokens,
        completion_tokens=completion.completion_tokens,
    )
