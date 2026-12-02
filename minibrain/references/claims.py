from sqlalchemy.orm import Session

from minibrain.references.job import KEY_ENV
from minibrain.references.runs import sent
from minibrain.references.store import ReferenceProblem, resolve
from minibrain.registry.models import Job, ReferenceModel
from minibrain.settings import Settings

DELETED = "the reference model of this run was deleted; pick another and score again"
CHANGED = "{name} changed after this run was queued; score it again"


def claimed_reference(session: Session, job: Job) -> ReferenceModel:
    found = job.params.get("reference_model")
    reference = session.get(ReferenceModel, found) if isinstance(found, int) else None
    if reference is None:
        raise ReferenceProblem(DELETED)
    params = job.params
    queued = (params.get("provider"), params.get("base_url"), params.get("provider_model"), params.get("region"))
    if (reference.provider, reference.base_url, reference.model, reference.region) != queued:
        raise ReferenceProblem(CHANGED.format(name=reference.name))
    return reference


def claim_env(session: Session, settings: Settings, job: Job) -> dict[str, str]:
    reference = claimed_reference(session, job)
    endpoint = resolve(session, settings, reference)
    sent(session, job, reference)
    session.commit()
    return {KEY_ENV: endpoint.key}
