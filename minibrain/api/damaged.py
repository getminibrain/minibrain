import logging
from dataclasses import dataclass

import duckdb
from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.artifacts import DamagedArtifactError, damage_in
from minibrain.registry.models import BaseModel, DatasetVersion, Source, Version

DAMAGED_STATUS = 409
BACKUP = "or restore it from a backup."

log = logging.getLogger("minibrain")


@dataclass(frozen=True)
class Owner:
    label: str
    next_step: str
    repair: str | None = None


def dataset_owner(version: DatasetVersion) -> Owner:
    name = version.dataset.name if version.dataset is not None else "a deleted dataset"
    if version.number is None and version.base is not None:
        return Owner(
            f"The training copy of {name} v{version.base.number}",
            f"Start the training run again to rebuild it, {BACKUP}",
        )
    return Owner(
        f"The rows of {name} v{version.number}",
        f"Repair it under Integrity on the version's page, which saves it again from its sources, {BACKUP}",
        f"/api/dataset-versions/{version.id}/repair",
    )


def owner_of(session: Session, artifact_id: str) -> Owner:
    version = session.scalars(select(DatasetVersion).where(DatasetVersion.artifact_id == artifact_id)).first()
    if version is not None:
        return dataset_owner(version)
    source = session.scalars(select(Source).where(Source.artifact_id == artifact_id)).first()
    if source is not None:
        return Owner(f"The source {source.name}", f"Upload the file again, {BACKUP}")
    adapter = session.scalars(select(Version).where(Version.adapter_artifact_id == artifact_id)).first()
    if adapter is not None:
        return Owner(f"The weights of {adapter.model.name} v{adapter.number}", "Restore them from a backup.")
    for base in session.scalars(select(BaseModel)):
        if any(entry.get("sha256") == artifact_id for entry in base.files or []):
            return Owner(f"A file of {base.name}", "Verify files on its Overview, then Download again.")
    return Owner("A stored file", "Restore it from a backup.")


def damaged_body(session: Session, error: DamagedArtifactError) -> dict[str, str | None]:
    owner = owner_of(session, error.artifact_id)
    detail = (
        f"{owner.label} failed its integrity check: its file (artifact {error.artifact_id[:12]}) no longer matches "
        f"its SHA-256, so it was changed, cut or replaced in storage. {owner.next_step}"
    )
    return {"detail": detail, "artifact": error.artifact_id, "repair": owner.repair}


async def damaged_answer(request: Request, error: Exception) -> JSONResponse:
    found = damage_in(error)
    if found is None:
        raise error
    log.warning("artifact %s failed its integrity check: %s", found.artifact_id, found)
    with request.app.state.sessions() as session:
        body = damaged_body(session, found)
    return JSONResponse(status_code=DAMAGED_STATUS, content=body)


DAMAGED_ERRORS: tuple[type[Exception], ...] = (DamagedArtifactError, duckdb.Error)
