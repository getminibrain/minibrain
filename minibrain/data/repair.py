import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactError, ArtifactStore, DamagedArtifactError
from minibrain.auth.identity import current_actor
from minibrain.connections.spec import ConnectionProblem
from minibrain.data.dataset_versions import DATASET_VERSION_FILE, steps_applied
from minibrain.data.limits import load_limits
from minibrain.data.runs import saving
from minibrain.data.shared import aliases_for, fingerprint, tables_of
from minibrain.data.sources import SourceError, copy_rows, sampled
from minibrain.data.steps import config_of
from minibrain.policy import PolicyError
from minibrain.registry.files import store_for
from minibrain.registry.models import AuditEvent, DatasetVersion, Source
from minibrain.registry.service import ConflictError
from minibrain.settings import Settings

log = logging.getLogger("minibrain.data")

INTACT = "The file matches its SHA-256."
REPAIRED = "Saved again from its sources: the file matches its SHA-256 again."
UNREACHABLE = (SourceError, ConnectionProblem, PolicyError, OSError)


@dataclass(frozen=True)
class Integrity:
    artifact: str
    intact: bool
    detail: str
    repaired: bool = False
    repairable: bool = False


def version_label(version: DatasetVersion) -> str:
    name = version.dataset.name if version.dataset is not None else "a deleted dataset"
    if version.number is None and version.base is not None:
        return f"The training copy of {name} v{version.base.number}"
    return f"{name} v{version.number}"


def damage_of(store: ArtifactStore, artifact_id: str) -> str | None:
    if not store.has(artifact_id):
        return "its file is missing from storage"
    try:
        store.verify(artifact_id)
    except DamagedArtifactError as error:
        log.warning("dataset version file %s failed its integrity check: %s", artifact_id, error)
        return "its file no longer matches its SHA-256: it was changed, cut or replaced in storage"
    return None


def checked_integrity(session: Session, settings: Settings, version: DatasetVersion) -> Integrity:
    damage = damage_of(store_for(settings), version.hash)
    if damage is None:
        return Integrity(version.hash, True, INTACT)
    reason = unrepairable(session, settings, version)
    how = f"It cannot be repaired: {reason}." if reason else "Repair saves it again from its sources."
    return Integrity(version.hash, False, f"{version_label(version)}: {damage}. {how}", repairable=reason is None)


def sources_read(session: Session, version: DatasetVersion) -> list[Source]:
    names = list((version.fingerprints or {}).keys())
    found = session.scalars(select(Source).where(Source.table_name.in_(names))).all() if names else []
    return sorted(found, key=lambda source: source.table_name)


def unrepairable(session: Session, settings: Settings, version: DatasetVersion) -> str | None:
    if version.number is None and version.base is not None:
        return "it is rebuilt with the model's accepted feedback each time a training run starts; start the run again"
    if version.dataset is None:
        return "its dataset was deleted"
    if not version.sql:
        return "it does not keep the query it was saved with"
    recorded = version.fingerprints or {}
    if not recorded:
        return "it does not record the sources it was read from"
    sources = sources_read(session, version)
    gone = sorted(set(recorded) - {source.table_name for source in sources})
    if gone:
        return f"the source {gone[0]} it was read from is gone"
    for source in sources:
        try:
            current = fingerprint(settings, source)
        except UNREACHABLE as error:
            return f"its source {source.table_name} cannot be read ({error})"
        if current != recorded[source.table_name]:
            return f"its source {source.table_name} changed since it was saved, so its rows cannot be read as they were"
    return None


def rebuilt(session: Session, settings: Settings, version: DatasetVersion, target: Path) -> None:
    sources = sources_read(session, version)
    store = store_for(settings)
    sql = str(version.sql)
    sample = version.sample
    query = sampled(sql, int(sample["rows"]), int(sample["seed"])) if sample else sql
    limit = max(load_limits(session).row_limit, version.rows or 0)
    try:
        rows = copy_rows(tables_of(settings, store, sources), query, target, limit, aliases_for(sources))
    except UNREACHABLE as error:
        raise ConflictError(f"{version_label(version)} cannot be repaired: its query failed ({error})") from error
    if rows > limit:
        raise ConflictError(
            f"{version_label(version)} cannot be repaired: its query now returns more rows than it held"
        )
    steps = [config_of(item) for item in version.steps or []]
    steps_applied(settings, steps, version.recognisers, target, max(limit, version.rows or 0))


def restored(store: ArtifactStore, version: DatasetVersion, target: Path) -> None:
    with target.open("rb") as stream:
        try:
            store.put_stream(stream, expected=version.hash, replace=True)
        except ArtifactError as error:
            raise ConflictError(
                f"{version_label(version)} cannot be repaired: reading its sources again gives other rows than the "
                "ones it was saved with"
            ) from error
    store.sizes.forget(version.hash)


def repair_dataset_version(session: Session, settings: Settings, version: DatasetVersion) -> Integrity:
    store = store_for(settings)
    with session.no_autoflush:
        if damage_of(store, version.hash) is None:
            return Integrity(version.hash, True, INTACT)
        reason = unrepairable(session, settings, version)
        if reason is not None:
            raise ConflictError(f"{version_label(version)} cannot be repaired: {reason}.")
        settings.work_dir().mkdir(parents=True, exist_ok=True)
        with saving(), tempfile.TemporaryDirectory(dir=settings.work_dir()) as scratch:
            target = Path(scratch) / DATASET_VERSION_FILE
            rebuilt(session, settings, version, target)
            restored(store, version, target)
    session.add(
        AuditEvent(
            actor=current_actor(),
            action="dataset.repair",
            target=f"dataset:{version.dataset.slug}" if version.dataset is not None else "dataset",
            detail={"version": version.number, "artifact": version.hash}
            | ({"name": version.dataset.name} if version.dataset is not None else {}),
        )
    )
    return Integrity(version.hash, True, REPAIRED, repaired=True)
