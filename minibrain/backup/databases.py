import contextlib
import os
import shutil
import sqlite3
import subprocess
from collections.abc import Callable
from pathlib import Path

import psutil
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import MetaData, create_engine, inspect, make_url, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from minibrain.backup.archive import POSTGRES, SQLITE, BackupError
from minibrain.leader import LOCK_KEY
from minibrain.registry.db import MIGRATIONS, is_sqlite
from minibrain.uninstall import running_processes

PG_DUMP = "pg_dump"
PG_RESTORE = "pg_restore"
CLIENT_TOOLS = (
    "the PostgreSQL client tools at the server's major version or later "
    "(postgresql-client on Debian and Ubuntu, postgresql-client-<version> from apt.postgresql.org for a newer "
    "server, libpq on Homebrew)"
)
NO_SCHEMA = "holds no minibrain tables: start the coordinator on it once, or check MINIBRAIN_DATABASE_URL"

type Reader[T] = Callable[[Session], T]


def kind_of(url: str) -> str:
    if is_sqlite(url):
        return SQLITE
    backend = make_url(url).get_backend_name()
    if backend != POSTGRES:
        raise BackupError(f"backups cover SQLite and Postgres databases, not {backend}")
    return POSTGRES


def sqlite_path(url: str) -> Path:
    database = make_url(url).database
    if not database or database == ":memory:":
        raise BackupError(f"{url} is not a SQLite database file")
    return Path(database)


def tool(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise BackupError(f"{name} is not on the PATH. Install {CLIENT_TOOLS}, then run this again")
    return found


def libpq(url: str) -> tuple[str, dict[str, str]]:
    parsed = make_url(url)
    environment = dict(os.environ)
    if parsed.password:
        environment["PGPASSWORD"] = str(parsed.password)
    address = parsed.set(drivername="postgresql", password=None).render_as_string(hide_password=False)
    return address, environment


def run_tool(command: list[str], environment: dict[str, str]) -> None:
    done = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        detail = done.stderr.strip() or f"exit code {done.returncode}"
        raise BackupError(f"{Path(command[0]).name} failed: {detail}")


def revision_of(session: Session) -> str:
    try:
        found = [str(row) for row in session.execute(text("SELECT version_num FROM alembic_version")).scalars()]
    except SQLAlchemyError as error:
        raise BackupError(f"the database {NO_SCHEMA}") from error
    if len(found) != 1:
        raise BackupError(f"the database {NO_SCHEMA}")
    return found[0]


def scripts() -> ScriptDirectory:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    return ScriptDirectory.from_config(config)


def known_revision(revision: str) -> bool:
    try:
        return scripts().get_revision(revision) is not None
    except CommandError:
        return False


def head_revision() -> str:
    return str(scripts().get_current_head())


def sqlite_snapshot[T](url: str, target: Path, read: Reader[T]) -> T:
    source = sqlite_path(url)
    if not source.is_file() or source.stat().st_size == 0:
        raise BackupError(f"{source} {NO_SCHEMA}")
    origin = sqlite3.connect(source, timeout=30)
    copy = sqlite3.connect(target)
    try:
        origin.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")
    finally:
        copy.close()
        origin.close()
    engine = create_engine(f"sqlite:///{target}", poolclass=NullPool)
    try:
        with Session(engine) as session:
            return read(session)
    finally:
        engine.dispose()


def postgres_snapshot[T](url: str, target: Path, read: Reader[T]) -> T:
    pg_dump = tool(PG_DUMP)
    address, environment = libpq(url)
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            connection.execution_options(isolation_level="REPEATABLE READ")
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                snapshot = str(connection.execute(text("SELECT pg_export_snapshot()")).scalar_one())
                with Session(bind=connection) as session:
                    found = read(session)
                command = [pg_dump, "--format=custom", "--no-password", f"--snapshot={snapshot}"]
                run_tool([*command, f"--file={target}", f"--dbname={address}"], environment)
                return found
    finally:
        engine.dispose()


def snapshot[T](url: str, target: Path, read: Reader[T]) -> T:
    if kind_of(url) == SQLITE:
        return sqlite_snapshot(url, target, read)
    return postgres_snapshot(url, target, read)


def postgres_tables(url: str) -> list[str]:
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            return inspect(connection).get_table_names()
    finally:
        engine.dispose()


def postgres_coordinator_running(url: str) -> bool:
    engine = create_engine(url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as connection:
            free = bool(connection.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_KEY}).scalar())
            if free:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_KEY})
            return not free
    finally:
        engine.dispose()


def sqlite_coordinator_running(path: Path) -> bool:
    if not path.is_file():
        return False
    wanted = path.resolve()
    for pid in running_processes():
        with contextlib.suppress(psutil.Error, OSError):
            if any(Path(item.path).resolve() == wanted for item in psutil.Process(pid).open_files()):
                return True
    return False


def drop_tables(url: str) -> None:
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.begin() as connection:
            found = MetaData()
            found.reflect(bind=connection)
            found.drop_all(bind=connection)
    finally:
        engine.dispose()


def pg_restore_from(url: str, dump: Path) -> None:
    address, environment = libpq(url)
    command = [tool(PG_RESTORE), "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction"]
    run_tool([*command, "--no-password", f"--dbname={address}", str(dump)], environment)


def restore_postgres(url: str, dump: Path, replace: bool) -> None:
    tool(PG_RESTORE)
    if not replace:
        pg_restore_from(url, dump)
        return
    previous = dump.with_name(f"{dump.name}.previous")
    postgres_snapshot(url, previous, lambda _session: None)
    drop_tables(url)
    try:
        pg_restore_from(url, dump)
    except BaseException as error:
        try:
            drop_tables(url)
            pg_restore_from(url, previous)
        except Exception as again:
            raise BackupError(f"{error}; putting the database back as it was also failed: {again}") from again
        raise
    finally:
        previous.unlink(missing_ok=True)
