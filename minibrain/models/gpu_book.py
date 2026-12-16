import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.ml.planner import HEADROOM, Base, Machine, Need, smallest_need, smallest_run
from minibrain.ml.planner import Settings as PlanSettings
from minibrain.models.full_versions import base_key_of
from minibrain.models.gpus import (
    GRANT_NODE,
    Grant,
    Hold,
    NoGpuError,
    choose,
    choose_engine,
    choose_whole,
    engine_gpus,
    gpu_states,
    gpus_for,
    largest_usable,
    room_bytes,
    serving_bytes,
    shared,
    slot_copy,
    slot_model,
    waiting_text,
)
from minibrain.models.hardware import FIXED_OVERHEAD, NodeReport, needed_bytes, split_need
from minibrain.models.offload import least_gpu
from minibrain.models.placement import layout_of, weights_of
from minibrain.models.ram import (
    RamHold,
    engine_holder,
    engine_ram,
    fits_some_machine,
    job_holder,
    job_ram,
    models_in_ram,
    planned_peak,
    pool_reports,
    ram_budget,
    ram_free,
    ram_holds,
    ram_wait_text,
    too_large_text,
    training_peak,
)
from minibrain.models.ram import job_holds as ram_job_holds
from minibrain.models.train_facts import base_facts
from minibrain.policy import load as load_policy
from minibrain.registry.models import EngineGrant, Job, JobKind, JobStatus, Node, now
from minibrain.registry.service import NotFoundError
from minibrain.settings import Settings

FRESH_SECONDS = 60.0
FRESH = timedelta(seconds=FRESH_SECONDS)
Placed = Grant | str | None


@dataclass(frozen=True)
class EngineRoom:
    held: dict[str, int]
    room: int
    waits: bool


def job_holds(session: Session, node: str) -> list[Hold]:
    running = session.execute(select(Job.id, Job.kind, Job.gpu).where(Job.status == JobStatus.RUNNING))
    return [
        hold
        for job_id, kind, gpu in running
        if isinstance(gpu, dict) and gpu.get(GRANT_NODE) == node
        for hold in Grant.from_dict(gpu).holds(job_holder(job_id, kind))
    ]


def training_need(params: Mapping[str, Any], machine: Machine) -> Need | None:
    found = training_peak(params, machine)
    if found is not None:
        return Need(found.devices, int(found.peak / HEADROOM))
    peak = planned_peak(params)
    return None if peak is None else Need(planned_devices(params), int(peak / HEADROOM))


def planned_devices(params: Mapping[str, Any]) -> int:
    recipe = params.get("recipe")
    found = recipe.get("devices") if isinstance(recipe, dict) else None
    return found if isinstance(found, int) and not isinstance(found, bool) and found > 1 else 1


def job_need(session: Session, job: Job, report: NodeReport) -> Need:
    params = job.params or {}
    if job.kind == JobKind.TRAIN:
        found = training_need(params, Machine.from_report(report))
        if found is not None:
            return Need(found.devices, min(found.peak, largest_usable(report)))
    key = params.get("base_model") or job.base_model_key
    need = needed_bytes(weights_of(session, str(key))[0]) if key else FIXED_OVERHEAD
    count = gpus_for(report, need, True) if shared(report) else 1
    return Need(count, min(split_need(need, count), largest_usable(report)))


def job_least(session: Session, job: Job, report: NodeReport) -> int:
    return job_need(session, job, report).peak


def choose_for(report: NodeReport, holds: list[Hold], need: Need, sharing: bool) -> Grant | None:
    if need.devices > 1:
        return choose_whole(report, holds, need.peak, need.devices, engine=False)
    return choose(report, holds, need.peak, sharing)


def training_least(base: Base, settings: PlanSettings, seq: int, report: NodeReport) -> Need | None:
    found = smallest_need(base, Machine.from_report(report), settings, seq)
    if found is None:
        return None
    return Need(found.devices, min(int(found.peak / HEADROOM), largest_usable(report)))


def roomiest(room: list[int]) -> int:
    return max(range(len(room)), key=lambda index: (room[index], -index))


def reserve_base(session: Session, settings: Settings, key: str, weights: int) -> Base:
    try:
        return base_facts(session, settings, key)
    except NotFoundError:
        return Base.of(key, None, weights, None, None)


def training_reserve(session: Session, settings: Settings, key: str, weights: int, report: NodeReport) -> int:
    base = reserve_base(session, settings, base_key_of(session, key), weights)
    peak = smallest_run(base, Machine.from_report(report))
    return 0 if peak is None else int(peak / HEADROOM)


def fresh_grants(session: Session, node: str, moment: datetime) -> dict[str, Grant]:
    query = select(EngineGrant).where(EngineGrant.node_id == node, EngineGrant.updated_at >= moment - FRESH)
    return {row.slot: Grant.from_dict(row.grant) for row in session.scalars(query.order_by(EngineGrant.slot))}


def model_gpus(session: Session, node: str, moment: datetime) -> dict[str, list[list[int]]]:
    found: dict[str, list[list[int]]] = {}
    for slot, grant in sorted(fresh_grants(session, node, moment).items(), key=lambda item: slot_copy(item[0])):
        found.setdefault(slot_model(slot), []).append(list(grant.devices))
    return found


class GpuBook:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        settings: Settings,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], datetime] = now,
    ) -> None:
        self.sessions = sessions
        self.settings = settings
        self.clock = clock
        self.wall = wall
        self.lock = threading.RLock()
        self.waits: dict[str, dict[str, tuple[str, float]]] = {}
        self.short: dict[str, dict[str, float]] = {}
        self.in_ram: dict[str, tuple[list[str], float]] = {}

    def fresh(self, stamped: float) -> bool:
        return self.clock() - stamped < FRESH_SECONDS

    def grant_rows(self, session: Session, node: str) -> dict[str, EngineGrant]:
        found = session.scalars(select(EngineGrant).where(EngineGrant.node_id == node).order_by(EngineGrant.slot))
        return {row.slot: row for row in found}

    def engine_grants(self, session: Session, node: str) -> dict[str, Grant]:
        return fresh_grants(session, node, self.wall())

    def holds(self, session: Session, node: str) -> list[Hold]:
        grants = sorted(self.engine_grants(session, node).items())
        engines = [hold for slot, grant in grants for hold in grant.holds(engine_holder(slot_model(slot)))]
        return engines + job_holds(session, node)

    def lock_node(self, session: Session, node: str) -> None:
        session.execute(select(Node.id).where(Node.id == node).with_for_update())

    def reported(self, session: Session, node: str, worker: str, running: dict[str, Grant]) -> None:
        with self.lock:
            self.lock_node(session, node)
            moment = self.wall()
            rows = self.grant_rows(session, node)
            for slot, row in rows.items():
                gone = row.reported and row.worker == worker and slot not in running
                if gone or (slot not in running and row.updated_at < moment - FRESH):
                    session.delete(row)
            for slot, grant in running.items():
                row = rows.get(slot)
                if row is None:
                    row = EngineGrant(node_id=node, slot=slot)
                    session.add(row)
                row.worker, row.grant, row.reported, row.updated_at = worker, grant.as_dict(), True, moment
            session.commit()

    def sharing(self, session: Session) -> bool:
        return bool(load_policy(session)["gpu_sharing"])

    def engine_grant(self, session: Session, report: NodeReport, node: str, key: str) -> Grant | None:
        if not shared(report):
            return None
        with self.lock:
            weights = weights_of(session, key)[0]
            layout = layout_of(session, key)
            holds = self.holds(session, node)
            least = needed_bytes(weights) if layout is None else least_gpu(layout)
            count = engine_gpus(report, weights) if layout is None else 1
            sharing = self.sharing(session) and count == 1
            reserve = training_reserve(session, self.settings, key, weights, report) if sharing else 0
            grant = choose_engine(report, holds, least, serving_bytes(weights), reserve, sharing, count)
            if grant is None:
                held = f"{report.host}: {gpu_states(report, holds)}"
                each = split_need(least, count)
                raise NoGpuError(waiting_text(engine_holder(key), each, report, holds, sharing, count), held)
            return grant

    def ram_engines(self, node: str) -> list[str]:
        with self.lock:
            keys, stamped = self.in_ram.get(node, ([], 0.0))
            return list(keys) if self.fresh(stamped) else []

    def ram_fitting(
        self, session: Session, jobs: Sequence[Job], report: NodeReport, machine: str, pool: str, moment: datetime
    ) -> tuple[Job | None, list[tuple[Job, str]]]:
        free = ram_free(report, ram_holds(session, report, machine, self.ram_engines(machine)))
        refused: list[tuple[Job, str]] = []
        for job in jobs:
            need = job_ram(session, job, report)
            if need is None or need <= free:
                return job, refused
            if need > ram_budget(report):
                others = [found for found in pool_reports(session, pool, moment) if found.host != report.host]
                if not fits_some_machine(others, need):
                    refused.append((job, too_large_text(job_holder(job.id, job.kind).capitalize(), need, report)))
        return None, refused

    def hosted_in_ram(self, session: Session, report: NodeReport, node: str, wanted: list[str]) -> dict[str, Placed]:
        with self.lock:
            before = self.ram_engines(node)
            order = [key for key in wanted if key in before] + [key for key in wanted if key not in before]
            holds = ram_job_holds(session, report, node)
            budget = ram_budget(report)
            waits = self.waits[node] = {}
            found: dict[str, Placed] = {}
            admitted: list[str] = []
            for key in order:
                need = engine_ram(session, key, report)
                if need > budget:
                    found[key] = too_large_text(engine_holder(key).capitalize(), need, report)
                elif need + sum(hold.bytes for hold in holds) > budget:
                    found[key] = ram_wait_text(engine_holder(key), need, report, holds)
                else:
                    holds.append(RamHold(engine_holder(key), need))
                    admitted.append(key)
                    found[key] = None
                if isinstance(found[key], str):
                    waits[key] = (str(found[key]), self.clock())
            self.in_ram[node] = (admitted, self.clock())
            return {key: found[key] for key in wanted}

    def hosted(
        self, session: Session, report: NodeReport, node: str, wanted: list[str], worker: str = ""
    ) -> dict[str, Placed]:
        if models_in_ram(report):
            return self.hosted_in_ram(session, report, node, wanted)
        found: dict[str, Placed] = {}
        with self.lock:
            self.lock_node(session, node)
            moment = self.wall()
            for slot, row in self.grant_rows(session, node).items():
                if row.updated_at < moment - FRESH or (not row.reported and slot not in wanted):
                    session.delete(row)
            session.flush()
            running = self.engine_grants(session, node)
            waits = self.waits[node] = {}
            short = self.short[node] = {}
            for slot in wanted:
                if slot in running:
                    found[slot] = running[slot]
                    continue
                key = slot_model(slot)
                try:
                    grant = self.engine_grant(session, report, node, key)
                except NoGpuError as error:
                    found[slot] = str(error)
                    waits[key] = (error.held, self.clock())
                    short[key] = self.clock()
                    continue
                if grant is not None:
                    row = EngineGrant(node_id=node, slot=slot, worker=worker, grant=grant.as_dict(), reported=False)
                    row.updated_at = moment
                    session.add(row)
                    session.flush()
                found[slot] = grant
            session.commit()
        return found

    def engines_waiting(self, node: str) -> list[str]:
        with self.lock:
            return sorted(key for key, stamped in self.short.get(node, {}).items() if self.fresh(stamped))

    def give_way(self, node: str, keys: list[str], held: str) -> None:
        with self.lock:
            moment = self.clock()
            self.waits.setdefault(node, {}).update({slot_model(key): (held, moment) for key in keys})

    def waiting(self, pool: str, key: str) -> str | None:
        with self.lock:
            for node, waits in sorted(self.waits.items()):
                found = waits.get(key)
                if node.startswith(f"{pool}/") and found is not None and self.fresh(found[1]):
                    return found[0]
        return None

    def engine_room(self, report: NodeReport, node: str, need: Need) -> EngineRoom | None:
        if not shared(report):
            return None
        with self.sessions() as session:
            sharing = self.sharing(session)
            grants = self.engine_grants(session, node)
        holds = [hold for slot, found in grants.items() for hold in found.holds(engine_holder(slot_model(slot)))]
        grant = choose_for(report, holds, need, sharing)
        room = room_bytes(report, holds)
        device = grant.device if grant is not None else roomiest(room)
        held: dict[str, int] = {}
        for slot, found in sorted(grants.items()):
            if device in found.devices:
                held[slot_model(slot)] = held.get(slot_model(slot), 0) + found.bytes
        if not held:
            return None
        return EngineRoom(held, max(0, room[device]), grant is None)

    def job_grant(self, session: Session, job: Job, report: NodeReport, node: str) -> Grant | None:
        with self.lock:
            need = job_need(session, job, report)
            return choose_for(report, self.holds(session, node), need, self.sharing(session))
