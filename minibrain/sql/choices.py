from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from minibrain.connections.spec import DATABASES, KIND_LABELS
from minibrain.connections.store import get_connection, list_connections, resolve
from minibrain.registry.service import ConflictError
from minibrain.settings import Settings
from minibrain.sql.databases import (
    DEMO_DATABASES,
    SQLITE,
    DatabaseProblem,
    DatabaseRef,
    demo_database,
    open_database,
    read_at,
)
from minibrain.sql.schema import rendered_schema


@dataclass(frozen=True)
class Choice:
    ref: DatabaseRef
    name: str
    dialect: str
    description: str


def choices(session: Session) -> list[Choice]:
    found = [
        Choice(
            DatabaseRef(connection=connection.id),
            connection.name,
            KIND_LABELS[connection.kind],
            f"{KIND_LABELS[connection.kind]} connection",
        )
        for connection in list_connections(session)
        if connection.kind in DATABASES
    ]
    demos = [
        Choice(DatabaseRef(demo=demo.key), demo.name, SQLITE, demo.description)
        for demo in DEMO_DATABASES.values()
        if demo.path.is_file()
    ]
    return found + demos


def chosen(session: Session, connection_id: int | None, demo: str | None) -> Choice:
    if (connection_id is None) == (demo is None):
        raise ConflictError("pick one database: a PostgreSQL or MySQL connection, or a demo database")
    if demo is not None:
        found = demo_database(demo)
        return Choice(DatabaseRef(demo=found.key), found.name, SQLITE, found.description)
    connection = get_connection(session, int(connection_id or 0))
    if connection.kind not in DATABASES:
        raise ConflictError(f"{connection.name} is not a PostgreSQL or MySQL connection")
    label = KIND_LABELS[connection.kind]
    return Choice(DatabaseRef(connection=connection.id), connection.name, label, f"{label} connection")


def read_database(session: Session, settings: Settings, choice: Choice, queries: Iterable[str]) -> dict[str, Any]:
    ref = choice.ref
    resolved = None
    if ref.connection is not None:
        resolved = resolve(session, settings, get_connection(session, ref.connection))
    database = open_database(ref, resolved)
    try:
        tables = database.tables()
    finally:
        database.close()
    if not tables:
        raise DatabaseProblem(f"{choice.name} has no tables this connection can read")
    rendered = rendered_schema(tables, queries)
    return ref.as_dict() | {
        "name": choice.name,
        "dialect": choice.dialect,
        "schema": rendered.text,
        "tables": rendered.tables,
        "shown": rendered.shown,
        "read_at": read_at(),
    }
