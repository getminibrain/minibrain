from dataclasses import dataclass, replace
from enum import StrEnum
from functools import partial
from typing import Any

import anyio
from fastapi import HTTPException, Request
from fastapi.routing import APIRoute
from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.orm import Session

from minibrain.auth.key_access import CURRENT_KEY, KeyUse, current_key
from minibrain.gateway.config import Grant, owner_of
from minibrain.gateway.grounding import key_access
from minibrain.registry.models import BaseModel, IndexDocument, Job, Model

API_PREFIX = "/api/"
NOT_FOR_KEYS = (
    "An API key reaches only the /api routes MCP tools, minibrain run and file uploads use, within the key's own "
    "models and documents: it cannot manage API keys, accounts or sign-ins, or reach the rest of /api. Sign in to do "
    "that."
)
ALL_MODELS_NEEDED = "{action} needs an API key for all models; a Builder or Admin creates one under API keys."
ALL_MODELS_ACTIONS: dict[tuple[str, str], str] = {
    ("GET", "/api/datasets"): "Listing datasets",
    ("POST", "/api/sources"): "Uploading a data file",
    ("POST", "/api/models"): "Creating a model",
    ("PUT", "/api/models/{name}/file"): "Applying a model file",
}


def all_models_needed(method: str, template: str) -> str:
    return ALL_MODELS_NEEDED.format(action=ALL_MODELS_ACTIONS[(method, template)])


class Reach(StrEnum):
    OPEN = "open"
    NARROWED = "narrowed"
    MODEL = "model"
    ROWS = "rows"
    JOB = "job"
    ALL_MODELS = "all_models"


KEY_ROUTES: dict[tuple[str, str], Reach] = {
    ("GET", "/api/auth/session"): Reach.OPEN,
    ("GET", "/api/models"): Reach.NARROWED,
    ("GET", "/api/jobs"): Reach.NARROWED,
    ("POST", "/api/playground/chat/completions"): Reach.NARROWED,
    ("GET", "/api/models/{name}"): Reach.MODEL,
    ("POST", "/api/models/{name}/deploy"): Reach.MODEL,
    ("GET", "/api/models/{name}/versions"): Reach.MODEL,
    ("POST", "/api/models/{name}/versions"): Reach.MODEL,
    ("POST", "/api/models/{name}/versions/{number}/promote"): Reach.MODEL,
    ("GET", "/api/models/{name}/versions/{number}/card.md"): Reach.MODEL,
    ("POST", "/api/models/{name}/rescore"): Reach.MODEL,
    ("POST", "/api/models/{name}/run"): Reach.MODEL,
    ("GET", "/api/models/{name}/model.yaml"): Reach.MODEL,
    ("GET", "/api/models/{name}/versions/{number}/answers"): Reach.ROWS,
    ("GET", "/api/jobs/{job_id}"): Reach.JOB,
    ("POST", "/api/jobs/{job_id}/pause"): Reach.JOB,
    ("POST", "/api/jobs/{job_id}/resume"): Reach.JOB,
    ("GET", "/api/datasets"): Reach.ALL_MODELS,
    ("POST", "/api/sources"): Reach.ALL_MODELS,
    ("POST", "/api/models"): Reach.ALL_MODELS,
    ("PUT", "/api/models/{name}/file"): Reach.ALL_MODELS,
}


def not_covered(name: str) -> str:
    return f"This API key does not cover {name}"


def rows_hidden(name: str) -> str:
    return (
        f"This API key cannot read every document in the index of {name}, so it cannot see the rows {name} was "
        "scored on"
    )


@dataclass(frozen=True)
class Reached:
    key: KeyUse
    refused: tuple[int, str] | None = None


def reads_index(session: Session, key: KeyUse, model_id: int) -> bool:
    access = key_access(key.grant)
    if access.everything:
        return True
    groups = session.scalars(select(IndexDocument.access_groups).where(IndexDocument.model_id == model_id))
    return all(access.allows(found or []) for found in groups)


def model_reach(session: Session, key: KeyUse, name: str, rows: bool) -> Reached:
    custom = session.scalar(select(Model).where(Model.slug == name))
    if custom is None and session.get(BaseModel, name) is None:
        return Reached(key)
    owner = owner_of(custom.id, None) if custom is not None else owner_of(None, name)
    if not key.grant.owns(owner):
        return Reached(key, (403, not_covered(name)))
    reads = custom is None or reads_index(session, key, custom.id)
    if rows and not reads:
        return Reached(key, (403, rows_hidden(name)))
    return Reached(replace(key, reads_rows=reads))


def job_owner(job: Job) -> str | None:
    if job.model_id is not None:
        return owner_of(job.model_id, None)
    if job.model_slug is None and job.base_model_id is not None:
        return owner_of(None, job.base_model_id)
    return None


def job_reach(session: Session, key: KeyUse, job_id: str) -> Reached:
    job = session.get(Job, int(job_id)) if job_id.isdigit() else None
    if job is None:
        return Reached(key)
    owner = job_owner(job)
    if not key.grant.all_models and (owner is None or not key.grant.owns(owner)):
        return Reached(key, (404, f"No job {job.id}"))
    reads = job.model_id is None or reads_index(session, key, job.model_id)
    return Reached(replace(key, reads_rows=reads))


def key_reach(session: Session, key: KeyUse, method: str, template: str, params: dict[str, Any]) -> Reached:
    verb = "GET" if method == "HEAD" else method
    reach = KEY_ROUTES.get((verb, template))
    if reach is None:
        return Reached(key, (403, NOT_FOR_KEYS))
    if reach is Reach.ALL_MODELS and not key.grant.all_models:
        return Reached(key, (403, all_models_needed(verb, template)))
    if reach in (Reach.MODEL, Reach.ROWS):
        return model_reach(session, key, str(params["name"]), reach is Reach.ROWS)
    if reach is Reach.JOB:
        return job_reach(session, key, str(params["job_id"]))
    return Reached(key)


def reach_of(state: Any, key: KeyUse, method: str, template: str, params: dict[str, Any]) -> Reached:
    with state.sessions() as session:
        return key_reach(session, key, method, template, params)


async def within_key_scope(request: Request) -> None:
    found = getattr(request.state, "identity", None)
    key = getattr(found, "key", None)
    if not isinstance(key, KeyUse) or not request.scope["path"].startswith(API_PREFIX):
        return
    route = request.scope.get("route")
    template = route.path if isinstance(route, APIRoute) else ""
    call = partial(reach_of, request.app.state, key, request.method, template, dict(request.path_params))
    reached = await anyio.to_thread.run_sync(call)
    if reached.refused is not None:
        raise HTTPException(status_code=reached.refused[0], detail=reached.refused[1])
    CURRENT_KEY.set(reached.key)


@dataclass(frozen=True)
class Covered:
    models: dict[int, str]
    bases: list[str]


def covered(session: Session, grant: Grant) -> Covered:
    rows = session.execute(select(Model.id, Model.slug))
    models = {model_id: slug for model_id, slug in rows if grant.owns(owner_of(model_id, None))}
    bases = [base for base in session.scalars(select(BaseModel.id)) if grant.owns(owner_of(None, base))]
    return Covered(models, bases)


def shown_models(session: Session) -> frozenset[str] | None:
    key = current_key()
    if key is None or key.grant.all_models:
        return None
    found = covered(session, key.grant)
    return frozenset([*found.models.values(), *found.bases])


def covered_jobs(session: Session) -> list[ColumnElement[bool]]:
    key = current_key()
    if key is None or key.grant.all_models:
        return []
    found = covered(session, key.grant)
    on_base = and_(Job.model_id.is_(None), Job.model_slug.is_(None), Job.base_model_id.in_(found.bases))
    return [or_(Job.model_id.in_(list(found.models)), on_base)]
