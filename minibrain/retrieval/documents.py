import hashlib
import json
import os
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.connections.s3 import filesystem
from minibrain.connections.store import get_connection, resolve
from minibrain.data.folders import MAX_FILES, allowed_roots, check_folder, top_of, walk
from minibrain.data.limits import load_limits
from minibrain.data.remote import hidden, listing, parse_s3, plain_message
from minibrain.data.shared import table_of
from minibrain.data.sources import SourceError, quote_identifier, run_query, select_from
from minibrain.data.watched import FOLDER_CHANGED, FolderChanged, Watched, verified, watch
from minibrain.registry.models import Source
from minibrain.retrieval import extract
from minibrain.retrieval.chunks import Break, is_document, is_packed, readable
from minibrain.retrieval.extract import Unreadable, size_problem
from minibrain.retrieval.reader_process import ReaderFailed, shared_reader
from minibrain.settings import Settings

FOLDER = "folder"
BUCKET = "bucket"
TABLE = "table"
FILES = "files"
MAX_DOCUMENT_BYTES = 5_000_000
GROUP_SPLIT = re.compile(r"[,;]")


class DocumentError(Exception):
    pass


class UnreadableDocument(DocumentError):
    pass


@dataclass(frozen=True)
class Document:
    key: str
    title: str
    location: str
    text: str
    access_groups: tuple[str, ...]
    breaks: tuple[Break, ...] = ()
    pages: int | None = None


@dataclass(frozen=True)
class Listed:
    key: str
    stamp: str | None
    read: Callable[[], Document | None]


def clean_groups(values: Sequence[Any]) -> tuple[str, ...]:
    found = {str(value).strip() for value in values if str(value).strip()}
    return tuple(sorted(found))


def parsed_groups(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, list | tuple):
        return clean_groups(value)
    text = str(value).strip()
    if text.startswith("["):
        try:
            found = json.loads(text)
        except json.JSONDecodeError:
            found = None
        if isinstance(found, list):
            return clean_groups(found)
    return clean_groups(GROUP_SPLIT.split(text))


def decoded(raw: bytes) -> str:
    return raw.decode("utf-8-sig", errors="replace")


def document_of(name: str, location: str, raw: bytes, groups: tuple[str, ...]) -> Document | None:
    try:
        found = shared_reader().read(name, raw) if is_packed(name) else readable(name, decoded(raw))
    except (Unreadable, ReaderFailed) as error:
        raise UnreadableDocument(str(error)) from error
    if not found.text:
        return None
    return Document(name, found.title, location, found.text, groups, found.breaks, found.pages)


def read_limit(name: str) -> int:
    return (extract.MAX_PACKED_BYTES if is_packed(name) else MAX_DOCUMENT_BYTES) + 1


def too_large(name: str, size: int, location: str) -> None:
    if is_packed(name):
        problem = size_problem(name, size)
        if problem is not None:
            raise DocumentError(f"{location} is {problem}")
    elif size > MAX_DOCUMENT_BYTES:
        raise DocumentError(f"{location} is larger than {MAX_DOCUMENT_BYTES // 1_000_000} MB; split it")


def folder_documents(session: Session, source: dict[str, Any]) -> Iterator[Listed]:
    try:
        root = check_folder(session, str(source["path"]))
    except SourceError as error:
        raise DocumentError(str(error)) from error
    groups = clean_groups(source.get("access_groups") or [])
    top = top_of(root, allowed_roots(session))
    count = 0
    for path, found in walk(root):
        if not is_document(path.name):
            continue
        count += 1
        if count > MAX_FILES:
            raise DocumentError(f"{root} has more than {MAX_FILES:,} documents; point at a narrower folder")
        relative = os.path.relpath(path, root)
        reader = folder_reader(path, relative, groups, watch([path], top))
        yield Listed(relative, f"{found.st_size}:{found.st_mtime_ns}", reader)


def folder_reader(
    path: Path, relative: str, groups: tuple[str, ...], watched: Watched
) -> Callable[[], Document | None]:
    def read() -> Document | None:
        try:
            with verified([watched]):
                with path.open("rb") as stream:
                    raw = stream.read(read_limit(relative))
                too_large(relative, len(raw), relative)
                return document_of(relative, relative, raw, groups)
        except FolderChanged:
            raise DocumentError(f"{relative}: {FOLDER_CHANGED}") from None

    return read


def bucket_documents(session: Session, settings: Settings, source: dict[str, Any]) -> Iterator[Listed]:
    try:
        connection = resolve(session, settings, get_connection(session, int(source["connection_id"])))
        bucket, rest = parse_s3(str(source["path"]), connection)
        found = listing(connection, bucket, rest)
    except Exception as error:
        raise DocumentError(plain_message(error)) from error
    fs = filesystem(connection)
    groups = clean_groups(source.get("access_groups") or [])
    entries = [
        (name, info)
        for name, info in sorted(found.items())
        if info.get("type", "file") == "file" and not hidden(name) and is_document(name)
    ]
    if len(entries) > MAX_FILES:
        raise DocumentError(f"{source['path']} holds more than {MAX_FILES:,} documents; narrow the path")
    prefix = f"{bucket}/"
    for name, info in entries:
        key = name.removeprefix(prefix)
        size = int(info.get("size") or 0)
        stamp = f"{size}:{info.get('ETag') or info.get('LastModified') or ''}"
        yield Listed(key, stamp, bucket_reader(fs, name, key, size, groups))


def bucket_reader(fs: Any, name: str, key: str, size: int, groups: tuple[str, ...]) -> Callable[[], Document | None]:
    def read() -> Document | None:
        too_large(key, size, key)
        raw = bytes(fs.cat_file(name, start=0, end=read_limit(key)))
        too_large(key, len(raw), key)
        return document_of(key, f"s3://{name}", raw, groups)

    return read


def files_documents(store: ArtifactStore, source: dict[str, Any]) -> Iterator[Listed]:
    groups = clean_groups(source.get("access_groups") or [])
    for item in source.get("files") or []:
        name, artifact = str(item["name"]), str(item["artifact"])
        yield Listed(name, artifact, file_reader(store, name, artifact, groups))


def file_reader(store: ArtifactStore, name: str, artifact: str, groups: tuple[str, ...]) -> Callable[[], Document]:
    def read() -> Document:
        with store.open(artifact) as stream:
            found = document_of(name, name, stream.read(), groups)
        if found is None:
            raise DocumentError(f"{name} has no text")
        return found

    return read


def column_or_null(name: str | None) -> str:
    return quote_identifier(name) if name else "NULL"


def table_rows(session: Session, settings: Settings, store: ArtifactStore, source: dict[str, Any]) -> list[list[Any]]:
    row = session.get(Source, int(source["source_id"]))
    if row is None:
        raise DocumentError("its data source was deleted; remove it or pick another")
    columns = [(column_or_null(source.get(role)), role) for role in ("text", "title", "key", "access")]
    sql = select_from(columns, [row.table_name])
    limit = load_limits(session).row_limit
    try:
        found = run_query([table_of(settings, store, row)], sql, limit + 1, as_text=True)
    except Exception as error:
        raise DocumentError(f"{row.name}: {plain_message(error)}") from error
    if len(found.rows) > limit:
        raise DocumentError(f"{row.name} has more than {limit:,} rows, the row limit; filter it into a dataset first")
    return found.rows


def row_key(text: str, key: Any) -> str:
    if key is not None and str(key).strip():
        return str(key).strip()
    return hashlib.sha256(text.encode(), usedforsecurity=False).hexdigest()[:32]


def table_documents(
    session: Session, settings: Settings, store: ArtifactStore, source: dict[str, Any]
) -> Iterator[Listed]:
    row = session.get(Source, int(source["source_id"]))
    name = row.name if row is not None else "table"
    static = clean_groups(source.get("access_groups") or [])
    seen: set[str] = set()
    for text, title, key, access in table_rows(session, settings, store, source):
        if text is None or not str(text).strip():
            continue
        body = str(text).strip()
        found_key = row_key(body, key)
        if found_key in seen:
            continue
        seen.add(found_key)
        groups = clean_groups([*static, *parsed_groups(access)])
        heading = str(title).strip() if title is not None and str(title).strip() else f"{name} · {found_key[:12]}"
        document = Document(found_key, heading, f"{name} · {found_key}", body, groups)
        yield Listed(found_key, None, lambda document=document: document)


def listed(session: Session, settings: Settings, store: ArtifactStore, source: dict[str, Any]) -> Iterator[Listed]:
    kind = source.get("kind")
    if kind == FOLDER:
        return folder_documents(session, source)
    if kind == BUCKET:
        return bucket_documents(session, settings, source)
    if kind == TABLE:
        return table_documents(session, settings, store, source)
    if kind == FILES:
        return files_documents(store, source)
    raise DocumentError(f"unknown kind of index source: {kind}")
