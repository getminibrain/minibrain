import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from minibrain.backup.archive import BackupError
from minibrain.backup.create import create_backup, opened_output
from minibrain.backup.databases import head_revision, known_revision, sqlite_path
from minibrain.cli_output import say
from minibrain.registry.db import is_sqlite, migrate
from minibrain.settings import Settings, private_folder
from minibrain.versions import library_version

SKIP_ENV = "MINIBRAIN_UPGRADE_BACKUP"
SKIPPED = ("0", "off", "false", "no")
FOLDER = "backups"
PREFIX = "minibrain-before-upgrade-"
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
    return sorted(folder.glob(f"{PREFIX}*.tar"))


def prune(folder: Path, keep: int = KEEP) -> list[Path]:
    dropped = kept_backups(folder)[:-keep]
    for path in dropped:
        path.unlink(missing_ok=True)
    return dropped


def backup_before_upgrade(settings: Settings, moment: datetime | None = None) -> Path:
    folder = backups_folder(settings)
    private_folder(folder)
    stamp = (moment or datetime.now(UTC)).strftime("%Y%m%d-%H%M%S")
    target = folder / f"{PREFIX}{stamp}.tar"
    with opened_output(target) as sink:
        create_backup(settings, sink)
    prune(folder)
    return target


def skipped() -> bool:
    return os.environ.get(SKIP_ENV, "").strip().lower() in SKIPPED


def refusal(revision: str, error: Exception) -> str:
    return (
        f"minibrain: the backup before migrating the database from revision {revision} to v{running_version()} "
        f"failed, so nothing was migrated: {error}. Fix that and start again; or back up yourself with the release "
        f"you had (minibrain backup) and start once with {SKIP_ENV}=0"
    )


def migrate_safely(settings: Settings, tell: Say = say) -> Path | None:
    revision = pending(settings.database_url)
    taken: Path | None = None
    if revision is not None and skipped():
        tell(f"minibrain: migrating the database to v{running_version()} without a backup first ({SKIP_ENV}=0)")
    elif revision is not None:
        try:
            taken = backup_before_upgrade(settings)
        except (BackupError, OSError, SQLAlchemyError) as error:
            raise UpgradeBackupError(refusal(revision, error)) from error
        tell(
            f"minibrain: backed up the database before migrating it to v{running_version()}: {taken} "
            "(without the master key)"
        )
    migrate(settings.database_url)
    return taken
