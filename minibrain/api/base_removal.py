from sqlalchemy.orm import Session

from minibrain.api.schemas import BaseRemoval, RemovalIndex, RemovalModel
from minibrain.api.views import job_info
from minibrain.models.deployments import is_deployed
from minibrain.registry.models import BaseModel, Job, Model
from minibrain.retrieval.embedders import is_embedder
from minibrain.teardown import (
    are,
    base_jobs,
    dependent_jobs,
    dependents_of,
    embedder_indexes,
    embedder_jobs,
    uncancelled,
)
from minibrain.wording import listed, plural


def needed_by(session: Session, base: BaseModel, dependents: list[Model]) -> list[Job]:
    found = base_jobs(session, base) + dependent_jobs(session, dependents) + embedder_jobs(session, base)
    unique = {job.id: job for job in uncancelled(found)}
    return [unique[key] for key in sorted(unique)]


def refusal_of(base: BaseModel, deployed: bool, models: list[RemovalModel], jobs: list[Job]) -> str | None:
    reasons = []
    if deployed:
        reasons.append(f"{base.name} is deployed; undeploy it first")
    if models:
        names = [model.name for model in models]
        reasons.append(f"{listed(names)} {are(names)} built on it; delete them first")
    if jobs:
        them = "it" if len(jobs) == 1 else "them"
        needs = "needs" if len(jobs) == 1 else "need"
        reasons.append(f"{plural(len(jobs), 'job')} {needs} it; wait for {them} or cancel {them}")
    return "; ".join(reasons) or None


def removal_of(session: Session, base: BaseModel) -> BaseRemoval:
    dependents = dependents_of(session, base)
    models = [RemovalModel(key=model.slug, name=model.name, live=is_deployed(model)) for model in dependents]
    jobs = needed_by(session, base, dependents)
    deployed = is_deployed(base)
    indexes = []
    for index in embedder_indexes(session, base):
        owner = session.get(Model, index.model_id)
        if owner is not None:
            indexes.append(
                RemovalIndex(model=owner.slug, name=owner.name, documents=index.documents, chunks=index.chunks)
            )
    return BaseRemoval(
        key=base.id,
        name=base.name,
        size_bytes=base.size_bytes,
        embedding=is_embedder(base.repo),
        deployed=deployed,
        models=models,
        jobs=[job_info(job) for job in jobs],
        indexes=indexes,
        refusal=refusal_of(base, deployed, models, jobs),
    )
