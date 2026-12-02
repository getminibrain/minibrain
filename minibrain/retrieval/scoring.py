from typing import Any

from sqlalchemy.orm import Session

from minibrain.data.golden import golden_splits, scorable_rows
from minibrain.models.registry import base_readiness
from minibrain.registry.files import store_for
from minibrain.registry.models import GoldenSet, Job, JobStatus, Model, ModelIndex, Version, VersionStatus
from minibrain.retrieval.index import waits_for_index
from minibrain.retrieval.manage import enqueue_sync, waiting_for
from minibrain.retrieval.search import EVERYTHING
from minibrain.retrieval.service import model_plan, sources_with
from minibrain.settings import Settings


def index_synced(session: Session, model: Model) -> bool:
    return not waits_for_index(session, model)


def answers_from_data(version: Version) -> bool:
    data = version.dataset_version
    return data is not None and bool(data.counts) and data.passages >= sum(data.counts.values())


def index_ready(session: Session, version: Version) -> bool:
    return answers_from_data(version) or index_synced(session, version.model)


def score_waiting_for_index(session: Session, model_id: int | None) -> list[Version]:
    model = session.get(Model, model_id) if model_id is not None else None
    if model is None or not index_synced(session, model):
        return []
    return [
        version
        for version in sorted(model.versions, key=lambda item: item.number)
        if version.status == VersionStatus.READY
        and version.metrics is None
        and scorable_rows(version)
        and base_readiness(session, version.base_model) == "ready"
    ]


def sync_failed(session: Session, job: Job) -> None:
    index = session.get(ModelIndex, job.model_id) if job.model_id is not None else None
    if index is not None and job.status != JobStatus.CANCELLED:
        index.sync_error = job.error


def syncs_after_download(session: Session, base_key: str) -> list[Job]:
    jobs: list[Job] = []
    for index in waiting_for(session, base_key):
        model = session.get(Model, index.model_id)
        if model is not None:
            jobs.append(enqueue_sync(session, model))
    return jobs


def eval_sources(
    session: Session, settings: Settings, version: Version, golden: GoldenSet | None
) -> dict[str, list[list[dict[str, Any]]]] | None:
    plan = model_plan(session, version.model)
    if plan is None:
        return None
    examples = golden_splits(session, store_for(settings), version, golden)
    if not examples:
        return None
    found: dict[str, list[list[dict[str, Any]]]] = {}
    for name, rows in examples.items():
        asked = [example.question for example in rows if not example.sources]
        retrieved = iter(sources_with(session, settings, plan, asked, EVERYTHING) if asked else [])
        found[name] = [[] if example.sources else [source.as_dict() for source in next(retrieved)] for example in rows]
    return found
