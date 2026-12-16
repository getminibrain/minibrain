from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import admin, builder, viewer
from minibrain.api.base_models import (
    context_for,
    deploy_base,
    detail_of,
    health_for,
    model_row,
    update_base,
    wake_teardowns,
)
from minibrain.api.base_removal import removal_of
from minibrain.api.deps import LocalNodeDep, QueueDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.jobs import canceller
from minibrain.api.key_reach import shown_models
from minibrain.api.model_rows import all_rows
from minibrain.api.models import deploy_custom, read_custom, update_custom
from minibrain.api.schemas import (
    BaseModelDetail,
    BaseRemoval,
    DeployRequest,
    FitInfo,
    GgufSuggestion,
    ModelDetail,
    ModelRow,
    ModelUpdate,
    Placement,
    PoolPlacement,
)
from minibrain.auth.identity import current_actor, current_role
from minibrain.auth.roles import LABELS, Role, allows
from minibrain.base_models import ExpertLayout
from minibrain.models.deployments import owner_key, pinned_pool, served_base
from minibrain.models.offload import experts_pool_fit
from minibrain.models.placement import RUNS, Asked, PoolOption, automatic, pool_options
from minibrain.registry.models import BaseModel, CatalogVariant, Model
from minibrain.registry.service import no_model
from minibrain.settings import Settings
from minibrain.tasks.rebase import Target, gguf_targets
from minibrain.teardown import delete_base, delete_custom

router = APIRouter(prefix="/api/models")

Kind = Literal["custom", "base"]
ListKind = Annotated[Kind | None, Query(description="Only custom or only base models.")]
AnyModelDetail = Annotated[ModelDetail | BaseModelDetail, Field(discriminator="kind")]
NAME_HELP = "Custom and base models share one namespace of API names, so a name finds either kind."
BASE_ADMIN = "Base models need the Admin role."


def find(session: Session, name: str) -> Model | BaseModel:
    custom = session.scalar(select(Model).where(Model.slug == name))
    if custom is not None:
        return custom
    base = session.get(BaseModel, name)
    if base is None:
        raise no_model(session, name)
    return base


def require_admin() -> None:
    if not allows(current_role(), Role.ADMIN):
        raise HTTPException(status_code=403, detail=f"This needs the {LABELS[Role.ADMIN]} role")


def detail_for(session: Session, settings: Settings, request: Request, model: Model | BaseModel) -> AnyModelDetail:
    if isinstance(model, Model):
        return read_custom(session, settings, model)
    return detail_of(session, settings, request, model)


@router.get(
    "",
    dependencies=[Depends(viewer)],
    summary="List models",
    description="Custom and base models as rows: availability, activity, deployment, versions and usage, "
    "most recently changed first.",
)
def list_models(
    request: Request, session: SessionDep, settings: SettingsDep, store: StoreDep, kind: ListKind = None
) -> list[ModelRow]:
    rows = all_rows(session, settings, store, health_for(request), context_for(session, settings, request))
    shown = shown_models(session)
    return [row for row in rows if (kind is None or row.kind == kind) and (shown is None or row.key in shown)]


@router.get("/{name}", dependencies=[Depends(viewer)], summary="Read a model", description=NAME_HELP)
def read_model(name: str, request: Request, session: SessionDep, settings: SettingsDep) -> AnyModelDetail:
    return detail_for(session, settings, request, find(session, name))


@router.patch(
    "/{name}",
    dependencies=[Depends(builder)],
    summary="Rename, describe or tag a model",
    description=f"{BASE_ADMIN} {NAME_HELP}",
)
def update_model(
    name: str, body: ModelUpdate, request: Request, session: SessionDep, settings: SettingsDep
) -> AnyModelDetail:
    model = find(session, name)
    if isinstance(model, Model):
        return update_custom(session, settings, model, body)
    require_admin()
    update_base(session, model, body)
    session.commit()
    return detail_of(session, settings, request, model)


@router.delete(
    "/{name}",
    status_code=202,
    dependencies=[Depends(builder)],
    summary="Delete a model",
    description=f"{BASE_ADMIN} Deleting runs in the background; the row shows its progress. With undeploy, a "
    "deployed model is stopped first; with cancel_jobs, its running jobs are cancelled; with cascade, a base "
    "model's custom models are deleted with it.",
)
def delete_model(
    name: str,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    queue: QueueDep,
    undeploy: bool = False,
    cancel_jobs: bool = False,
    cascade: bool = False,
) -> ModelRow:
    model = find(session, name)
    cancel = canceller(session, queue, cancel_jobs)
    if isinstance(model, Model):
        delete_custom(session, model, current_actor(), undeploy=undeploy, cancel=cancel)
    else:
        require_admin()
        delete_base(session, model, current_actor(), cascade=cascade, undeploy=undeploy, cancel=cancel)
    session.commit()
    wake_teardowns(request)
    return model_row(request, session, settings, store, "custom" if isinstance(model, Model) else "base", name)


@router.get(
    "/{name}/removal",
    dependencies=[Depends(admin)],
    summary="What removing a base model's download would affect",
    description="The custom models, deployments and jobs that need the base, which refuse removal, and the model "
    "indexes that search with it when it is an embedding model. Remove it with DELETE /api/models/{name}.",
)
def base_removal(name: str, session: SessionDep) -> BaseRemoval:
    base = session.get(BaseModel, name)
    if base is None:
        raise no_model(session, name)
    return removal_of(session, base)


@router.post(
    "/{name}/deploy",
    dependencies=[Depends(builder)],
    summary="Deploy or undeploy a model",
    description="Deploying serves the model on /v1 under its API name from a compute pool: the one given, or auto "
    "for the pool where it fits, this machine first. Deploying a deployed model with another pool moves it there. "
    "A pool where it does not fit answers 422. Undeploying answers 202 while it stops.",
)
def deploy_model(
    name: str,
    body: DeployRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    node: LocalNodeDep,
) -> AnyModelDetail:
    model = find(session, name)
    asked = Asked(body.pool, body.replicas, settings.local_serving)
    if isinstance(model, Model):
        stopping = deploy_custom(session, model, body.deployed, node, asked)
    else:
        stopping = deploy_base(session, settings, model, body.deployed, node, asked)
    if stopping:
        response.status_code = 202
    session.commit()
    if not body.deployed:
        wake_teardowns(request)
    return detail_for(session, settings, request, model)


@router.get(
    "/{name}/placement",
    dependencies=[Depends(viewer)],
    summary="Where a model can run",
    description="Each compute pool with how the model fits there, and the pool auto would pick. "
    "base asks how it fits on another base, such as the base of a rebuilt version about to go live. " + NAME_HELP,
)
def placement(
    name: str, session: SessionDep, settings: SettingsDep, node: LocalNodeDep, base: str | None = None
) -> Placement:
    model = find(session, name)
    deployment = model.deployment
    key = base or served_base(model)
    options = pool_options(session, node, key, owner_key(model), settings.local_serving)
    chosen = automatic(options)
    ggufs = gguf_targets(session, key)
    return Placement(
        pool=deployment.pool if deployment is not None else None,
        moving_from=deployment.moving_from if deployment is not None else None,
        automatic=chosen.name if chosen is not None else None,
        pinned=pinned_pool(session, model) is not None,
        pools=[
            PoolPlacement(
                name=option.name,
                label=option.label,
                description=option.description,
                fit=FitInfo(**option.fit),
                machines=option.machines,
                free_bytes=option.free_bytes,
                room=option.room,
                refused=option.refused,
                gguf_variant=gguf_suggestion(ggufs, option),
            )
            for option in options
        ],
    )


def fit_in(variant: CatalogVariant, option: PoolOption) -> dict[str, Any]:
    layout = ExpertLayout.of(variant.files)
    return experts_pool_fit(variant.weights_bytes, variant.requires, option.hardware, layout)


def gguf_suggestion(ggufs: list[tuple[Target, CatalogVariant]], option: PoolOption) -> GgufSuggestion | None:
    too_large = option.machines > 0 and option.fit["level"] == "insufficient"
    if not ggufs or not (option.cpu_only or too_large):
        return None
    fits = [(target, fit_in(variant, option)) for target, variant in ggufs]
    running = [(target, fit) for target, fit in fits if fit["level"] in RUNS]
    found = running[0] if running else fits[0] if option.cpu_only else None
    if found is None:
        return None
    target, fit = found
    return GgufSuggestion(
        key=target.key,
        name=target.name,
        catalog_id=target.catalog_id,
        installed=target.installed,
        llama_cpp=option.llama_cpp,
        reason="cpu" if option.cpu_only else "too_large",
        experts_in_ram=bool(fit.get("experts_in_ram")),
    )
