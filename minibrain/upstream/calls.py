import hashlib
import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.encoding import UTF8
from minibrain.data.mapping import ColumnMap, pair_map
from minibrain.data.shared import (
    Added,
    Outcome,
    free_table_name,
    same_upload,
    source_name,
    store_upload,
)
from minibrain.data.sources import SourceError
from minibrain.providers.terms import terms_warning
from minibrain.registry.models import RequestLog, Source, UpstreamRoute, now
from minibrain.registry.service import NotFoundError

ROUTE_SOURCE = "route"
SUFFIX = ".jsonl"
INPUT = "input"
OUTPUT = "output"
ANSWERS_KEPT = "answers_kept"
MOST_ROWS = 200_000
NOTHING_KEPT = (
    "no call to {name} in this range kept its input and answer; turn on Keep request inputs and answers for the "
    "route, let calls come in, and add them then"
)


def in_utc(moment: datetime | None) -> datetime | None:
    return moment if moment is None or moment.tzinfo else moment.replace(tzinfo=UTC)


@dataclass(frozen=True)
class CallRange:
    since: datetime | None
    until: datetime | None

    def checked(self) -> "CallRange":
        found = CallRange(in_utc(self.since), in_utc(self.until))
        if found.since is not None and found.until is not None and found.since >= found.until:
            raise SourceError("the range starts before it ends: pick a start earlier than the end")
        return found

    def conditions(self) -> list[ColumnElement[bool]]:
        found: list[ColumnElement[bool]] = []
        if self.since is not None:
            found.append(RequestLog.at >= self.since)
        if self.until is not None:
            found.append(RequestLog.at < self.until)
        return found


@dataclass(frozen=True)
class CallCounts:
    calls: int
    kept: int
    first: datetime | None
    last: datetime | None


def answered(route: UpstreamRoute, span: CallRange) -> list[ColumnElement[bool]]:
    return [RequestLog.upstream_route_id == route.id, RequestLog.status == 200, *span.conditions()]


def kept(route: UpstreamRoute, span: CallRange) -> list[ColumnElement[bool]]:
    return [*answered(route, span), RequestLog.input.is_not(None), RequestLog.output.is_not(None)]


def count_calls(session: Session, route: UpstreamRoute, span: CallRange) -> CallCounts:
    calls = session.scalar(select(func.count(RequestLog.id)).where(*answered(route, span)))
    found = session.execute(
        select(func.count(RequestLog.id), func.min(RequestLog.at), func.max(RequestLog.at)).where(*kept(route, span))
    ).one()
    return CallCounts(calls=int(calls or 0), kept=int(found[0] or 0), first=found[1], last=found[2])


def kept_calls(route: UpstreamRoute, span: CallRange) -> Select[str | None, str | None, datetime, str | None]:
    query = select(RequestLog.input, RequestLog.output, RequestLog.at, RequestLog.response_id).where(*kept(route, span))
    return query.order_by(RequestLog.at, RequestLog.id).limit(MOST_ROWS)


def kept_inputs(route: UpstreamRoute, span: CallRange) -> Select[str | None, datetime, str | None]:
    query = select(RequestLog.input, RequestLog.at, RequestLog.response_id).where(*kept(route, span))
    return query.order_by(RequestLog.at, RequestLog.id).limit(MOST_ROWS)


def call_line(text: str | None, answer: str, at: datetime, response_id: str | None) -> str:
    row = {INPUT: text, OUTPUT: answer, "at": at.isoformat(), "response_id": response_id}
    return json.dumps(row, ensure_ascii=False)


def answered_lines(session: Session, route: UpstreamRoute, span: CallRange) -> list[str]:
    return [
        call_line(text, answer or "", at, response_id)
        for text, answer, at, response_id in session.execute(kept_calls(route, span))
        if (text or "").strip() and (answer or "").strip()
    ]


def input_lines(session: Session, route: UpstreamRoute, span: CallRange) -> list[str]:
    return [
        call_line(text, "", at, response_id)
        for text, at, response_id in session.execute(kept_inputs(route, span))
        if (text or "").strip()
    ]


def snapshot(session: Session, route: UpstreamRoute, span: CallRange, answers: bool = True) -> bytes:
    lines = answered_lines(session, route, span) if answers else input_lines(session, route, span)
    if not lines:
        raise SourceError(NOTHING_KEPT.format(name=route.name))
    return ("\n".join(lines) + "\n").encode()


def origin_of(route: UpstreamRoute, span: CallRange, rows: int, answers: bool) -> dict[str, Any]:
    reference = route.reference_model
    return {
        "route_id": route.id,
        "route": route.name,
        "reference": reference.name if reference is not None else None,
        "provider": reference.provider if reference is not None else None,
        "model": reference.model if reference is not None else None,
        "since": span.since.isoformat() if span.since else None,
        "until": (span.until or now()).isoformat(),
        "rows": rows,
        ANSWERS_KEPT: answers,
    }


def answers_kept(source: Source) -> bool:
    return source.kind != ROUTE_SOURCE or (source.origin or {}).get(ANSWERS_KEPT) is not False


def route_map(source: Source) -> ColumnMap | None:
    return None if answers_kept(source) else pair_map(INPUT, OUTPUT)


def calls_terms_warning(source: Source) -> str | None:
    origin = source.origin or {}
    if source.kind != ROUTE_SOURCE or not origin.get("provider") or not answers_kept(source):
        return None
    return terms_warning(str(origin["provider"]), str(origin.get("model") or ""))


def answers_terms_warning(sources: list[Source]) -> str | None:
    return next((found for found in map(calls_terms_warning, sources) if found is not None), None)


def add_route_calls(
    session: Session, store: ArtifactStore, route_id: int, span: CallRange, name: str | None, answers: bool = True
) -> Added:
    route = session.get(UpstreamRoute, route_id)
    if route is None:
        raise NotFoundError(f"no upstream route {route_id}")
    chosen = CallRange(span.since, span.until or now()).checked()
    content = snapshot(session, route, chosen, answers)
    stream = io.BytesIO(content)
    kind = "calls" if answers else "inputs"
    filename = f"{route.name}-{kind}{SUFFIX}"
    digest = hashlib.sha256(content).hexdigest()
    same = same_upload(session, digest, filename)
    if same is not None:
        return Added(same, Outcome.EXISTING)
    label = source_name(session, name, f"{route.name} {kind}")
    artifact = store_upload(session, store, filename, stream, digest)
    source = Source(
        name=label,
        filename=filename,
        table_name=free_table_name(session, label),
        kind=ROUTE_SOURCE,
        artifact_id=artifact.id,
        size=artifact.size,
        encoding=UTF8,
        origin=origin_of(route, chosen, content.count(b"\n"), answers),
    )
    session.add(source)
    session.flush()
    return Added(source, Outcome.CREATED)
