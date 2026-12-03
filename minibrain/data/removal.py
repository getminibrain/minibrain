from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.shared import release_upload
from minibrain.registry.models import Dataset, Model, ModelIndex, Source
from minibrain.registry.service import ConflictError
from minibrain.retrieval.documents import TABLE


def reads(index: ModelIndex, source: Source) -> bool:
    return any(item.get("kind") == TABLE and item.get("source_id") == source.id for item in index.sources)


def index_readers(session: Session, source: Source) -> list[Model]:
    found = [index.model for index in session.scalars(select(ModelIndex)) if reads(index, source)]
    return sorted(found, key=lambda model: model.name)


def source_in_use(session: Session, source: Source) -> str | None:
    if source.datasets:
        names = ", ".join(dataset.name for dataset in source.datasets)
        return f"{source.name} is used by {names}; delete those datasets first"
    readers = index_readers(session, source)
    if readers:
        names = ", ".join(model.name for model in readers)
        return f"{source.name} is read by the index of {names}; remove it from that index first"
    return None


def remove_source(session: Session, store: ArtifactStore, source: Source) -> str:
    refusal = source_in_use(session, source)
    if refusal is not None:
        raise ConflictError(refusal)
    artifact_id, filename, table_name = source.artifact_id, source.filename, source.table_name
    session.delete(source)
    release_upload(session, store, artifact_id, filename)
    return table_name


def remove_dataset(session: Session, dataset: Dataset) -> list[str]:
    released = sorted(model.slug for model in dataset.models)
    for model in list(dataset.models):
        model.dataset_id = None
    for dataset_version in dataset.versions:
        dataset_version.dataset = None
    session.delete(dataset)
    session.flush()
    return released
