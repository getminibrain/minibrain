import json
import math
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import DateTime, create_engine, event, inspect, update
from sqlalchemy.engine import Dialect, Engine
from sqlalchemy.orm import DeclarativeBase, QueryableAttribute, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

MIGRATIONS = Path(__file__).parent / "migrations"


class Base(DeclarativeBase):
    pass


class UtcDateTime(TypeDecorator[datetime]):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        aware = value if value.tzinfo else value.replace(tzinfo=UTC)
        utc = aware.astimezone(UTC)
        return utc.replace(tzinfo=None) if dialect.name == "sqlite" else utc

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


class MigrationError(Exception):
    pass


def sqlite_pragmas(foreign_keys: bool) -> Callable[[Any, Any], None]:
    def configure(connection: Any, _record: Any) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys else 'OFF'}")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    return configure


def finite(value: Any) -> Any:
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: finite(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [finite(item) for item in value]
    return value


def finite_json(value: Any) -> str:
    try:
        return json.dumps(value, allow_nan=False)
    except ValueError:
        return json.dumps(finite(value), allow_nan=False)


def make_engine(url: str, foreign_keys: bool = True) -> Engine:
    if not is_sqlite(url):
        return create_engine(url, pool_pre_ping=True, json_serializer=finite_json)
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30}, json_serializer=finite_json)
    event.listen(engine, "connect", sqlite_pragmas(foreign_keys))
    return engine


def check_foreign_keys(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":
        return
    with engine.connect() as connection:
        broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
    if broken:
        raise MigrationError(f"foreign keys broken after migrating: {broken[:5]}")


def migrate(url: str) -> None:
    engine = make_engine(url, foreign_keys=False)
    try:
        config = Config()
        config.set_main_option("script_location", str(MIGRATIONS))
        config.attributes["engine"] = engine
        command.upgrade(config, "head")
        check_foreign_keys(engine)
    finally:
        engine.dispose()


def lock_row(session: Session, row: Base, column: QueryableAttribute[Any]) -> bool:
    mapper = inspect(row).mapper
    key = mapper.primary_key[0]
    claim = (
        update(type(row))
        .where(key == mapper.primary_key_from_instance(row)[0])
        .values({column: column})
        .returning(key)
        .execution_options(synchronize_session=False)
    )
    if session.execute(claim).scalar() is None:
        return False
    session.expire(row)
    return True


def make_sessions(url: str) -> sessionmaker[Session]:
    return sessionmaker(make_engine(url), expire_on_commit=False)


def close_sessions(sessions: sessionmaker[Session]) -> None:
    engine = sessions.kw.get("bind")
    if isinstance(engine, Engine):
        engine.dispose()
