import os
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from minibrain.backup.archive import BackupError
from minibrain.backup.databases import head_revision, known_revision, revision_of, sqlite_path, sqlite_snapshot
from minibrain.cli_output import say
from minibrain.registry.db import is_sqlite, migrate
from minibrain.settings import PRIVATE_FILE, Settings, private_folder
from minibrain.versions import library_version

SKIP_ENV = "MINIBRAIN_UPGRADE_BACKUP"
SKIPPED = ("0", "off", "false", "no")
FOLDER = "backups"
PREFIX = "minibrain-before-upgrade-"
SUFFIX = ".db"
POSTGRES_NOTE = "Postgres: minibrain does not back up the database before migrating; use your database's own backups"
KEEP = 3
VERSION_TABLE = "alembic_version"

Say = Callable[[str], None]


class UpgradeBackupError(Exception):
    pass


def running_version() -> str:
    return library_version("minibrain") or "unknown"


def empty_sqlite(url: str) -> bool:
    path = sqlite_path(url)
    return not path.is_file() or path.stat().st_size == 0


def current_revision(url: str) -> str | None:
    if is_sqlite(url) and empty_sqlite(url):
        return None
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            if VERSION_TABLE not in inspect(connection).get_table_names():
                return None
            found = [str(row) for row in connection.execute(text("SELECT version_num FROM alembic_version")).scalars()]
    finally:
        engine.dispose()
    return found[0] if len(found) == 1 else None


def pending(url: str) -> str | None:
    found = current_revision(url)
    if found is None or found == head_revision() or not known_revision(found):
        return None
    return found


def backups_folder(settings: Settings) -> Path:
    return settings.home / FOLDER


def kept_backups(folder: Path) -> list[Path]:
    return sorted(folder.glob(f"{PREFIX}*{SUFFIX}"))


def prune(folder: Path, keep: int = KEEP) -> list[Path]:
    dropped = kept_backups(folder)[:-keep]
    for path in dropped:
        path.unlink(missing_ok=True)
    return dropped


def copy_database(url: str, target: Path) -> None:
    draft = target.with_name(f".{target.name}.partial")
    draft.unlink(missing_ok=True)
    try:
        sqlite_snapshot(url, draft, revision_of)
        draft.chmod(PRIVATE_FILE)
        os.replace(draft, target)
    finally:
        draft.unlink(missing_ok=True)


def backup_before_upgrade(settings: Settings, moment: datetime | None = None) -> Path:
    folder = backups_folder(settings)
    private_folder(folder)
    stamp = (moment or datetime.now(UTC)).strftime("%Y%m%d-%H%M%S")
    target = folder / f"{PREFIX}{stamp}{SUFFIX}"
    if target.exists():
        raise BackupError(f"{target} already exists")
    copy_database(settings.database_url, target)
    prune(folder)
    return target


def skipped() -> bool:
    return os.environ.get(SKIP_ENV, "").strip().lower() in SKIPPED


def refusal(settings: Settings, revision: str, error: Exception) -> str:
    return (
        f"minibrain: the backup before migrating the database from revision {revision} to v{running_version()} "
        f"failed, so nothing was migrated: {error}. Fix that and start again; or copy "
        f"{sqlite_path(settings.database_url)} somewhere safe with main stopped and start once with {SKIP_ENV}=0"
    )


def backed_up(settings: Settings, revision: str, tell: Say) -> Path | None:
    if not is_sqlite(settings.database_url):
        tell(POSTGRES_NOTE)
        return None
    if skipped():
        tell(f"minibrain: migrating the database to v{running_version()} without a backup first ({SKIP_ENV}=0)")
        return None
    try:
        taken = backup_before_upgrade(settings)
    except (BackupError, OSError, sqlite3.Error, SQLAlchemyError) as error:
        raise UpgradeBackupError(refusal(settings, revision, error)) from error
    tell(f"minibrain: backed up the database before migrating it to v{running_version()}: {taken}")
    return taken


def migrate_safely(settings: Settings, tell: Say = say) -> Path | None:
    revision = pending(settings.database_url)
    taken = backed_up(settings, revision, tell) if revision is not None else None
    migrate(settings.database_url)
    return taken
