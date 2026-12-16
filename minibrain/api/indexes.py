from datetime import datetime
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from minibrain.api.access import builder, viewer
from minibrain.api.catalog import ensure_reachable, require_acceptance
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.document_access import person_access
from minibrain.api.schemas import LicenceAcceptance
from minibrain.api.sorting import CURSOR_PATTERN, Keyset, keyset_rows
from minibrain.auth.identity import current_actor, current_role
from minibrain.auth.roles import Role, allows
from minibrain.connections.store import get_connection
from minibrain.models.registry import start_download
from minibrain.policy import PolicyError
from minibrain.registry.models import (
    AuditEvent,
    CatalogModel,
    IndexDocument,
    Job,
    Model,
    ModelIndex,
)
from minibrain.registry.models import (
    BaseModel as BaseRow,
)
from minibrain.registry.service import ConflictError, get_model
from minibrain.retrieval.documents import BUCKET, FOLDER, TABLE
from minibrain.retrieval.index import IndexProblem, embedder_state, index_of
from minibrain.retrieval.manage import (
    MAX_CONTEXT_TOKENS,
    MAX_TOP_K,
    active_sync,
    add_file,
    add_source,
    checked_bucket,
    checked_folder,
    checked_table,
    configure,
    default_embedder,
    enqueue_sync,
    installed_embedders,
    last_sync,
    remove_source,
    require_index,
)
from minibrain.retrieval.search import Access, query_terms
from minibrain.retrieval.service import hit_dict, model_plan, search_with
from minibrain.settings import Settings

router = APIRouter(prefix="/api/models/{name}/index")

RetrievalMode = Literal["off", "on", "required"]
SourceKind = Literal["folder", "bucket", "table", "files"]
DOCUMENT_PAGE = 50
DOCUMENT_PAGE_MAX = 200
RESTRICTED_SOURCE = "A source in access groups you are not in"
SOURCE_NOT_YOURS = (
    "This source has documents in access groups you are not in, so only an admin or someone in them can remove it"
)


class EmbedderChoice(BaseModel):
    key: str
    name: str


class EmbedderInfo(BaseModel):
    key: str
    name: str
    state: Literal["ready", "pending", "missing"]
    choices: list[EmbedderChoice] = Field(description="Embedding models installed here.")
    license_name: str | None = Field(default=None, description="The embedding model's licence, from the catalogue.")
    license_url: str | None = None


class IndexFileInfo(BaseModel):
    name: str
    size: int


class IndexSourceInfo(BaseModel):
    id: str
    kind: SourceKind
    label: str = Field(description="Where the documents come from, in a few words.")
    access_groups: list[str] = Field(
        description="The access groups of every document from this source; empty when everyone may read them."
    )
    documents: int
    path: str | None = None
    connection_id: int | None = None
    source_id: int | None = None
    text: str | None = None
    title: str | None = None
    key: str | None = None
    access: str | None = None
    files: list[IndexFileInfo] = Field(default_factory=list)


class IndexProblemInfo(BaseModel):
    source: str
    document: str
    problem: str


class IndexJobInfo(BaseModel):
    id: int
    status: str
    progress: float | None
    error: str | None


class IndexInfo(BaseModel):
    retrieval: RetrievalMode = Field(
        description="off: the model answers without its index; on: it answers with the chunks found; required: it "
        "refuses when no chunk supports an answer."
    )
    embedder: EmbedderInfo
    embedded_with: str | None = Field(
        default=None,
        description="The embedding model the stored documents were embedded with, when it is not the chosen one: "
        "search and answers use it until the next sync embeds them again.",
    )
    top_k: int = Field(description="The most chunks added to a request.")
    context_tokens: int = Field(description="The most tokens of chunks added to a request.")
    sources: list[IndexSourceInfo]
    documents: int
    chunks: int
    synced_at: datetime | None
    sync_error: str | None
    problems: list[IndexProblemInfo]
    waiting: str | None = Field(description="Why the next sync has not started, such as a download in progress.")
    changed: bool = Field(description="Sources or settings changed since the last sync.")
    job: IndexJobInfo | None


class IndexUpdate(BaseModel):
    retrieval: RetrievalMode | None = None
    top_k: int | None = Field(default=None, ge=1, le=MAX_TOP_K)
    context_tokens: int | None = Field(default=None, ge=100, le=MAX_CONTEXT_TOKENS)
    embedder: str | None = Field(default=None, min_length=1)


class IndexSourceCreate(BaseModel):
    kind: Literal["folder", "bucket", "table"]
    path: str | None = Field(default=None, description="A server folder, or an s3:// path for a bucket.")
    connection_id: int | None = Field(default=None, description="The S3 connection, for a bucket.")
    source_id: int | None = Field(default=None, description="The data source, for a table.")
    text: str | None = Field(default=None, description="The table column holding each document's text.")
    title: str | None = Field(default=None, description="The table column holding each document's title.")
    key: str | None = Field(default=None, description="The table column that names each row; rows changed by it.")
    access: str | None = Field(
        default=None, description="The table column holding each row's access groups, separated by commas."
    )
    access_groups: list[str] = Field(
        default_factory=list,
        max_length=50,
        description="Access groups for every document from this source; empty when everyone may read them.",
    )


class IndexDocumentInfo(BaseModel):
    id: int
    source: str
    title: str
    location: str
    access_groups: list[str]
    chunks: int
    characters: int
    pages: int | None = Field(default=None, description="A PDF's page count; null for other documents.")
    synced_at: datetime


class IndexDocumentPage(BaseModel):
    items: list[IndexDocumentInfo]
    next_cursor: str | None = Field(description="Pass as cursor for the next page; null on the last page.")
    total: int = Field(description="Documents that match, across every page.")


class IndexSearch(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    groups: list[str] | None = Field(
        default=None,
        description="Search as someone in these groups, within what you may read; leave it out to search as you.",
    )


class IndexHit(BaseModel):
    chunk: int
    document: int
    title: str
    location: str
    access_groups: list[str]
    position: int
    page: int | None = Field(default=None, description="The PDF page the chunk is on; null for other documents.")
    text: str
    score: float = Field(description="Hybrid rank: 1 when it ranks first by meaning and by words.")
    similarity: float
    lexical: float


class IndexSearchResult(BaseModel):
    hits: list[IndexHit]
    terms: list[str] = Field(
        description="The question's words that the word ranking (BM25) looks for: lower case, without common words "
        "such as how and what.",
    )


def embedder_name(session: Session, key: str) -> str:
    base = session.get(BaseRow, key)
    if base is not None:
        return base.name
    entry = session.get(CatalogModel, key)
    return entry.name if entry is not None else key


def embedder_info(session: Session, key: str) -> EmbedderInfo:
    choices = [EmbedderChoice(key=base.id, name=base.name) for base in installed_embedders(session)]
    state = embedder_state(session, key)
    entry = session.get(CatalogModel, key)
    return EmbedderInfo(
        key=key,
        name=embedder_name(session, key),
        state=state,
        choices=choices,
        license_name=entry.license_name if entry is not None else None,
        license_url=entry.license_url if entry is not None else None,
    )


def connection_name(session: Session, connection_id: Any) -> str:
    try:
        return get_connection(session, int(connection_id)).name
    except Exception:
        return "a removed connection"


def source_label(session: Session, source: dict[str, Any]) -> str:
    kind = source.get("kind")
    if kind == FOLDER:
        return str(source.get("path"))
    if kind == BUCKET:
        return f"{source.get('path')} via {connection_name(session, source.get('connection_id'))}"
    if kind == TABLE:
        return f"{source.get('name')} · {source.get('text')}"
    count = len(source.get("files") or [])
    return f"{count} uploaded file{'' if count == 1 else 's'}"


def document_counts(session: Session, model: Model) -> dict[str, int]:
    rows = session.execute(select(IndexDocument.source).where(IndexDocument.model_id == model.id)).scalars()
    found: dict[str, int] = {}
    for source in rows:
        found[source] = found.get(source, 0) + 1
    return found


def hidden_source(source: dict[str, Any], counts: dict[str, int]) -> IndexSourceInfo:
    return IndexSourceInfo(
        id=str(source["id"]),
        kind=source["kind"],
        label=RESTRICTED_SOURCE,
        access_groups=list(source.get("access_groups") or []),
        documents=counts.get(str(source["id"]), 0),
    )


def source_info(session: Session, source: dict[str, Any], counts: dict[str, int], access: Access) -> IndexSourceInfo:
    if not access.allows(source.get("access_groups") or []):
        return hidden_source(source, counts)
    files = [
        IndexFileInfo(name=str(item["name"]), size=int(item.get("size") or 0)) for item in source.get("files") or []
    ]
    return IndexSourceInfo(
        id=str(source["id"]),
        kind=source["kind"],
        label=source_label(session, source),
        access_groups=list(source.get("access_groups") or []),
        documents=counts.get(str(source["id"]), 0),
        path=source.get("path"),
        connection_id=source.get("connection_id"),
        source_id=source.get("source_id"),
        text=source.get("text"),
        title=source.get("title"),
        key=source.get("key"),
        access=source.get("access"),
        files=files,
    )


def job_info(job: Job | None) -> IndexJobInfo | None:
    if job is None:
        return None
    return IndexJobInfo(id=job.id, status=job.status, progress=job.progress, error=job.error)


def index_info(session: Session, model: Model) -> IndexInfo:
    index = index_of(session, model)
    if index is None:
        key = default_embedder(session)
        return IndexInfo(
            retrieval="off",
            embedder=embedder_info(session, key),
            top_k=5,
            context_tokens=2000,
            sources=[],
            documents=0,
            chunks=0,
            synced_at=None,
            sync_error=None,
            problems=[],
            waiting=None,
            changed=False,
            job=None,
        )
    counts = document_counts(session, model)
    access = person_access(session)
    changed = index.synced_at is None or index.updated_at > index.synced_at
    return IndexInfo(
        retrieval=cast(RetrievalMode, index.retrieval),
        embedder=embedder_info(session, index.embedder),
        embedded_with=embedder_name(session, index.embedded_with)
        if index.embedded_with and index.embedded_with != index.embedder and index.chunks
        else None,
        top_k=index.top_k,
        context_tokens=index.context_tokens,
        sources=[source_info(session, source, counts, access) for source in index.sources],
        documents=index.documents,
        chunks=index.chunks,
        synced_at=index.synced_at,
        sync_error=index.sync_error,
        problems=[IndexProblemInfo(**problem) for problem in index.problems],
        waiting=index.waiting,
        changed=bool(index.sources) and changed,
        job=job_info(active_sync(session, model) or last_sync(session, model)),
    )


def audit(session: Session, model: Model, action: str, **detail: Any) -> None:
    session.add(
        AuditEvent(actor=current_actor(), action=action, target=model.slug, detail={"name": model.name} | detail)
    )


@router.get("", dependencies=[Depends(viewer)], summary="Read a custom model's index")
def read_index(name: str, session: SessionDep) -> IndexInfo:
    return index_info(session, get_model(session, name))


@router.put(
    "",
    dependencies=[Depends(builder)],
    summary="Change a custom model's retrieval",
    description="Turns retrieval off, on or required and sets how many chunks, and how many of their tokens, reach "
    "each request. A model without an index gets one. A new embedding model re-embeds every document on the next "
    "sync.",
)
def update_index(name: str, body: IndexUpdate, session: SessionDep) -> IndexInfo:
    model = get_model(session, name)
    index, before = configure(session, model, body.retrieval, body.top_k, body.context_tokens, body.embedder)
    after = {key: getattr(index, key) for key in before}
    if after != before:
        audit(session, model, "index.update", before=before, after=after)
    session.commit()
    return index_info(session, model)


def checked_source(session: Session, settings: Settings, store: Any, body: IndexSourceCreate) -> dict[str, Any]:
    if body.kind == FOLDER:
        if not body.path:
            raise IndexProblem("give the folder's full path")
        return checked_folder(session, body.path)
    if body.kind == BUCKET:
        if not body.path or body.connection_id is None:
            raise IndexProblem("give an S3 connection and an s3:// path")
        return checked_bucket(session, settings, body.connection_id, body.path)
    if body.source_id is None or not body.text:
        raise IndexProblem("pick a data source and the column holding the text")
    columns = {"text": body.text, "title": body.title, "key": body.key, "access": body.access}
    return checked_table(session, settings, store, body.source_id, columns)


@router.post(
    "/sources",
    status_code=201,
    dependencies=[Depends(builder)],
    summary="Add a source to a custom model's index",
    description="A server folder inside the Folder sources policy, an S3 path through a connection, or a data "
    "source's table with a text column. Text, Markdown, reStructuredText, HTML, PDF and Word (.docx) files are read "
    "as documents; a table reads one document a row. Access groups limit every document from it to callers in one "
    "of them.",
)
def create_source(
    name: str, body: IndexSourceCreate, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> IndexInfo:
    model = get_model(session, name)
    index = require_index(session, model)
    try:
        source = checked_source(session, settings, store, body)
    except PolicyError as error:
        raise IndexProblem(str(error)) from error
    added = add_source(index, source, body.access_groups)
    groups = added["access_groups"]
    audit(session, model, "index.source_add", source=added["id"], kind=added["kind"], access_groups=groups)
    session.commit()
    return index_info(session, model)


@router.delete(
    "/sources/{source_id}",
    dependencies=[Depends(builder)],
    summary="Remove a source from a custom model's index",
    description="Removes the source and its documents from the index at once; uploaded files no other index reads "
    "are deleted.",
)
def delete_source(name: str, source_id: str, session: SessionDep, store: StoreDep) -> IndexInfo:
    model = get_model(session, name)
    index = require_index(session, model)
    require_reads_source(session, index, source_id)
    removed = remove_source(session, store, index, source_id)
    audit(session, model, "index.source_remove", source=source_id, kind=removed.get("kind"))
    session.commit()
    return index_info(session, model)


@router.post(
    "/files",
    status_code=201,
    dependencies=[Depends(builder)],
    summary="Upload documents to a custom model's index",
    description="Text, Markdown, reStructuredText or HTML files of up to 5 MB each, or PDF and Word (.docx) files "
    "of up to 15 MB and 2,000 pages, stored once by content. Files sent with the same access groups share one source; "
    "one with the name of a file already there replaces it.",
)
def upload_files(
    name: str,
    files: list[UploadFile],
    session: SessionDep,
    store: StoreDep,
    access_groups: Annotated[str, Form(description="Access groups, separated by commas.")] = "",
) -> IndexInfo:
    model = get_model(session, name)
    index = require_index(session, model)
    wanted = [group.strip() for group in access_groups.split(",") if group.strip()]
    for upload in files:
        target = add_file(session, store, index, upload.filename or "", upload.file, wanted)
        audit(session, model, "index.file_add", source=target["id"], file=upload.filename, access_groups=wanted)
    session.commit()
    return index_info(session, model)


def fetch_embedder(session: Session, settings: Settings, index: ModelIndex, accepted: bool) -> str:
    entry = session.get(CatalogModel, index.embedder)
    name = entry.name if entry is not None else index.embedder
    if entry is None or not entry.variants:
        raise IndexProblem(f"the embedding model {name} is not on this install; an admin imports it under Models")
    if not allows(current_role(), Role.ADMIN):
        raise IndexProblem(f"the embedding model {name} is not on this install; ask an admin to add it from Discover")
    variant = entry.variants[0]
    try:
        require_acceptance(entry, accepted)
        ensure_reachable(session, entry, variant)
        start_download(session, settings, entry, variant, current_actor())
    except (ConflictError, PolicyError) as error:
        raise IndexProblem(f"the embedding model {name} is not on this install. {error}") from error
    return name


@router.post(
    "/sync",
    dependencies=[Depends(builder)],
    summary="Sync a custom model's index",
    description="Runs a sync job that mirrors the sources: reads every source, embeds only the documents that changed "
    "and drops the ones that left their source. When the embedding model is missing, an admin's sync with "
    "accept_license downloads it first and the sync starts once it is ready.",
)
def sync_index(
    name: str, session: SessionDep, settings: SettingsDep, body: LicenceAcceptance | None = None
) -> IndexInfo:
    model = get_model(session, name)
    index = require_index(session, model)
    if not index.sources and not index.documents:
        raise IndexProblem("add a source to the index first")
    state = embedder_state(session, index.embedder)
    if state == "missing":
        fetching = fetch_embedder(session, settings, index, body is not None and body.accept_license)
        index.waiting = f"Waiting for {fetching} to download"
    elif state == "pending":
        index.waiting = f"Waiting for {embedder_name(session, index.embedder)} to download"
    else:
        job = enqueue_sync(session, model)
        audit(session, model, "index.sync", job=job.id)
    session.commit()
    return index_info(session, model)


DOCUMENT_ORDER = Keyset(columns=(IndexDocument.synced_at, IndexDocument.id), descending=True)


def document_filter(model: Model, q: str) -> list[ColumnElement[bool]]:
    where: list[ColumnElement[bool]] = [IndexDocument.model_id == model.id]
    term = q.strip()
    if term:
        where.append(
            or_(
                IndexDocument.title.icontains(term, autoescape=True),
                IndexDocument.location.icontains(term, autoescape=True),
                IndexDocument.source.icontains(term, autoescape=True),
            )
        )
    return where


def document_info(row: IndexDocument) -> IndexDocumentInfo:
    return IndexDocumentInfo(
        id=row.id,
        source=row.source,
        title=row.title,
        location=row.location,
        access_groups=list(row.access_groups),
        chunks=row.chunks,
        characters=row.characters,
        pages=row.pages,
        synced_at=row.synced_at,
    )


@router.get(
    "/documents",
    dependencies=[Depends(builder)],
    summary="List the documents in a custom model's index",
    description="Most recently synced first, a page at a time. q matches the title, location or source.",
)
def list_documents(
    name: str,
    session: SessionDep,
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1)] = DOCUMENT_PAGE,
    cursor: Annotated[str | None, Query(pattern=CURSOR_PATTERN)] = None,
) -> IndexDocumentPage:
    where = document_filter(get_model(session, name), q)
    query = select(IndexDocument).where(*where)
    size = min(limit, DOCUMENT_PAGE_MAX)
    access = person_access(session)
    if not access.everything:
        return readable_documents(session, where, access, cursor, size)
    found = keyset_rows(session, query, DOCUMENT_ORDER, cursor, size)
    total = session.scalar(select(func.count()).select_from(IndexDocument).where(*where)) or 0
    return IndexDocumentPage(
        items=[document_info(row[0]) for row in found.rows],
        next_cursor=DOCUMENT_ORDER.encode(found.last) if found.more and found.last is not None else None,
        total=total,
    )


def readable_documents(
    session: Session, where: list[ColumnElement[bool]], access: Access, cursor: str | None, size: int
) -> IndexDocumentPage:
    query = select(IndexDocument).where(*where)
    kept: list[IndexDocument] = []
    more = False
    while not more:
        found = keyset_rows(session, query, DOCUMENT_ORDER, cursor, DOCUMENT_PAGE_MAX)
        readable = [row[0] for row in found.rows if access.allows(row[0].access_groups or [])]
        more = len(kept) + len(readable) > size
        kept += readable[: size - len(kept)]
        if not found.more or found.last is None:
            break
        cursor = DOCUMENT_ORDER.encode(found.last)
    groups = session.scalars(select(IndexDocument.access_groups).where(*where))
    last = [kept[-1].synced_at, kept[-1].id] if kept else None
    return IndexDocumentPage(
        items=[document_info(row) for row in kept],
        next_cursor=DOCUMENT_ORDER.encode(last) if more and last is not None else None,
        total=sum(1 for found in groups if access.allows(found or [])),
    )


def require_reads_source(session: Session, index: ModelIndex, source_id: str) -> None:
    access = person_access(session)
    if access.everything:
        return
    source = next((item for item in index.sources if item.get("id") == source_id), {})
    owned = (IndexDocument.model_id == index.model_id, IndexDocument.source == source_id)
    groups = [source.get("access_groups") or [], *session.scalars(select(IndexDocument.access_groups).where(*owned))]
    if not all(access.allows(found or []) for found in groups):
        raise HTTPException(status_code=403, detail=SOURCE_NOT_YOURS)


@router.post(
    "/search",
    dependencies=[Depends(builder)],
    summary="Search a custom model's index",
    description="The gateway's hybrid search: meaning (the embedding model) and words (BM25) ranked together, over "
    "the documents you may read: documents with no access group, and those in your access groups (every one for "
    "admins). With groups, as someone in those groups, never beyond what you may read.",
)
def search_index(name: str, body: IndexSearch, session: SessionDep, settings: SettingsDep) -> IndexSearchResult:
    model = get_model(session, name)
    index = require_index(session, model)
    plan = model_plan(session, model)
    if plan is None or index.synced_at is None:
        raise IndexProblem("sync the index and turn retrieval on to search it")
    access = person_access(session).narrowed(body.groups)
    hits = search_with(session, settings, plan, [body.query], access)[0]
    return IndexSearchResult(hits=[IndexHit(**hit_dict(hit)) for hit in hits], terms=query_terms(body.query))
