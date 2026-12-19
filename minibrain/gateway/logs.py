import logging
import threading
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.models.on_demand import record_requests
from minibrain.registry.models import ApiKey, AuditEvent, Model, RequestLog, ReservedName, UpstreamRoute

FLUSH_SECONDS = 2.0
MAX_BUFFERED = 10_000
SINK_BATCH = 500
SINK_BYTES = 16 * 1024 * 1024
ENTRY_BYTES = 1024
CHAT_KIND = "chat"
COMPLETION_KIND = "completion"
CUSTOM_KIND = "custom"

log = logging.getLogger("minibrain.gateway")


@dataclass(frozen=True)
class LogEntry:
    at: datetime
    key_id: int | None
    model_id: int | None
    model: str
    version: int | None
    status: int
    latency_ms: float
    contract: int | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    response_id: str | None = None
    input: str | None = None
    output: str | None = None
    finish_reason: str | None = None
    safety: dict[str, Any] | None = None
    kind: str = CHAT_KIND
    trace_id: str | None = None
    upstream_route_id: int | None = None

    def as_json(self) -> dict:
        return asdict(self) | {"at": self.at.isoformat()}


Sink = Callable[[list[LogEntry]], None]


def weight(entry: LogEntry) -> int:
    return ENTRY_BYTES + len(entry.input or "") + len(entry.output or "")


def parts(batch: list[LogEntry]) -> Iterator[list[LogEntry]]:
    part: list[LogEntry] = []
    size = 0
    for entry in batch:
        if part and (len(part) >= SINK_BATCH or size + weight(entry) > SINK_BYTES):
            yield part
            part, size = [], 0
        part.append(entry)
        size += weight(entry)
    if part:
        yield part


class LogBuffer:
    def __init__(self, sink: Sink) -> None:
        self.sink = sink
        self.entries: list[LogEntry] = []
        self.lock = threading.Lock()
        self.dropped = 0

    def add(self, entry: LogEntry) -> None:
        with self.lock:
            if len(self.entries) >= MAX_BUFFERED:
                self.entries.pop(0)
                self.dropped += 1
            self.entries.append(entry)

    def flush(self) -> int:
        with self.lock:
            batch, self.entries = self.entries, []
        sent = 0
        try:
            for part in parts(batch):
                self.sink(part)
                sent += len(part)
        except Exception:
            with self.lock:
                self.entries = (batch[sent:] + self.entries)[-MAX_BUFFERED:]
            raise
        return len(batch)

    def flush_forever(self, stop: threading.Event) -> None:
        kept = False
        while not stop.wait(FLUSH_SECONDS):
            try:
                self.flush()
                kept = False
            except Exception:
                if not kept:
                    log.warning("request logs kept in memory until the coordinator answers")
                kept = True
        self.flush()


def named(entry: LogEntry) -> str | None:
    return entry.model.partition("@")[0] if entry.upstream_route_id is None else None


@dataclass(frozen=True)
class Known:
    keys: set[int]
    models: dict[int, tuple[str, str]]
    routes: set[int]
    slugs: dict[str, int] = field(default_factory=dict)
    deleted: dict[str, str] = field(default_factory=dict)

    def keep(self, entry: LogEntry) -> LogEntry:
        key_id = entry.key_id if entry.key_id in self.keys else None
        model_id = entry.model_id if entry.model_id in self.models else self.slugs.get(named(entry) or "")
        route_id = entry.upstream_route_id if entry.upstream_route_id in self.routes else None
        return replace(entry, key_id=key_id, model_id=model_id, upstream_route_id=route_id)

    def owner(self, entry: LogEntry) -> tuple[str | None, str | None]:
        if entry.model_id is not None:
            return self.models[entry.model_id]
        slug = named(entry)
        return (slug, self.deleted[slug]) if slug in self.deleted else (None, None)

    def row(self, entry: LogEntry) -> RequestLog:
        slug, name = self.owner(entry)
        return RequestLog(**asdict(entry), model_slug=slug, model_name=name)


def existing(session: Session, batch: list[LogEntry]) -> Known:
    keys = set(session.scalars(select(ApiKey.id).where(ApiKey.id.in_({e.key_id for e in batch if e.key_id}))))
    wanted = {entry.model_id for entry in batch if entry.model_id}
    names = {slug for slug in map(named, batch) if slug}
    owners = or_(Model.id.in_(wanted), Model.slug.in_(names))
    found = session.execute(select(Model.id, Model.slug, Model.name).where(owners))
    gone = select(ReservedName.name, ReservedName.model_name).where(
        ReservedName.name.in_(names), ReservedName.kind == CUSTOM_KIND
    )
    routes = {entry.upstream_route_id for entry in batch if entry.upstream_route_id}
    known = set(session.scalars(select(UpstreamRoute.id).where(UpstreamRoute.id.in_(routes)))) if routes else set()
    models = {row.id: (row.slug, row.name) for row in found}
    slugs = {slug: model_id for model_id, (slug, _) in models.items()}
    deleted = {str(name): str(label) for name, label in session.execute(gone)}
    return Known(keys=keys, models=models, routes=known, slugs=slugs, deleted=deleted)


def key_actor(key_id: int | None) -> str:
    return f"api_key:{key_id}" if key_id is not None else "api_key:unknown"


def blocked_event(entry: LogEntry) -> AuditEvent | None:
    found = entry.safety or {}
    if not found.get("blocked"):
        return None
    target = f"{entry.model}@{entry.version}" if entry.version is not None and "@" not in entry.model else entry.model
    detail = {
        "safety_model": found.get("model"),
        "stage": found.get("stage"),
        "categories": found.get("categories") or [],
        "response_id": entry.response_id,
        "key_id": entry.key_id,
    }
    return AuditEvent(at=entry.at, actor=key_actor(entry.key_id), action="safety.block", target=target, detail=detail)


def database_sink(sessions: sessionmaker[Session]) -> Sink:
    def write(batch: list[LogEntry]) -> None:
        with sessions() as session:
            known = existing(session, batch)
            entries = list(map(known.keep, batch))
            session.add_all(map(known.row, entries))
            session.add_all(event for event in map(blocked_event, entries) if event is not None)
            last_used: dict[int, datetime] = {}
            for entry in entries:
                if entry.key_id is not None and entry.status < 400:
                    last_used[entry.key_id] = max(entry.at, last_used.get(entry.key_id, entry.at))
            for key_id, at in last_used.items():
                key = session.get(ApiKey, key_id)
                if key is not None:
                    key.last_used_at = at
            record_requests(session, [(entry.model_id, entry.model, entry.at) for entry in entries])
            session.commit()

    return write
