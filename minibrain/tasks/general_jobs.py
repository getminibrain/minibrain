from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.jobs.make_way import BACKGROUND_PRIORITY
from minibrain.jobs.queue import active_with_key, enqueue
from minibrain.jobs.specs import general_params
from minibrain.models.registry import base_hash, base_readiness
from minibrain.registry.compute import REMOVED
from minibrain.registry.models import Job, JobKind, Model, Node, Version, VersionKind, VersionStatus, now
from minibrain.settings import Settings
from minibrain.tasks.general_ability import graded, suite_digest
from minibrain.tasks.general_runs import active_general, base_result, current, prompt_versions_on

BASE_RUN = "base_run"


def base_key(session: Session, base_model: str) -> str:
    return f"general-base:{base_model}:{(base_hash(session, base_model) or '')[:16]}:{suite_digest()[:16]}"


def version_key(version: Version) -> str:
    return f"general:{version.id}:{suite_digest()[:16]}"


def cpu_only(session: Session) -> bool:
    found = session.scalars(select(Node.hardware).where(Node.state != REMOVED))
    reported = [hardware for hardware in found if hardware]
    return bool(reported) and all(str(hardware.get("accelerator") or "cpu") == "cpu" for hardware in reported)


def runnable(session: Session, version: Version) -> bool:
    return version.status == VersionStatus.READY and base_readiness(session, version.base_model) == "ready"


def share_base(session: Session, base_model: str, result: dict[str, Any]) -> None:
    for version in prompt_versions_on(session, base_model):
        if not current(version.general) and version.status != VersionStatus.DELETING:
            version.general = dict(result)


def base_running(session: Session, base_model: str) -> Job | None:
    return active_with_key(session, base_key(session, base_model))


def base_version(model: Model, base_model: str, hint: Version | None) -> Version | None:
    if hint is not None and hint.kind == VersionKind.PROMPT and hint.status == VersionStatus.READY:
        return hint
    found = [
        version
        for version in model.versions
        if version.kind == VersionKind.PROMPT
        and version.base_model == base_model
        and version.status == VersionStatus.READY
    ]
    return max(found, key=lambda version: version.number, default=None)


def ensure_base(
    session: Session, settings: Settings, model: Model, base_model: str, hint: Version | None = None
) -> Job | None:
    found = base_result(session, base_model)
    if found is not None:
        share_base(session, base_model, found)
        return None
    chosen = base_version(model, base_model, hint)
    if chosen is None or not runnable(session, chosen):
        return None
    params = general_params(session, settings, chosen) | {BASE_RUN: True}
    key = base_key(session, base_model)
    return enqueue(session, JobKind.GENERAL, params, model.id, chosen.id, key, priority=BACKGROUND_PRIORITY)


def queue_general(session: Session, settings: Settings, version: Version, asked: bool = False) -> Job | None:
    if not asked and cpu_only(session):
        return None
    if version.kind == VersionKind.PROMPT:
        return ensure_base(session, settings, version.model, version.base_model, version)
    ensure_base(session, settings, version.model, version.base_model)
    if current(version.general) or not runnable(session, version):
        return None
    running = active_general(session, version)
    if running is not None:
        return running
    params = general_params(session, settings, version)
    key = version_key(version)
    return enqueue(session, JobKind.GENERAL, params, version.model_id, version.id, key, priority=BACKGROUND_PRIORITY)


def apply_general(session: Session, job: Job) -> None:
    version = job.version
    result = job.result or {}
    base_model = str(job.params.get("base_model") or (version.base_model if version else ""))
    found = graded(result.get("answers") or {}) | {
        "base_model": base_model,
        "base_hash": base_hash(session, base_model),
        "device": result.get("device"),
        "job": job.id,
        "scored_at": now().isoformat(),
    }
    if version is not None and version.status != VersionStatus.DELETING:
        version.general = found
    if job.params.get(BASE_RUN) or (version is not None and version.kind == VersionKind.PROMPT):
        share_base(session, base_model, found)
