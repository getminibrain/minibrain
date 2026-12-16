import codecs
import hashlib
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session, object_session

from minibrain.artifacts import CHUNK, ArtifactStore, Packing
from minibrain.connections.store import get_connection, resolve
from minibrain.connections.vault import VaultError, seal, unseal
from minibrain.data.delta import DELTA, LOG, delta_state, local_path, refuse_remote
from minibrain.data.encoding import EncodingCheck, is_text, transcode, transcoded
from minibrain.data.folders import FolderScan, allowed_roots, check_folder, detect_format, inside, scan, top_of
from minibrain.data.https_json import (
    HTTPS_SOURCE,
    JSON_FORMAT,
    HttpsRequest,
    HttpsRows,
    check_header_name,
    check_json_path,
    check_url,
    https_state,
    origin_of,
)
from minibrain.data.limits import load_limits
from minibrain.data.mapping import ColumnMap, mapping_sql, missing_columns, stored
from minibrain.data.names import free_name, same_name
from minibrain.data.proposal import profiles_of, propose
from minibrain.data.remote import (
    DATABASE,
    ICEBERG,
    REMOTE_KINDS,
    S3_SOURCE,
    RemoteState,
    S3Reader,
    cached,
    check_column,
    check_query,
    check_table,
    database_state,
    iceberg_state,
    require_kind,
    s3_state,
)
from minibrain.data.sources import (
    READERS,
    SOURCE_TABLE,
    ColumnSummary,
    SourceError,
    Table,
    describe,
    stage,
    stage_files,
    statement_tables,
    table_name_base,
)
from minibrain.data.transcoded import (
    fallback_staging,
    folder_build,
    folder_encodings,
    overall,
    s3_build,
    s3_encodings,
)
from minibrain.policy import PolicyError
from minibrain.policy import load as load_policy
from minibrain.registry.files import ArtifactKind, register
from minibrain.registry.models import Artifact, Dataset, DatasetFolder, DatasetVersion, Model, Source, Version, now
from minibrain.registry.service import ConflictError, NameTakenError, NotFoundError, slugify
from minibrain.settings import Settings

LABEL_NAMES = ("label", "category", "intent", "class", "target", "topic", "tag")
ANSWER_NAMES = ("answer", "response", "output", "completion", "reply", "expected", "fields", "sql")
FOLDER = "folder"
UPLOAD = "upload"
BLANK_BYTES = b" \t\r\n\xef\xbb\xbf"
WHITESPACE = b" \t\r\n"
EMPTY_ARRAY = b"[]"
JSON_READERS = frozenset(READERS[suffix] for suffix in (".json", ".jsonl", ".ndjson"))


class Outcome(StrEnum):
    CREATED = "created"
    REPLACED = "replaced"
    EXISTING = "existing"


class NameTaken(StrEnum):
    KEEP_BOTH = "keep_both"
    REPLACE = "replace"
    FAIL = "fail"


@dataclass(frozen=True)
class Added:
    source: Source
    outcome: Outcome


def staging_key(artifact_id: str, filename: str) -> str:
    return f"{artifact_id}{Path(filename).suffix.lower()}"


def staged_utf8(store: ArtifactStore, artifact_id: str, filename: str, encoding: str, target: Path) -> None:
    suffix = Path(filename).suffix.lower()
    plain = target.parent / Path(filename).name
    with store.open(artifact_id) as stream, plain.open("wb") as out:
        transcode(stream, out, encoding)
    stage_files([str(plain)], READERS[suffix], filename, target)


def staging_of(store: ArtifactStore, source: Source) -> str:
    artifact_id = str(source.artifact_id)
    key = staging_key(artifact_id, source.filename)
    encoding = source.encoding
    if encoding is not None and transcoded(encoding):
        return store.staged(key, lambda target: staged_utf8(store, artifact_id, source.filename, encoding, target))
    return store.staged(key, lambda target: stage(store.url(artifact_id, source.filename), target))


def allowed_folder(source: Source) -> Path:
    session = object_session(source)
    if session is None or source.path is None:
        raise SourceError(f"{source.name} has no folder")
    resolved = Path(source.path).resolve()
    if not inside(resolved, allowed_roots(session)):
        raise SourceError(f"{source.path} is no longer in the folders minibrain may read (Settings, Data)")
    return resolved


def folder_scan(source: Source) -> FolderScan:
    root = allowed_folder(source)
    session = object_session(source)
    top = top_of(root, allowed_roots(session)) if session is not None else root
    return scan(root, source.format or detect_format(root), top)


def delta_of(source: Source) -> RemoteState:
    return delta_state(allowed_folder(source))


def https_context(source: Source) -> str:
    return f"minibrain.source.{source.id}"


def allowed_url(session: Session, name: str, url: str) -> None:
    policy = load_policy(session)
    try:
        policy.outbound(url)
    except PolicyError as error:
        hint = ". An admin adds it under Settings, Network, Allowed hosts" if policy["network"] == "allowlist" else ""
        raise PolicyError(f"{name}: {error}{hint}") from error


def header_value(settings: Settings, source: Source) -> str | None:
    if not source.header_name or not source.secret:
        return None
    try:
        return unseal(settings, source.secret, https_context(source))
    except VaultError as error:
        raise SourceError(f"{source.name}: the header value {error}") from error


def https_request(settings: Settings, source: Source) -> HttpsRequest:
    return HttpsRequest(source.path or "", source.json_path, source.header_name, header_value(settings, source))


def https_of(settings: Settings, source: Source) -> RemoteState:
    session = object_session(source)
    if session is None:
        raise SourceError(f"{source.name} is not loaded")
    allowed_url(session, source.name, source.path or "")
    request = https_request(settings, source)
    limit = load_limits(session).row_limit
    key = (source.id, HTTPS_SOURCE, source.path, source.json_path, source.header_name, source.secret, limit)
    return cached(key, lambda: https_state(request, limit, source.name))


def https_table(store: ArtifactStore, source: Source, state: RemoteState) -> Table:
    reader = state.reader
    if not isinstance(reader, HttpsRows):
        raise SourceError(f"{source.name} could not be read")
    staging = fallback_staging(store, source.table_name, state.fingerprint, reader.build)
    return Table(name=source.table_name, staging=staging, fingerprint=state.fingerprint)


def remote_state(settings: Settings, source: Source) -> RemoteState:
    session = object_session(source)
    if session is None or source.connection is None:
        raise SourceError(f"{source.name} has no connection")
    connection = resolve(session, settings, source.connection)
    key = (
        source.id,
        source.connection.id,
        source.connection.updated_at,
        source.path,
        source.format,
        source.query,
        source.change_column,
    )
    if source.kind == S3_SOURCE:
        return cached(key, lambda: s3_state(connection, source.path or "", source.format))
    if source.kind == ICEBERG:
        return cached(key, lambda: iceberg_state(connection, source.path or ""))
    return cached(key, lambda: database_state(connection, source.path, source.query, source.change_column))


def note_encoding(source: Source, encodings: list[str]) -> str | None:
    found = overall(encodings) if encodings else None
    if source.encoding != found:
        source.encoding = found
    return found


def s3_table(store: ArtifactStore, source: Source, state: RemoteState) -> Table:
    reader = state.reader
    if not isinstance(reader, S3Reader) or state.format is None:
        return Table(name=source.table_name, fingerprint=state.fingerprint, remote=reader)
    encodings = s3_encodings(reader, state.format)
    if not transcoded(note_encoding(source, encodings)):
        return Table(name=source.table_name, fingerprint=state.fingerprint, remote=reader)
    build = s3_build(reader, state.format, encodings)
    staging = fallback_staging(store, source.table_name, state.fingerprint, build)
    return Table(name=source.table_name, staging=staging, fingerprint=state.fingerprint)


def folder_table(store: ArtifactStore, source: Source) -> Table:
    found = folder_scan(source)
    encodings = folder_encodings(found)
    if transcoded(note_encoding(source, encodings)):
        staging = fallback_staging(store, source.table_name, found.fingerprint, folder_build(found, encodings))
        return Table(name=source.table_name, staging=staging, fingerprint=found.fingerprint)
    return Table(
        name=source.table_name,
        files=tuple(item.path for item in found.files),
        reader=READERS[found.format],
        fingerprint=found.fingerprint,
        watched=found.watched,
    )


def table_of(settings: Settings, store: ArtifactStore, source: Source) -> Table:
    if source.kind == HTTPS_SOURCE:
        return https_table(store, source, https_of(settings, source))
    if source.kind == S3_SOURCE:
        return s3_table(store, source, remote_state(settings, source))
    if source.kind in REMOTE_KINDS or source.kind == DELTA:
        state = delta_of(source) if source.kind == DELTA else remote_state(settings, source)
        return Table(name=source.table_name, fingerprint=state.fingerprint, remote=state.reader)
    if source.kind == FOLDER:
        return folder_table(store, source)
    return Table(name=source.table_name, staging=staging_of(store, source), fingerprint=fingerprint(settings, source))


def fingerprint(settings: Settings, source: Source) -> str:
    if source.kind == HTTPS_SOURCE:
        return https_of(settings, source).fingerprint
    if source.kind in REMOTE_KINDS:
        return remote_state(settings, source).fingerprint
    if source.kind == DELTA:
        return delta_of(source).fingerprint
    return folder_scan(source).fingerprint if source.kind == FOLDER else str(source.artifact_id)


def tables_of(settings: Settings, store: ArtifactStore, sources: Sequence[Source]) -> list[Table]:
    return [table_of(settings, store, source) for source in sources]


def aliases_for(sources: Sequence[Source]) -> dict[str, str]:
    return {SOURCE_TABLE: sources[0].table_name} if len(sources) == 1 else {}


def source_columns(settings: Settings, store: ArtifactStore, source: Source) -> list[str]:
    return [column.name for column in describe(table_of(settings, store, source))[0]]


def free_table_name(session: Session, name: str, keep: Source | None = None) -> str:
    base = table_name_base(name)
    taken = {found for found in session.scalars(select(Source.table_name)) if keep is None or found != keep.table_name}
    candidates = (base if number == 1 else f"{base}_{number}" for number in range(1, 10_000))
    return next(candidate for candidate in candidates if candidate not in taken)


def source_named(session: Session, name: str, keep: Source | None = None) -> Source | None:
    found = session.scalars(select(Source).order_by(Source.id))
    return next((source for source in found if source is not keep and same_name(source.name, name)), None)


def free_source_name(session: Session, name: str, keep: Source | None = None) -> str:
    return free_name(name, [source.name for source in session.scalars(select(Source)) if source is not keep])


def taken_error(session: Session, taken: Source, name: str, keep: Source | None = None) -> NameTakenError:
    return NameTakenError(
        f"There is already a source called {taken.name}", taken.name, free_source_name(session, name, keep), taken.id
    )


def require_free_source_name(session: Session, name: str, keep: Source | None = None) -> None:
    taken = source_named(session, name, keep)
    if taken is not None:
        raise taken_error(session, taken, name, keep)


def source_name(session: Session, typed: str | None, derived: str) -> str:
    wanted = (typed or "").strip()
    if not wanted:
        return free_source_name(session, derived)
    require_free_source_name(session, wanted)
    return wanted


def first_source(session: Session, *conditions: ColumnElement[bool]) -> Source | None:
    return session.scalar(select(Source).where(*conditions).order_by(Source.id).limit(1))


@dataclass(frozen=True)
class ContentFacts:
    digest: str
    encoding: str | None
    empty: bool


def content_facts(stream: BinaryIO, filename: str) -> ContentFacts:
    digest = hashlib.sha256()
    check = EncodingCheck() if is_text(filename) else None
    empty = True
    content = bytearray()
    while block := stream.read(CHUNK):
        digest.update(block)
        empty = empty and not block.strip(BLANK_BYTES)
        if len(content) <= len(EMPTY_ARRAY):
            content += block.removeprefix(codecs.BOM_UTF8) if not content else block
            content = bytearray(content.translate(None, WHITESPACE))
        if check is not None:
            check.feed(block)
    stream.seek(0)
    array = read_as(filename) in JSON_READERS and content == EMPTY_ARRAY
    return ContentFacts(digest.hexdigest(), check.result() if check is not None else None, empty or array)


def read_as(filename: str) -> str | None:
    return READERS.get(Path(filename).suffix.lower())


def same_upload(session: Session, digest: str, filename: str) -> Source | None:
    found = session.scalars(select(Source).where(Source.artifact_id == digest).order_by(Source.id))
    return next((source for source in found if read_as(source.filename) == read_as(filename)), None)


def store_upload(session: Session, store: ArtifactStore, filename: str, stream: BinaryIO, digest: str) -> Artifact:
    stored = store.put_stream(stream, digest)
    return register(session, stored.id, ArtifactKind.SOURCE, Packing.FILE, filename, stored.size)


def artifact_in_use(session: Session, artifact_id: str) -> bool:
    references = (Source.artifact_id, DatasetVersion.artifact_id, Version.adapter_artifact_id)
    return any(
        session.scalar(select(column).where(column == artifact_id).limit(1)) is not None for column in references
    )


def release_upload(session: Session, store: ArtifactStore, artifact_id: str | None, filename: str) -> None:
    session.flush()
    if artifact_id is None or artifact_in_use(session, artifact_id):
        return
    found = session.get(Artifact, artifact_id)
    if found is None or found.kind != ArtifactKind.SOURCE:
        return
    session.delete(found)
    store.delete(artifact_id)
    shutil.rmtree(store.staged_path(staging_key(artifact_id, filename)), ignore_errors=True)


def replace_upload(
    session: Session,
    store: ArtifactStore,
    source: Source,
    filename: str,
    stream: BinaryIO,
    digest: str,
    encoding: str | None,
) -> None:
    if source.kind != UPLOAD:
        raise ConflictError(f"{source.name} is not an uploaded file, so a file cannot replace it; keep both instead")
    previous, previous_name = source.artifact_id, source.filename
    artifact = store_upload(session, store, filename, stream, digest)
    source.filename = filename
    source.artifact_id = artifact.id
    source.size = artifact.size
    source.encoding = encoding
    release_upload(session, store, previous, previous_name)


def add_source(
    session: Session,
    store: ArtifactStore,
    filename: str,
    stream: BinaryIO,
    name_taken: NameTaken = NameTaken.KEEP_BOTH,
) -> Added:
    facts = content_facts(stream, filename)
    if facts.empty:
        raise SourceError(f"{filename} is empty: upload a file that has rows of data")
    digest, encoding = facts.digest, facts.encoding
    same = same_upload(session, digest, filename)
    if same is not None:
        return Added(same, Outcome.EXISTING)
    clash = source_named(session, filename)
    if clash is not None and name_taken == NameTaken.FAIL:
        raise taken_error(session, clash, filename)
    if clash is not None and name_taken == NameTaken.REPLACE:
        replace_upload(session, store, clash, filename, stream, digest, encoding)
        return Added(clash, Outcome.REPLACED)
    name = free_source_name(session, filename)
    artifact = store_upload(session, store, filename, stream, digest)
    source = Source(
        name=name,
        filename=filename,
        table_name=free_table_name(session, name),
        artifact_id=artifact.id,
        size=artifact.size,
        encoding=encoding,
    )
    session.add(source)
    session.flush()
    return Added(source, Outcome.CREATED)


def add_folder(session: Session, path: str, name: str | None, format: str | None) -> Added:
    root = check_folder(session, path)
    if (root / LOG).is_dir():
        raise SourceError(
            f"{root} is a Delta Lake table: add it as a Lakehouse table, so minibrain reads its current version "
            "rather than every file in it"
        )
    chosen = format or detect_format(root)
    if chosen not in READERS:
        raise SourceError("pick CSV, TSV, JSON, JSON Lines or Parquet")
    same = first_source(session, Source.kind == FOLDER, Source.path == str(root), Source.format == chosen)
    if same is not None:
        return Added(same, Outcome.EXISTING)
    found = scan(root, chosen)
    label = source_name(session, name, root.name or str(root))
    source = Source(
        name=label,
        filename=root.name or str(root),
        table_name=free_table_name(session, label),
        kind=FOLDER,
        path=str(root),
        format=chosen,
        size=found.size,
    )
    note_encoding(source, folder_encodings(found))
    session.add(source)
    session.flush()
    return Added(source, Outcome.CREATED)


def add_delta(session: Session, path: str, name: str | None) -> Added:
    refuse_remote(path)
    root = check_folder(session, local_path(path))
    same = first_source(session, Source.kind == DELTA, Source.path == str(root))
    if same is not None:
        return Added(same, Outcome.EXISTING)
    state = delta_state(root)
    label = source_name(session, name, root.name or str(root))
    source = Source(
        name=label,
        filename=root.name or str(root),
        table_name=free_table_name(session, label),
        kind=DELTA,
        path=str(root),
    )
    session.add(source)
    session.flush()
    describe(Table(name=source.table_name, fingerprint=state.fingerprint, remote=state.reader))
    return Added(source, Outcome.CREATED)


def add_remote(
    session: Session,
    settings: Settings,
    store: ArtifactStore,
    kind: str,
    connection_id: int,
    name: str | None,
    path: str | None = None,
    format: str | None = None,
    query: str | None = None,
    change_column: str | None = None,
) -> Added:
    connection = get_connection(session, connection_id)
    resolved = resolve(session, settings, connection)
    require_kind(kind, resolved)
    if format is not None and format not in READERS:
        raise SourceError("pick CSV, TSV, JSON, JSON Lines or Parquet")
    if kind == DATABASE:
        table = check_table(path) if path and path.strip() else None
        query = check_query(query, resolved.config.kind) if query and query.strip() else None
        if (table is None) == (query is None):
            raise SourceError("give either a table or a query")
        path, change_column = table, check_column(change_column)
        label = table or "query"
    else:
        path = (path or "").strip()
        label = path.rstrip("/").rsplit("/", 1)[-1] or path
    same = same_remote(session, kind, connection_id, path, format, query)
    if same is not None:
        return Added(same, Outcome.EXISTING)
    title = source_name(session, name, connection.name if label == "query" else label)
    source = Source(
        name=title,
        filename=label,
        table_name=free_table_name(session, title),
        kind=kind,
        connection=connection,
        path=path,
        format=format,
        query=query,
        change_column=change_column,
    )
    session.add(source)
    session.flush()
    state = remote_state(settings, source)
    source.size = state.size
    if kind == S3_SOURCE and source.format is None:
        source.format = state.format
    describe(table_of(settings, store, source))
    return Added(source, Outcome.CREATED)


def same_remote(
    session: Session, kind: str, connection_id: int, path: str | None, format: str | None, query: str | None
) -> Source | None:
    location = Source.path.is_not_distinct_from(path)
    if kind in (S3_SOURCE, ICEBERG) and path is not None:
        location = func.rtrim(Source.path, "/") == path.rstrip("/")
    conditions = [Source.kind == kind, Source.connection_id == connection_id, location]
    if kind == DATABASE:
        conditions.append(Source.query.is_not_distinct_from(query))
    if format is not None:
        conditions.append(Source.format == format)
    return first_source(session, *conditions)


@dataclass(frozen=True)
class HttpsChoice:
    url: str
    json_path: str | None = None
    header_name: str | None = None
    header_value: str | None = None


def checked_https(choice: HttpsChoice, keeps_value: bool) -> HttpsChoice:
    url = check_url(choice.url)
    json_path = check_json_path(choice.json_path)
    name = check_header_name(choice.header_name)
    value = (choice.header_value or "").strip() or None
    if name is None and value is not None:
        raise SourceError("give the header name for the header value, such as Authorization")
    if name is not None and value is None and not keeps_value:
        raise SourceError(f"give the value of the {name} header, or leave both header fields empty")
    return HttpsChoice(url, json_path, name, value)


def seal_header(settings: Settings, source: Source, value: str | None) -> None:
    if source.header_name is None:
        source.secret = None
    elif value is not None:
        try:
            source.secret = seal(settings, value, https_context(source))
        except VaultError as error:
            raise SourceError(f"the header value cannot be stored: {error}") from error


def add_https(
    session: Session, settings: Settings, store: ArtifactStore, choice: HttpsChoice, name: str | None
) -> Added:
    checked = checked_https(choice, keeps_value=False)
    allowed_url(session, name or checked.url, checked.url)
    same = first_source(
        session,
        Source.kind == HTTPS_SOURCE,
        Source.path == checked.url,
        Source.json_path.is_not_distinct_from(checked.json_path),
    )
    if same is not None:
        return Added(same, Outcome.EXISTING)
    label = checked.url.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1] or checked.url
    title = source_name(session, name, label)
    source = Source(
        name=title,
        filename=label,
        table_name=free_table_name(session, title),
        kind=HTTPS_SOURCE,
        path=checked.url,
        format=JSON_FORMAT,
        json_path=checked.json_path,
        header_name=checked.header_name,
    )
    session.add(source)
    session.flush()
    seal_header(settings, source, checked.header_value)
    state = https_of(settings, source)
    source.size = state.size
    describe(https_table(store, source, state))
    return Added(source, Outcome.CREATED)


def update_https(
    session: Session, settings: Settings, store: ArtifactStore, source: Source, choice: HttpsChoice
) -> Source:
    if source.kind != HTTPS_SOURCE:
        raise ConflictError(f"{source.name} is not an HTTPS JSON source")
    keeps = bool(source.secret) and choice.header_name is not None
    checked = checked_https(choice, keeps_value=keeps)
    saved = origin_of(source.path or "")
    if checked.header_name is not None and checked.header_value is None and origin_of(checked.url) != saved:
        raise SourceError(f"give the {checked.header_name} header value again: the saved one goes only to {saved}")
    allowed_url(session, source.name, checked.url)
    source.path = checked.url
    source.json_path = checked.json_path
    source.header_name = checked.header_name
    seal_header(settings, source, checked.header_value)
    state = https_of(settings, source)
    source.size = state.size
    describe(https_table(store, source, state))
    return source


RESERVED_SLUGS = frozenset({"new"})


def free_slug(session: Session, name: str) -> str:
    base = slugify(name) or "dataset"
    taken = set(session.scalars(select(Dataset.slug))) | RESERVED_SLUGS
    candidates = (base if number == 1 else f"{base}-{number}" for number in range(1, 10_000))
    return next(candidate for candidate in candidates if candidate not in taken)


def proposed_map(tables: Sequence[Table]) -> ColumnMap | None:
    found = propose(profiles_of(tables))
    return found.mapping if found.confident else None


ANSWER_VALUES = (2, 200)
ANSWER_CHARS = 40


def named(column: str, names: tuple[str, ...]) -> bool:
    return column.lower() in names


def could_answer(column: ColumnSummary, text: ColumnSummary) -> bool:
    low, high = ANSWER_VALUES
    short = column.average_length is not None and column.average_length <= ANSWER_CHARS
    return column is not text and short and low <= column.distinct <= high


def suggested_pair(columns: Sequence[ColumnSummary]) -> tuple[str | None, str | None]:
    texts = [column for column in columns if column.average_length]
    text = max(texts, key=lambda column: column.average_length or 0, default=None)
    if text is None:
        return None, None
    answers = [column for column in texts if could_answer(column, text)]
    answer = min(
        answers, key=lambda column: (not named(column.name, LABEL_NAMES + ANSWER_NAMES), column.distinct), default=None
    )
    return text.name, answer.name if answer is not None else None


def apply_map(dataset: Dataset, source: Source, mapping: ColumnMap | None, types: dict[str, str]) -> None:
    dataset.source = source
    dataset.sources = [source]
    dataset.template = stored(mapping) if mapping else None
    dataset.sql = mapping_sql(mapping, [source.table_name], types) if mapping else None
    dataset.updated_at = now()


def map_columns(
    settings: Settings, store: ArtifactStore, dataset: Dataset, source: Source, mapping: ColumnMap | None = None
) -> None:
    table = table_of(settings, store, source)
    types = {column.name: column.type for column in describe(table)[0]}
    chosen = mapping if mapping and not missing_columns(mapping, list(types)) else proposed_map([table])
    apply_map(dataset, source, chosen, types)


def add_dataset(
    session: Session,
    settings: Settings,
    store: ArtifactStore,
    name: str,
    source: Source | None,
    folder: DatasetFolder | None = None,
    mapping: ColumnMap | None = None,
) -> Dataset:
    dataset = Dataset(slug=free_slug(session, name), name=name, folder_id=folder.id if folder is not None else None)
    session.add(dataset)
    session.flush()
    if source is not None:
        map_columns(settings, store, dataset, source, mapping)
    return dataset


def sources_in(session: Session, sql: str, fallback: Sequence[Source] = ()) -> list[Source]:
    names = statement_tables(sql)
    found = [source for source in session.scalars(select(Source)) if source.table_name.lower() in names]
    if SOURCE_TABLE in names and len(fallback) == 1 and fallback[0] not in found:
        found.append(fallback[0])
    if not found:
        raise SourceError("the query reads no source: use one of the table names listed beside the editor")
    found.sort(key=lambda source: source.table_name)
    if SOURCE_TABLE in names and len(found) > 1:
        tables = ", ".join(source.table_name for source in found)
        raise SourceError(
            f"{SOURCE_TABLE} stands for the only source of a one-source query; with several sources, "
            f"use their table names: {tables}"
        )
    return found


def dataset_of(model: Model) -> Dataset:
    if model.dataset is None:
        raise ConflictError("upload a data file or pick a dataset first")
    return model.dataset


def dataset_sql(dataset: Dataset) -> str:
    if not dataset.sql:
        raise ConflictError("map an input column and a label column, or a messages column, first")
    return dataset.sql


def dataset_tables(settings: Settings, store: ArtifactStore, dataset: Dataset) -> tuple[list[Table], dict[str, str]]:
    return tables_of(settings, store, dataset.sources), aliases_for(dataset.sources)


def get_dataset(session: Session, slug: str) -> Dataset:
    found = session.scalar(select(Dataset).where(Dataset.slug == slug))
    if found is None:
        raise NotFoundError(f"no dataset called {slug}")
    return found


def get_source(session: Session, source_id: int) -> Source:
    found = session.get(Source, source_id)
    if found is None:
        raise NotFoundError(f"no source {source_id}")
    return found
