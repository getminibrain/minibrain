from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.shared import release_upload
from minibrain.registry.models import Dataset, Source
from minibrain.registry.service import ConflictError


def source_in_use(source: Source) -> str | None:
    if not source.datasets:
        return None
    names = ", ".join(dataset.name for dataset in source.datasets)
    return f"{source.name} is used by {names}; delete those datasets first"


def remove_source(session: Session, store: ArtifactStore, source: Source) -> str:
    refusal = source_in_use(source)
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
