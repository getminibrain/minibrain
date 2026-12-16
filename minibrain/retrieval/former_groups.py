from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.registry.models import IndexFormerGroups


def keep_groups(session: Session, model_id: int, groups: Iterable[Sequence[str] | None]) -> None:
    leaving = {tuple(sorted(found)) for found in groups if found}
    if not leaving:
        return
    held = select(IndexFormerGroups.access_groups).where(IndexFormerGroups.model_id == model_id)
    known = {tuple(sorted(found or [])) for found in session.scalars(held)}
    for found in sorted(leaving - known):
        session.add(IndexFormerGroups(model_id=model_id, access_groups=list(found)))
