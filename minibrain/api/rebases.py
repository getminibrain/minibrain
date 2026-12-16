from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import builder, viewer
from minibrain.api.deps import LocalNodeDep, QueueDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.jobs import cancel
from minibrain.api.rebase_runs import chosen_models, method_text, plan_model, start, target_of
from minibrain.api.rebase_schemas import (
    RebaseCancel,
    RebaseCounts,
    RebaseDetail,
    RebaseInfo,
    RebaseModelInfo,
    RebasePlan,
    RebasePlanModel,
    RebaseSide,
    RebaseStart,
)
from minibrain.api.schemas import DecisionInfo
from minibrain.api.sorting import FILTER_VALUES
from minibrain.api.views import cost_info
from minibrain.auth.identity import current_actor
from minibrain.ml.methods import label_of
from minibrain.models.registry import base_readiness
from minibrain.registry.models import AuditEvent, Model, Rebase, RebaseModel, TeardownKind, Version, VersionStatus
from minibrain.registry.prices import DevicePrices, load_prices
from minibrain.registry.service import ConflictError, NotFoundError
from minibrain.tasks.rebase import base_name
from minibrain.tasks.rebasing import (
    RUNNING_STATES,
    Progress,
    active_jobs,
    is_live,
    progress_of,
)
from minibrain.tasks.service import decision, held_out_score, version_metric

router = APIRouter(prefix="/api/rebases")

LISTED = 100
FAILED_STATES = ("failed", "cancelled")


def get_rebase(session: Session, rebase_id: int) -> Rebase:
    found = session.get(Rebase, rebase_id)
    if found is None:
        raise NotFoundError(f"No rebase {rebase_id}")
    return found


def side_of(session: Session, model: Model, version: Version | None, prices: DevicePrices) -> RebaseSide | None:
    if version is None:
        return None
    metrics = version.metrics or {}
    latency = metrics.get("latency") or {}
    return RebaseSide(
        number=version.number,
        kind=version.kind,
        method_label=label_of(version.method) if version.trained else None,
        base_model=version.base_model,
        base_name=base_name(session, version.base_model),
        status=version.status,
        score=held_out_score(version),
        metric=version_metric(version),
        latency_p50_ms=latency.get("p50_ms"),
        latency_p95_ms=latency.get("p95_ms"),
        cost=cost_info(metrics, prices),
        live=is_live(model, version),
    )


def source_version(item: RebaseModel) -> Version | None:
    model = item.model
    if model is None or item.source_number is None:
        return None
    return next((version for version in model.versions if version.number == item.source_number), None)


def promote_refusal(session: Session, item: RebaseModel, found: Progress) -> str | None:
    model, version = item.model, item.version
    if found.state not in ("passes", "below_rule") or model is None or version is None:
        return None
    teardown = model.teardown
    if teardown is not None and teardown.kind != TeardownKind.UNDEPLOY:
        return f"{model.name} is being deleted."
    if base_readiness(session, version.base_model) != "ready":
        return f"{base_name(session, version.base_model)} is no longer on this install."
    if found.state == "below_rule" and version.live_at is None:
        return f"Doesn't meet the deploy rule: {found.reason}"
    return None


def delta_of(source: RebaseSide | None, version: RebaseSide | None) -> float | None:
    if source is None or version is None or source.score is None or version.score is None:
        return None
    return version.score - source.score


def item_info(session: Session, item: RebaseModel, prices: DevicePrices) -> RebaseModelInfo:
    found = progress_of(session, item)
    model, version = item.model, item.version
    source = side_of(session, model, source_version(item), prices) if model is not None else None
    made = side_of(session, model, version, prices) if model is not None else None
    ready = model is not None and version is not None and version.status == VersionStatus.READY
    job = found.job
    running = job is not None and found.state in RUNNING_STATES
    return RebaseModelInfo(
        model=model.slug if model is not None else item.model_slug,
        model_name=model.name if model is not None else item.model_name,
        model_deleted=model is None,
        from_base=item.from_base,
        from_base_name=base_name(session, item.from_base),
        state=found.state,
        reason=found.reason,
        progress=job.progress if running and job is not None else None,
        job_id=job.id if job is not None else None,
        job_kind=job.kind if job is not None else None,
        source=source,
        version=made,
        delta=delta_of(source, made),
        promotion=DecisionInfo.model_validate(decision(model, version).as_dict())
        if ready and model is not None and version is not None
        else None,
        promote_refusal=promote_refusal(session, item, found),
        promoted_at=item.promoted_at,
        promoted_by=item.promoted_by,
    )


def counts_of(items: list[RebaseModelInfo]) -> RebaseCounts:
    states = [item.state for item in items]
    return RebaseCounts(
        models=len(states),
        rebuilding=sum(1 for state in states if state in RUNNING_STATES),
        passes=states.count("passes"),
        live=states.count("live"),
        failed=sum(1 for state in states if state in FAILED_STATES),
        skipped=states.count("skipped"),
    )


def rebase_detail(session: Session, rebase: Rebase) -> RebaseDetail:
    prices = load_prices(session)
    items = [item_info(session, item, prices) for item in rebase.models]
    return RebaseDetail(
        id=rebase.id,
        base_model=rebase.base_model,
        base_name=rebase.base_name,
        created_by=rebase.created_by,
        created_at=rebase.created_at,
        counts=counts_of(items),
        models=items,
    )


def rebase_info(detail: RebaseDetail) -> RebaseInfo:
    return RebaseInfo.model_validate(detail.model_dump(exclude={"models"}))


@router.get(
    "",
    dependencies=[Depends(viewer)],
    summary="List rebases",
    description="Newest first, each with how many of its models are rebuilding, pass the deploy rule or are live.",
)
def list_rebases(session: SessionDep, base: str | None = None) -> list[RebaseInfo]:
    query = select(Rebase).order_by(Rebase.id.desc()).limit(LISTED)
    if base is not None:
        query = query.where(Rebase.base_model == base)
    return [rebase_info(rebase_detail(session, rebase)) for rebase in session.scalars(query)]


@router.get(
    "/plan",
    dependencies=[Depends(builder)],
    summary="Preview a rebase",
    description=(
        "What a rebase onto the base would do for each custom model: the version it rebuilds and how, "
        "or why the model would be skipped. Nothing is started."
    ),
)
def plan_rebase(
    base: str,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    node: LocalNodeDep,
    model: Annotated[list[str] | None, Query(max_length=FILTER_VALUES)] = None,
) -> RebasePlan:
    target = target_of(session, settings, node, base)
    found: list[RebasePlanModel] = []
    for chosen in chosen_models(session, model):
        planned = plan_model(session, settings, store, node, chosen, target)
        source = planned.source
        from_base = source.base_model if source is not None else chosen.base_model
        found.append(
            RebasePlanModel(
                model=chosen.slug,
                model_name=chosen.name,
                from_base=from_base,
                from_base_name=base_name(session, from_base),
                source=source.number if source is not None else None,
                source_live=source is not None and is_live(chosen, source),
                kind=str(planned.kind) if planned.kind is not None and planned.skip is None else None,
                method_label=method_text(planned) if planned.skip is None else None,
                skip=planned.skip,
            )
        )
    return RebasePlan(base_model=target.key, base_name=target.name, models=found)


@router.post(
    "",
    status_code=201,
    dependencies=[Depends(builder)],
    summary="Rebuild custom models on a new base",
    description=(
        "Rebuilds each model's live version (else its newest ready one) on the base with the same data and "
        "settings, as one training or scoring job per model, and scores it on the same held-out rows. Models "
        "that can't be rebuilt there are skipped with the reason. Nothing goes live until a version is promoted."
    ),
)
def start_rebase(
    body: RebaseStart, session: SessionDep, settings: SettingsDep, store: StoreDep, node: LocalNodeDep
) -> RebaseDetail:
    rebase = start(session, settings, store, node, body.base_model, body.models, current_actor())
    session.commit()
    return rebase_detail(session, rebase)


@router.get("/{rebase_id}", dependencies=[Depends(viewer)], summary="Read a rebase")
def read_rebase(rebase_id: int, session: SessionDep) -> RebaseDetail:
    return rebase_detail(session, get_rebase(session, rebase_id))


def wanted_items(rebase: Rebase, names: list[str] | None) -> list[RebaseModel]:
    if names is None:
        return list(rebase.models)
    known = {item.model_slug: item for item in rebase.models}
    missing = [name for name in names if name not in known]
    if missing:
        raise NotFoundError(f"Rebase #{rebase.id} has no model {missing[0]}")
    return [known[name] for name in dict.fromkeys(names)]


@router.post(
    "/{rebase_id}/cancel",
    dependencies=[Depends(builder)],
    summary="Cancel a rebase's rebuilds",
    description="Cancels the running and queued jobs of the models named, or of every model in the rebase.",
)
def cancel_rebase(
    rebase_id: int, session: SessionDep, queue: QueueDep, body: RebaseCancel | None = None
) -> RebaseDetail:
    rebase = get_rebase(session, rebase_id)
    stopped: dict[str, list[int]] = {}
    for item in wanted_items(rebase, body.models if body is not None else None):
        version = item.version
        if version is None:
            continue
        for job in active_jobs(session, version):
            cancel(session, queue, job, reason="rebase", rebase=rebase.id)
            stopped.setdefault(item.model_slug, []).append(job.id)
    if not stopped:
        raise ConflictError(f"Nothing is running in rebase #{rebase.id}")
    facts = {
        "name": f"Rebase #{rebase.id}",
        "base": rebase.base_model,
        "models": sorted(stopped),
        "jobs": [job for jobs in stopped.values() for job in jobs],
    }
    session.add(AuditEvent(actor=current_actor(), action="rebase.cancel", target=f"rebase:{rebase.id}", detail=facts))
    session.commit()
    return rebase_detail(session, rebase)
