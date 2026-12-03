from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, replace
from functools import lru_cache
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, UploadFile
from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from minibrain import provision
from minibrain.api.access import admin, builder
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.mapping_schemas import column_map
from minibrain.api.schemas import (
    RUN_NAME,
    AppliedStepInfo,
    CatalogueUpdate,
    ChangeCounts,
    ChangedRowInfo,
    ChangeInfo,
    ChatMessage,
    CheckInfo,
    CheckName,
    ColumnChangeInfo,
    ColumnInfo,
    ColumnStats,
    ColumnSwapInfo,
    ColumnSwapRequest,
    DatasetCreate,
    DatasetStep,
    DatasetSummary,
    DataSettings,
    DataSettingsUpdate,
    DatasetVersionDiff,
    DatasetVersionDiffRows,
    DatasetVersionInfo,
    DatasetVersionRequest,
    DatasetVersionRows,
    DatasetVersionStats,
    DeltaSourceCreate,
    DemoDataInfo,
    DemoDataItem,
    DemoDataRemoval,
    DismissRequest,
    FolderCreate,
    FolderRoots,
    HttpsSourceCreate,
    HttpsSourceUpdate,
    LabelCount,
    LabelShiftInfo,
    MappingUpdate,
    NameTakenInfo,
    OutputSuggestion,
    OverLimitInfo,
    PreviewResponse,
    PreviewRow,
    QualityInfo,
    QueryRequest,
    QueryResponse,
    QueryShapeInfo,
    QueryShapeRequest,
    RecogniserInfo,
    RouteCallsOrigin,
    SchemaChangeInfo,
    SchemaCheckRequest,
    SourceAdded,
    SourceKind,
    SourceRef,
    SourceStats,
    SourceSummary,
    TranscriptInfo,
    TranscriptsInfo,
    TranscriptsRequest,
)
from minibrain.api.views import (
    change_info,
    contract_info,
    dataset_delete_lock,
    dataset_version_info,
    mapping_info,
    sample_of,
)
from minibrain.artifacts import ArtifactStore
from minibrain.auth.identity import current_actor
from minibrain.connections.spec import ConnectionProblem
from minibrain.data.checks import QUICK_CHECKS, QUICK_TEXT_CHARS, run_checks
from minibrain.data.dataset_folders import folder_or_root, require_free_dataset_name
from minibrain.data.dataset_versions import (
    changes_since,
    cleanup,
    mapping_of,
    refuse_lost_columns,
    schema_change_of,
    step_context,
    take_version,
    version_if_mapped,
    versions_of,
)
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
from minibrain.data.diff import CHANGE_KINDS, ChangeKind, changed_rows, compare
from minibrain.data.fakes import KEY_NAME as FAKE_KEY
from minibrain.data.fakes import Faker
from minibrain.data.feedback import example_counts
from minibrain.data.folders import allowed_roots
from minibrain.data.https_json import HTTPS_SOURCE
from minibrain.data.limits import DataLimits, load_limits, save_limits
from minibrain.data.mapping import (
    ColumnMap,
    checked,
    mapping_sql,
    missing_columns,
    pair_map,
    read_map,
    shown_as_columns,
    stored,
)
from minibrain.data.personal import checked_recognisers, installed_model, scanner, stored_recognisers
from minibrain.data.remote import REMOTE_KINDS
from minibrain.data.removal import remove_dataset, remove_source
from minibrain.data.runs import PREVIEW_SLOTS, PREVIEW_WAIT_SECONDS, RUNS_PER_PAGE, PreviewsBusy, cancel, running
from minibrain.data.schema_changes import (
    ColumnChange,
    SchemaChange,
    Shape,
    column_changes,
    swapped_map,
    swapped_sql,
    usage_of,
)
from minibrain.data.shared import (
    FOLDER,
    Added,
    HttpsChoice,
    NameTaken,
    Outcome,
    add_dataset,
    add_delta,
    add_folder,
    add_https,
    add_source,
    aliases_for,
    dataset_sql,
    dataset_tables,
    delta_of,
    folder_scan,
    get_dataset,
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
    ExampleRow,
    QueryShape,
    ShapeLimits,
    SourceError,
    Table,
    assess,
    count_rows,
    describe,
    example_rows,
    label_counts,
    output_columns,
    query_shape,
    require_mapping,
    run_query,
    safe_filename,
    saved_quality,
    saved_rows,
    summarize,
    to_text,
    without_context,
)
from minibrain.data.splits import counted_labels
from minibrain.data.steps import Context, Step, apply_steps, checked_steps, scrubbed_counts
from minibrain.data.transcoded import drop_fallbacks
from minibrain.data.transcripts import SHOWN, Viewpoint, model_view, preset_view, suggested_preset, transcripts
from minibrain.policy import PolicyError, locked_sources
from minibrain.registry.files import dataset_version_location
from minibrain.registry.models import AuditEvent, Dataset, DatasetVersion, Source, now
from minibrain.registry.service import ConflictError, NotFoundError, get_model, latest_version
from minibrain.settings import Settings
from minibrain.sql.statements import SQL_BASIS, sql_answers
from minibrain.tags import merged_tags, user_tags
from minibrain.tasks.contracts import FREE_TEXT, MAX_LABELS, suggested_contract
from minibrain.tasks.examples import turns_of
from minibrain.tasks.rewrites import BASIS as REWRITE_BASIS
from minibrain.tasks.rewrites import rewrites_inputs
from minibrain.upstream.calls import ROUTE_SOURCE

router = APIRouter(prefix="/api")

PREVIEW_ROWS = 20
OUTPUT_ROWS = 200
SOURCE_ROWS = "SELECT * FROM source"
QUERY_ROWS = 50
MORE_ROWS = 500
DIFF_ROWS = 50
STATS_SAMPLE = 10_000
LABEL_COUNTS = 200
QUICK_CHECK_ROWS = 50_000
SHAPE_LIMITS = ShapeLimits(rows=QUICK_CHECK_ROWS, chars=QUICK_TEXT_CHARS // 2, labels=MAX_LABELS + 1)
NO_ANSWER_COLUMN = "no answer column is picked in the dataset yet"
TRANSCRIPT_ROWS = 200
STEP_LIST = TypeAdapter(list[DatasetStep])


Aliases = tuple[tuple[str, str], ...]


@lru_cache(maxsize=512)
def cached_shape(tables: tuple[Table, ...], aliases: Aliases, sql: str) -> tuple[tuple[ColumnInfo, ...], int]:
    columns = output_columns(tables, sql, dict(aliases))
    rows = count_rows(tables, sql, dict(aliases))
    return tuple(ColumnInfo(name=column.name, type=column.type) for column in columns), rows


@lru_cache(maxsize=128)
def cached_summary(table: Table) -> tuple[tuple[ColumnSummary, ...], int]:
    summaries, sampled = summarize(table, STATS_SAMPLE)
    return tuple(summaries), sampled


@lru_cache(maxsize=512)
def cached_describe(table: Table) -> tuple[tuple[ColumnInfo, ...], int]:
    columns, rows = describe(table)
    return tuple(ColumnInfo(name=column.name, type=column.type) for column in columns), rows


def source_kind(source: Source) -> SourceKind:
    if source.kind in REMOTE_KINDS or source.kind in (DELTA, ROUTE_SOURCE, HTTPS_SOURCE):
        return cast(SourceKind, source.kind)
    return "folder" if source.kind == FOLDER else "upload"


def source_ref(source: Source) -> SourceRef:
    return SourceRef(id=source.id, name=source.name, table=source.table_name, kind=source_kind(source))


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


def dataset_changes(settings: Settings, dataset: Dataset, latest: DatasetVersion | None) -> ChangeInfo | None:
    try:
        return change_info(changes_since(settings, dataset, latest))
    except SourceError:
        return None


def column_change_info(change: ColumnChange) -> ColumnChangeInfo:
    return ColumnChangeInfo.model_validate(change, from_attributes=True)


def schema_change_info(found: SchemaChange, sql: str | None = None) -> SchemaChangeInfo:
    return SchemaChangeInfo(
        since=found.since,
        tone=cast(Any, found.tone),
        title=found.title,
        message=found.message,
        blocking=found.blocking,
        columns=[column_change_info(change) for change in found.changes],
        swaps=[
            ColumnSwapInfo(
                table=swap.table,
                column=swap.column,
                replacement=swap.replacement,
                role=cast(Any, swap.role),
                question=swap.question,
                sql=swapped_sql(sql, swap.column, swap.replacement) if sql else None,
            )
            for swap in found.swaps
        ],
    )


def known_shape(tables: Sequence[Table]) -> Shape:
    return {table.name: [[column.name, column.type] for column in cached_describe(table)[0]] for table in tables}


def saved_schema_change(settings: Settings, store: ArtifactStore, dataset: Dataset) -> SchemaChange | None:
    session = object_session(dataset)
    if session is None or not dataset.sql or not dataset.sources:
        return None
    try:
        tables = tables_of(settings, store, dataset.sources)
        return schema_change_of(
            session, settings, dataset, tables, dataset.sql, mapping_of(dataset), known_shape(tables)
        )
    except (SourceError, ConnectionProblem, PolicyError):
        return None


def dataset_schema_change(settings: Settings, store: ArtifactStore, dataset: Dataset) -> SchemaChangeInfo | None:
    found = saved_schema_change(settings, store, dataset)
    return schema_change_info(found) if found is not None else None


def lost_column(settings: Settings, store: ArtifactStore, dataset: Dataset) -> str | None:
    found = saved_schema_change(settings, store, dataset)
    return found.refusal if found is not None and found.blocking else None


def known_splits(latest: DatasetVersion | None, changed: ChangeInfo | None) -> dict[str, int] | None:
    if latest is None or not latest.counts or changed is None or changed.data or changed.query:
        return None
    return dict(latest.counts)


def dataset_shape(
    settings: Settings, store: ArtifactStore, dataset: Dataset
) -> tuple[list[ColumnInfo], int | None, str | None]:
    if not dataset.sql or not dataset.sources:
        return [], None, None
    try:
        tables, aliases = dataset_tables(settings, store, dataset)
        columns, rows = cached_shape(tuple(tables), tuple(aliases.items()), dataset.sql)
    except SourceError as error:
        return [], None, without_context(str(error))
    return list(columns), rows, None


def dataset_summary(settings: Settings, store: ArtifactStore, dataset: Dataset) -> DatasetSummary:
    columns, rows, problem = dataset_shape(settings, store, dataset)
    columns_mode = shown_as_columns(read_map(dataset.template)) or not dataset.sql
    latest = latest_version(dataset)
    changed = dataset_changes(settings, dataset, latest)
    session = object_session(dataset)
    return DatasetSummary(
        slug=dataset.slug,
        name=dataset.name,
        description=dataset.description or "",
        tags=dataset.tags or [],
        demo=is_demo(dataset),
        mode="columns" if columns_mode else "sql",
        source_id=dataset.source_id,
        sources=[source_ref(source) for source in dataset.sources],
        rows=rows,
        columns=columns,
        error=problem,
        mapping=mapping_info(dataset),
        models=[model.slug for model in dataset.models],
        model_names=[model.name for model in dataset.models],
        delete_lock=dataset_delete_lock(dataset),
        test_examples=example_counts(session, list(dataset.models)) if session is not None else {},
        splits=known_splits(latest, changed),
        dataset_version=dataset_version_info(latest, samples=True) if latest is not None else None,
        changed=changed,
        row_limit=load_limits(session).row_limit if session is not None else DataLimits().row_limit,
        folder_id=dataset.folder_id,
        updated_at=dataset.updated_at,
        steps=STEP_LIST.validate_python(dataset.steps or []),
        recognisers=[RecogniserInfo.model_validate(item) for item in dataset.recognisers or []],
        schema_change=dataset_schema_change(settings, store, dataset),
    )


def describe_item(item: Source | Dataset, body: CatalogueUpdate) -> None:
    if body.name is not None:
        item.name = body.name.strip()
    if body.description is not None:
        item.description = body.description.strip() or None
    if body.tags is not None:
        item.tags = merged_tags(item.tags, body.tags) or None


def require_rows(settings: Settings, store: ArtifactStore, source: Source) -> None:
    if cached_describe(table_of(settings, store, source))[1] == 0:
        raise ConflictError(f"{source.name} has no rows: add rows to it, then make the dataset")


def column_sources(session: Session, dataset: Dataset, body: MappingUpdate) -> list[Source]:
    if body.source_ids:
        return [get_source(session, source_id) for source_id in dict.fromkeys(body.source_ids)]
    if body.source_id is not None:
        return [get_source(session, body.source_id)]
    current = dataset.source or (dataset.sources[0] if dataset.sources else None)
    if current is None:
        raise ConflictError("pick the source the columns come from")
    return [current]


def check_mapping(tables: Sequence[Table], aliases: dict[str, str], sql: str) -> None:
    require_mapping(output_columns(tables, sql, aliases))
    run_query(tables, sql, 1, aliases)


def requested_cleanup(body: MappingUpdate) -> dict[str, str] | None:
    if body.cleanup is None:
        return None
    return {key: str(value) for key, value in body.cleanup.model_dump(exclude_none=True).items()}


def requested_map(body: MappingUpdate) -> ColumnMap | None:
    cleanup = requested_cleanup(body)
    if body.mapping is not None:
        return column_map(body.mapping, cleanup)
    if body.template is not None:
        found = read_map(body.template) or ColumnMap()
    elif body.input_column and body.label_column:
        found = pair_map(body.input_column, body.label_column)
    else:
        return None
    return replace(found, skip_empty=body.skip_empty, cleanup=found.cleanup if cleanup is None else cleanup)


def mapped_sql(mapping: ColumnMap, sources: Sequence[Source], tables: Sequence[Table]) -> str:
    types = {column.name: column.type for table in tables for column in cached_describe(table)[0]}
    missing = missing_columns(mapping, list(types))
    if missing:
        raise SourceError(f"the sources have no column called {', '.join(missing)}")
    return mapping_sql(mapping, [source.table_name for source in sources], types)


def step_configs(steps: Sequence[DatasetStep]) -> list[dict[str, Any]]:
    return checked_steps([step.model_dump() for step in steps])


def recogniser_configs(recognisers: Sequence[RecogniserInfo]) -> list[dict[str, str]]:
    return stored_recognisers([item.model_dump() for item in recognisers])


def apply_step_choices(
    dataset: Dataset, steps: Sequence[DatasetStep] | None, recognisers: Sequence[RecogniserInfo] | None
) -> None:
    if steps is not None:
        dataset.steps = step_configs(steps) or None
    if recognisers is not None:
        dataset.recognisers = recogniser_configs(recognisers) or None


def apply_mapping(
    session: Session, settings: Settings, store: ArtifactStore, dataset: Dataset, body: MappingUpdate
) -> None:
    apply_step_choices(dataset, body.steps, body.recognisers)
    mapping = requested_map(body)
    if body.sql is not None:
        sources = sources_in(session, body.sql, dataset.sources)
        tables = tables_of(settings, store, sources)
        refuse_lost_columns(session, settings, dataset, tables, body.sql, None)
        check_mapping(tables, aliases_for(sources), body.sql)
        dataset.sql = body.sql
        dataset.sources = sources
        dataset.source = sources[0] if len(sources) == 1 else None
        dataset.template = None
    elif mapping is not None:
        sources = column_sources(session, dataset, body)
        for source in sources:
            require_rows(settings, store, source)
        tables = tables_of(settings, store, sources)
        refuse_lost_columns(session, settings, dataset, tables, None, mapping)
        sql = mapped_sql(mapping, sources, tables)
        check_mapping(tables, {}, sql)
        dataset.source = sources[0] if len(sources) == 1 else None
        dataset.sources = sources
        dataset.template = stored(checked(mapping))
        dataset.sql = sql
    else:
        raise ConflictError("send an input column and a label column, a template, or SQL")
    dataset.updated_at = now()


def query_rows(
    tables: Sequence[Table], sql: str, aliases: dict[str, str] | None = None, limit: int = QUERY_ROWS
) -> QueryResponse:
    result = run_query(tables, sql, limit, aliases, as_text=True)
    rows = [[to_text(value) for value in row] for row in result.rows]
    return QueryResponse(columns=result.columns, types=result.types, rows=rows)


def first_example(rows: Sequence[ExampleRow]) -> list[ChatMessage]:
    found = next(((messages, expected) for messages, text, expected in rows if text and expected), (None, None))
    return chat_example(*found)


def quick_checks(
    found: QueryShape, session: Session, dismissed: dict[str, str], recognisers: Sequence[RecogniserInfo] = ()
) -> list[CheckInfo]:
    quality = found.quality
    kept = quality.rows - quality.empty - quality.duplicates if quality is not None else 0
    counts = dict(found.labels)
    findings = run_checks(
        found.checked or [],
        None,
        load_limits(session).checks(),
        labelled=bool(counted_labels(counts, kept)),
        examples=kept,
        only=QUICK_CHECKS,
        text_budget=QUICK_TEXT_CHARS,
        label_counts=counts,
        scan=scanner(checked_recognisers([item.model_dump() for item in recognisers]), names=False),
        names_later=installed_model() is not None,
    )
    return [
        CheckInfo.model_validate(item | {"dismissed": dismissed.get(str(item["check"])) == item["signature"]})
        for item in (finding.as_dict() for finding in findings)
    ]


def shape_of_query(
    session: Session,
    tables: Sequence[Table],
    sql: str,
    aliases: dict[str, str] | None = None,
    dismissed: dict[str, str] | None = None,
    recognisers: Sequence[RecogniserInfo] = (),
) -> QueryShapeInfo:
    found = query_shape(tables, sql, SHAPE_LIMITS, aliases)
    quality = found.quality
    if quality is None or found.checked is None:
        return QueryShapeInfo(
            rows=found.rows, missing=found.missing, quality=None, largest_share=None, checks=None, example=[]
        )
    usable = quality.rows - quality.empty
    return QueryShapeInfo(
        rows=found.rows,
        missing=[],
        quality=QualityInfo.model_validate(quality, from_attributes=True),
        largest_share=quality.largest_label / usable if usable else None,
        checks=quick_checks(found, session, dismissed or {}, recognisers),
        example=chat_example(*found.example),
        checked=len(found.checked),
    )


def chat_example(messages: str | None, expected: str | None) -> list[ChatMessage]:
    turns = turns_of(messages) or ()
    found = [ChatMessage(role=turn.role, content=turn.content) for turn in turns]
    return [*found, ChatMessage(role="assistant", content=expected)] if found and expected else found


def preview_of(
    tables: Sequence[Table],
    aliases: dict[str, str],
    sql: str,
    limit: int = PREVIEW_ROWS,
    steps: Sequence[Step] = (),
    context: Context | None = None,
) -> PreviewResponse:
    quality = assess(tables, sql, aliases)
    rows = example_rows(tables, sql, aliases, limit)
    counts = label_counts(tables, sql, LABEL_COUNTS, aliases)
    if steps and context is not None:
        rows = apply_steps(rows, steps, context).rows[:limit]
        counts = scrubbed_counts(counts, steps, context)
    return PreviewResponse(
        rows=[PreviewRow(input=text, label=expected) for _, text, expected in rows],
        quality=QualityInfo.model_validate(quality, from_attributes=True),
        labels=sorted(label for label, _ in counts),
        label_counts=[LabelCount(label=label, rows=size) for label, size in counts],
        example=first_example(rows),
    )


def dataset_preview_of(
    settings: Settings, store: ArtifactStore, dataset: Dataset, limit: int = PREVIEW_ROWS
) -> PreviewResponse:
    tables, aliases = dataset_tables(settings, store, dataset)
    context = step_context(settings, dataset.recognisers)
    return preview_of(tables, aliases, dataset_sql(dataset), limit, dataset.steps or [], context)


@router.get("/sources", dependencies=[Depends(builder)], summary="List sources")
def list_sources(session: SessionDep, settings: SettingsDep, store: StoreDep) -> list[SourceSummary]:
    found = session.scalars(select(Source).order_by(Source.id.desc()))
    return [source_summary(settings, store, source) for source in found]


OVER_LIMIT: dict[int | str, dict[str, Any]] = {
    409: {"model": OverLimitInfo, "description": "The query returns more rows than the limit"}
}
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


RUN_DESCRIPTION = (
    "Name the run to replace it: a newer request with the same run stops this one, so a live preview never queues "
    f"work. A stopped run answers 409. At most {PREVIEW_SLOTS} previews run on the server at once, the rows, shape "
    f"and count of one page (runs named page.rows, page.shape and page.count, up to {RUNS_PER_PAGE}) counting as one; "
    f"another waits up to {PREVIEW_WAIT_SECONDS:g} seconds for a turn, then answers 503. All previews together use "
    "at most a quarter of the server's memory, split evenly over every run that can be going at once, and half its "
    "cores, split over the slots; a run that needs more memory spills to disk, then answers 422."
)


@contextmanager
def previewing(run: str | None) -> Iterator[None]:
    try:
        with running(current_actor(), run):
            yield
    except PreviewsBusy as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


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


@router.get("/datasets", dependencies=[Depends(builder)], summary="List datasets")
def list_datasets(session: SessionDep, settings: SettingsDep, store: StoreDep) -> list[DatasetSummary]:
    found = session.scalars(select(Dataset).order_by(Dataset.name))
    return [dataset_summary(settings, store, dataset) for dataset in found]


@router.post(
    "/datasets",
    status_code=201,
    responses={409: {"model": NameTakenInfo}},
    dependencies=[Depends(builder)],
    summary="Create a dataset",
)
def create_dataset(body: DatasetCreate, session: SessionDep, settings: SettingsDep, store: StoreDep) -> DatasetSummary:
    tags = user_tags(body.tags or [])
    first = body.source_ids[0] if body.source_ids else body.source_id
    source = get_source(session, first) if first is not None else None
    if source is None and body.sql is None:
        raise ConflictError("pick a source, or write SQL over the sources")
    folder = folder_or_root(session, body.folder_id)
    require_free_dataset_name(session, body.name, folder)
    if source is not None:
        require_rows(settings, store, source)
    mapping = MappingUpdate(
        source_id=body.source_id,
        source_ids=body.source_ids,
        input_column=body.input_column,
        label_column=body.label_column,
        mapping=body.mapping,
        template=body.template,
        skip_empty=body.skip_empty,
        cleanup=body.cleanup,
        sql=body.sql,
        steps=body.steps,
        recognisers=body.recognisers,
    )
    requested = mapping.sql is not None or requested_map(mapping) is not None
    dataset = add_dataset(session, settings, store, body.name, None if requested else source, folder)
    if requested and source is not None:
        dataset.source = source
        dataset.sources = [source]
    dataset.description = (body.description or "").strip() or None
    dataset.tags = tags or None
    apply_step_choices(dataset, body.steps, body.recognisers)
    if requested:
        apply_mapping(session, settings, store, dataset, mapping)
    version_if_mapped(session, settings, dataset, sample_of(body.sample))
    session.commit()
    return dataset_summary(settings, store, dataset)


@router.get("/datasets/{slug}", dependencies=[Depends(builder)], summary="Read a dataset")
def read_dataset(slug: str, session: SessionDep, settings: SettingsDep, store: StoreDep) -> DatasetSummary:
    return dataset_summary(settings, store, get_dataset(session, slug))


@router.patch(
    "/datasets/{slug}",
    responses={409: {"model": NameTakenInfo}},
    dependencies=[Depends(builder)],
    summary="Rename or describe a dataset",
)
def update_dataset(
    slug: str, body: CatalogueUpdate, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> DatasetSummary:
    dataset = get_dataset(session, slug)
    if body.name is not None:
        require_free_dataset_name(session, body.name, folder_or_root(session, dataset.folder_id), keep=dataset)
    describe_item(dataset, body)
    session.commit()
    return dataset_summary(settings, store, dataset)


@router.put("/datasets/{slug}/mapping", dependencies=[Depends(builder)], summary="Change a dataset's mapping")
def update_dataset_mapping(
    slug: str, body: MappingUpdate, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> DatasetSummary:
    dataset = get_dataset(session, slug)
    apply_mapping(session, settings, store, dataset, body)
    take_version(session, settings, dataset, sample_of(body.sample))
    cleanup(session, settings)
    session.commit()
    return dataset_summary(settings, store, dataset)


SCHEMA_DESCRIPTION = (
    "Compares the columns of the sources a query or picked columns read with the columns the dataset's latest version "
    "recorded: columns gone, new or of another type, whether the query reads them, a likely replacement for each "
    "column it reads that is gone (a new column of the same type with a similar name or values), and one note "
    "saying what to do. Null when nothing changed or the latest version recorded no columns."
)


def checked_sources(session: Session, dataset: Dataset, body: SchemaCheckRequest) -> list[Source]:
    if body.mapping is not None and body.source_ids:
        return [get_source(session, source_id) for source_id in dict.fromkeys(body.source_ids)]
    if body.sql and body.sql.strip():
        return sources_in(session, body.sql, dataset.sources)
    return list(dataset.sources)


@router.post(
    "/datasets/{slug}/schema",
    dependencies=[Depends(builder)],
    summary="Check a dataset draft against its sources' columns",
    description=SCHEMA_DESCRIPTION,
)
def dataset_schema(
    slug: str, body: SchemaCheckRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SchemaChangeInfo | None:
    dataset = get_dataset(session, slug)
    mapping = column_map(body.mapping) if body.mapping is not None else None
    sql = None if mapping is not None else body.sql
    try:
        tables = tables_of(settings, store, checked_sources(session, dataset, body))
        found = schema_change_of(session, settings, dataset, tables, sql, mapping, known_shape(tables))
    except (SourceError, ConnectionProblem, PolicyError):
        return None
    return schema_change_info(found, sql) if found is not None else None


def swapped_query(
    dataset: Dataset, sources: Sequence[Source], tables: Sequence[Table], column: str, replacement: str
) -> None:
    mapping = mapping_of(dataset)
    if column.lower() not in usage_of(dataset.sql, mapping):
        raise ConflictError(f"{dataset.name} does not read a column called {column}")
    if mapping is not None:
        swapped = swapped_map(mapping, column, replacement)
        sql = mapped_sql(swapped, sources, tables)
        check_mapping(tables, {}, sql)
        dataset.template = stored(checked(swapped))
    else:
        sql = swapped_sql(dataset_sql(dataset), column, replacement)
        check_mapping(tables, aliases_for(sources), sql)
    dataset.sql = sql
    dataset.updated_at = now()


@router.post(
    "/datasets/{slug}/schema/swap",
    responses=OVER_LIMIT,
    dependencies=[Depends(builder)],
    summary="Read a new column in place of one that is gone",
    description="Changes the dataset's picked columns or SQL to read `replacement` wherever it read `column`, then "
    "saves the next version, as saving the query does.",
)
def swap_dataset_column(
    slug: str, body: ColumnSwapRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> DatasetSummary:
    dataset = get_dataset(session, slug)
    sources = list(dataset.sources)
    tables = tables_of(settings, store, sources)
    names = {column.name.lower(): column.name for table in tables for column in cached_describe(table)[0]}
    replacement = names.get(body.replacement.lower())
    if replacement is None:
        raise ConflictError(f"the sources have no column called {body.replacement}")
    swapped_query(dataset, sources, tables, body.column, replacement)
    take_version(session, settings, dataset)
    cleanup(session, settings)
    session.commit()
    return dataset_summary(settings, store, dataset)


@router.get("/datasets/{slug}/preview", dependencies=[Depends(builder)], summary="Preview a dataset's rows")
def dataset_preview(
    slug: str,
    session: SessionDep,
    settings: SettingsDep,
    store: StoreDep,
    rows: int = Query(PREVIEW_ROWS, ge=1, le=MORE_ROWS),
) -> PreviewResponse:
    dataset = get_dataset(session, slug)
    try:
        return dataset_preview_of(settings, store, dataset, rows)
    except SourceError as error:
        raise SourceError(lost_column(settings, store, dataset) or without_context(str(error))) from error


def dataset_rows(settings: Settings, store: ArtifactStore, dataset: Dataset) -> list[ExampleRow]:
    if not dataset.sql or not dataset.sources:
        return []
    try:
        tables, aliases = dataset_tables(settings, store, dataset)
        return example_rows(tables, dataset_sql(dataset), aliases, OUTPUT_ROWS)
    except (SourceError, ConnectionProblem, PolicyError):
        return []


def dataset_answers(settings: Settings, store: ArtifactStore, dataset: Dataset) -> list[str]:
    return [expected for _, _, expected in dataset_rows(settings, store, dataset) if expected]


@router.get(
    "/datasets/{slug}/output", dependencies=[Depends(builder)], summary="Suggest the output a model on a dataset gives"
)
def dataset_output(slug: str, session: SessionDep, settings: SettingsDep, store: StoreDep) -> OutputSuggestion:
    dataset = get_dataset(session, slug)
    if not dataset.sql:
        return OutputSuggestion(contract=contract_info(FREE_TEXT), basis=NO_ANSWER_COLUMN, preset="general")
    latest = latest_version(dataset)
    rows = dataset_rows(settings, store, dataset)
    found = suggested_contract(latest.labels if latest else [], [expected for _, _, expected in rows if expected])
    pairs = [(text, expected) for _, text, expected in rows if text and expected]
    if found.contract == FREE_TEXT and sql_answers([expected for _, expected in pairs]):
        return OutputSuggestion(contract=contract_info(FREE_TEXT), basis=SQL_BASIS, preset="sql")
    if found.contract == FREE_TEXT and rewrites_inputs(pairs):
        return OutputSuggestion(contract=contract_info(FREE_TEXT), basis=REWRITE_BASIS, preset="rewrite")
    return OutputSuggestion(contract=contract_info(found.contract), basis=found.basis, preset=found.preset)


@router.post(
    "/datasets/{slug}/query",
    dependencies=[Depends(builder)],
    summary="Run SQL over a dataset's sources",
    description=RUN_DESCRIPTION,
)
def dataset_query(
    slug: str, body: QueryRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> QueryResponse:
    dataset = get_dataset(session, slug)
    sources = sources_in(session, body.sql, dataset.sources)
    with previewing(body.run):
        return query_rows(tables_of(settings, store, sources), body.sql, aliases_for(dataset.sources), body.rows)


@router.post(
    "/datasets/{slug}/query/shape",
    dependencies=[Depends(builder)],
    summary="Count a dataset query's rows and run the quick checks",
    description="As POST /api/query/shape, reading the dataset's sources by their old names too and marking the "
    f"checks dismissed on the dataset. {RUN_DESCRIPTION}",
)
def dataset_query_shape(
    slug: str, body: QueryShapeRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> QueryShapeInfo:
    dataset = get_dataset(session, slug)
    sources = sources_in(session, body.sql, dataset.sources)
    with previewing(body.run):
        return shape_of_query(
            session,
            tables_of(settings, store, sources),
            body.sql,
            aliases_for(dataset.sources),
            dataset.dismissed or {},
            body.recognisers,
        )


def viewpoint(
    session: Session, rows: Sequence[ExampleRow], preset: str | None, model: str | None, dataset: Dataset | None
) -> Viewpoint:
    if model:
        return model_view(get_model(session, model))
    if preset:
        return preset_view(preset, rows)
    if dataset is not None and dataset.models:
        return model_view(min(dataset.models, key=lambda item: item.name.casefold()))
    return preset_view(suggested_preset(rows), rows)


def transcripts_info(
    session: Session,
    settings: Settings,
    raw: Sequence[ExampleRow],
    body: TranscriptsRequest,
    dataset: Dataset | None,
) -> TranscriptsInfo:
    steps = step_configs(body.steps)
    context = Context(
        faker=Faker(settings.secret(FAKE_KEY)),
        recognisers=checked_recognisers([item.model_dump() for item in body.recognisers]),
    )
    applied = apply_steps(raw, steps, context)
    view = viewpoint(session, applied.rows, body.preset, body.model, dataset)
    return TranscriptsInfo(
        rows=len(raw),
        preset=view.preset,
        model=view.model,
        system=view.instructions,
        steps=[AppliedStepInfo.model_validate(item.as_dict()) for item in applied.effects],
        transcripts=[
            TranscriptInfo.model_validate({"messages": item.messages, "changed_by": list(item.changed_by)})
            for item in transcripts(applied.rows, view, applied.changed_by)
        ],
    )


TRANSCRIPTS_DESCRIPTION = (
    f"Runs the query on its first {TRANSCRIPT_ROWS} rows, applies the built-in steps sent, and returns the first "
    f"{SHOWN} examples as the chat a model trains on: the system prompt of the model (or preset) first, then the "
    "turns and the answer. With neither, the first model on the dataset or the preset its answers suggest. "
    f"{RUN_DESCRIPTION}"
)


@router.post(
    "/query/transcripts",
    dependencies=[Depends(builder)],
    summary="Preview a query's examples as training chats",
    description=TRANSCRIPTS_DESCRIPTION,
)
def any_query_transcripts(
    body: TranscriptsRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> TranscriptsInfo:
    sources = sources_in(session, body.sql)
    with previewing(body.run):
        raw = example_rows(tables_of(settings, store, sources), body.sql, limit=TRANSCRIPT_ROWS)
    return transcripts_info(session, settings, raw, body, None)


@router.post(
    "/datasets/{slug}/query/transcripts",
    dependencies=[Depends(builder)],
    summary="Preview a dataset query's examples as training chats",
    description=f"As POST /api/query/transcripts, reading the dataset's sources by their old names too. "
    f"{TRANSCRIPTS_DESCRIPTION}",
)
def dataset_query_transcripts(
    slug: str, body: TranscriptsRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> TranscriptsInfo:
    dataset = get_dataset(session, slug)
    sources = sources_in(session, body.sql, dataset.sources)
    with previewing(body.run):
        raw = example_rows(tables_of(settings, store, sources), body.sql, aliases_for(dataset.sources), TRANSCRIPT_ROWS)
    return transcripts_info(session, settings, raw, body, dataset)


@router.delete(
    "/datasets/{slug}",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Delete a dataset",
    description="Refused with 409 while a training or scoring job of a model on it is queued or running.",
)
def delete_dataset(slug: str, session: SessionDep, settings: SettingsDep) -> None:
    dataset = get_dataset(session, slug)
    lock = dataset_delete_lock(dataset)
    if lock is not None:
        raise ConflictError(lock)
    target, name = f"dataset:{dataset.slug}", dataset.name
    released = remove_dataset(session, dataset)
    detail = {"name": name, "models": released}
    session.add(AuditEvent(actor=current_actor(), action="dataset.delete", target=target, detail=detail))
    cleanup(session, settings)
    session.commit()


@router.get("/datasets/{slug}/versions", dependencies=[Depends(builder)], summary="List a dataset's versions")
def list_dataset_versions(slug: str, session: SessionDep) -> list[DatasetVersionInfo]:
    return [
        dataset_version_info(dataset_version, samples=True)
        for dataset_version in versions_of(get_dataset(session, slug))
    ]


@router.post(
    "/datasets/{slug}/versions",
    status_code=201,
    responses=OVER_LIMIT,
    dependencies=[Depends(builder)],
    summary="Save a dataset version",
    description="Refused with 409 and the row counts when the query returns more rows than the limit; send a sample "
    "to save a random sample instead. A sample is audited as dataset.sample, and a full version that follows a "
    "sample as dataset.full.",
)
def save_dataset_version(
    slug: str, session: SessionDep, settings: SettingsDep, body: DatasetVersionRequest | None = None
) -> DatasetVersionInfo:
    request = body or DatasetVersionRequest()
    dataset_version = take_version(session, settings, get_dataset(session, slug), sample_of(request.sample))
    cleanup(session, settings)
    session.commit()
    return dataset_version_info(dataset_version, samples=True)


def get_dataset_version(session: Session, dataset_version_id: int) -> DatasetVersion:
    found = session.get(DatasetVersion, dataset_version_id)
    if found is None:
        raise NotFoundError(f"no dataset version {dataset_version_id}")
    return found


@router.get(
    "/dataset-versions/{dataset_version_id}/stats",
    dependencies=[Depends(builder)],
    summary="Describe the rows a dataset version holds",
    description="Row, empty and duplicate counts and rows per label of the saved rows, the ones a model trains on.",
)
def dataset_version_stats(dataset_version_id: int, session: SessionDep, store: StoreDep) -> DatasetVersionStats:
    found = get_dataset_version(session, dataset_version_id)
    quality, counts = saved_quality(dataset_version_location(session, store, found), LABEL_COUNTS)
    return DatasetVersionStats(
        quality=QualityInfo.model_validate(quality, from_attributes=True),
        label_counts=[LabelCount(label=label, rows=size) for label, size in counts],
    )


@router.get(
    "/dataset-versions/{dataset_version_id}/rows",
    dependencies=[Depends(builder)],
    summary="Read the rows a dataset version holds",
    description="A page of the saved rows in stored order, with the column types and one training example.",
)
def dataset_version_rows(
    dataset_version_id: int,
    session: SessionDep,
    store: StoreDep,
    rows: int = Query(PREVIEW_ROWS, ge=1, le=MORE_ROWS),
    offset: int = Query(0, ge=0),
) -> DatasetVersionRows:
    found = get_dataset_version(session, dataset_version_id)
    saved = saved_rows(dataset_version_location(session, store, found), offset, rows)
    return DatasetVersionRows(
        columns=[ColumnInfo(name=name, type=kind) for name, kind in saved.columns],
        rows=[PreviewRow(input=text, label=expected) for _, text, expected in saved.rows],
        total=saved.total,
        offset=offset,
        example=chat_example(*saved.example),
    )


@router.get(
    "/dataset-versions/{dataset_version_id}/transcripts",
    dependencies=[Depends(builder)],
    summary="Show a dataset version's examples as training chats",
    description=f"The first {SHOWN} saved examples as the chat a model trains on, after the version's built-in "
    "steps: the system prompt of the model (or preset) first, then the turns and the answer.",
)
def dataset_version_transcripts(
    dataset_version_id: int,
    session: SessionDep,
    store: StoreDep,
    preset: str | None = Query(None, max_length=64),
    model: str | None = Query(None, max_length=200),
) -> TranscriptsInfo:
    found = get_dataset_version(session, dataset_version_id)
    saved = saved_rows(dataset_version_location(session, store, found), 0, TRANSCRIPT_ROWS)
    view = viewpoint(session, saved.rows, preset, model, found.dataset)
    return TranscriptsInfo(
        rows=len(saved.rows),
        preset=view.preset,
        model=view.model,
        system=view.instructions,
        transcripts=[
            TranscriptInfo.model_validate({"messages": item.messages, "changed_by": []})
            for item in transcripts(saved.rows, view)
        ],
    )


@router.get(
    "/dataset-versions/{dataset_version_id}/diff/{other_id}",
    dependencies=[Depends(builder)],
    summary="Compare two dataset versions",
    description="Rows added, removed, relabelled and unchanged, and rows per label in each. Rows match by their "
    "input after trimming spaces; rows with an empty input or label are left out.",
)
def diff_dataset_versions(
    dataset_version_id: int, other_id: int, session: SessionDep, store: StoreDep
) -> DatasetVersionDiff:
    before, after = get_dataset_version(session, dataset_version_id), get_dataset_version(session, other_id)
    found = compare(dataset_version_location(session, store, before), dataset_version_location(session, store, after))
    return DatasetVersionDiff(
        before=dataset_version_info(before),
        after=dataset_version_info(after),
        added=found.added,
        removed=found.removed,
        relabelled=found.relabelled,
        unchanged=found.unchanged,
        labels=[LabelShiftInfo(label=item.label, before=item.before, after=item.after) for item in found.labels],
        columns=version_columns(before, after),
    )


def version_columns(before: DatasetVersion, after: DatasetVersion) -> list[ColumnChangeInfo] | None:
    if not before.source_columns or not after.source_columns:
        return None
    usage = usage_of(after.sql, None)
    return [column_change_info(change) for change in column_changes(before.source_columns, after.source_columns, usage)]


@router.get(
    "/dataset-versions/{dataset_version_id}/diff/{other_id}/rows",
    dependencies=[Depends(builder)],
    summary="Page the rows that changed between two dataset versions",
    description="Added, removed and relabelled rows, in that order and then by input. `change` keeps some kinds, "
    "`search` keeps rows whose input or labels contain it, ignoring case; the counts per kind follow the search.",
)
def diff_dataset_version_rows(
    dataset_version_id: int,
    other_id: int,
    session: SessionDep,
    store: StoreDep,
    change: Annotated[list[ChangeKind] | None, Query()] = None,
    search: str = Query("", max_length=200),
    offset: int = Query(0, ge=0),
    rows: int = Query(DIFF_ROWS, ge=1, le=MORE_ROWS),
) -> DatasetVersionDiffRows:
    before, after = get_dataset_version(session, dataset_version_id), get_dataset_version(session, other_id)
    found = changed_rows(
        dataset_version_location(session, store, before),
        dataset_version_location(session, store, after),
        kinds=change or CHANGE_KINDS,
        search=search,
        offset=offset,
        limit=rows,
    )
    return DatasetVersionDiffRows(
        rows=[ChangedRowInfo.model_validate(item, from_attributes=True) for item in found.rows],
        total=found.total,
        offset=offset,
        counts=ChangeCounts.model_validate(found.counts),
    )


def data_settings(limits: DataLimits) -> DataSettings:
    locked = provision.provided("data").sources
    return DataSettings.model_validate(
        asdict(limits) | {"checks_off": list(limits.checks_off), "locked": locked, "names_model": installed_model()}
    )


@router.put(
    "/datasets/{slug}/checks/{check}/dismissal",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Dismiss a data check",
)
def dismiss_check(slug: str, check: CheckName, body: DismissRequest, session: SessionDep) -> None:
    dataset = get_dataset(session, slug)
    dataset.dismissed = (dataset.dismissed or {}) | {check: body.signature}
    session.commit()


@router.delete(
    "/datasets/{slug}/checks/{check}/dismissal",
    status_code=204,
    dependencies=[Depends(builder)],
    summary="Restore a dismissed data check",
)
def restore_check(slug: str, check: CheckName, session: SessionDep) -> None:
    dataset = get_dataset(session, slug)
    dataset.dismissed = {name: value for name, value in (dataset.dismissed or {}).items() if name != check} or None
    session.commit()


@router.get("/settings/data", dependencies=[Depends(builder)], summary="Read data settings")
def read_data_settings(session: SessionDep) -> DataSettings:
    return data_settings(load_limits(session))


@router.put("/settings/data", dependencies=[Depends(admin)], summary="Change data settings")
def update_data_settings(body: DataSettingsUpdate, session: SessionDep, settings: SettingsDep) -> DataSettings:
    limits = save_limits(session, body.model_dump(exclude_none=True))
    cleanup(session, settings)
    session.commit()
    return data_settings(limits)
