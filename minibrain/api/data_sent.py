from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.schemas import DataSent
from minibrain.providers.chat import COMPATIBLE, PROVIDER_LABELS
from minibrain.registry.models import AuditEvent, Job

Kind = Literal["reference", "labelling"]
SENDING: dict[str, Kind] = {"model.reference_score": "reference", "model.label": "labelling"}


def destination(provider: str, address: str) -> str:
    if provider == COMPATIBLE:
        return urlparse(address).hostname or address
    return PROVIDER_LABELS.get(provider, provider)


def started_jobs(session: Session, ids: set[int]) -> dict[int, datetime | None]:
    if not ids:
        return {}
    return {job: started for job, started in session.execute(select(Job.id, Job.started_at).where(Job.id.in_(ids)))}


def went_out(job: Any, started: dict[int, datetime | None]) -> bool:
    return not isinstance(job, int) or job not in started or started[job] is not None


def sent_of(action: str, at: datetime, detail: dict[str, Any]) -> DataSent:
    provider = str(detail.get("provider"))
    job = detail.get("job")
    return DataSent.model_validate(
        {
            "kind": SENDING[action],
            "job": job if isinstance(job, int) else None,
            "name": str(detail.get("reference") or provider),
            "provider": provider,
            "destination": destination(provider, str(detail.get("address") or "")),
            "rows": int(detail.get("rows") or 0),
            "at": at,
        }
    )


def sent_runs(session: Session) -> dict[str, list[DataSent]]:
    query = select(AuditEvent.target, AuditEvent.action, AuditEvent.at, AuditEvent.detail).where(
        AuditEvent.action.in_(list(SENDING))
    )
    events = [(target, action, at, detail or {}) for target, action, at, detail in session.execute(query)]
    outside = [event for event in events if not event[3].get("inside_network")]
    started = started_jobs(session, {job for *_, detail in outside if isinstance(job := detail.get("job"), int)})
    found: dict[str, list[DataSent]] = {}
    for target, action, at, detail in outside:
        if went_out(detail.get("job"), started):
            found.setdefault(target, []).append(sent_of(action, at, detail))
    return {target: sorted(items, key=lambda item: item.at, reverse=True) for target, items in found.items()}
