import contextlib
import hashlib
import shutil
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.artifacts import ArtifactStore
from minibrain.models.health import content_hash
from minibrain.models.registry import missing_files, model_folder, stored_file
from minibrain.registry.models import (
    BaseModel,
    BaseModelStatus,
    IndexChunk,
    IndexDocument,
    Model,
    ModelIndex,
    Retrieval,
    now,
)
from minibrain.registry.service import ConflictError
from minibrain.registry.settings_store import read, write
from minibrain.retrieval.chunks import chunked
from minibrain.retrieval.documents import Document, DocumentError, Listed, UnreadableDocument, listed
from minibrain.retrieval.embedders import Embedder, Embedders, EmbedderSpec, is_embedder
from minibrain.retrieval.former_groups import keep_groups
from minibrain.retrieval.search import Passage, Snapshot
from minibrain.settings import Settings

MAX_CHUNKS = 200_000
EMBED_BATCH = 64
PROBLEMS_KEPT = 50
REPORT_EVERY = 200
SNAPSHOTS_KEPT = 16


class IndexProblem(ConflictError):
    pass


class SyncCancelled(Exception):
    pass


def index_of(session: Session, model: Model) -> ModelIndex | None:
    return session.get(ModelIndex, model.id)


def waits_for_index(session: Session, model: Model) -> bool:
    found = index_of(session, model)
    return found is not None and found.retrieval != Retrieval.OFF and found.synced_at is None


EmbedderState = Literal["ready", "pending", "missing"]


def embedder_state(session: Session, key: str) -> EmbedderState:
    base = session.get(BaseModel, key)
    if base is None:
        return "missing"
    if base.status in (BaseModelStatus.DOWNLOADING, BaseModelStatus.IMPORTING):
        return "pending"
    return "ready" if base.status == BaseModelStatus.AVAILABLE else "missing"


def complete(target: Path, wanted: str) -> bool:
    marker = target / ".complete"
    return marker.is_file() and marker.read_text() == wanted


def swap_in(staging: Path, target: Path, wanted: str) -> None:
    retired = staging.with_name(f"{staging.name}.old")
    with contextlib.suppress(FileNotFoundError):
        target.rename(retired)
    try:
        staging.rename(target)
    except OSError:
        if not complete(target, wanted):
            raise
    shutil.rmtree(retired, ignore_errors=True)


def local_copy(settings: Settings, base: BaseModel) -> Path:
    target = settings.home / "cache" / "embedders" / base.id
    wanted = content_hash(base.files) or base.revision or ""
    if complete(target, wanted):
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{base.id}.", dir=target.parent))
    try:
        for entry in base.files:
            name = str(entry["path"])
            found = stored_file(settings, base, name)
            if found is None:
                raise IndexProblem(f"{base.name} is missing {name} in storage; repair it under Models")
            path = staging / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(found)
        (staging / ".complete").write_text(wanted)
        if not complete(target, wanted):
            swap_in(staging, target, wanted)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target


def embedder_spec(session: Session, settings: Settings, key: str) -> EmbedderSpec:
    base = session.get(BaseModel, key)
    if base is None or base.status != BaseModelStatus.AVAILABLE:
        raise IndexProblem(f"the embedding model {key} is not on this install; an admin adds it from Discover")
    if not is_embedder(base.repo):
        raise IndexProblem(f"{base.name} is not an embedding model")
    if base.store != "s3" and missing_files(settings, base):
        raise IndexProblem(f"{base.name} is missing files; repair it under Models")
    folder = local_copy(settings, base) if base.store == "s3" else model_folder(settings, base)
    return EmbedderSpec(base.id, str(base.repo), str(folder), content_hash(base.files))


def unreadable_key(model_id: int) -> str:
    return f"index.unreadable.{model_id}"


def digest(*parts: str) -> str:
    return hashlib.sha256("\n\x1f".join(parts).encode()).hexdigest()


def stamp_of(identity: str, groups: Sequence[str], stamp: str | None) -> str | None:
    return None if stamp is None else digest(identity, ",".join(groups), stamp)


@dataclass(frozen=True)
class Known:
    id: int
    content_hash: str
    stamp: str | None


@dataclass
class Pending:
    source: str
    document: Document
    stamp: str | None
    content_hash: str
    known: Known | None


@dataclass
class Tally:
    added: int = 0
    changed: int = 0
    unchanged: int = 0
    removed: int = 0
    read: int = 0
    problems: list[dict[str, str]] = field(default_factory=list)

    @property
    def touched(self) -> bool:
        return bool(self.added or self.changed or self.removed)

    def problem(self, source: str, document: str, message: str) -> None:
        if len(self.problems) < PROBLEMS_KEPT:
            self.problems.append({"source": source, "document": document, "problem": message})


Report = Callable[[str, float | None], None]


def nothing(_message: str, _progress: float | None) -> None:
    return None


def never() -> bool:
    return False


def source_label(source: dict[str, Any]) -> str:
    return str(source.get("path") or source.get("name") or source.get("kind"))


class Sync:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        settings: Settings,
        store: ArtifactStore,
        embedders: Embedders,
        model_id: int,
        report: Report = nothing,
        cancelled: Callable[[], bool] = never,
    ) -> None:
        self.sessions = sessions
        self.settings = settings
        self.store = store
        self.embedders = embedders
        self.model_id = model_id
        self.report = report
        self.cancelled = cancelled
        self.tally = Tally()
        self.pending: list[Pending] = []
        self.seen: set[tuple[str, str]] = set()
        self.failed: set[str] = set()
        self.remembered: dict[str, list[str]] = {}
        self.unreadable: dict[str, list[str]] = {}
        self.chunks = 0

    def prepare(self) -> tuple[EmbedderSpec, list[dict[str, Any]], dict[tuple[str, str], Known]]:
        with self.sessions() as session:
            index = session.get(ModelIndex, self.model_id)
            if index is None:
                raise IndexProblem("this model has no index")
            spec = embedder_spec(session, self.settings, index.embedder)
            stored = {
                (row.source, row.key): Known(row.id, row.content_hash, row.stamp)
                for row in session.scalars(select(IndexDocument).where(IndexDocument.model_id == self.model_id))
            }
            self.chunks = int(
                session.scalar(select(func.count(IndexChunk.id)).where(IndexChunk.model_id == self.model_id)) or 0
            )
            self.remembered = dict(read(session, unreadable_key(self.model_id), {}) or {})
            return spec, [dict(source) for source in index.sources], stored

    def run(self) -> dict[str, Any]:
        spec, sources, stored = self.prepare()
        embedder = self.embedders.get(spec)
        for source in sources:
            self.read_source(source, spec.identity, stored, embedder)
        self.flush(embedder)
        self.remove_unseen(stored, {str(source["id"]) for source in sources})
        return self.finish(len(sources), spec.key)

    def read_source(
        self, source: dict[str, Any], identity: str, stored: dict[tuple[str, str], Known], embedder: Embedder
    ) -> None:
        source_id = str(source["id"])
        self.report(f"Reading {source_label(source)}", None)
        with self.sessions() as session:
            try:
                for item in listed(session, self.settings, self.store, source):
                    if self.cancelled():
                        raise SyncCancelled
                    self.take(source_id, source, item, identity, stored.get((source_id, item.key)))
                    if len(self.pending) >= EMBED_BATCH:
                        self.flush(embedder)
            except DocumentError as error:
                self.failed.add(source_id)
                self.tally.problem(source_id, "", f"{source_label(source)}: {error}")

    def take(self, source_id: str, source: dict[str, Any], item: Listed, identity: str, known: Known | None) -> None:
        groups = sorted(str(group) for group in source.get("access_groups") or [])
        stamp = stamp_of(identity, groups, item.stamp)
        self.seen.add((source_id, item.key))
        if known is not None and stamp is not None and known.stamp == stamp:
            self.tally.unchanged += 1
            return
        marker = f"{source_id}\x1f{item.key}"
        earlier = self.remembered.get(marker)
        if stamp is not None and earlier is not None and earlier[0] == stamp:
            self.unreadable[marker] = earlier
            self.tally.problem(source_id, item.key, earlier[1])
            return
        try:
            document = item.read()
        except UnreadableDocument as error:
            if stamp is not None:
                self.unreadable[marker] = [stamp, str(error)]
            self.tally.problem(source_id, item.key, str(error))
            return
        except (DocumentError, OSError) as error:
            self.tally.problem(source_id, item.key, str(error))
            return
        self.tally.read += 1
        if self.tally.read % REPORT_EVERY == 0:
            self.report(f"Read {self.tally.read:,} documents", None)
        if document is None:
            self.seen.discard((source_id, item.key))
            return
        found = digest(identity, document.title, document.text)
        self.pending.append(Pending(source_id, document, stamp, found, known))

    def flush(self, embedder: Embedder) -> None:
        if not self.pending:
            return
        batch, self.pending = self.pending, []
        changed = [item for item in batch if item.known is None or item.known.content_hash != item.content_hash]
        pieces = {id(item): chunked(item.document.text, item.document.breaks) for item in changed}
        texts = [f"{item.document.title}\n{piece.text}" for item in changed for piece in pieces[id(item)]]
        added = len(texts) - sum(self.chunk_count(item) for item in changed if item.known is not None)
        if self.chunks + added > MAX_CHUNKS:
            raise IndexProblem(f"the index would hold more than {MAX_CHUNKS:,} chunks; index fewer documents")
        vectors = embedder.documents(texts) if texts else np.zeros((0, 0), dtype=np.float32)
        with self.sessions() as session:
            offset = 0
            for item in batch:
                if id(item) in pieces:
                    count = len(pieces[id(item)])
                    self.write(session, item, pieces[id(item)], vectors[offset : offset + count])
                    offset += count
                else:
                    self.regroup(session, item)
            session.commit()
        self.chunks += added

    def chunk_count(self, item: Pending) -> int:
        if item.known is None:
            return 0
        with self.sessions() as session:
            return int(
                session.scalar(select(func.count(IndexChunk.id)).where(IndexChunk.document_id == item.known.id)) or 0
            )

    def document_row(self, session: Session, item: Pending) -> IndexDocument:
        row = session.get(IndexDocument, item.known.id) if item.known is not None else None
        if row is None:
            row = IndexDocument(model_id=self.model_id, source=item.source, key=item.document.key)
            session.add(row)
        if row.access_groups and list(row.access_groups) != list(item.document.access_groups):
            keep_groups(session, self.model_id, [row.access_groups])
        row.title = item.document.title[:500]
        row.location = item.document.location
        row.access_groups = list(item.document.access_groups)
        row.pages = item.document.pages
        row.stamp = item.stamp
        row.content_hash = item.content_hash
        row.synced_at = now()
        return row

    def regroup(self, session: Session, item: Pending) -> None:
        row = session.get(IndexDocument, item.known.id) if item.known is not None else None
        if row is None:
            return
        if list(row.access_groups) != list(item.document.access_groups) or row.location != item.document.location:
            self.tally.changed += 1
        else:
            self.tally.unchanged += 1
        self.document_row(session, item)

    def write(self, session: Session, item: Pending, pieces: Sequence[Any], vectors: np.ndarray) -> None:
        if item.known is not None:
            session.execute(delete(IndexChunk).where(IndexChunk.document_id == item.known.id))
            self.tally.changed += 1
        else:
            self.tally.added += 1
        row = self.document_row(session, item)
        row.chunks = len(pieces)
        row.characters = len(item.document.text)
        session.flush()
        for position, (piece, vector) in enumerate(zip(pieces, vectors, strict=True)):
            session.add(
                IndexChunk(
                    model_id=self.model_id,
                    document_id=row.id,
                    position=position,
                    start=piece.start,
                    page=piece.page,
                    text=piece.text,
                    vector=np.asarray(vector, dtype=np.float32).tobytes(),
                )
            )

    def remove_unseen(self, stored: dict[tuple[str, str], Known], current: set[str]) -> None:
        gone = [
            known.id
            for (source, key), known in stored.items()
            if (source, key) not in self.seen and (source not in self.failed or source not in current)
        ]
        if not gone:
            return
        with self.sessions() as session:
            for start in range(0, len(gone), 500):
                batch = IndexDocument.id.in_(gone[start : start + 500])
                keep_groups(session, self.model_id, session.scalars(select(IndexDocument.access_groups).where(batch)))
                session.execute(delete(IndexDocument).where(batch))
            session.commit()
        self.tally.removed += len(gone)

    def finish(self, sources: int, embedder: str) -> dict[str, Any]:
        with self.sessions() as session:
            index = session.get(ModelIndex, self.model_id)
            if index is None:
                raise IndexProblem("the index was removed during the sync")
            documents = session.scalar(
                select(func.count(IndexDocument.id)).where(IndexDocument.model_id == self.model_id)
            )
            chunks = session.scalar(select(func.count(IndexChunk.id)).where(IndexChunk.model_id == self.model_id))
            index.documents = int(documents or 0)
            index.chunks = int(chunks or 0)
            if self.tally.touched or index.synced_at is None or index.embedded_with != embedder:
                index.generation += 1
            index.embedded_with = embedder
            finished = now()
            index.synced_at = finished
            index.problems = list(self.tally.problems)
            write(session, unreadable_key(self.model_id), self.unreadable)
            index.sync_error = f"{len(self.failed)} of {sources} sources could not be read" if self.failed else None
            index.waiting = None
            index.updated_at = finished
            session.commit()
            result = {
                "documents": index.documents,
                "chunks": index.chunks,
                "added": self.tally.added,
                "changed": self.tally.changed,
                "unchanged": self.tally.unchanged,
                "removed": self.tally.removed,
                "problems": len(self.tally.problems),
            }
        self.report(
            f"{result['documents']:,} documents, {result['chunks']:,} chunks: {self.tally.added} added, "
            f"{self.tally.changed} changed, {self.tally.removed} removed",
            1.0,
        )
        return result


def load_snapshot(session: Session, model_id: int) -> Snapshot:
    rows = session.execute(
        select(
            IndexChunk.id,
            IndexChunk.document_id,
            IndexChunk.position,
            IndexChunk.page,
            IndexChunk.text,
            IndexChunk.vector,
            IndexDocument.title,
            IndexDocument.location,
            IndexDocument.access_groups,
        )
        .join(IndexDocument, IndexDocument.id == IndexChunk.document_id)
        .where(IndexChunk.model_id == model_id)
        .order_by(IndexChunk.id)
    ).all()
    passages = [
        Passage(chunk_id, document_id, title, location, tuple(sorted(groups or [])), position, text, page)
        for chunk_id, document_id, position, page, text, _vector, title, location, groups in rows
    ]
    return Snapshot.of(passages, [np.frombuffer(row.vector, dtype=np.float32) for row in rows])


class Snapshots:
    def __init__(self, keep: int = SNAPSHOTS_KEPT) -> None:
        self.keep = keep
        self.found: OrderedDict[tuple[str, int, int], Snapshot] = OrderedDict()
        self.lock = threading.Lock()

    def get(self, session: Session, model_id: int, generation: int) -> Snapshot:
        database = str(session.get_bind().engine.url)
        key = (database, model_id, generation)
        with self.lock:
            cached = self.found.get(key)
            if cached is not None:
                self.found.move_to_end(key)
                return cached
        loaded = load_snapshot(session, model_id)
        with self.lock:
            for stale in [item for item in self.found if item[:2] == key[:2]]:
                self.found.pop(stale)
            self.found[key] = loaded
            while len(self.found) > self.keep:
                self.found.popitem(last=False)
        return loaded


SNAPSHOTS = Snapshots()
