import secrets
from collections.abc import Sequence
from typing import Any, BinaryIO

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore, Packing, plain_name
from minibrain.connections.store import get_connection, resolve
from minibrain.data.folders import check_folder
from minibrain.data.remote import parse_s3
from minibrain.data.shared import source_columns
from minibrain.data.sources import SourceError
from minibrain.jobs.queue import enqueue
from minibrain.registry.files import register
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    Artifact,
    BaseModel,
    BaseModelStatus,
    IndexChunk,
    IndexDocument,
    Job,
    JobKind,
    Model,
    ModelIndex,
    Retrieval,
    Source,
    now,
)
from minibrain.registry.service import NotFoundError
from minibrain.retrieval.chunks import is_document, is_packed
from minibrain.retrieval.documents import BUCKET, FILES, FOLDER, TABLE, clean_groups
from minibrain.retrieval.embedders import DEFAULT_EMBEDDER, is_embedder
from minibrain.retrieval.extract import size_problem
from minibrain.retrieval.former_groups import keep_groups
from minibrain.retrieval.index import IndexProblem, index_of
from minibrain.settings import Settings

DOCUMENT_KIND = "document"
MAX_TOP_K = 20
MAX_CONTEXT_TOKENS = 32_000
MAX_FILE_BYTES = 5_000_000
SOURCES_MAX = 20


def installed_embedders(session: Session) -> list[BaseModel]:
    found = session.scalars(select(BaseModel).where(BaseModel.status == BaseModelStatus.AVAILABLE))
    return [base for base in found if is_embedder(base.repo)]


def default_embedder(session: Session) -> str:
    installed = installed_embedders(session)
    if any(base.id == DEFAULT_EMBEDDER for base in installed) or not installed:
        return DEFAULT_EMBEDDER
    return installed[0].id


def ensure_index(session: Session, model: Model, retrieval: str = Retrieval.ON) -> ModelIndex:
    found = index_of(session, model)
    if found is not None:
        return found
    found = ModelIndex(model_id=model.id, retrieval=retrieval, embedder=default_embedder(session), sources=[])
    session.add(found)
    session.flush()
    return found


def require_index(session: Session, model: Model) -> ModelIndex:
    found = index_of(session, model)
    if found is None:
        raise NotFoundError(f"{model.name} has no index; turn retrieval on first")
    return found


def check_embedder(session: Session, key: str) -> str:
    base = session.get(BaseModel, key)
    if base is not None and not is_embedder(base.repo):
        raise IndexProblem(f"{base.name} is not an embedding model; pick one with Embedding in the catalogue")
    if base is None and key != DEFAULT_EMBEDDER:
        raise IndexProblem(f"{key} is not an embedding model on this install")
    return key


def configure(
    session: Session,
    model: Model,
    retrieval: str | None,
    top_k: int | None,
    context_tokens: int | None,
    embedder: str | None,
) -> tuple[ModelIndex, dict[str, Any]]:
    index = ensure_index(session, model, retrieval or Retrieval.ON)
    before = {
        "retrieval": index.retrieval,
        "top_k": index.top_k,
        "context_tokens": index.context_tokens,
        "embedder": index.embedder,
    }
    if retrieval is not None:
        index.retrieval = retrieval
    if top_k is not None:
        index.top_k = top_k
    if context_tokens is not None:
        index.context_tokens = context_tokens
    if embedder is not None and embedder != index.embedder:
        index.embedder = check_embedder(session, embedder)
        index.updated_at = now()
    return index, before


def new_source_id() -> str:
    return secrets.token_hex(4)


def checked_folder(session: Session, path: str) -> dict[str, Any]:
    try:
        return {"kind": FOLDER, "path": str(check_folder(session, path))}
    except SourceError as error:
        raise IndexProblem(str(error)) from error


def checked_bucket(session: Session, settings: Settings, connection_id: int, path: str) -> dict[str, Any]:
    connection = resolve(session, settings, get_connection(session, connection_id))
    if connection.config.kind != "s3":
        raise IndexProblem(f"{connection.name} is not an S3 connection")
    try:
        parse_s3(path, connection)
    except SourceError as error:
        raise IndexProblem(str(error)) from error
    return {"kind": BUCKET, "connection_id": connection.id, "path": path.strip()}


def checked_table(
    session: Session,
    settings: Settings,
    store: ArtifactStore,
    source_id: int,
    columns: dict[str, str | None],
) -> dict[str, Any]:
    source = session.get(Source, source_id)
    if source is None:
        raise NotFoundError(f"no data source {source_id}")
    try:
        known = source_columns(settings, store, source)
    except Exception as error:
        raise IndexProblem(f"{source.name} cannot be read: {error}") from error
    for role, column in columns.items():
        if column is not None and column not in known:
            raise IndexProblem(f"{source.name} has no column {column} for the {role}; it has {', '.join(known)}")
    return {"kind": TABLE, "source_id": source.id, "name": source.name} | columns


def add_source(index: ModelIndex, source: dict[str, Any], groups: Sequence[str]) -> dict[str, Any]:
    if len(index.sources) >= SOURCES_MAX:
        raise IndexProblem(f"an index takes at most {SOURCES_MAX} sources")
    duplicate = next((item for item in index.sources if same_place(item, source)), None)
    if duplicate is not None:
        raise IndexProblem("this index already reads that source")
    added = {"id": new_source_id(), **source, "access_groups": list(clean_groups(groups))}
    index.sources = [*index.sources, added]
    index.updated_at = now()
    return added


def same_place(left: dict[str, Any], right: dict[str, Any]) -> bool:
    keys = ("kind", "path", "connection_id", "source_id", "text")
    return left.get("kind") != FILES and all(left.get(key) == right.get(key) for key in keys)


def source_in(index: ModelIndex, source_id: str) -> dict[str, Any]:
    found = next((item for item in index.sources if item.get("id") == source_id), None)
    if found is None:
        raise NotFoundError(f"this index has no source {source_id}")
    return found


def remove_source(session: Session, store: ArtifactStore, index: ModelIndex, source_id: str) -> dict[str, Any]:
    found = source_in(index, source_id)
    index.sources = [item for item in index.sources if item.get("id") != source_id]
    for item in found.get("files") or []:
        release_file(session, store, str(item["artifact"]))
    drop_documents(session, index, source_id)
    return found


def drop_documents(session: Session, index: ModelIndex, source_id: str) -> None:
    owned = (IndexDocument.model_id == index.model_id, IndexDocument.source == source_id)
    index.problems = [problem for problem in index.problems if problem.get("source") != source_id]
    if not session.scalar(select(func.count(IndexDocument.id)).where(*owned)):
        return
    keep_groups(session, index.model_id, session.scalars(select(IndexDocument.access_groups).where(*owned)))
    session.execute(delete(IndexDocument).where(*owned))
    count = select(func.count(IndexDocument.id)).where(IndexDocument.model_id == index.model_id)
    chunks = select(func.count(IndexChunk.id)).where(IndexChunk.model_id == index.model_id)
    index.documents = int(session.scalar(count) or 0)
    index.chunks = int(session.scalar(chunks) or 0)
    index.generation += 1


def files_source(index: ModelIndex, groups: Sequence[str]) -> dict[str, Any]:
    wanted = list(clean_groups(groups))
    uploads = [item for item in index.sources if item.get("kind") == FILES]
    found = next((item for item in uploads if list(item.get("access_groups") or []) == wanted), None)
    if found is not None:
        return found
    return add_source(index, {"kind": FILES, "files": []}, wanted)


def file_size_problem(name: str, size: int) -> str | None:
    if is_packed(name):
        return size_problem(name, size)
    return f"larger than {MAX_FILE_BYTES // 1_000_000} MB; split it" if size > MAX_FILE_BYTES else None


def add_file(
    session: Session, store: ArtifactStore, index: ModelIndex, name: str, stream: BinaryIO, groups: Sequence[str]
) -> dict[str, Any]:
    clean = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not clean or not is_document(clean):
        raise IndexProblem(
            f"{name or 'the file'} is not a text, Markdown, reStructuredText, HTML, PDF or Word (.docx) document"
        )
    if not plain_name(clean):
        raise IndexProblem(f"{clean!r} is not a usable file name: rename it without control characters, shorter")
    stored = store.put_stream(stream)
    problem = file_size_problem(clean, stored.size)
    if problem is not None:
        release_stored(session, store, stored.id)
        raise IndexProblem(f"{clean} is {problem}")
    register(session, stored.id, DOCUMENT_KIND, Packing.FILE, clean, stored.size)
    found = files_source(index, groups)
    replaced = {str(item["artifact"]) for item in found.get("files") or [] if item.get("name") == clean}
    files = [item for item in found.get("files") or [] if item.get("name") != clean]
    files.append({"name": clean, "artifact": stored.id, "size": stored.size})
    target = found | {"files": sorted(files, key=lambda item: str(item["name"]))}
    index.sources = [target if item.get("id") == target["id"] else item for item in index.sources]
    index.updated_at = now()
    for artifact_id in replaced - {stored.id}:
        release_file(session, store, artifact_id)
    return target


def file_artifacts(index: ModelIndex) -> set[str]:
    return {str(item["artifact"]) for source in index.sources for item in source.get("files") or []}


def used_elsewhere(session: Session, artifact_id: str) -> bool:
    return any(artifact_id in file_artifacts(index) for index in session.scalars(select(ModelIndex)))


def release_stored(session: Session, store: ArtifactStore, artifact_id: str) -> None:
    if session.get(Artifact, artifact_id) is None:
        store.delete(artifact_id)


def release_file(session: Session, store: ArtifactStore, artifact_id: str) -> None:
    session.flush()
    if used_elsewhere(session, artifact_id):
        return
    found = session.get(Artifact, artifact_id)
    if found is not None and found.kind == DOCUMENT_KIND:
        session.delete(found)
        store.delete(artifact_id)


def only_here(session: Session, model: Model) -> set[str]:
    index = index_of(session, model)
    if index is None:
        return set()
    others = [found for found in session.scalars(select(ModelIndex)) if found.model_id != model.id]
    elsewhere = {artifact for found in others for artifact in file_artifacts(found)}
    kept = file_artifacts(index) - elsewhere
    return {artifact for artifact in kept if (row := session.get(Artifact, artifact)) and row.kind == DOCUMENT_KIND}


def active_sync(session: Session, model: Model) -> Job | None:
    query = select(Job).where(
        Job.model_id == model.id, Job.kind == JobKind.INDEX_SYNC, Job.status.in_(ACTIVE_JOB_STATUSES)
    )
    return session.scalar(query.order_by(Job.id.desc()).limit(1))


def last_sync(session: Session, model: Model) -> Job | None:
    query = select(Job).where(Job.model_id == model.id, Job.kind == JobKind.INDEX_SYNC)
    return session.scalar(query.order_by(Job.id.desc()).limit(1))


def enqueue_sync(session: Session, model: Model) -> Job:
    index = require_index(session, model)
    index.waiting = None
    return enqueue(session, JobKind.INDEX_SYNC, {"model_id": model.id}, model.id, None, f"index:{model.id}")


def waiting_for(session: Session, key: str) -> list[ModelIndex]:
    return list(session.scalars(select(ModelIndex).where(ModelIndex.embedder == key, ModelIndex.waiting.is_not(None))))
