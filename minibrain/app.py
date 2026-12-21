import asyncio
import logging
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm.exc import ObjectDeletedError, StaleDataError

from minibrain.api import (
    accounts,
    audit,
    auth,
    base_models,
    cards,
    catalog,
    compute,
    connections,
    data,
    dataset_folders,
    dataset_versions,
    encryption,
    exports,
    feedback,
    golden_sets,
    indexes,
    install,
    internal,
    internal_gateway,
    job_metrics,
    job_usage,
    jobs,
    join_requests,
    join_tokens,
    keys,
    labelling,
    live_scoring,
    mappings,
    me,
    model_activity,
    model_files,
    model_page,
    model_resource,
    model_traffic,
    models,
    names_models,
    notifications,
    ops,
    overview,
    playground,
    playground_sessions,
    policies,
    presets,
    problems,
    product_feedback,
    prompt_layout,
    rebase,
    rebases,
    reference,
    reference_models,
    request_logs,
    reserved_names,
    safety,
    sources,
    system,
    training_plan,
    upstream_routes,
    versions,
    whats_new,
)
from minibrain.api.access import Identify, KnownHost, SecurityHeaders, TrustedProxy
from minibrain.api.audit import PeerAddress
from minibrain.api.catalog import schedule_forever
from minibrain.api.damaged import DAMAGED_ERRORS, damaged_answer
from minibrain.api.deps import local_node
from minibrain.api.key_reach import within_key_scope
from minibrain.api.path_ids import ids_in_range
from minibrain.api.problems import open_problems
from minibrain.api.sections import tag_sections
from minibrain.api.uploads import artifact_folders, upload_folders, upload_limit
from minibrain.artifacts import ArtifactError
from minibrain.auth.accounts import AccountError, SignInError, WrongPassword, ensure_csrf_key
from minibrain.auth.config import load_auth
from minibrain.auth.email_trust import audit_email_trust
from minibrain.auth.first_run import SetupTokenError
from minibrain.auth.hosts import load_hosts
from minibrain.auth.oidc import OidcClient
from minibrain.auth.passwords import PasswordError
from minibrain.auth.throttle import ChecksBusy, TooManyAttempts
from minibrain.backup.upgrade import migrate_safely
from minibrain.body_gate import INTERNAL_PREFIX, PUBLIC_BODIES, BodyGate, coordinator_known
from minibrain.body_limit import limit_bodies
from minibrain.connections.spec import ConnectionProblem
from minibrain.connections.store import sync_declared
from minibrain.connections.vault import VaultError
from minibrain.data.dataset_versions import OverLimitError
from minibrain.data.extensions import configure as configure_extensions
from minibrain.data.feedback import FeedbackError, database_feedback
from minibrain.data.runs import QueryCancelled, SavesBusy, clear_spills
from minibrain.data.sources import SourceError
from minibrain.data.splits import DatasetVersionError
from minibrain.encryption.envelope import EnvelopeError
from minibrain.encryption.keys import EncryptionError, ensure_master_key, keys_for
from minibrain.encryption.providers import KeyUnavailableError
from minibrain.encryption.rekey import rekey_forever
from minibrain.gateway import routes as gateway_routes
from minibrain.gateway.capacity import PLAYGROUND, PLAYGROUND_CONCURRENCY, Generations
from minibrain.gateway.config import LocalConfig, stream_minutes
from minibrain.gateway.errors import OpenAIError, Unavailable, invalid_body, openai_error, unavailable_answer
from minibrain.gateway.front_door import FRONT_DOOR_KEY_ENV
from minibrain.gateway.logs import LogBuffer, database_sink
from minibrain.gateway.relay import GatewayDrain, NoGateway, RelayBackend, no_gateway_drain
from minibrain.jobs.coordinator import CoordinatorJobs
from minibrain.jobs.effects import DomainEffects
from minibrain.jobs.queue import JobStateError, LeaseError, SqlJobQueue
from minibrain.jobs.removal import DeleteRefused
from minibrain.leader import Leader, leader_for, starting_alone
from minibrain.lifecycle import Loop, joined, started
from minibrain.maintenance import purge_forever, score_live_forever, seal_forever
from minibrain.mcp.http import MCP_PATH, mcp_route
from minibrain.models.catalog import seed
from minibrain.models.engine_waits import EngineWaits
from minibrain.models.gpu_book import GpuBook
from minibrain.models.health import report_problems
from minibrain.models.machine_metrics import MetricsHistory, Sampler, sample_forever
from minibrain.models.on_demand import settle_forever
from minibrain.models.placement import PlacementError
from minibrain.models.registry import missing_files
from minibrain.models.trial_placements import keep as keep_trial
from minibrain.notifications.notifier import Notifier
from minibrain.notifications.pressure import ApiTimer, ApiTimes, CoordinatorPressure
from minibrain.object_store import apply as apply_storage
from minibrain.policy import LockedError, PolicyError
from minibrain.provision import check_config
from minibrain.recent_logs import capture
from minibrain.references.store import ReferenceProblem
from minibrain.registry.compute import MachineRemovedError, coordinator_node_id
from minibrain.registry.db import close_sessions, make_sessions
from minibrain.registry.files import MissingArtifactError, store_for
from minibrain.registry.models import SYSTEM_ACTOR
from minibrain.registry.pool_settings import WorkloadError
from minibrain.registry.service import ConflictError, ModelNameError, NameTakenError, NotFoundError
from minibrain.retrieval.index import IndexProblem
from minibrain.retrieval.runner import IndexRunner
from minibrain.retrieval.service import LocalRetriever
from minibrain.serve.backend import EngineUnavailableError, ServingBackend
from minibrain.serve.engines import Demand
from minibrain.settings import Settings, load_settings
from minibrain.shared_secrets import adopt as adopt_secrets
from minibrain.siem import Forwarder
from minibrain.storage import free_bytes
from minibrain.tags import TagError
from minibrain.teardown import Drain, JobsRunningError, Teardowns
from minibrain.telemetry.context import RequestContext
from minibrain.telemetry.logs import configure_logging, quiet_reads
from minibrain.telemetry.prometheus import load_metrics_access
from minibrain.telemetry.setup import coordinator_telemetry
from minibrain.telemetry.usage import UsageReporter
from minibrain.upstream.forward import LocalForwarder
from minibrain.versions import running

EXPIRY_SECONDS = 5.0
API_PREFIXES = ("api/", "v1/", "internal/", "healthz", "readyz", "metrics")
FASTAPI_DOC_PATHS = frozenset({"docs", "docs/oauth2-redirect", "redoc", "openapi.json"})

NUMBER_OUT_OF_RANGE = "A number in the request is too large."
CHANGED_MEANWHILE = "Another request changed or deleted this at the same moment; reload and retry."
RACE_ERRORS = (StaleDataError, ObjectDeletedError)
ERROR_STATUS: dict[type[Exception], int] = {
    NotFoundError: 404,
    ConflictError: 409,
    NameTakenError: 409,
    OverLimitError: 409,
    JobsRunningError: 409,
    LeaseError: 409,
    JobStateError: 409,
    DeleteRefused: 409,
    MissingArtifactError: 409,
    SourceError: 422,
    QueryCancelled: 409,
    TagError: 422,
    ModelNameError: 422,
    DatasetVersionError: 422,
    FeedbackError: 422,
    ArtifactError: 422,
    EngineUnavailableError: 503,
    SavesBusy: 503,
    PolicyError: 403,
    PlacementError: 422,
    WorkloadError: 422,
    MachineRemovedError: 410,
    LockedError: 409,
    ConnectionProblem: 422,
    ReferenceProblem: 422,
    IndexProblem: 409,
    AccountError: 422,
    PasswordError: 422,
    SignInError: 401,
    WrongPassword: 403,
    TooManyAttempts: 429,
    ChecksBusy: 429,
    SetupTokenError: 403,
    EncryptionError: 422,
    KeyUnavailableError: 503,
    VaultError: 503,
    EnvelopeError: 500,
}

log = logging.getLogger("minibrain")


def error_body(error: Exception) -> dict[str, Any]:
    if isinstance(error, NameTakenError):
        return {"detail": str(error), "name": error.name, "suggestion": error.suggestion, "taken": error.taken}
    if isinstance(error, OverLimitError):
        return {"detail": str(error), "total_rows": error.total, "row_limit": error.limit}
    if isinstance(error, JobsRunningError):
        return {"detail": str(error), "jobs": error.jobs}
    return {"detail": str(error)}


def retry_after(error: Exception) -> dict[str, str] | None:
    seconds = error.seconds if isinstance(error, TooManyAttempts | ChecksBusy) else None
    return {"Retry-After": str(seconds)} if seconds is not None else None


async def domain_error(_request: Request, error: Exception) -> JSONResponse:
    status = ERROR_STATUS.get(type(error), 400)
    return JSONResponse(status_code=status, content=error_body(error), headers=retry_after(error))


async def out_of_range(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": NUMBER_OUT_OF_RANGE})


async def changed_meanwhile(request: Request, error: Exception) -> JSONResponse:
    log.warning("%s %s raced another request: %s", request.method, request.url.path, error)
    return JSONResponse(status_code=409, content={"detail": CHANGED_MEANWHILE})


def mount_web(app: FastAPI, dist: Path, ui_url: str | None = None) -> None:
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str, request: Request) -> Response:
        if path.startswith(API_PREFIXES) or path in FASTAPI_DOC_PATHS:
            raise HTTPException(status_code=404)
        if ui_url:
            query = f"?{request.url.query}" if request.url.query else ""
            return RedirectResponse(f"{ui_url}/{path.lstrip('/')}{query}")
        if not (root / "index.html").exists():
            raise HTTPException(status_code=404)
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(root / "index.html")


def drain_for(settings: Settings) -> Drain:
    if settings.gateway_url is None:
        return no_gateway_drain
    return GatewayDrain(settings.gateway_url, settings.secret("gateway_token"))


def relay_for(settings: Settings, demand: Demand) -> ServingBackend:
    if settings.gateway_url is None:
        return NoGateway()
    return RelayBackend(settings.gateway_url, settings.secret("gateway_token"), demand.ask)


def expire_forever(queue: SqlJobQueue, stop: threading.Event, leader: Leader) -> None:
    while not stop.wait(EXPIRY_SECONDS):
        try:
            if leader.held():
                queue.expire()
        except Exception:
            log.exception("lease expiry failed")


def background_loops(app: FastAPI, stop: threading.Event) -> list[Loop]:
    leader = app.state.leader
    return [
        (expire_forever, (app.state.queue, stop, leader)),
        (schedule_forever, (app.state.sessions, stop, leader)),
        (purge_forever, (app.state.sessions, app.state.settings, stop, leader)),
        (seal_forever, (app.state.sessions, stop, leader)),
        (score_live_forever, (app.state.sessions, app.state.settings, stop, leader)),
        (rekey_forever, (app.state.sessions, app.state.store, keys_for(app.state.settings), stop, leader)),
        (app.state.siem.forever, (stop, leader)),
        (app.state.teardowns.forever, (stop, leader)),
        (settle_forever, (app.state.sessions, stop, leader)),
        (app.state.usage.forever, (stop, leader)),
        (LocalConfig.refresh_forever, (app.state.gateway_config, stop)),
        (LogBuffer.flush_forever, (app.state.request_logs, stop)),
        (app.state.telemetry.refresh_forever, (stop,)),
        (sample_forever, (app.state.machine_metrics, coordinator_node_id(), Sampler(), stop)),
        (app.state.indexer.forever, (stop,)),
        (app.state.jobs.forever, (stop,)),
        (app.state.notifier.forever, (stop,)),
    ]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    quiet_reads()
    stop = threading.Event()
    threads = started(background_loops(app, stop)) if app.state.background else []
    yield
    stop.set()
    await asyncio.to_thread(joined, threads)
    app.state.leader.release()
    app.state.request_logs.flush()
    app.state.telemetry.shutdown()
    close_sessions(app.state.sessions)


def prepared_database(settings: Settings) -> tuple[sessionmaker[Session], bytes]:
    with starting_alone(settings.database_url):
        migrate_safely(settings)
        sessions = make_sessions(settings.database_url)
        keys_for(settings).attach(sessions)
        with sessions() as session:
            ensure_master_key(session, keys_for(settings), SYSTEM_ACTOR)
            session.commit()
        adopt_secrets(settings, sessions)
        with sessions() as session:
            seed(session)
            sync_declared(session)
            csrf_key = ensure_csrf_key(session)
            session.commit()
    return sessions, csrf_key


def create_app(
    settings: Settings | None = None,
    backend: ServingBackend | None = None,
    background: bool = True,
    config_max_age: float = 1.0,
) -> FastAPI:
    settings = settings or load_settings()
    configure_extensions(settings.home)
    clear_spills()
    configure_logging()
    check_config()
    capture()
    sessions, csrf_key = prepared_database(settings)
    with sessions() as session:
        report_problems(session, lambda model: missing_files(settings, model))
    app = FastAPI(
        title="minibrain",
        version=running(),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
        dependencies=[Depends(ids_in_range), Depends(within_key_scope)],
    )
    app.state.settings = settings
    app.state.sessions = sessions
    app.state.csrf_key = csrf_key
    app.state.auth = load_auth()
    app.state.oidc = OidcClient(app.state.auth.oidc) if app.state.auth.oidc else None
    with sessions() as session:
        audit_email_trust(session, app.state.auth)
        session.commit()
    app.state.leader = leader_for(settings.database_url)
    app.state.store = store_for(settings)
    with sessions() as session:
        apply_storage(app.state.store, session, settings)
    app.state.gpus = GpuBook(sessions, settings)
    app.state.engine_waits = EngineWaits()
    app.state.queue = SqlJobQueue(sessions, DomainEffects(settings), gpus=app.state.gpus)
    app.state.queue.grace()
    app.state.demand = Demand(keep=partial(keep_trial, sessions))
    app.state.front_door_key = os.environ.get(FRONT_DOOR_KEY_ENV) or None
    if backend is None:
        backend = relay_for(settings, app.state.demand)
    app.state.backend = backend
    app.state.gateway_config = LocalConfig(sessions, app.state.store, settings, app.state.auth, max_age=config_max_age)
    app.state.teardowns = Teardowns(sessions, settings, app.state.gateway_config, drain_for(settings))
    app.state.request_logs = LogBuffer(database_sink(sessions))
    minutes = stream_minutes(app.state.gateway_config.current)
    app.state.generations = Generations(settings.gateway_concurrency, stream_minutes=minutes)
    app.state.playground = Generations(
        PLAYGROUND_CONCURRENCY, PLAYGROUND, waits_for_engines=True, stream_minutes=minutes
    )
    app.state.feedback = database_feedback(sessions)
    app.state.upstream = LocalForwarder(sessions, settings)
    app.state.retriever = LocalRetriever(sessions, settings)
    app.state.indexer = IndexRunner(sessions, settings, app.state.store, app.state.queue)
    app.state.jobs = CoordinatorJobs(sessions, settings, app.state.store, app.state.queue)
    app.state.siem = Forwarder(sessions)
    app.state.usage = UsageReporter(sessions, settings, lambda: local_node(app))
    app.state.background = background
    app.state.machine_metrics = MetricsHistory()
    app.state.api_times = ApiTimes()
    coordinator_node = coordinator_node_id()
    app.state.pressure = CoordinatorPressure(
        app.state.machine_metrics,
        app.state.api_times,
        coordinator_node,
        coordinator_node.partition("/")[2],
        lambda: free_bytes(settings.home),
    )
    app.state.notifier = Notifier(
        sessions,
        settings,
        app.state.store,
        app.state.pressure,
        app.state.machine_metrics,
        lambda: local_node(app),
        app.state.leader,
        app.state.engine_waits,
    )
    app.state.metrics_access = load_metrics_access()
    app.state.telemetry = coordinator_telemetry(
        sessions, settings, app.state.metrics_access, open_problems(app), app.state.pressure.readings
    )
    app.state.telemetry.refresh()
    for error in ERROR_STATUS:
        app.add_exception_handler(error, domain_error)
    for error in DAMAGED_ERRORS:
        app.add_exception_handler(error, damaged_answer)
    app.add_exception_handler(OpenAIError, openai_error)
    app.add_exception_handler(Unavailable, unavailable_answer)
    app.add_exception_handler(RequestValidationError, invalid_body)
    app.add_exception_handler(OverflowError, out_of_range)
    for error in RACE_ERRORS:
        app.add_exception_handler(error, changed_meanwhile)
    limit_bodies(app, uploads=upload_limit, folders=upload_folders, stored=artifact_folders)
    known = coordinator_known(sessions, settings)
    app.add_middleware(BodyGate, known=known, public=PUBLIC_BODIES, checked=(INTERNAL_PREFIX, MCP_PATH))
    app.add_middleware(Identify)
    app.add_middleware(PeerAddress)
    app.add_middleware(RequestContext)
    app.add_middleware(KnownHost, hosts=load_hosts())
    app.add_middleware(SecurityHeaders)
    app.add_middleware(ApiTimer)
    app.add_middleware(TrustedProxy)
    for module in (
        auth,
        me,
        accounts,
        models,
        model_files,
        indexes,
        rebase,
        rebases,
        model_page,
        model_traffic,
        model_activity,
        live_scoring,
        sources,
        data,
        dataset_versions,
        dataset_folders,
        connections,
        base_models,
        model_resource,
        catalog,
        compute,
        problems,
        notifications,
        product_feedback,
        whats_new,
        join_tokens,
        join_requests,
        policies,
        encryption,
        audit,
        versions,
        prompt_layout,
        exports,
        presets,
        safety,
        playground,
        playground_sessions,
        training_plan,
        mappings,
        names_models,
        cards,
        feedback,
        golden_sets,
        keys,
        jobs,
        job_metrics,
        job_usage,
        overview,
        request_logs,
        reserved_names,
        reference,
        reference_models,
        upstream_routes,
        labelling,
        install,
        system,
        internal,
        internal_gateway,
        ops,
    ):
        app.include_router(module.router)
    app.include_router(join_requests.machines)
    app.include_router(gateway_routes.upstream_router)
    app.router.routes.append(mcp_route())
    tag_sections(app.routes)
    app.openapi = partial(documented, app, gateway_routes.router.routes)
    mount_web(app, settings.web_dist, settings.ui_url)
    return app


def documented(app: FastAPI, extra: list[Any]) -> dict[str, Any]:
    if not app.openapi_schema:
        tag_sections(extra)
        app.openapi_schema = get_openapi(
            title=app.title,
            version=app.version,
            openapi_version=app.openapi_version,
            summary=app.summary,
            description=app.description,
            routes=[*app.routes, *extra],
            tags=app.openapi_tags,
            servers=app.servers,
            separate_input_output_schemas=app.separate_input_output_schemas,
        )
    return app.openapi_schema
