import logging
import threading
from datetime import date
from typing import Any

import httpx
import pydantic
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from minibrain import provision
from minibrain.api.access import admin, viewer
from minibrain.api.deps import LocalNodeDep, SessionDep, SettingsDep
from minibrain.api.model_rows import base_availability, model_job
from minibrain.api.schemas import (
    AddedInfo,
    CatalogCheck,
    CatalogEntry,
    CatalogResponse,
    CatalogVariantInfo,
    DownloadRequest,
    FitInfo,
    HardwareInfo,
    JobInfo,
    ModelRow,
    PoolChoice,
)
from minibrain.api.training_plan import train_fit
from minibrain.api.views import job_info
from minibrain.auth.identity import current_actor
from minibrain.base_models import DEFAULT_BASE_MODEL, ExpertLayout
from minibrain.jobs.queue import enqueue
from minibrain.leader import Leader
from minibrain.ml.planner import Machine
from minibrain.models import hub
from minibrain.models.catalog import (
    DAILY_SYNC_KEY,
    catalog_place,
    catalog_refusal,
    catalog_url,
    daily_sync,
    sync_params,
    upsert,
)
from minibrain.models.connectivity import CONNECTIVITY
from minibrain.models.copies import BUCKET
from minibrain.models.hardware import LOCAL_POOL, Hardware, NodeReport, half_precision
from minibrain.models.hubadd import HubAddError, lookup, parse_repo
from minibrain.models.offload import experts_pool_fit
from minibrain.models.placement import RUNS
from minibrain.models.registry import start_download, weights_space
from minibrain.models.rules import licence_use
from minibrain.models.train_facts import trainer_machines
from minibrain.policy import load as load_policy
from minibrain.registry.compute import Pool, find_pool, pools
from minibrain.registry.models import (
    BaseModel,
    CatalogModel,
    CatalogVariant,
    Job,
    JobKind,
    JobStatus,
    TeardownKind,
    TeardownStatus,
    now,
)
from minibrain.registry.service import ConflictError, NotFoundError
from minibrain.registry.settings_store import write
from minibrain.settings import Settings
from minibrain.tasks.rebase import GGUF

router = APIRouter(prefix="/api/catalog")
SYNC_INTERVAL_SECONDS = 24 * 3600
SCHEDULE_CHECK_SECONDS = 3600.0

log = logging.getLogger("minibrain.catalog")


def pool_hardware(pool: Pool) -> Hardware:
    machines = [machine for machine in pool.machines() if machine.known]
    if not machines:
        return Hardware(pool.name, "Not reported yet", "unknown", None, None, "memory", pool=pool.name)
    return max(machines, key=lambda machine: machine.memory_bytes or 0)


def local_pool(session: Session, node: NodeReport) -> Pool:
    return find_pool(pools(session, node), LOCAL_POOL)


def local_info(session: Session, settings: Settings, node: NodeReport, entry: CatalogModel) -> CatalogEntry:
    pool = local_pool(session, node)
    return entry_info(session, settings, entry, pool.machines(), trainer_machines([pool]))


def cached_fully(variant: CatalogVariant) -> bool:
    from huggingface_hub import try_to_load_from_cache

    for entry in variant.files:
        found = try_to_load_from_cache(variant.repo, entry["path"], revision=variant.revision)
        if not isinstance(found, str):
            return False
    return True


def ensure_reachable(session: Session, entry: CatalogModel, variant: CatalogVariant) -> None:
    if cached_fully(variant):
        return
    load_policy(session).outbound(hub.endpoint())
    if CONNECTIVITY.check(lambda: load_policy(session)) is False:
        raise ConflictError("Offline: downloads need a connection. Import the model files instead.")
    if entry.gated and hub.token() is None:
        raise ConflictError(
            f"{entry.name} is gated. Accept its licence at {hub.endpoint()}/{variant.repo} "
            "and set HF_TOKEN on the minibrain server, then retry."
        )


def require_acceptance(entry: CatalogModel, accepted: bool) -> None:
    if not accepted:
        raise ConflictError(f"Review and accept the {entry.license_name} before downloading {entry.name}")


def removing(model: BaseModel) -> bool:
    teardown = model.teardown
    return teardown is not None and teardown.kind == TeardownKind.DELETE and teardown.status != TeardownStatus.FAILED


def added_for(session: Session, settings: Settings, entry: CatalogModel) -> list[AddedInfo]:
    added: list[AddedInfo] = []
    for model in session.scalars(select(BaseModel).where(BaseModel.catalog_id == entry.id)):
        availability = base_availability(model, model_job(session, model.id), settings)
        added.append(
            AddedInfo(
                key=model.id,
                variant_id=model.variant_id,
                availability=availability,
                error=model.error,
                removing=removing(model),
            )
        )
    return added


def variant_fit(variant: CatalogVariant, machines: list[Hardware]) -> dict[str, Any]:
    half = half_precision(variant.format, variant.precision)
    return experts_pool_fit(variant.weights_bytes, variant.requires, machines, ExpertLayout.of(variant.files), half)


def suggested_gguf(variants: list[CatalogVariantInfo], machines: list[Hardware]) -> str | None:
    known = [machine for machine in machines if machine.known]
    cpu_only = bool(known) and all(machine.kind == "cpu" for machine in known)
    others_run = any(variant.fit.level in RUNS for variant in variants if variant.format != GGUF)
    if not known or (others_run and not cpu_only):
        return None
    return next((variant.id for variant in variants if variant.format == GGUF and variant.fit.level in RUNS), None)


def with_suggestion(variants: list[CatalogVariantInfo], machines: list[Hardware]) -> list[CatalogVariantInfo]:
    chosen = suggested_gguf(variants, machines)
    return [variant.model_copy(update={"suggested": variant.id == chosen}) for variant in variants]


def variant_info(
    entry: CatalogModel, variant: CatalogVariant, machines: list[Hardware], trainers: list[Machine]
) -> CatalogVariantInfo:
    return CatalogVariantInfo(
        id=variant.id,
        label=variant.label,
        format=variant.format,
        precision=variant.precision,
        repo=variant.repo,
        revision=variant.revision,
        latest_revision=variant.latest_revision,
        size_bytes=variant.size_bytes,
        weights_bytes=variant.weights_bytes,
        files=len(variant.files),
        runtimes=list(variant.runtimes),
        requires=dict(variant.requires),
        fit=FitInfo(**variant_fit(variant, machines)),
        train_fit=train_fit(entry, variant, trainers),
    )


def entry_info(
    session: Session, settings: Settings, entry: CatalogModel, machines: list[Hardware], trainers: list[Machine]
) -> CatalogEntry:
    return CatalogEntry(
        id=entry.id,
        name=entry.name,
        description=entry.description,
        provider=entry.provider,
        repo=entry.repo,
        capabilities=list(entry.capabilities),
        license=entry.license,
        license_name=entry.license_name,
        license_summary=entry.license_summary,
        license_url=entry.license_url,
        license_use=licence_use(entry.license),
        gated=entry.gated,
        recommended=entry.recommended,
        recommendation=entry.recommendation,
        popularity=entry.popularity,
        context_tokens=entry.context_tokens,
        released=date.fromisoformat(entry.released) if entry.released else None,
        family=entry.family,
        generation=entry.generation,
        architecture=entry.architecture,
        tier=entry.tier,
        params_b=entry.params_b,
        moe=entry.moe,
        superseded_by=entry.superseded_by,
        origin=entry.origin,
        variants=with_suggestion(
            [variant_info(entry, variant, machines, trainers) for variant in entry.variants], machines
        ),
        added=added_for(session, settings, entry),
    )


def latest_sync(session: Session) -> Job | None:
    query = select(Job).where(Job.kind == JobKind.CATALOG_SYNC).order_by(Job.id.desc()).limit(1)
    return session.scalar(query)


def catalog_check(job: Job | None) -> CatalogCheck | None:
    if job is None or job.status not in (JobStatus.SUCCEEDED, JobStatus.FAILED):
        return None
    at = job.finished_at or job.created_at
    result = job.result or {}
    if job.status == JobStatus.FAILED:
        return CatalogCheck(at=at, outcome="failed", text=job.error or "The check failed")
    if result.get("unreachable"):
        return CatalogCheck(at=at, outcome="unreachable", text=str(result["unreachable"]))
    skipped = len(result.get("skipped") or [])
    newer = f"; {skipped} need a newer minibrain and stay out until you upgrade" if skipped else ""
    return CatalogCheck(
        at=at, outcome="updated", text=f"Updated from the catalogue {catalog_place(catalog_url())}{newer}"
    )


def pool_choice(pool: Pool) -> PoolChoice:
    return PoolChoice(name=pool.name, label=pool.label, description=pool.description)


@router.get("", dependencies=[Depends(viewer)], summary="List the model catalogue")
def catalogue(
    session: SessionDep, settings: SettingsDep, node: LocalNodeDep, pool: str | None = None
) -> CatalogResponse:
    found = pools(session, node)
    chosen = find_pool(found, pool)
    machines = chosen.machines()
    trainers = trainer_machines([chosen])
    policy = load_policy(session)
    entries = session.scalars(select(CatalogModel).order_by(CatalogModel.position))
    synced = [entry.synced_at for entry in session.scalars(select(CatalogModel)) if entry.synced_at is not None]
    sync = latest_sync(session)
    space = weights_space(session, settings)
    return CatalogResponse(
        entries=[entry_info(session, settings, entry, machines, trainers) for entry in entries],
        hardware=HardwareInfo(**pool_hardware(chosen).as_dict()),
        pools=[pool_choice(item) for item in found if item.machines() or item is chosen],
        pool=chosen.name,
        online=CONNECTIVITY.check(lambda: load_policy(session)) if policy.outbound_allowed(hub.endpoint()) else False,
        offline_forced=hub.offline() or not policy.outbound_allowed(hub.endpoint()),
        hub_add_allowed=policy["model_sources"] == "any",
        downloads_allowed=policy["model_sources"] != "imports",
        store_free_bytes=space.free,
        store_total_bytes=space.total,
        store_kind="s3" if space.kind == BUCKET else "folder",
        store_label=space.label,
        staging_free_bytes=space.staging_free,
        endpoint=hub.endpoint(),
        token_configured=hub.token() is not None,
        synced_at=max(synced, default=None),
        sync_job=job_info(sync) if sync is not None else None,
        catalog_url=catalog_url(),
        catalog_refusal=catalog_refusal(policy),
        catalog_check=catalog_check(sync),
        demo_base=DEFAULT_BASE_MODEL,
    )


@router.post(
    "/{catalog_id}/download", status_code=202, dependencies=[Depends(admin)], summary="Download a catalogue model"
)
def download(
    catalog_id: str, body: DownloadRequest, request: Request, session: SessionDep, settings: SettingsDep
) -> ModelRow:
    from minibrain.api.base_models import row_of

    entry = session.get(CatalogModel, catalog_id)
    variant = session.get(CatalogVariant, body.variant)
    if entry is None or variant is None or variant.catalog_id != entry.id:
        raise NotFoundError(f"{catalog_id} has no variant {body.variant}")
    require_acceptance(entry, body.accept_license)
    ensure_reachable(session, entry, variant)
    model = start_download(session, settings, entry, variant, current_actor())
    session.commit()
    return row_of(session, settings, request, model)


class HubAddRequest(pydantic.BaseModel):
    repo: str


@router.post(
    "/hub", status_code=201, dependencies=[Depends(admin)], summary="Add a Hugging Face model to the catalogue"
)
def add_from_hub(body: HubAddRequest, session: SessionDep, settings: SettingsDep, node: LocalNodeDep) -> CatalogEntry:
    policy = load_policy(session)
    policy.add_from_hub()
    policy.outbound(hub.endpoint())
    try:
        repo = parse_repo(body.repo)
    except HubAddError as error:
        raise ConflictError(str(error)) from error
    existing = session.scalar(select(CatalogModel).where(CatalogModel.repo == repo))
    if existing is not None:
        return local_info(session, settings, node, existing)
    try:
        entry = lookup(repo, lambda: load_policy(session))
    except HubAddError as error:
        raise ConflictError(str(error)) from error
    except httpx.HTTPError as error:
        raise ConflictError(f"Could not reach {hub.endpoint()}: {error}") from error
    upsert(session, entry)
    session.flush()
    added = session.get(CatalogModel, entry["id"])
    if added is None:
        raise NotFoundError(f"{repo} could not be added")
    added.origin = "hub"
    session.commit()
    return local_info(session, settings, node, added)


@router.delete(
    "/{catalog_id}", status_code=204, dependencies=[Depends(admin)], summary="Remove a model from the catalogue"
)
def remove_from_catalogue(catalog_id: str, session: SessionDep) -> None:
    entry = session.get(CatalogModel, catalog_id)
    if entry is None:
        raise NotFoundError(f"{catalog_id} is not in the catalogue")
    if entry.origin != "hub":
        raise ConflictError("Only models added from Hugging Face can be removed from the catalogue")
    if session.scalar(select(BaseModel.id).where(BaseModel.catalog_id == catalog_id).limit(1)) is not None:
        raise ConflictError(f"{entry.name} is on this install; delete the model first")
    session.delete(entry)
    session.commit()


@router.post("/sync", status_code=202, dependencies=[Depends(admin)], summary="Sync the catalogue")
def sync(session: SessionDep) -> JobInfo:
    refusal = catalog_refusal(load_policy(session))
    if refusal is not None:
        raise ConflictError(f"{refusal}; the catalogue bundled with this release stays in use")
    job = enqueue(session, JobKind.CATALOG_SYNC, sync_params(session), idempotency_key="catalog_sync")
    session.commit()
    return job_info(job)


class CatalogSettings(pydantic.BaseModel):
    daily_sync: bool


class CatalogSettingsInfo(CatalogSettings):
    daily_sync_locked: str | None = None


def catalog_settings(session: Session) -> CatalogSettingsInfo:
    locked = provision.provided("catalogue").source("daily_sync")
    return CatalogSettingsInfo(daily_sync=daily_sync(session), daily_sync_locked=locked)


@router.get("/settings", dependencies=[Depends(viewer)], summary="Read catalogue settings")
def read_settings(session: SessionDep) -> CatalogSettingsInfo:
    return catalog_settings(session)


@router.put("/settings", dependencies=[Depends(admin)], summary="Change catalogue settings")
def update_settings(body: CatalogSettings, session: SessionDep) -> CatalogSettingsInfo:
    if body.daily_sync != daily_sync(session):
        provision.provided("catalogue").refuse("daily_sync", "Check every day")
    write(session, DAILY_SYNC_KEY, body.daily_sync)
    session.commit()
    return catalog_settings(session)


def sync_due(session: Session) -> bool:
    if not daily_sync(session) or catalog_refusal(load_policy(session)) is not None:
        return False
    last = latest_sync(session)
    if last is not None and last.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        return False
    return last is None or (now() - last.created_at).total_seconds() > SYNC_INTERVAL_SECONDS


def schedule_forever(sessions: sessionmaker[Session], stop: threading.Event, leader: Leader) -> None:
    while True:
        try:
            if leader.held():
                with sessions() as session:
                    if sync_due(session):
                        enqueue(session, JobKind.CATALOG_SYNC, sync_params(session), idempotency_key="catalog_sync")
                        session.commit()
        except Exception:
            log.exception("catalogue sync scheduling failed")
        if stop.wait(SCHEDULE_CHECK_SECONDS):
            return
