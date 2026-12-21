import hashlib
import logging
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import IO, Any

from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, SessionTransaction

from minibrain.artifacts import CHUNK, ArtifactError, ArtifactStore, Packing, Recent, plain_name, read_to_end
from minibrain.encryption.keys import keys_for
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    Artifact,
    DatasetVersion,
    EngineReplica,
    GoldenSet,
    Job,
    JobAttempt,
    Source,
    Version,
    VersionExport,
)
from minibrain.settings import Settings

REFERENCES = (
    JobAttempt.log_artifact_id,
    Source.artifact_id,
    DatasetVersion.artifact_id,
    GoldenSet.artifact_id,
    Version.adapter_artifact_id,
    VersionExport.artifact_id,
    EngineReplica.log_artifact_id,
)
LISTENING = "minibrain.files.listening"
PENDING = "minibrain.files.pending"

log = logging.getLogger("minibrain.files")


class MissingArtifactError(Exception):
    pass


class ArtifactKind(StrEnum):
    SOURCE = "source"
    DATASET_VERSION = "dataset_version"
    GOLDEN_SET = "golden_set"
    ADAPTER = "adapter"
    TRAINED_WEIGHTS = "trained_weights"
    LOG = "log"


STORES: dict[Path, ArtifactStore] = {}


def store_for(settings: Settings) -> ArtifactStore:
    root = settings.artifacts_dir()
    if root not in STORES:
        STORES[root] = ArtifactStore(root, settings.cache_dir(), keys_for(settings), settings.home / "staging")
    return STORES[root]


def register(session: Session, artifact_id: str, kind: str, packing: str, name: str, size: int) -> Artifact:
    artifact = session.get(Artifact, artifact_id)
    if artifact is not None:
        return artifact
    if not plain_name(name):
        raise ArtifactError(f"{name!r} is not a plain file name for artifact {artifact_id}")
    try:
        with session.begin_nested():
            artifact = Artifact(id=artifact_id, kind=kind, packing=packing, name=name, size=size)
            session.add(artifact)
    except IntegrityError:
        artifact = session.get(Artifact, artifact_id)
        if artifact is None:
            raise
    return artifact


def store_file(session: Session, store: ArtifactStore, path: Path, kind: str) -> Artifact:
    stored = store.put_file(path)
    return register(session, stored.id, kind, Packing.FILE, path.name, stored.size)


def ref(session: Session, artifact_id: str | None) -> dict[str, Any] | None:
    if artifact_id is None:
        return None
    artifact = session.get(Artifact, artifact_id)
    if artifact is None:
        raise MissingArtifactError(f"artifact {artifact_id} is not registered")
    return {"id": artifact.id, "packing": artifact.packing, "name": artifact.name}


def materialize(session: Session, store: ArtifactStore, artifact_id: str) -> Path:
    found = ref(session, artifact_id)
    if found is None:
        raise MissingArtifactError("no artifact")
    return store.materialize(found["id"], found["packing"], found["name"])


def dataset_version_location(session: Session, store: ArtifactStore, dataset_version: DatasetVersion) -> str:
    found = ref(session, dataset_version.artifact_id)
    if found is None:
        raise MissingArtifactError(f"dataset version {dataset_version.hash[:12]} has no files")
    if not store.has(found["id"]):
        raise MissingArtifactError(
            f"The rows of dataset version {dataset_version.hash[:12]} are missing from storage; "
            "repair the version under Integrity on its page, which saves them again from its sources, or restore "
            "them from a backup"
        )
    return store.url(found["id"], found["name"])


@dataclass(frozen=True)
class PackedFile:
    path: str
    size: int
    sha256: str


PACKED_KEPT = 256
PACKED: Recent[str, list[PackedFile]] = Recent(PACKED_KEPT)


def digest(stream: IO[bytes]) -> tuple[int, str]:
    hasher = hashlib.sha256()
    size = 0
    while chunk := stream.read(CHUNK):
        hasher.update(chunk)
        size += len(chunk)
    return size, hasher.hexdigest()


def read_packed(store: ArtifactStore, artifact: Artifact) -> list[PackedFile]:
    with store.open(artifact.id) as stream:
        if artifact.packing == Packing.FILE:
            size, sha256 = digest(stream)
            return [PackedFile(path=artifact.name, size=size, sha256=sha256)]
        found: list[PackedFile] = []
        with tarfile.open(fileobj=stream, mode="r|") as archive:
            for member in archive:
                content = archive.extractfile(member) if member.isfile() else None
                if content is not None:
                    size, sha256 = digest(content)
                    found.append(PackedFile(path=member.name.removeprefix("./"), size=size, sha256=sha256))
        read_to_end(stream)
        return sorted(found, key=lambda item: item.path)


def packed_files(store: ArtifactStore, artifact: Artifact) -> list[PackedFile]:
    return PACKED.get(artifact.id, partial(read_packed, store, artifact))


def strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def wanted_by_jobs(session: Session, artifact_id: str) -> bool:
    active = session.scalars(select(Job.params).where(Job.status.in_(ACTIVE_JOB_STATUSES)))
    return any(artifact_id in set(strings(params)) for params in active)


def referenced(session: Session, artifact_id: str) -> bool:
    return wanted_by_jobs(session, artifact_id) or any(
        session.scalar(select(column).where(column == artifact_id).limit(1)) is not None for column in REFERENCES
    )


def delete_pending(session: Session) -> None:
    for store, artifact_id in session.info.pop(PENDING, []):
        try:
            store.delete(artifact_id)
        except Exception:
            log.exception("could not delete the stored file %s", artifact_id)


def forget_pending(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        session.info.pop(PENDING, None)


def delete_after_commit(session: Session, store: ArtifactStore, artifact_id: str) -> None:
    if LISTENING not in session.info:
        session.info[LISTENING] = True
        event.listen(session, "after_commit", delete_pending)
        event.listen(session, "after_transaction_end", forget_pending)
    session.info.setdefault(PENDING, []).append((store, artifact_id))


def drop_unreferenced(session: Session, store: ArtifactStore, candidates: set[str]) -> int:
    session.flush()
    dropped = 0
    for artifact_id in sorted(candidates):
        if referenced(session, artifact_id):
            continue
        found = session.get(Artifact, artifact_id)
        if found is not None:
            session.delete(found)
        delete_after_commit(session, store, artifact_id)
        dropped += 1
    return dropped
