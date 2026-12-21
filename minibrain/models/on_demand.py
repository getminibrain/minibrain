import logging
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from minibrain.leader import Leader
from minibrain.models.deployments import owner_row, served_base, served_name, serving_pool, stop_moving
from minibrain.models.gpus import AFTER, GRANT_NODE, HOLDER, slot_model
from minibrain.registry.compute import live_engines
from minibrain.registry.engine_failures import FAILED, label_of
from minibrain.registry.models import (
    SYSTEM_ACTOR,
    AuditEvent,
    Deployment,
    DeploymentLoad,
    EngineGrant,
    EngineReplica,
    Job,
    JobStatus,
    Model,
    now,
)

ALWAYS_ON = "always_on"
FIXED = "fixed"
ON_DEMAND = "on_demand"
READY = "ready"
LOADED = "ready"
LOAD_FAILED = "failed"
LOAD_CANCELLED = "cancelled"
UNLOAD_ACTION = "model.unload"
LOAD_ACTION = "model.load"
ASKED_BY_REQUEST = "a request arrived while it was unloaded"
TAKEN_BEFORE_READY = "placement took its GPUs again before it was ready"
SETTLE_SECONDS = 5.0
DRAIN_SECONDS = 120.0
REPORT_MARGIN = timedelta(seconds=2)
GRANT_FRESH = timedelta(seconds=60)
HOLDERS = {
    ALWAYS_ON: "an Always on model",
    FIXED: "a Fixed model",
    ON_DEMAND: "an On demand model that is answering",
}
A_JOB = "a training or scoring job"
ANOTHER_LOAD = "another model that is loading"

log = logging.getLogger("minibrain.models")

Place = tuple[str, str]


def gpu_class_of(found: Deployment) -> str:
    return found.gpu_class


def on_demand(found: Deployment) -> bool:
    return gpu_class_of(found) == ON_DEMAND


def place_of(found: Deployment) -> Place:
    return served_base(owner_row(found)), serving_pool(found)


def name_of(found: Deployment) -> str:
    return served_name(owner_row(found))


def is_loading(found: Deployment | None) -> bool:
    return found is not None and found.unloaded_at is None and found.load_asked_at is not None


def last_request_of(found: Deployment) -> datetime:
    return found.last_request_at or found.created_at


def copies_of(engines: Iterable[EngineReplica], place: Place) -> list[EngineReplica]:
    key, pool = place
    return [copy for copy in engines if copy.base_model == key and copy.pool == pool]


def draining(found: Deployment, copies: list[EngineReplica], moment: datetime) -> bool:
    if found.unloaded_at is None or moment - found.unloaded_at >= timedelta(seconds=DRAIN_SECONDS):
        return False
    told = found.unloaded_at + REPORT_MARGIN
    return any(copy.in_flight > 0 or copy.seen_at < told for copy in copies if copy.state == READY)


def copies_wanted(found: Deployment, ready: bool, drains: bool = False) -> int:
    if found.unloaded_at is not None:
        return found.replicas if drains else 0
    if found.load_asked_at is not None and not ready:
        return 1
    return found.replicas


def members_at(session: Session, place: Place) -> list[Deployment]:
    found = session.scalars(select(Deployment).order_by(Deployment.id))
    return [item for item in found if owner_row(item).teardown is None and place_of(item) == place]


def unloadable(session: Session, place: Place) -> bool:
    members = members_at(session, place)
    return bool(members) and all(on_demand(item) for item in members)


def audit(session: Session, found: Deployment, action: str, detail: dict[str, object]) -> None:
    target = name_of(found)
    session.add(AuditEvent(actor=SYSTEM_ACTOR, action=action, target=target, detail={"model": target} | detail))


def load_row(found: Deployment, outcome: str, moment: datetime, reason: str | None = None) -> DeploymentLoad:
    row = owner_row(found)
    asked = found.load_asked_at or moment
    return DeploymentLoad(
        model_id=row.id if isinstance(row, Model) else None,
        base_model_id=None if isinstance(row, Model) else row.id,
        model=served_name(row),
        engine_key=served_base(row),
        pool=serving_pool(found),
        asked_at=asked,
        ready_at=moment if outcome == LOADED else None,
        seconds=max((moment - asked).total_seconds(), 0.0),
        outcome=outcome,
        reason=reason,
    )


def finish_load(session: Session, found: Deployment, outcome: str, moment: datetime, reason: str | None) -> None:
    row = load_row(found, outcome, moment, reason)
    session.add(row)
    detail: dict[str, object] = {"outcome": outcome, "seconds": round(row.seconds or 0.0, 1)}
    audit(session, found, LOAD_ACTION, detail | {"reason": reason or ASKED_BY_REQUEST, "pool": row.pool})
    found.load_asked_at = None


def unload(session: Session, place: Place, reason: str) -> list[str]:
    members = members_at(session, place)
    if not members or not all(on_demand(item) for item in members):
        return []
    moment = now()
    unloaded: list[str] = []
    for found in members:
        was_loading = is_loading(found)
        changed = session.execute(
            update(Deployment)
            .where(Deployment.id == found.id, Deployment.unloaded_at.is_(None))
            .values(unloaded_at=moment, unload_reason=reason, updated_at=moment)
            .execution_options(synchronize_session=False)
        )
        session.refresh(found)
        if not getattr(changed, "rowcount", 0):
            continue
        if was_loading:
            finish_load(session, found, LOAD_CANCELLED, moment, TAKEN_BEFORE_READY)
        audit(session, found, UNLOAD_ACTION, {"reason": reason, "pool": serving_pool(found)})
        log.info("unloaded %s from pool %s: %s", name_of(found), serving_pool(found), reason)
        unloaded.append(name_of(found))
    return unloaded


def replaced(found: Deployment) -> None:
    if found.unloaded_at is None:
        return
    if not on_demand(found):
        found.unloaded_at, found.unload_reason, found.load_asked_at = None, None, now()
    elif found.moving_from is not None:
        stop_moving(found)


def requested(session: Session, key: str, pool: str | None) -> list[Deployment]:
    found = session.scalars(select(Deployment).order_by(Deployment.id))
    return [
        item
        for item in found
        if on_demand(item)
        and owner_row(item).teardown is None
        and served_base(owner_row(item)) == key
        and pool in (None, serving_pool(item))
    ]


def loaded_now(session: Session, found: Deployment, moment: datetime) -> bool:
    changed = session.execute(
        update(Deployment)
        .where(Deployment.id == found.id, Deployment.unloaded_at.is_not(None))
        .values(unloaded_at=None, unload_reason=None, load_asked_at=moment, last_request_at=moment, updated_at=moment)
        .execution_options(synchronize_session=False)
    )
    session.refresh(found)
    return bool(getattr(changed, "rowcount", 0))


@dataclass(frozen=True)
class Making:
    holder: str
    held_by: str


def making_room(session: Session, place: Place) -> Making | None:
    key, pool = place
    found = session.scalars(select(EngineGrant).order_by(EngineGrant.node_id, EngineGrant.slot))
    rows = [row for row in found if in_pool(row.node_id, pool)]
    held = {(row.node_id, row.slot) for row in rows}
    fresh = now() - GRANT_FRESH
    for row in rows:
        data = row.grant if isinstance(row.grant, dict) else {}
        victims = [slot for slot in data.get(AFTER) or [] if slot_model(str(slot)) == key]
        if row.updated_at < fresh or not any((row.node_id, slot) in held for slot in victims):
            continue
        if data.get(HOLDER):
            return Making(str(data[HOLDER]), A_JOB)
        return Making(f"the engine for {slot_model(row.slot)}", ANOTHER_LOAD)
    return None


def load(session: Session, key: str, pool: str | None) -> list[Deployment]:
    moment = now()
    found = requested(session, key, pool)
    for item in found:
        if item.unloaded_at is None:
            item.last_request_at = moment
        elif making_room(session, place_of(item)) is not None:
            log.info("a request asked for %s; it loads once what it made room for has its GPU", name_of(item))
        elif loaded_now(session, item, moment):
            log.info("a request asked for %s; loading it in pool %s", name_of(item), serving_pool(item))
    return found


def loading(session: Session) -> list[Deployment]:
    query = select(Deployment).where(Deployment.load_asked_at.is_not(None), Deployment.unloaded_at.is_(None))
    return list(session.scalars(query.order_by(Deployment.id)))


def became_ready(session: Session, key: str, pool: str) -> None:
    moment = now()
    for found in loading(session):
        if place_of(found) == (key, pool):
            finish_load(session, found, LOADED, moment, None)


def failed_since(copies: list[EngineReplica], moment: datetime) -> EngineReplica | None:
    return next(
        (copy for copy in copies if copy.state == FAILED and copy.failed_at is not None and copy.failed_at >= moment),
        None,
    )


def settle(session: Session) -> None:
    moment = now()
    engines = live_engines(session)
    for found in loading(session):
        copies = copies_of(engines, place_of(found))
        if any(copy.state == READY for copy in copies):
            finish_load(session, found, LOADED, moment, None)
            continue
        failure = failed_since(copies, found.load_asked_at or moment)
        if failure is not None:
            finish_load(session, found, LOAD_FAILED, moment, label_of(failure.reason))
    session.commit()


def settle_forever(sessions: sessionmaker[Session], stop: threading.Event, leader: Leader) -> None:
    while not stop.wait(SETTLE_SECONDS):
        try:
            if leader.held():
                with sessions() as session:
                    settle(session)
        except Exception:
            log.exception("could not settle the models loading on demand")


def unloaded_places(session: Session) -> set[Place]:
    found = session.scalars(select(Deployment).where(Deployment.unloaded_at.is_not(None)))
    return {place_of(item) for item in found}


def draining_places(session: Session) -> set[Place]:
    moment = now()
    engines = live_engines(session)
    found = session.scalars(select(Deployment).where(Deployment.unloaded_at.is_not(None)))
    return {place_of(item) for item in found if draining(item, copies_of(engines, place_of(item)), moment)}


def hold_places(session: Session, seconds: float) -> dict[str, dict[str, float]]:
    found: dict[str, dict[str, float]] = {}
    for item in session.scalars(select(Deployment).order_by(Deployment.id)):
        if on_demand(item):
            key, pool = place_of(item)
            found.setdefault(key, {})[pool] = seconds
    return found


def record_requests(session: Session, entries: Iterable[tuple[int | None, str, datetime]]) -> None:
    latest: dict[tuple[int | None, str], datetime] = {}
    for model_id, name, at in entries:
        owner = (model_id, name if model_id is None else "")
        latest[owner] = max(latest.get(owner, at), at)
    for (model_id, name), at in latest.items():
        column = Deployment.model_id == model_id if model_id is not None else Deployment.base_model_id == name
        session.execute(
            update(Deployment)
            .where(column, (Deployment.last_request_at.is_(None)) | (Deployment.last_request_at < at))
            .values(last_request_at=at)
            .execution_options(synchronize_session=False)
        )


def load_seconds(session: Session) -> dict[str, float]:
    latest = select(func.max(DeploymentLoad.id)).where(DeploymentLoad.outcome == LOADED).group_by(DeploymentLoad.model)
    query = select(DeploymentLoad.model, DeploymentLoad.seconds).where(DeploymentLoad.id.in_(latest))
    return {name: float(seconds) for name, seconds in session.execute(query) if seconds is not None}


def latest_load_ask(session: Session) -> datetime | None:
    return session.scalar(select(func.max(Deployment.load_asked_at)))


def in_pool(node: str, pool: str) -> bool:
    return node.startswith(f"{pool}/")


def engine_holders(session: Session, pool: str) -> set[str]:
    fresh = EngineGrant.updated_at >= now() - GRANT_FRESH
    keys = {
        slot_model(row.slot) for row in session.scalars(select(EngineGrant).where(fresh)) if in_pool(row.node_id, pool)
    }
    found = session.scalars(select(Deployment).order_by(Deployment.id))
    return {gpu_class_of(item) for item in found if place_of(item) in {(key, pool) for key in keys}}


def job_holding(session: Session, pool: str) -> bool:
    running = session.scalars(select(Job.gpu).where(Job.status == JobStatus.RUNNING))
    return any(isinstance(gpu, dict) and in_pool(str(gpu.get(GRANT_NODE) or ""), pool) for gpu in running)


def gpu_holder(session: Session, pool: str) -> str | None:
    classes = engine_holders(session, pool)
    for kind in (ALWAYS_ON, FIXED):
        if kind in classes:
            return HOLDERS[kind]
    if job_holding(session, pool):
        return A_JOB
    return HOLDERS[ON_DEMAND] if ON_DEMAND in classes else None
