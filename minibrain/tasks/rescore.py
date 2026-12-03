import hashlib
import json
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.golden import scorable_rows, snapshot
from minibrain.jobs.queue import enqueue
from minibrain.jobs.specs import eval_params, scoring_params
from minibrain.models.registry import base_readiness
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    DatasetVersion,
    GoldenSet,
    Job,
    JobKind,
    Model,
    Version,
    VersionKind,
    VersionStatus,
)
from minibrain.registry.service import ConflictError, latest_dataset_version
from minibrain.retrieval.scoring import index_ready
from minibrain.settings import Settings
from minibrain.tasks.service import model_graders, told, version_contract

RESCORE = "rescore"
GOLDEN_SET = "golden_set_id"
PENDING = (VersionStatus.TRAINING, VersionStatus.EVALUATING)


def graders_for(session: Session, model: Model, version: Version) -> list[dict[str, Any]] | None:
    try:
        configs = model_graders(session, model, version_contract(version))
    except ConflictError:
        return None
    return [told(config, version.instructions or "") for config in configs]


def scorable(session: Session, version: Version) -> bool:
    return (
        version.status == VersionStatus.READY
        and version.metrics is not None
        and scorable_rows(version)
        and base_readiness(session, version.base_model) == "ready"
        and index_ready(session, version)
    )


def rescore_key(version: Version, graders: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256(json.dumps(graders, sort_keys=True).encode(), usedforsecurity=False).hexdigest()
    return f"rescore:{version.id}:{digest[:16]}"


def stale_rescores(session: Session, version: Version, key: str) -> list[Job]:
    active = select(Job).where(
        Job.version_id == version.id,
        Job.kind.in_([JobKind.EVAL, JobKind.JUDGE, JobKind.SQL]),
        Job.status.in_(ACTIVE_JOB_STATUSES),
        Job.cancel_requested.is_(False),
    )
    return [job for job in session.scalars(active) if RESCORE in job.params and job.idempotency_key != key]


def rescore(session: Session, settings: Settings, model: Model, cancel: Callable[[Job], None]) -> list[Job]:
    jobs: list[Job] = []
    for version in sorted(model.versions, key=lambda item: item.number):
        graders = graders_for(session, model, version)
        if graders is None:
            continue
        if version.status in PENDING:
            version.graders = graders
            continue
        if not scorable(session, version):
            continue
        key = rescore_key(version, graders)
        for stale in stale_rescores(session, version, key):
            cancel(stale)
        params = eval_params(session, settings, version) | {RESCORE: graders}
        jobs.append(enqueue(session, JobKind.EVAL, params, model.id, version.id, key))
    return jobs


def golden_rescore_key(version: Version, golden: GoldenSet | None) -> str:
    return f"golden:{version.id}:{golden.id if golden is not None else 0}"


def stale_golden_rescores(session: Session, version: Version, key: str) -> list[Job]:
    return [job for job in stale_rescores(session, version, key) if GOLDEN_SET in job.params]


def golden_scorable(session: Session, version: Version, golden: GoldenSet | None) -> bool:
    data = version.dataset_version
    has_rows = golden is not None or (data is not None and bool(data.counts))
    return (
        version.status == VersionStatus.READY
        and has_rows
        and version.golden_set_id != (golden.id if golden is not None else None)
        and base_readiness(session, version.base_model) == "ready"
        and index_ready(session, version)
    )


def rescore_golden(
    session: Session, settings: Settings, golden: GoldenSet | None, model: Model, cancel: Callable[[Job], None]
) -> list[Job]:
    jobs: list[Job] = []
    for version in sorted(model.versions, key=lambda item: item.number):
        if not golden_scorable(session, version, golden):
            continue
        key = golden_rescore_key(version, golden)
        for stale in stale_golden_rescores(session, version, key):
            cancel(stale)
        params = scoring_params(session, settings, version, golden) | {
            GOLDEN_SET: golden.id if golden is not None else None,
            RESCORE: list(version.graders),
        }
        jobs.append(enqueue(session, JobKind.EVAL, params, model.id, version.id, key))
    return jobs


def counted(data: DatasetVersion | None) -> bool:
    return data is not None and bool(data.counts)


def unscored_baseline(model: Model) -> Version | None:
    found = next((version for version in model.versions if version.number == 0), None)
    if found is None or found.kind != VersionKind.PROMPT or found.status != VersionStatus.READY:
        return None
    return found if found.metrics is None else None


def score_baseline(session: Session, settings: Settings, store: ArtifactStore, model: Model) -> Job | None:
    version = unscored_baseline(model)
    if version is None:
        return None
    data = latest_dataset_version(model)
    if counted(data) and not counted(version.dataset_version):
        version.dataset_version = data
    version.golden_set = snapshot(session, settings, store, model)
    ready = base_readiness(session, version.base_model) == "ready" and index_ready(session, version)
    if not scorable_rows(version) or not ready:
        return None
    version.status = VersionStatus.EVALUATING
    session.flush()
    params = eval_params(session, settings, version)
    return enqueue(session, JobKind.EVAL, params, model.id, version.id, f"eval:{version.id}")
