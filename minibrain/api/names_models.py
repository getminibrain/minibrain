from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import admin
from minibrain.api.deps import SessionDep, SettingsDep
from minibrain.api.schemas import NamesChoiceInfo, NamesJobInfo, NamesModelDownload, NamesStatus
from minibrain.auth.identity import current_actor
from minibrain.data.names_models import (
    NamesChoice,
    choice_folder,
    chosen_by_environment,
    downloaded,
    names_choice,
    names_choices,
    names_folder,
    names_model,
    names_off,
    staging_folder,
)
from minibrain.jobs.queue import enqueue
from minibrain.models import hub
from minibrain.outbound import network_rule
from minibrain.policy import PolicyError
from minibrain.policy import load as load_policy
from minibrain.registry.models import ACTIVE_JOB_STATUSES, AuditEvent, Job, JobKind, JobStatus
from minibrain.registry.service import ConflictError, NotFoundError
from minibrain.settings import Settings

router = APIRouter(prefix="/api")

OFFLINE = (
    "MINIBRAIN_OFFLINE=1 turns downloads off: copy the model's folder from a connected install into {folder} instead"
)
DOWNLOAD_HELP = (
    "Downloads a spaCy English pipeline from Hugging Face into the pii folder of the coordinator's home, as a job, "
    "for Presidio to find names and places with. en_core_web_lg is used when both are there. Refused offline and "
    "under a network policy that does not allow Hugging Face."
)


def newest_job(session: Session) -> Job | None:
    query = select(Job).where(Job.kind == JobKind.NAMES_MODEL).order_by(Job.id.desc()).limit(1)
    return session.scalar(query)


def job_info(job: Job | None, settings: Settings) -> NamesJobInfo | None:
    if job is None or job.status == JobStatus.SUCCEEDED:
        return None
    model = str(job.params.get("name") or "")
    if job.status == JobStatus.CANCELLED or (job.status == JobStatus.FAILED and downloaded(settings.home, model)):
        return None
    return NamesJobInfo(id=job.id, model=model, status=job.status, progress=job.progress, error=job.error)


def names_status(session: Session, settings: Settings) -> NamesStatus:
    found = names_model(settings.home)
    choices = [
        NamesChoiceInfo(
            name=choice.name,
            version=choice.version,
            size_bytes=choice.size_bytes,
            recommended=choice.recommended,
            downloaded=downloaded(settings.home, choice.name),
        )
        for choice in names_choices().values()
    ]
    return NamesStatus(
        model=found.name if found else None,
        version=found.version if found else None,
        path=str(found.path) if found else None,
        source=found.source if found else None,
        off=names_off(),
        environment=chosen_by_environment(),
        folder=str(names_folder(settings.home)),
        offline=hub.offline(),
        choices=choices,
        job=job_info(newest_job(session), settings),
    )


def download_params(session: Session, settings: Settings, choice: NamesChoice) -> dict[str, Any]:
    return {
        "network": network_rule(load_policy(session)),
        "name": choice.name,
        "repo": choice.repo,
        "revision": choice.revision,
        "version": choice.version,
        "files": list(choice.files),
        "out": str(choice_folder(settings.home, choice.name)),
        "staging": str(staging_folder(settings.home, choice.name)),
    }


def start_names_download(session: Session, settings: Settings, name: str) -> Job:
    choice = names_choice(name)
    if choice is None:
        raise NotFoundError(f"no names model called {name}")
    if hub.offline():
        raise ConflictError(OFFLINE.format(folder=names_folder(settings.home)))
    try:
        load_policy(session).outbound(hub.endpoint())
    except PolicyError as error:
        raise ConflictError(f"{error}; copy the model's folder into {names_folder(settings.home)} instead") from error
    active = select(Job).where(Job.kind == JobKind.NAMES_MODEL, Job.status.in_(ACTIVE_JOB_STATUSES))
    running = session.scalar(active.limit(1))
    if running is not None:
        raise ConflictError(f"{running.params.get('name')} is already downloading")
    job = enqueue(
        session, JobKind.NAMES_MODEL, download_params(session, settings, choice), idempotency_key=f"names:{name}"
    )
    facts = {"model": name, "repo": choice.repo, "revision": choice.revision, "job": job.id}
    session.add(AuditEvent(actor=current_actor(), action="names_model.download", target=name, detail=facts))
    return job


@router.post(
    "/settings/data/names-model",
    status_code=202,
    dependencies=[Depends(admin)],
    summary="Download a names model",
    description=DOWNLOAD_HELP,
)
def download_names_model(body: NamesModelDownload, session: SessionDep, settings: SettingsDep) -> NamesStatus:
    start_names_download(session, settings, body.model)
    session.commit()
    return names_status(session, settings)
