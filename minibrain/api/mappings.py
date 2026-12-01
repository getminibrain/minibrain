from collections.abc import Sequence

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from minibrain.api.access import builder
from minibrain.api.data import cached_describe, mapped_sql
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.mapping_schemas import (
    ColumnMapping,
    MappingParseRequest,
    MappingProposal,
    MappingReason,
    MappingSqlInfo,
    ProposalRequest,
    column_map,
    column_mapping,
)
from minibrain.api.schemas import Cleanup
from minibrain.artifacts import ArtifactStore
from minibrain.data.mapping import mapping_sql
from minibrain.data.mapping_parse import parse_mapping
from minibrain.data.proposal import profiles_of, propose
from minibrain.data.shared import get_dataset, get_source, sources_in, tables_of
from minibrain.data.sources import SOURCE_TABLE, SourceError, Table, statement_tables
from minibrain.presets import preset
from minibrain.registry.models import Source
from minibrain.settings import Settings

router = APIRouter(prefix="/api/data/mappings")


class MappingSqlRequest(BaseModel):
    source_ids: list[int] = Field(min_length=1, max_length=20)
    mapping: ColumnMapping
    cleanup: Cleanup | None = Field(default=None, description="Clean-up steps compiled after the picked columns.")


class MappingParsed(BaseModel):
    mapping: ColumnMapping | None
    source_ids: list[int] = Field(default_factory=list)
    cleanup: Cleanup = Field(default_factory=Cleanup, description="Clean-up steps the SQL ends with.")
    reason: str | None = Field(default=None, description="Why the SQL cannot be shown as picked columns.")


def picked_sources(session: Session, ids: Sequence[int]) -> list[Source]:
    return [get_source(session, source_id) for source_id in dict.fromkeys(ids)]


def all_columns(tables: Sequence[Table]) -> list[str]:
    return list(dict.fromkeys(column.name for table in tables for column in cached_describe(table)[0]))


@router.post(
    "/proposal",
    dependencies=[Depends(builder)],
    summary="Propose which columns are the input and the answer",
    description="Reads up to 200 rows sampled from the first 2,000 of the sources and proposes the input, the answer "
    "and, for chat data, the turns, with one line on each choice. Deterministic: the same rows give the same "
    "proposal. Without a preset it also says which preset the data looks like.",
)
def propose_mapping(
    body: ProposalRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> MappingProposal:
    if body.preset:
        preset(body.preset)
    tables = tables_of(settings, store, picked_sources(session, body.source_ids))
    found = propose(profiles_of(tables), body.preset or None)
    return MappingProposal(
        preset=found.preset,
        mapping=column_mapping(found.mapping) if found.mapping is not None else None,
        reasons=[MappingReason(role=item.role, columns=list(item.columns), text=item.text) for item in found.reasons],
        note=found.note,
    )


@router.post(
    "/sql",
    dependencies=[Depends(builder)],
    summary="Write the SQL of picked columns",
    description="The DuckDB SQL a dataset with these picked columns, filters and held-out rows saves, and the same "
    "SQL keeping the sources' other columns for the preview. The SQL passes the same sandbox as written SQL.",
)
def mapping_sql_of(
    body: MappingSqlRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> MappingSqlInfo:
    sources = picked_sources(session, body.source_ids)
    tables = tables_of(settings, store, sources)
    cleanup = body.cleanup.model_dump(exclude_none=True) if body.cleanup is not None else {}
    mapping = column_map(body.mapping, {key: str(value) for key, value in cleanup.items()})
    sql = mapped_sql(mapping, sources, tables)
    types = {column.name: column.type for table in tables for column in cached_describe(table)[0]}
    preview = mapping_sql(mapping, [source.table_name for source in sources], types, all_columns(tables))
    statement_tables(sql)
    return MappingSqlInfo(sql=sql, preview_sql=preview)


def known_columns(settings: Settings, store: ArtifactStore, sources: Sequence[Source]) -> dict[str, list[str]]:
    tables = tables_of(settings, store, sources)
    return {source.table_name: all_columns([table]) for source, table in zip(sources, tables, strict=True)}


@router.post(
    "/parse",
    dependencies=[Depends(builder)],
    summary="Read picked columns back from SQL",
    description="Whether SQL is simple enough to show as picked columns, filters and held-out rows, and if so which. "
    "The answer is checked by writing the SQL of the columns again and comparing the two queries' parsed forms, so "
    "a mapping is only returned when it means exactly what the SQL does.",
)
def parse_mapping_of(
    body: MappingParseRequest, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> MappingParsed:
    own = get_dataset(session, body.dataset).sources if body.dataset else []
    try:
        sources = sources_in(session, body.sql, own)
        known = known_columns(settings, store, sources)
    except SourceError as error:
        return MappingParsed(mapping=None, reason=str(error))
    aliases = {SOURCE_TABLE: own[0].table_name} if len(own) == 1 else {}
    parsed = parse_mapping(body.sql, known, aliases)
    if parsed.mapping is None:
        return MappingParsed(mapping=None, reason=parsed.reason)
    by_table = {source.table_name.lower(): source.id for source in sources}
    return MappingParsed(
        mapping=column_mapping(parsed.mapping),
        cleanup=Cleanup.model_validate(parsed.mapping.cleanup),
        source_ids=[by_table[table.lower()] for table in parsed.tables if table.lower() in by_table],
    )
