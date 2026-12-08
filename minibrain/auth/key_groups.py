from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.registry.models import ApiKey, AuditEvent

GROUPS_REMOVED = "its creator left these access groups"


def documents_of(key: ApiKey) -> dict[str, Any]:
    return {"all_documents": key.all_documents, "access_groups": list(key.access_groups or [])}


def trim_keys_of(session: Session, user_id: int, held: set[str], actor: str) -> int:
    trimmed = 0
    for key in session.scalars(select(ApiKey).where(ApiKey.created_by_id == user_id)):
        before = documents_of(key)
        kept = [group for group in before["access_groups"] if group in held]
        if kept == before["access_groups"] and not key.all_documents:
            continue
        key.access_groups = kept or None
        key.all_documents = False
        detail = {"name": key.name, "before": before, "after": documents_of(key), "reason": GROUPS_REMOVED}
        session.add(AuditEvent(actor=actor, action="key.documents", target=key.prefix, detail=detail))
        trimmed += 1
    return trimmed
