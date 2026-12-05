import hashlib
import os
import secrets
import shutil
import tarfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import make_url

from minibrain.backup.archive import (
    CHECKSUMS,
    CHUNK,
    CONFIG,
    DATABASE_LABELS,
    HOME,
    HOME_PARTS,
    MANIFEST,
    MAX_CHECKSUMS,
    MAX_MANIFEST,
    POSTGRES,
    SQLITE,
    BackupError,
    Manifest,
    Meter,
    Metered,
    Watch,
    manifest_from,
    parse_checksums,
    safe_name,
)
from minibrain.backup.create import staging
from minibrain.backup.databases import (
    PG_RESTORE,
    head_revision,
    kind_of,
    known_revision,
    postgres_coordinator_running,
    postgres_tables,
    restore_postgres,
    sqlite_path,
    tool,
)
from minibrain.encryption.keys import keys_for
from minibrain.encryption.rekey import Plan, Tally, visit_secrets
from minibrain.policy import config_path
from minibrain.registry.audit_chain import ChainReport, verify
from minibrain.registry.db import close_sessions, make_sessions, migrate
from minibrain.settings import DATABASE_SIDE_FILES, PRIVATE_FILE, Settings, private_folder

ASIDE = ".before-restore-"


@dataclass(frozen=True)
class Restored:
    manifest: Manifest
    files: int
    aside: list[Path] = field(default_factory=list)


@dataclass(frozen=True)
class Checked:
    chain: ChainReport
    secrets: Tally


def described(url: str) -> str:
    return make_url(url).render_as_string(hide_password=True)


def has_content(path: Path) -> bool:
    if path.is_file():
        return path.stat().st_size > 0
    return path.is_dir() and any(item.is_file() for item in path.rglob("*"))


def database_in_use(settings: Settings, kind: str) -> str | None:
    if kind == SQLITE:
        path = sqlite_path(settings.database_url)
        return str(path) if has_content(path) else None
    if not postgres_tables(settings.database_url):
        return None
    return f"the Postgres database {described(settings.database_url)}"


def preflight(settings: Settings, kind: str, replace: bool) -> None:
    if kind == POSTGRES:
        tool(PG_RESTORE)
        if postgres_coordinator_running(settings.database_url):
            raise BackupError(
                "a coordinator is running on this Postgres database: stop every coordinator, then restore"
            )
    found = database_in_use(settings, kind)
    if found is not None and not replace:
        raise BackupError(f"{found} already holds data. Restore into an empty one, or pass --force to replace it")


def check_manifest(manifest: Manifest, kind: str) -> None:
    if manifest.database != kind:
        raise BackupError(
            f"this backup holds a {DATABASE_LABELS[manifest.database]} database and this install uses "
            f"{DATABASE_LABELS[kind]}: "
            "set MINIBRAIN_DATABASE_URL to match the backup"
        )
    if not known_revision(manifest.schema_revision):
        raise BackupError(
            f"this backup's database is at schema revision {manifest.schema_revision}, newer than this release "
            f"(up to {head_revision()}): install minibrain {manifest.minibrain} or later to restore it"
        )


def read_member(archive: tarfile.TarFile, info: tarfile.TarInfo, limit: int) -> bytes:
    if info.size > limit:
        raise BackupError(f"{info.name} is too large")
    stream = archive.extractfile(info)
    if stream is None:
        raise BackupError(f"{info.name} cannot be read")
    return stream.read()


def save_member(archive: tarfile.TarFile, info: tarfile.TarInfo, target: Path) -> str:
    stream = archive.extractfile(info)
    if stream is None:
        raise BackupError(f"{info.name} cannot be read")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_FILE)
    with os.fdopen(descriptor, "wb") as sink:
        while block := stream.read(CHUNK):
            digest.update(block)
            sink.write(block)
    return digest.hexdigest()


def compare(listed: dict[str, str], found: dict[str, str]) -> None:
    missing = sorted(set(listed) - set(found))
    extra = sorted(set(found) - set(listed))
    changed = sorted(name for name in set(listed) & set(found) if listed[name] != found[name])
    for label, names in (("is missing", missing), ("is not listed in SHA256SUMS", extra), ("is damaged", changed)):
        if names:
            more = f" and {len(names) - 1} more" if len(names) > 1 else ""
            raise BackupError(f"the backup is not intact: {names[0]}{more} {label}")


def extract(source: BinaryIO | Metered, stage: Path, kind: str) -> tuple[Manifest, list[str]]:
    found: dict[str, str] = {}
    manifest: Manifest | None = None
    listed: dict[str, str] | None = None
    try:
        with tarfile.open(fileobj=source, mode="r|*") as archive:
            for info in archive:
                name = safe_name(info.name)
                if not info.isreg():
                    raise BackupError(f"{name} in the backup is not a plain file")
                if listed is not None:
                    raise BackupError(f"{name} comes after {CHECKSUMS}, which must be the last file")
                if manifest is None:
                    if name != MANIFEST:
                        raise BackupError(f"this is not a minibrain backup: it starts with {name}, not {MANIFEST}")
                    data = read_member(archive, info, MAX_MANIFEST)
                    found[MANIFEST] = hashlib.sha256(data).hexdigest()
                    manifest = manifest_from(data)
                    check_manifest(manifest, kind)
                elif name == CHECKSUMS:
                    listed = parse_checksums(read_member(archive, info, MAX_CHECKSUMS))
                elif name in found:
                    raise BackupError(f"{name} is in the backup twice")
                else:
                    found[name] = save_member(archive, info, stage / name)
    except tarfile.TarError as error:
        raise BackupError(f"the backup cannot be read: {error}") from error
    if manifest is None:
        raise BackupError("this is not a minibrain backup: it is empty")
    if listed is None:
        raise BackupError(f"the backup is cut short: it ends before {CHECKSUMS}")
    compare(listed, found)
    if manifest.database_file not in found:
        raise BackupError(f"the backup holds no {manifest.database_file}")
    return manifest, sorted(name for name in found if name != MANIFEST)


def aside_folder(settings: Settings) -> Path:
    folder = settings.home / f"{ASIDE}{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}"
    return folder.with_name(f"{folder.name}-{secrets.token_hex(3)}") if folder.exists() else folder


def move_aside(path: Path, folder: Path, moved: list[Path]) -> None:
    if not path.exists():
        return
    private_folder(folder)
    target = folder / path.name
    shutil.move(path, target)
    moved.append(target)


def restore_sqlite(settings: Settings, staged: Path, folder: Path, moved: list[Path]) -> None:
    target = sqlite_path(settings.database_url)
    target.parent.mkdir(parents=True, exist_ok=True)
    for path in (target, *(target.with_name(target.name + suffix) for suffix in DATABASE_SIDE_FILES)):
        if has_content(path):
            move_aside(path, folder, moved)
        else:
            path.unlink(missing_ok=True)
    os.replace(staged, target)
    target.chmod(PRIVATE_FILE)


def home_conflicts(settings: Settings, members: list[str], stage: Path) -> list[Path]:
    parts = {Path(name).parts[1] for name in members if name.startswith(f"{HOME}/")}
    found = [settings.home / part for part in sorted(parts) if has_content(settings.home / part)]
    config = config_path()
    staged = stage / CONFIG
    if staged.is_file() and config.is_file() and config.read_bytes() != staged.read_bytes():
        found.append(config)
    return found


def place_home(settings: Settings, stage: Path, folder: Path, moved: list[Path]) -> None:
    for part in HOME_PARTS:
        staged = stage / HOME / part
        if not staged.is_dir():
            continue
        target = settings.home / part
        if has_content(target):
            move_aside(target, folder, moved)
        elif target.is_dir():
            shutil.rmtree(target)
        os.replace(staged, target)
    for part in ("keys", "secrets"):
        if (settings.home / part).is_dir():
            private_folder(settings.home / part)
    config = config_path()
    staged = stage / CONFIG
    if not staged.is_file() or (config.is_file() and config.read_bytes() == staged.read_bytes()):
        return
    if config.is_file():
        if config.parent == settings.home:
            move_aside(config, folder, moved)
        else:
            stamped = config.with_name(f"{config.name}{folder.name}")
            os.replace(config, stamped)
            moved.append(stamped)
    config.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(staged, config)


def restore_backup(
    settings: Settings,
    source: BinaryIO,
    replace: bool = False,
    watch: Watch | None = None,
    size: int | None = None,
) -> Restored:
    watching = watch or Watch()
    kind = kind_of(settings.database_url)
    preflight(settings, kind, replace)
    stage = staging(settings.home, ".restore-")
    moved: list[Path] = []
    try:
        watching.stage("Reading and checking the archive")
        manifest, members = extract(Metered(source, Meter(size, watching.moved)), stage, kind)
        conflicts = home_conflicts(settings, members, stage)
        if conflicts and not replace:
            names = ", ".join(str(path) for path in conflicts)
            raise BackupError(f"{names} already hold data. Restore into an empty home folder, or pass --force")
        watching.stage("Putting the files in place")
        folder = aside_folder(settings)
        if kind == SQLITE:
            restore_sqlite(settings, stage / manifest.database_file, folder, moved)
        else:
            restore_postgres(settings.database_url, stage / manifest.database_file, replace)
        place_home(settings, stage, folder, moved)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return Restored(manifest=manifest, files=len(members), aside=moved)


def check_restored(settings: Settings) -> Checked:
    migrate(settings.database_url)
    sessions = make_sessions(settings.database_url)
    keys = keys_for(settings)
    keys.attach(sessions)
    try:
        with sessions() as session:
            chain = verify(session)
            tally = Tally()
            visit_secrets(session, keys, Plan(), tally)
            session.rollback()
    finally:
        close_sessions(sessions)
    return Checked(chain=chain, secrets=tally)
