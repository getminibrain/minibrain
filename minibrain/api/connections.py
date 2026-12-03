from collections.abc import Callable
from typing import cast

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from minibrain.api.access import admin, builder
from minibrain.api.deps import SessionDep, SettingsDep, StoreDep
from minibrain.api.schemas import (
    ConnectionBody,
    ConnectionCheck,
    ConnectionInfo,
    ConnectionKind,
    ConnectionSourceRef,
    ConnectionTables,
    ConnectionTestBody,
    DatabaseSourceCreate,
    ExtensionInfo,
    ExtensionsInfo,
    IcebergSourceCreate,
    S3SourceCreate,
    SourceAdded,
)
from minibrain.api.sources import ADDED_RESPONSES, added_source
from minibrain.auth.identity import current_actor
from minibrain.connections.spec import ConnectionConfig, ConnectionProblem, clean, clean_name, config_from
from minibrain.connections.store import (
    Resolved,
    blocked,
    check_policy,
    config_of,
    create_connection,
    delete_connection,
    get_connection,
    list_connections,
    locked,
    reference,
    require_editable,
    resolve,
    secret_of,
    secret_problem,
    update_connection,
)
from minibrain.data import extensions
from minibrain.data.remote import DATABASE, ICEBERG, S3_SOURCE, database_tables, probe
from minibrain.data.shared import add_remote
from minibrain.data.sources import SourceError
from minibrain.policy import PolicyError
from minibrain.registry.models import AuditEvent, Connection
from minibrain.settings import Settings

router = APIRouter(prefix="/api")
TESTED = "connection.test"


def body_config(body: ConnectionBody) -> ConnectionConfig:
    return config_from(body.model_dump(exclude={"name", "secret", "id"}))


def connection_info(session: Session, settings: Settings, connection: Connection) -> ConnectionInfo:
    config = config_of(connection)
    ref = reference(connection)
    missing = secret_problem(settings, connection)
    return ConnectionInfo(
        id=connection.id,
        name=connection.name,
        kind=cast(ConnectionKind, config.kind),
        endpoint=config.endpoint,
        region=config.region,
        bucket=config.bucket,
        access_key=config.access_key,
        path_style=config.path_style,
        host=config.host,
        port=config.port,
        database=config.database,
        user=config.user,
        ssl_mode=config.ssl_mode,
        summary=config.summary,
        secret_set=missing is None,
        secret_source=ref.label if ref is not None else None,
        locked=locked(connection),
        problem=blocked(session, connection) or missing,
        sources=[ConnectionSourceRef(id=source.id, name=source.name) for source in connection.sources],
        created_at=connection.created_at,
        updated_at=connection.updated_at,
    )


@router.get("/connections", dependencies=[Depends(builder)], summary="List connections")
def read_connections(session: SessionDep, settings: SettingsDep) -> list[ConnectionInfo]:
    found = list_connections(session)
    session.commit()
    return [connection_info(session, settings, connection) for connection in found]


@router.post("/connections", status_code=201, dependencies=[Depends(admin)], summary="Add a connection")
def add_connection(body: ConnectionBody, session: SessionDep, settings: SettingsDep) -> ConnectionInfo:
    connection = create_connection(session, settings, body.name, body_config(body), body.secret, current_actor())
    session.commit()
    return connection_info(session, settings, connection)


@router.put("/connections/{connection_id}", dependencies=[Depends(admin)], summary="Change a connection")
def change_connection(
    connection_id: int, body: ConnectionBody, session: SessionDep, settings: SettingsDep
) -> ConnectionInfo:
    connection = get_connection(session, connection_id)
    update_connection(session, settings, connection, body.name, body_config(body), body.secret, current_actor())
    session.commit()
    return connection_info(session, settings, connection)


@router.delete(
    "/connections/{connection_id}", status_code=204, dependencies=[Depends(admin)], summary="Remove a connection"
)
def remove_connection(connection_id: int, session: SessionDep) -> None:
    delete_connection(session, get_connection(session, connection_id), current_actor())
    session.commit()


ONLY_SAVED_ADDRESS = "the saved secret goes only to {saved}; give the secret again to test {draft}"


def draft_resolved(session: Session, settings: Settings, body: ConnectionTestBody) -> Resolved:
    name, config = clean_name(body.name), clean(body_config(body))
    check_policy(session, name, config)
    secret = (body.secret or "").strip()
    if not secret and body.id is not None:
        saved = get_connection(session, body.id)
        require_editable(saved)
        if config.address != config_of(saved).address:
            raise ConnectionProblem(ONLY_SAVED_ADDRESS.format(saved=config_of(saved).summary, draft=config.summary))
        secret = secret_of(settings, saved)
    if not secret:
        raise ConnectionProblem("give the secret to test with")
    return Resolved(id=body.id or 0, name=name, config=config, secret=secret)


def tested(
    session: Session, target: str, name: str, config: ConnectionConfig, check: ConnectionCheck, saved: bool
) -> None:
    detail = {"name": name, "kind": config.kind, "address": config.summary, "saved_secret": saved, "ok": check.ok}
    session.add(AuditEvent(actor=current_actor(), action=TESTED, target=target, detail=detail))
    session.commit()


def checked(connection: Callable[[], Resolved]) -> ConnectionCheck:
    try:
        return ConnectionCheck(ok=True, message=probe(connection()))
    except (SourceError, ConnectionProblem, PolicyError) as error:
        return ConnectionCheck(ok=False, message=str(error))


@router.post("/connections/test", dependencies=[Depends(admin)], summary="Test connection settings")
def test_connection(body: ConnectionTestBody, session: SessionDep, settings: SettingsDep) -> ConnectionCheck:
    check = checked(lambda: draft_resolved(session, settings, body))
    target = f"connection:{body.id}" if body.id is not None else "connection"
    tested(session, target, body.name, body_config(body), check, not (body.secret or "").strip())
    return check


@router.post("/connections/{connection_id}/test", dependencies=[Depends(admin)], summary="Test a saved connection")
def test_saved_connection(connection_id: int, session: SessionDep, settings: SettingsDep) -> ConnectionCheck:
    connection = get_connection(session, connection_id)
    check = checked(lambda: resolve(session, settings, connection))
    tested(session, f"connection:{connection.id}", connection.name, config_of(connection), check, True)
    return check


@router.get(
    "/connections/{connection_id}/tables", dependencies=[Depends(builder)], summary="List a connection's tables"
)
def connection_tables(connection_id: int, session: SessionDep, settings: SettingsDep) -> ConnectionTables:
    connection = resolve(session, settings, get_connection(session, connection_id))
    if connection.config.kind not in ("postgres", "mysql"):
        raise ConnectionProblem(f"{connection.name} is not a database connection")
    return ConnectionTables(tables=database_tables(connection))


@router.get("/extensions", dependencies=[Depends(builder)], summary="List DuckDB extensions")
def read_extensions() -> ExtensionsInfo:
    return ExtensionsInfo(
        version=extensions.engine_version(),
        platform=extensions.platform(),
        directory=str(extensions.directory()),
        repository=extensions.repository(),
        command=extensions.INSTALL_COMMAND,
        extensions=[
            ExtensionInfo(name=state.name, purpose=state.purpose, installed=state.installed)
            for state in extensions.status()
        ],
    )


@router.post(
    "/sources/s3",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Add an S3 source",
)
def add_s3_source(
    body: S3SourceCreate, response: Response, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceAdded:
    added = add_remote(
        session, settings, store, S3_SOURCE, body.connection_id, body.name, path=body.path, format=body.format
    )
    return added_source(session, settings, store, added, response)


@router.post(
    "/sources/database",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Add a database source",
)
def add_database_source(
    body: DatabaseSourceCreate, response: Response, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceAdded:
    added = add_remote(
        session,
        settings,
        store,
        DATABASE,
        body.connection_id,
        body.name,
        path=body.table,
        query=body.query,
        change_column=body.change_column,
    )
    return added_source(session, settings, store, added, response)


@router.post(
    "/sources/iceberg",
    status_code=201,
    responses=ADDED_RESPONSES,
    dependencies=[Depends(builder)],
    summary="Add an Iceberg source",
)
def add_iceberg_source(
    body: IcebergSourceCreate, response: Response, session: SessionDep, settings: SettingsDep, store: StoreDep
) -> SourceAdded:
    added = add_remote(session, settings, store, ICEBERG, body.connection_id, body.name, path=body.path)
    return added_source(session, settings, store, added, response)
