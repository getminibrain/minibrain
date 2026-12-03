from dataclasses import asdict
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, Path, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import builder
from minibrain.api.data import (
    MORE_ROWS,
    QUERY_ROWS,
    QUICK_CHECK_ROWS,
    RUN_DESCRIPTION,
    SHAPE_LIMITS,
    cached_describe,
    describe_item,
    previewing,
    query_rows,
    shape_of_query,
    source_kind,
)
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.schemas import (
    RUN_NAME,
    CatalogueUpdate,
    ColumnInfo,
    ColumnStats,
    DeltaSourceCreate,
    DemoDataInfo,
    DemoDataItem,
    DemoDataRemoval,
    FolderCreate,
    FolderRoots,
    HttpsSourceCreate,
    HttpsSourceUpdate,
    NameTakenInfo,
    QueryRequest,
    QueryResponse,
    QueryShapeInfo,
    QueryShapeRequest,
    RouteCallsOrigin,
    SourceAdded,
    SourceStats,
    SourceSummary,
)
from minibrain.artifacts import ArtifactStore
from minibrain.auth.identity import current_actor
from minibrain.connections.spec import ConnectionProblem
from minibrain.data.delta import DELTA
from minibrain.data.demo_data import (
    DemoItem,
    add_demo,
    available_demos,
    drop_tables,
    is_demo,
    removal_plan,
    remove_demo_data,
)
from minibrain.data.folders import allowed_roots
from minibrain.data.https_json import HTTPS_SOURCE
from minibrain.data.remote import REMOTE_KINDS
from minibrain.data.removal import remove_source
from minibrain.data.runs import cancel
from minibrain.data.shared import (
    FOLDER,
    Added,
    HttpsChoice,
    NameTaken,
    Outcome,
    add_delta,
    add_folder,
    add_https,
    add_source,
    aliases_for,
    delta_of,
    folder_scan,
    get_source,
    https_of,
    remote_state,
    require_free_source_name,
    sources_in,
    suggested_pair,
    table_of,
    tables_of,
    update_https,
)
from minibrain.data.sources import (
    ColumnSummary,
    SourceError,
    Table,
    safe_filename,
    summarize,
)
from minibrain.data.transcoded import drop_fallbacks
from minibrain.policy import PolicyError, locked_sources
from minibrain.registry.models import AuditEvent, Source
from minibrain.settings import Settings
from minibrain.upstream.calls import ROUTE_SOURCE

router = APIRouter(prefix="/api")

SOURCE_ROWS = "SELECT * FROM source"

STATS_SAMPLE = 10_000


@lru_cache(maxsize=128)
def cached_summary(table: Table) -> tuple[tuple[ColumnSummary, ...], int]:
    summaries, sampled = summarize(table, STATS_SAMPLE)
    return tuple(summaries), sampled


def folder_fields(source: Source) -> dict[str, Any]:
    if source.kind != FOLDER:
        return {}
    try:
        found = folder_scan(source)
    except SourceError as error:
        return {"path": source.path, "format": source.format, "error": str(error)}
    return {
        "path": source.path,
        "format": source.format,
        "files": len(found.files),
        "modified_at": found.modified_at,
        "size": found.size,
    }


def delta_fields(source: Source) -> dict[str, Any]:
    if source.kind != DELTA:
        return {}
    try:
        state = delta_of(source)
    except (SourceError, PolicyError) as error:
        return {"path": source.path, "error": str(error)}
    return {
        "path": source.path,
        "modified_at": state.modified_at,
        "fingerprint": state.fingerprint,
        "fingerprint_detail": state.detail,
    }


def remote_fields(settings: Settings, source: Source) -> dict[str, Any]:
    if source.kind not in REMOTE_KINDS:
        return {}
    connection = source.connection
    fields: dict[str, Any] = {
        "path": source.path,
        "format": source.format,
        "query": source.query,
        "change_column": source.change_column,
        "connection_id": source.connection_id,
        "connection": connection.name if connection is not None else None,
    }
    try:
        state = remote_state(settings, source)
    except (SourceError, ConnectionProblem, PolicyError) as error:
        return fields | {"error": str(error)}
    return fields | {
        "files": state.files,
        "size": state.size or source.size,
        "modified_at": state.modified_at,
        "fingerprint": state.fingerprint,
        "fingerprint_detail": state.detail,
    }


def https_fields(settings: Settings, source: Source) -> dict[str, Any]:
    if source.kind != HTTPS_SOURCE:
        return {}
    fields: dict[str, Any] = {
        "path": source.path,
        "format": source.format,
        "json_path": source.json_path,
        "header_name": source.header_name,
        "header_set": bool(source.header_name and source.secret),
    }
    try:
        state = https_of(settings, source)
    except (SourceError, PolicyError) as error:
        return fields | {"error": str(error)}
    return fields | {
        "size": state.size or source.size,
        "modified_at": state.modified_at,
        "fingerprint": state.fingerprint,
        "fingerprint_detail": state.detail,
    }


def source_summary(settings: Settings, store: ArtifactStore, source: Source) -> SourceSummary:
    fields: dict[str, Any] = (
        {"size": source.size}
        | folder_fields(source)
        | delta_fields(source)
        | remote_fields(settings, source)
        | https_fields(settings, source)
    )
    columns: tuple[ColumnInfo, ...] = ()
    rows: int | None = None
    if not fields.get("error"):
        try:
            columns, rows = cached_describe(table_of(settings, store, source))
        except (SourceError, ConnectionProblem, PolicyError) as error:
            fields["error"] = str(error)
    return SourceSummary(
        id=source.id,
        kind=source_kind(source),
        name=source.name,
        filename=source.filename,
        table=source.table_name,
        description=source.description or "",
        tags=source.tags or [],
        demo=is_demo(source),
        rows=rows,
        columns=list(columns),
        datasets=[dataset.slug for dataset in source.datasets],
        created_at=source.created_at,
        encoding=source.encoding,
        upstream=RouteCallsOrigin.model_validate(source.origin)
        if source.kind == ROUTE_SOURCE and source.origin
        else None,
        **fields,
    )


@router.get("/sources", dependencies=[Depends(builder)], summary="List sources")
def list_sources(session: SessionDep, settings: SettingsDep, store: StoreDep) -> list[SourceSummary]:
    found = session.scalars(select(Source).order_by(Source.id.desc()))
    return [source_summary(settings, store, source) for source in found]


ADDED_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"model": SourceAdded, "description": "Already added, so nothing new was stored; or replaced"},
    409: {"model": NameTakenInfo, "description": "The name is taken"},
}


def added_source(
    session: Session, settings: Settings, store: ArtifactStore, added: Added, response: Response
) -> SourceAdded:
    session.commit()
    if added.outcome != Outcome.CREATED:
        response.status_code = 200
    summary = source_summary(settings, store, added.source)
    return SourceAdded(**summary.model_dump(), outcome=added.outcome.value)


@router.post(
    "/sources",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Upload a file as a source",
)
def upload_source(
    file: UploadFile,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    name_taken: NameTaken = NameTaken.KEEP_BOTH,
) -> SourceAdded:
    added = add_source(session, store, safe_filename(file.filename or ""), file.file, name_taken)
    return added_source(session, settings, store, added, response)


@router.get("/data/folders", dependencies=[Depends(builder)], summary="List server folders for sources")
def folder_roots(session: SessionDep) -> FolderRoots:
    return FolderRoots(roots=[str(root) for root in allowed_roots(session)], locked="data_folders" in locked_sources())


@router.post(
    "/sources/folders",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Add a server folder source",
)
def add_folder_source(
    body: FolderCreate, response: Response, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceAdded:
    added = add_folder(session, body.path, body.name, body.format)
    return added_source(session, settings, store, added, response)


@router.post(
    "/sources/delta",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Add a Delta table source",
)
def add_delta_source(
    body: DeltaSourceCreate, response: Response, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceAdded:
    added = add_delta(session, body.path, body.name)
    return added_source(session, settings, store, added, response)


HTTPS_DESCRIPTION = (
    "Reads one https:// URL that answers with JSON: the list at the JSON path, or the whole response when it is a "
    "list, one row an item. The optional header (such as Authorization) is stored encrypted and never returned. The "
    "host must be allowed by the Network policy. One GET a read, no paging and no incremental sync; the response is "
    "at most 64 MB and the row limit, within 30 seconds."
)


@router.post(
    "/sources/https",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Add an HTTPS JSON source",
    description=HTTPS_DESCRIPTION,
)
def add_https_source(
    body: HttpsSourceCreate, response: Response, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceAdded:
    choice = HttpsChoice(body.url, body.json_path, body.header_name, body.header_value)
    added = add_https(session, settings, store, choice, body.name)
    if added.outcome == Outcome.CREATED:
        audit_https(session, "source.https_add", added.source)
    return added_source(session, settings, store, added, response)


def audit_https(session: Session, action: str, source: Source, **detail: Any) -> None:
    session.add(
        AuditEvent(
            actor=current_actor(),
            action=action,
            target=f"source:{source.id}",
            detail={"name": source.name, "url": source.path, "header": source.header_name} | detail,
        )
    )


@router.put(
    "/sources/{source_id}/https",
    dependencies=[Depends(builder)],
    summary="Change an HTTPS JSON source",
    description="Changes the URL, JSON path or header. Leave the header value empty to keep the stored one; leave "
    "the header name empty to send no header. " + HTTPS_DESCRIPTION,
)
def change_https_source(
    source_id: int, body: HttpsSourceUpdate, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceSummary:
    source = get_source(session, source_id)
    choice = HttpsChoice(body.url, body.json_path, body.header_name, body.header_value)
    replaced = bool((body.header_value or "").strip())
    update_https(session, settings, store, source, choice)
    audit_https(session, "source.https_update", source, secret="replaced" if replaced else "kept")
    session.commit()
    return source_summary(settings, store, source)


@router.get("/demo-data", dependencies=[Depends(builder)], summary="List demo data files")
def list_demo_data() -> list[DemoDataInfo]:
    return [DemoDataInfo(**asdict(demo)) for demo in available_demos()]


@router.post(
    "/demo-data/{file}",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Add a demo data file as a source",
)
def add_demo_source(
    file: str,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    name_taken: NameTaken = NameTaken.KEEP_BOTH,
) -> SourceAdded:
    added = add_demo(session, store, file, name_taken)
    return added_source(session, settings, store, added, response)


def demo_items(items: list[DemoItem]) -> list[DemoDataItem]:
    return [DemoDataItem(**asdict(item)) for item in items]


REMOVAL_HELP = (
    "Demo sources and datasets that nothing uses are removed. A demo dataset a model uses stays, named with its "
    "models, until those models are deleted, and so do the demo sources it reads."
)


@router.get(
    "/demo-data/removal",
    dependencies=[Depends(builder)],
    summary="Preview Remove demo data",
    description=REMOVAL_HELP,
)
def preview_demo_removal(session: SessionDep) -> DemoDataRemoval:
    plan = removal_plan(session)
    return DemoDataRemoval(removed=demo_items(plan.removed), kept=demo_items(plan.kept))


@router.delete("/demo-data", dependencies=[Depends(builder)], summary="Remove demo data", description=REMOVAL_HELP)
def remove_demo(session: SessionDep, settings: SettingsDep, store: StoreDep) -> DemoDataRemoval:
    result = remove_demo_data(session, settings, store)
    detail = {
        "removed": [f"{item.kind} {item.name}" for item in result.removed],
        "kept": [f"{item.kind} {item.name}: {item.reason}" for item in result.kept],
    }
    session.add(AuditEvent(actor=current_actor(), action="demo_data.remove", target="demo_data", detail=detail))
    session.commit()
    drop_tables(store, result.tables)
    return DemoDataRemoval(removed=demo_items(result.removed), kept=demo_items(result.kept))


@router.get("/sources/{source_id}", dependencies=[Depends(builder)], summary="Read a source")
def read_source(source_id: int, session: SessionDep, settings: SettingsDep, store: StoreDep) -> SourceSummary:
    return source_summary(settings, store, get_source(session, source_id))


@router.patch(
    "/sources/{source_id}",
    responses={409: {"model": NameTakenInfo}},
    dependencies=[Depends(builder)],
    summary="Change a source",
)
def update_source(
    source_id: int, body: CatalogueUpdate, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceSummary:
    source = get_source(session, source_id)
    if body.name is not None:
        require_free_source_name(session, body.name, keep=source)
    describe_item(source, body)
    session.commit()
    return source_summary(settings, store, source)


@router.get("/sources/{source_id}/rows", dependencies=[Depends(builder)], summary="Read a source's rows")
def source_rows(
    source_id: int,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    rows: int = Query(QUERY_ROWS, ge=1, le=MORE_ROWS),
) -> QueryResponse:
    source = get_source(session, source_id)
    return query_rows([table_of(settings, store, source)], SOURCE_ROWS, aliases_for([source]), rows)


@router.get("/sources/{source_id}/stats", dependencies=[Depends(builder)], summary="Read a source's column statistics")
def source_stats(source_id: int, session: SessionDep, settings: SettingsDep, store: StoreDep) -> SourceStats:
    table = table_of(settings, store, get_source(session, source_id))
    summaries, sampled = cached_summary(table)
    suggested_input, suggested_label = suggested_pair(summaries)
    return SourceStats(
        rows=cached_describe(table)[1],
        sampled=sampled,
        columns=[ColumnStats.model_validate(summary, from_attributes=True) for summary in summaries],
        suggested_input=suggested_input,
        suggested_label=suggested_label,
    )


@router.post("/sources/{source_id}/query", dependencies=[Depends(builder)], summary="Run SQL over a source")
def source_query(
    source_id: int, body: QueryRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> QueryResponse:
    source = get_source(session, source_id)
    sources = sources_in(session, body.sql, [source])
    with previewing(body.run):
        return query_rows(tables_of(settings, store, sources), body.sql, aliases_for([source]), body.rows)


@router.post("/query", dependencies=[Depends(builder)], summary="Run SQL over any sources", description=RUN_DESCRIPTION)
def any_query(body: QueryRequest, session: SessionDep, settings: SettingsDep, store: StoreDep) -> QueryResponse:
    sources = sources_in(session, body.sql)
    with previewing(body.run):
        return query_rows(tables_of(settings, store, sources), body.sql, limit=body.rows)


@router.post(
    "/query/shape",
    dependencies=[Depends(builder)],
    summary="Count a query's rows and run the quick checks",
    description="The row count, labels, empty and repeated inputs and the quick data checks of what the query would "
    f"save, without saving it. Checks read every row up to {QUICK_CHECK_ROWS:,} and a random sample of a larger "
    f"result, fewer rows when inputs are long so the sample holds about {SHAPE_LIMITS.chars:,} characters; label "
    f"balance and the single-label stop count every row. {RUN_DESCRIPTION}",
)
def any_query_shape(
    body: QueryShapeRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> QueryShapeInfo:
    sources = sources_in(session, body.sql)
    with previewing(body.run):
        return shape_of_query(session, tables_of(settings, store, sources), body.sql, recognisers=body.recognisers)


@router.delete(
    "/query/runs/{run}",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Stop a named query run",
    description="Stops your run with this name if it is still going; nothing happens if it has finished.",
)
def cancel_query_run(run: str = Path(max_length=64, pattern=RUN_NAME)) -> None:
    cancel(current_actor(), run)


@router.delete("/sources/{source_id}", status_code=204, dependencies=[Depends(builder)], summary="Delete a source")
def delete_source(source_id: int, session: SessionDep, store: StoreDep) -> None:
    table_name = remove_source(session, store, get_source(session, source_id))
    session.commit()
    drop_fallbacks(store, table_name)
