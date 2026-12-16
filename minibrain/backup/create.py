import io
import os
import secrets
import shutil
import tarfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain import shared_secrets
from minibrain.artifacts import is_artifact_id
from minibrain.backup.archive import (
    CHECKSUMS,
    CONFIG,
    DATABASE_FILES,
    MANIFEST,
    BackupError,
    Hashing,
    Manifest,
    Meter,
    Watch,
    allowed,
    checksums_text,
    home_member,
    safe_name,
)
from minibrain.backup.databases import kind_of, revision_of, snapshot
from minibrain.encryption.keys import KEY_DIR, LABELS, OFF, POLICY, key_file
from minibrain.encryption.providers import LOCAL
from minibrain.models.copies import BUCKET
from minibrain.object_store import S3, StorageConfig, load_config
from minibrain.policy import config_path
from minibrain.policy import load as load_policy
from minibrain.registry.models import BaseModel
from minibrain.settings import PRIVATE_FILE, Settings, private_folder
from minibrain.versions import running

MEMBER_MODE = 0o600
COMPRESSED = (".gz", ".tgz")


@dataclass(frozen=True)
class Snapshot:
    revision: str
    storage: StorageConfig
    provider: str
    held: frozenset[str]
    models: tuple[tuple[str, str, str | None], ...]


@dataclass(frozen=True)
class Written:
    manifest: Manifest
    files: int
    size: int


def read_snapshot(session: Session) -> Snapshot:
    revision = revision_of(session)
    rows = session.execute(select(BaseModel.id, BaseModel.store, BaseModel.path)).all()
    return Snapshot(
        revision=revision,
        storage=load_config(session),
        provider=str(load_policy(session).values.get(POLICY, LOCAL)),
        held=frozenset(shared_secrets.held_names(session)),
        models=tuple((str(key), str(store), path) for key, store, path in rows),
    )


def take(found: dict[str, Path], stage: Path, source: Path, name: str, copy: bool = False) -> None:
    if name in found or not allowed(PurePosixPath(name)):
        return
    target = stage / name
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        if copy:
            shutil.copy2(source, target)
        else:
            os.link(source, target)
    except FileNotFoundError:
        return
    except OSError:
        if copy:
            raise
        found[name] = source
        return
    found[name] = target


def files_under(folder: Path) -> Iterator[Path]:
    if folder.is_dir():
        yield from (path for path in sorted(folder.rglob("*")) if path.is_file() and not path.is_symlink())


def take_folder(found: dict[str, Path], stage: Path, home: Path, part: str, copy: bool = False) -> None:
    for path in files_under(home / part):
        take(found, stage, path, home_member(PurePosixPath(path.relative_to(home).as_posix())), copy)


def take_artifacts(found: dict[str, Path], stage: Path, home: Path) -> None:
    root = home / "artifacts"
    if not root.is_dir():
        return
    for path in sorted(root.glob("*/*")):
        if is_artifact_id(path.name) and path.parent.name == path.name[:2] and path.is_file():
            take(found, stage, path, home_member(PurePosixPath("artifacts", path.name[:2], path.name)))


def take_files(found: dict[str, Path], stage: Path, home: Path, base_models: bool) -> None:
    take_artifacts(found, stage, home)
    if base_models:
        take_folder(found, stage, home, "models")


def skipped_models(taken: Snapshot) -> list[str]:
    local = [key for key, store, _ in taken.models if store != BUCKET]
    if not local:
        return []
    return [
        f"{len(local)} base model{'s' if len(local) != 1 else ''}: download them again after restoring, "
        "or back up with --with-base-models"
    ]


def unkept_model(name: str, kept: set[str]) -> bool:
    parts = PurePosixPath(name).parts
    return parts[1] == "models" and (len(parts) < 4 or parts[2] not in kept)


def keep_models(found: dict[str, Path], settings: Settings, taken: Snapshot) -> list[str]:
    managed = (settings.home / "models").resolve()
    kept: set[str] = set()
    notes: list[str] = []
    for key, store, path in taken.models:
        if store == BUCKET:
            continue
        if path and Path(path).resolve() != (managed / key):
            notes.append(f"base model {key}: its files stay in {path}, outside the home folder")
            continue
        kept.add(key)
    for name in [name for name in found if unkept_model(name, kept)]:
        del found[name]
    return notes


def take_small(found: dict[str, Path], stage: Path, settings: Settings, taken: Snapshot, keys: bool) -> None:
    home = settings.home
    if keys:
        take_folder(found, stage, home, KEY_DIR, copy=True)
    for path in files_under(settings.secrets_dir()):
        if path.parent == settings.secrets_dir() and not path.name.startswith(".") and path.name not in taken.held:
            take(found, stage, path, home_member(PurePosixPath("secrets", path.name)), copy=True)
    config = config_path()
    if config.is_file():
        take(found, stage, config, CONFIG, copy=True)


def storage_record(config: StorageConfig) -> dict[str, str]:
    if config.kind != S3:
        return {"kind": config.kind}
    return {
        "kind": config.kind,
        "endpoint": config.endpoint,
        "bucket": config.bucket,
        "prefix": config.prefix,
        "region": config.region,
    }


def master_key_record(settings: Settings, taken: Snapshot, found: dict[str, Path]) -> dict[str, object]:
    location = key_file(settings)
    included = any(name.startswith(f"home/{KEY_DIR}/") for name in found)
    return {"provider": taken.provider, "in_archive": included, "file": str(location.path)}


def key_line(record: dict[str, Any]) -> str:
    if record.get("in_archive"):
        return "It holds the master key with the data: store it as carefully as the key itself."
    provider = str(record.get("provider") or LOCAL)
    where = (
        f"it stays in {LABELS.get(provider, provider)}" if provider not in (LOCAL, OFF) else f"it is {record['file']}"
    )
    return f"The master key is not in the archive: {where}, and a restore needs it."


def notes_for(taken: Snapshot) -> list[str]:
    if taken.storage.kind != S3:
        return []
    bucket = f"{taken.storage.bucket} at {taken.storage.endpoint}"
    return [f"artifacts and base models in the bucket {bucket}: keep versioning on in the bucket"]


def add_bytes(archive: tarfile.TarFile, name: str, data: bytes) -> str:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mtime = int(datetime.now(UTC).timestamp())
    info.mode = MEMBER_MODE
    reader = Hashing(io.BytesIO(data))
    archive.addfile(info, reader)
    return reader.hexdigest()


def add_file(archive: tarfile.TarFile, name: str, path: Path, meter: Meter) -> tuple[str, int]:
    with path.open("rb") as stream:
        status = os.fstat(stream.fileno())
        info = tarfile.TarInfo(safe_name(name))
        info.size = status.st_size
        info.mtime = int(status.st_mtime)
        info.mode = MEMBER_MODE
        reader = Hashing(stream, meter)
        archive.addfile(info, reader)
    return reader.hexdigest(), status.st_size


def write_archive(sink: BinaryIO, manifest: Manifest, found: dict[str, Path], compress: bool, watch: Watch) -> int:
    digests: dict[str, str] = {}
    total = 0
    meter = Meter(sum(path.stat().st_size for path in found.values()), watch.moved)
    with tarfile.open(fileobj=sink, mode="w|gz" if compress else "w|", format=tarfile.PAX_FORMAT) as archive:
        digests[MANIFEST] = add_bytes(archive, MANIFEST, manifest.to_bytes())
        for name in sorted(found):
            digests[name], size = add_file(archive, name, found[name], meter)
            total += size
        add_bytes(archive, CHECKSUMS, checksums_text(digests))
    return total


def staging(home: Path, prefix: str) -> Path:
    private_folder(home)
    stage = home / f"{prefix}{secrets.token_hex(6)}"
    private_folder(stage)
    return stage


@contextmanager
def opened_output(output: Path) -> Iterator[BinaryIO]:
    if output.exists():
        raise BackupError(f"{output} already exists; name another file with --output")
    draft = output.with_name(f".{output.name}.{secrets.token_hex(4)}.partial")
    descriptor = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_FILE)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(draft, output)
    finally:
        draft.unlink(missing_ok=True)


def default_name() -> str:
    return f"minibrain-backup-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.tar"


def compressed(output: Path | None) -> bool:
    return output is not None and output.name.endswith(COMPRESSED)


def collect(settings: Settings, stage: Path, keys: bool, base_models: bool) -> tuple[Manifest, dict[str, Path]]:
    kind = kind_of(settings.database_url)
    found: dict[str, Path] = {}
    take_files(found, stage, settings.home, base_models)
    database = stage / DATABASE_FILES[kind]
    database.parent.mkdir(parents=True, exist_ok=True)
    taken = snapshot(settings.database_url, database, read_snapshot)
    found[DATABASE_FILES[kind]] = database
    take_files(found, stage, settings.home, base_models)
    notes = notes_for(taken) + (keep_models(found, settings, taken) if base_models else skipped_models(taken))
    take_small(found, stage, settings, taken, keys)
    record = master_key_record(settings, taken, found)
    manifest = Manifest(
        minibrain=running(),
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        schema_revision=taken.revision,
        database=kind,
        storage=storage_record(taken.storage),
        master_key=record,
        not_copied=notes,
    )
    return manifest, found


def create_backup(
    settings: Settings,
    sink: BinaryIO,
    keys: bool = False,
    compress: bool = False,
    base_models: bool = False,
    watch: Watch | None = None,
) -> Written:
    watching = watch or Watch()
    stage = staging(settings.home, ".backup-")
    try:
        watching.stage("Copying the database")
        manifest, found = collect(settings, stage, keys, base_models)
        watching.stage("Writing the archive")
        size = write_archive(sink, manifest, found, compress, watching)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return Written(manifest=manifest, files=len(found), size=size)
