import contextlib
import dataclasses
import errno
import hashlib
import json
import os
import secrets
import shutil
import tarfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

import yaml
from sqlalchemy import make_url
from sqlalchemy.exc import SQLAlchemyError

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
    sqlite_coordinator_running,
    sqlite_path,
    tool,
)
from minibrain.encryption.envelope import EnvelopeError
from minibrain.encryption.keys import KEY_DIR, KEY_ENV, KEY_FILE, OFF, Keys, key_file, records_of
from minibrain.encryption.providers import LOCAL, KeyUnavailableError
from minibrain.encryption.rekey import Plan, Tally, visit_secrets
from minibrain.policy import config_path
from minibrain.redaction import redact
from minibrain.registry.audit_chain import ChainReport, verify
from minibrain.registry.db import close_sessions, make_sessions, migrate
from minibrain.settings import DATABASE_SIDE_FILES, PRIVATE_FILE, Settings, private_folder

ASIDE = ".before-restore-"
SHOWN_CHARS = 400
TAIL_BLOCK = 64 * 1024
TRUST_POLICY = ("encryption", "vault_", "hsm_", "kms_", "network", "allowed_hosts", "default_role")
READING = "Reading and checking the archive"
CHECKING_KEY = "Checking the master key"
PLACING = "Putting the files in place"


@dataclass(frozen=True)
class Checked:
    chain: ChainReport
    secrets: Tally


@dataclass(frozen=True)
class Restored:
    manifest: Manifest
    files: int
    aside: list[Path] = field(default_factory=list)
    checked: Checked | None = None
    trusted: list[str] = field(default_factory=list)


def shown(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
    text = "".join(char if char.isprintable() else "?" for char in text)
    return text if len(text) <= SHOWN_CHARS else f"{text[: SHOWN_CHARS - 1]}…"


def section(loaded: dict[Any, Any], name: str) -> dict[Any, Any]:
    found = loaded.get(name)
    return found if isinstance(found, dict) else {}


def trust_lines(text: str) -> list[str]:
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError:
        return ["minibrain.yaml: not valid YAML; the coordinator will refuse it"]
    if not isinstance(loaded, dict):
        return []
    policy = redact(section(loaded, "policy"))
    chosen = [f"policy.{key} = {shown(value)}" for key, value in policy.items() if str(key).startswith(TRUST_POLICY)]
    return chosen + [f"auth.{key} = {shown(value)}" for key, value in redact(section(loaded, "auth")).items()]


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
    if kind == SQLITE and sqlite_coordinator_running(sqlite_path(settings.database_url)):
        raise BackupError("a minibrain process has this SQLite database open: stop minibrain, then restore")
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


def drain(source: BinaryIO | Metered) -> None:
    while source.read(TAIL_BLOCK):
        continue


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
        drain(source)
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


def removed(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


class Placement:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.moved: list[Path] = []
        self.undo: list[Callable[[], object]] = []

    def aside(self, path: Path) -> None:
        if not path.exists():
            return
        private_folder(self.folder)
        target = self.folder / path.name
        shutil.move(path, target)
        self.moved.append(target)
        self.undo.append(lambda: shutil.move(target, path))

    def put(self, staged: Path, target: Path) -> None:
        try:
            os.replace(staged, target)
        except OSError as error:
            if error.errno != errno.EXDEV:
                raise
            shutil.move(staged, target)
        self.undo.append(lambda: removed(target))

    def copy(self, staged: Path, target: Path) -> None:
        shutil.copyfile(staged, target)
        self.undo.append(lambda: removed(target))

    def renamed(self, path: Path, stamped: Path) -> None:
        os.replace(path, stamped)
        self.moved.append(stamped)
        self.undo.append(lambda: os.replace(stamped, path))

    def roll_back(self) -> None:
        for step in reversed(self.undo):
            with contextlib.suppress(OSError):
                step()
        with contextlib.suppress(OSError):
            self.folder.rmdir()


def restore_sqlite(settings: Settings, staged: Path, placement: Placement) -> None:
    target = sqlite_path(settings.database_url)
    target.parent.mkdir(parents=True, exist_ok=True)
    for path in (target, *(target.with_name(target.name + suffix) for suffix in DATABASE_SIDE_FILES)):
        if has_content(path):
            placement.aside(path)
        else:
            path.unlink(missing_ok=True)
    placement.put(staged, target)
    target.chmod(PRIVATE_FILE)


def home_conflicts(settings: Settings, members: list[str], stage: Path) -> list[Path]:
    parts = {Path(name).parts[1] for name in members if name.startswith(f"{HOME}/")}
    found = [settings.home / part for part in sorted(parts) if has_content(settings.home / part)]
    config = config_path()
    staged = stage / CONFIG
    if staged.is_file() and config.is_file() and config.read_bytes() != staged.read_bytes():
        found.append(config)
    return found


def place_home(settings: Settings, stage: Path, placement: Placement) -> list[str]:
    for part in HOME_PARTS:
        staged = stage / HOME / part
        if not staged.is_dir():
            continue
        target = settings.home / part
        if has_content(target):
            placement.aside(target)
        elif target.is_dir():
            shutil.rmtree(target)
        placement.put(staged, target)
    for part in ("keys", "secrets"):
        if (settings.home / part).is_dir():
            private_folder(settings.home / part)
    config = config_path()
    staged = stage / CONFIG
    if not staged.is_file() or (config.is_file() and config.read_bytes() == staged.read_bytes()):
        return []
    if config.is_file():
        if config.parent == settings.home:
            placement.aside(config)
        else:
            placement.renamed(config, config.with_name(f"{config.name}{placement.folder.name}"))
    config.parent.mkdir(parents=True, exist_ok=True)
    placement.copy(staged, config)
    return trust_lines(staged.read_text(errors="replace"))


def needs_key(manifest: Manifest) -> bool:
    record = manifest.master_key
    return str(record.get("provider") or LOCAL) in (LOCAL, OFF) and not record.get("in_archive")


def missing_key(settings: Settings, manifest: Manifest) -> str:
    target = key_file(settings).path
    made = manifest.master_key.get("file") or f"{KEY_DIR}/{KEY_FILE} in its home folder"
    return (
        f"this backup was made without the master key and {target} does not exist: copy {made} from the install "
        f"that made it to {target}, or set {KEY_ENV} to it, then restore again"
    )


def key_settings(settings: Settings, manifest: Manifest, stage: Path, url: str) -> Settings:
    home = stage / HOME if manifest.master_key.get("in_archive") else settings.home
    return dataclasses.replace(settings, home=home, database=url)


def unopened(tally: Tally, path: Path) -> str:
    count = len(tally.problems)
    return f"{count} of {tally.secrets} stored secrets do not open with the master key at {path} ({tally.problems[0]})"


def check_staged(settings: Settings, manifest: Manifest, stage: Path) -> Checked:
    url = f"sqlite:///{stage / manifest.database_file}"
    migrate(url)
    checking = key_settings(settings, manifest, stage, url)
    present = key_file(checking).path.is_file()
    if needs_key(manifest) and not present and key_records(url):
        raise BackupError(missing_key(settings, manifest))
    checked = check_database(checking, url, secrets=present or not needs_key(manifest), opening=True)
    if checked.secrets.problems:
        hint = f"; copy the master key of the install that made it ({manifest.master_key.get('file')})"
        found = unopened(checked.secrets, key_file(checking).path)
        raise BackupError(f"{found}{hint if needs_key(manifest) else ''}")
    return checked


def check_key(settings: Settings, manifest: Manifest, stage: Path, kind: str) -> Checked | None:
    if kind == SQLITE:
        return check_staged(settings, manifest, stage)
    if needs_key(manifest) and not key_file(settings).path.is_file():
        raise BackupError(missing_key(settings, manifest))
    return None


class StepFailed(BackupError):
    pass


def failed(step: str, error: Exception, after: str) -> StepFailed:
    return StepFailed(f"{step.lower()} failed: {error}; {after}")


def put_back(kind: str) -> str:
    return "everything was put back as it was" if kind == SQLITE else "the home folder was put back as it was"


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
    fresh = not settings.home.exists()
    stage = staging(settings.home, ".restore-")
    placement = Placement(aside_folder(settings))
    step = READING
    done = False
    trusted: list[str] = []
    try:
        watching.stage(step)
        manifest, members = extract(Metered(source, Meter(size, watching.moved)), stage, kind)
        conflicts = home_conflicts(settings, members, stage)
        if conflicts and not replace:
            names = ", ".join(str(path) for path in conflicts)
            raise StepFailed(f"{names} already hold data. Restore into an empty home folder, or pass --force")
        step = CHECKING_KEY
        watching.stage(step)
        checked = check_key(settings, manifest, stage, kind)
        step = PLACING
        watching.stage(step)
        try:
            if kind == SQLITE:
                restore_sqlite(settings, stage / manifest.database_file, placement)
            else:
                restore_postgres(settings.database_url, stage / manifest.database_file, replace)
            trusted = place_home(settings, stage, placement)
        except Exception as error:
            placement.roll_back()
            raise failed(step, error, put_back(kind)) from error
        done = True
    except StepFailed:
        raise
    except (BackupError, OSError, SQLAlchemyError, KeyUnavailableError, EnvelopeError) as error:
        raise failed(step, error, "nothing was changed") from error
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        if fresh and not done:
            with contextlib.suppress(OSError):
                settings.home.rmdir()
    return Restored(manifest=manifest, files=len(members), aside=placement.moved, checked=checked, trusted=trusted)


def key_records(url: str) -> bool:
    sessions = make_sessions(url)
    try:
        with sessions() as session:
            return bool(records_of(session))
    finally:
        close_sessions(sessions)


def check_database(settings: Settings, url: str, secrets: bool = True, opening: bool = False) -> Checked:
    sessions = make_sessions(url)
    keys = Keys(settings)
    keys.attach(sessions)
    tally = Tally()
    try:
        with sessions() as session:
            chain = verify(session)
            if secrets:
                visit_secrets(session, keys, Plan(rewrap=opening), tally)
            session.rollback()
    finally:
        close_sessions(sessions)
    return Checked(chain=chain, secrets=tally)


def check_restored(settings: Settings) -> Checked:
    migrate(settings.database_url)
    return check_database(settings, settings.database_url)
