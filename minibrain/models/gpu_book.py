import math
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.ml.planner import HEADROOM, Base, Machine, Need, smallest_need
from minibrain.ml.planner import Settings as PlanSettings
from minibrain.models.gpus import (
    AFTER,
    ALWAYS_ON,
    ALWAYS_ON_WHOLE,
    CLASS_RANK,
    FIXED,
    GRANT_NODE,
    HOLDER,
    NO_ONE,
    ON_DEMAND,
    SHARING_OFF,
    WHOLE,
    EngineSize,
    Fit,
    GpuClass,
    Grant,
    Hold,
    NoGpuError,
    Yielding,
    choose,
    choose_whole,
    engine_fit,
    engine_gpus,
    fit_whole,
    gpu_states,
    gpus_for,
    largest_usable,
    room_bytes,
    shared,
    slot_copy,
    slot_model,
    waiting_text,
)
from minibrain.models.gpus import job_fit as gpu_job_fit
from minibrain.models.hardware import FIXED_OVERHEAD, NodeReport, needed_bytes, split_need
from minibrain.models.offload import least_gpu
from minibrain.models.on_demand import unload as unload_place
from minibrain.models.placement import engine_hosts, layout_of, weights_of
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
from minibrain.models.serving_memory import Sizes
from minibrain.policy import load as load_policy
from minibrain.registry.compute import node_id
from minibrain.registry.models import EngineGrant, Job, JobKind, JobStatus, Node, now
from minibrain.settings import Settings

FRESH_SECONDS = 60.0
FRESH = timedelta(seconds=FRESH_SECONDS)
Placed = Grant | str | None
EXPERTS_IN_RAM = "It keeps experts in RAM, so it takes its GPU whole."
ON_DEMAND_WHOLE = "With GPU sharing off, on-demand models take whole GPUs."
RESERVED = "~job-"
LEAST_USED = "the least recently used on-demand model"


@dataclass(frozen=True)
class Wanted:
    least: int
    count: int
    size: EngineSize
    why: str | None


def fits_size(grant: Grant, size: EngineSize) -> bool:
    if size.whole:
        return grant.whole
    return grant.bytes == size.bytes and grant.context == size.longest


def reservation(job_id: int) -> str:
    return f"{RESERVED}{job_id}"


def reserved(slot: str) -> bool:
    return slot.startswith(RESERVED)


def pool_of(node: str) -> str:
    return node.partition("/")[0]


def names_text(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


@dataclass(frozen=True)
class Room:
    machine: str | None
    unload: list[str]
    reason: str | None = None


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


def job_needs(session: Session, job: Job, report: NodeReport) -> list[Need]:
    least = job_need(session, job, report)
    params = job.params or {}
    peak = planned_peak(params) if job.kind == JobKind.TRAIN else None
    if peak is None:
        return [least]
    planned = Need(planned_devices(params), min(int(peak / HEADROOM), largest_usable(report)))
    return [least] if planned.peak <= least.peak and planned.devices == least.devices else [planned, least]


def job_least(session: Session, job: Job, report: NodeReport) -> int:
    return job_need(session, job, report).peak


def choose_for(report: NodeReport, holds: list[Hold], need: Need, sharing: bool) -> Grant | None:
    if need.devices > 1:
        return choose_whole(report, holds, need.peak, need.devices)
    return choose(report, holds, need.peak, sharing)


def job_fit(
    report: NodeReport, holds: list[Hold], need: Need, sharing: bool, reserve: bool, yielding: Yielding
) -> Fit | None:
    if need.devices > 1:
        found = fit_whole(report, holds, need.peak, need.devices, (), yielding)
        if found is None:
            return None
        chosen, victims = found
        total = min(report.gpus[index].memory_bytes for index in chosen)
        return Fit(Grant(chosen[0], total, total, 0, chosen), victims)
    return gpu_job_fit(report, holds, need.peak, sharing, reserve, yielding)


def first_fit(
    report: NodeReport, holds: list[Hold], needs: list[Need], sharing: bool, reserve: bool, yielding: Yielding
) -> Fit | None:
    for need in needs:
        for unloading in (NO_ONE, yielding):
            found = job_fit(report, holds, need, sharing, reserve, unloading)
            if found is not None:
                return found
    return None


def training_least(base: Base, settings: PlanSettings, seq: int, report: NodeReport) -> Need | None:
    found = smallest_need(base, Machine.from_report(report), settings, seq)
    if found is None:
        return None
    return Need(found.devices, min(int(found.peak / HEADROOM), largest_usable(report)))


def roomiest(room: list[int]) -> int:
    return max(range(len(room)), key=lambda index: (room[index], -index))


def fresh_rows(session: Session, node: str, moment: datetime) -> dict[str, dict[str, Any]]:
    query = select(EngineGrant).where(EngineGrant.node_id == node, EngineGrant.updated_at >= moment - FRESH)
    return {row.slot: dict(row.grant) for row in session.scalars(query.order_by(EngineGrant.slot))}


def fresh_grants(session: Session, node: str, moment: datetime) -> dict[str, Grant]:
    return {
        slot: Grant.from_dict(data) for slot, data in fresh_rows(session, node, moment).items() if not reserved(slot)
    }


def reserved_holds(session: Session, node: str, moment: datetime, skip: str | None = None) -> list[Hold]:
    rows = fresh_rows(session, node, moment).items()
    return [
        hold
        for slot, data in rows
        if reserved(slot) and slot != skip
        for hold in Grant.from_dict(data).holds(str(data.get(HOLDER) or "a job"))
    ]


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

    def holds(self, session: Session, node: str, skip: str | None = None) -> list[Hold]:
        grants = sorted(self.engine_grants(session, node).items())
        engines = [
            hold
            for slot, grant in grants
            if slot != skip
            for hold in grant.holds(engine_holder(slot_model(slot)), slot)
        ]
        return engines + job_holds(session, node) + reserved_holds(session, node, self.wall(), skip)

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

    def sizes(self, session: Session, pool: str) -> Sizes:
        return Sizes(session, self.settings, self.sharing(session), pool)

    def wanted(self, session: Session, report: NodeReport, key: str, sizes: Sizes) -> Wanted:
        weights = weights_of(session, key)[0]
        layout = layout_of(session, key)
        size = sizes.of(key)
        if layout is not None:
            return Wanted(least_gpu(layout), 1, EngineSize(size.gpu_class, True), EXPERTS_IN_RAM)
        least = needed_bytes(weights)
        count = engine_gpus(report, weights)
        if count > 1:
            return Wanted(least, count, EngineSize(size.gpu_class, True), None)
        if not size.whole:
            return Wanted(least, 1, size, None)
        why = ALWAYS_ON_WHOLE if size.gpu_class == ALWAYS_ON else ON_DEMAND_WHOLE
        return Wanted(least, 1, size, f"{SHARING_OFF} {why}" if not sizes.sharing else why)

    def yielding(self, session: Session, sizes: Sizes, slot: str, size: EngineSize, holds: list[Hold]) -> Yielding:
        stamps = {
            hold.slot: sizes.used(slot_model(hold.slot))
            for hold in holds
            if hold.slot and hold.gpu_class == ON_DEMAND and sizes.unloadable(slot_model(hold.slot))
        }
        if size.gpu_class != ON_DEMAND:
            return Yielding(stamps)
        return Yielding(stamps, sizes.used(slot_model(slot)))

    def unload(self, session: Session, node: str, fit: Fit, sizes: Sizes, purpose: str) -> list[str]:
        pool = pool_of(node)
        names: list[str] = []
        for key in sorted({slot_model(slot) for slot in fit.slots}):
            unload_place(session, (key, pool), f"{LEAST_USED}, to {purpose}")
            names.append(sizes.label(key))
        session.flush()
        return names

    def place_engine(
        self, session: Session, report: NodeReport, node: str, slot: str, sizes: Sizes, worker: str, moment: datetime
    ) -> Placed:
        key = slot_model(slot)
        asked = self.wanted(session, report, key, sizes)
        own = fresh_rows(session, node, moment).get(slot)
        rows = self.grant_rows(session, node)
        pending = [victim for victim in (own or {}).get(AFTER) or [] if victim in rows]
        if own is not None and pending:
            fit = Fit(Grant.from_dict(own), tuple(Hold("", 0, 0, ON_DEMAND, victim) for victim in pending))
            names = self.unload(session, node, fit, sizes, f"load {sizes.label(key)}")
            self.reserve(session, node, slot, worker, own, moment)
            return f"Waiting for {names_text(names)} to unload on {report.host}"
        holds = self.holds(session, node, skip=slot)
        copies = self.copy_devices(session, node, key, skip=slot)
        fit = engine_fit(report, holds, asked.least, asked.size, asked.count, copies)
        if fit is None:
            yielding = self.yielding(session, sizes, slot, asked.size, holds)
            fit = engine_fit(report, holds, asked.least, asked.size, asked.count, copies, yielding)
        if fit is None:
            held = f"{report.host}: {gpu_states(report, holds)}"
            each = split_need(asked.least, asked.count) if asked.size.whole else asked.size.bytes
            raise NoGpuError(waiting_text(engine_holder(key), each, report, holds, asked.why, asked.count), held)
        if fit.unload:
            names = self.unload(session, node, fit, sizes, f"load {sizes.label(key)}")
            self.reserve(session, node, slot, worker, fit.grant.as_dict() | {AFTER: fit.slots}, moment)
            return f"Waiting for {names_text(names)} to unload on {report.host}"
        self.reserve(session, node, slot, worker, fit.grant.as_dict(), moment)
        return fit.grant

    def reserve(
        self, session: Session, node: str, slot: str, worker: str, data: dict[str, Any], moment: datetime
    ) -> None:
        row = session.get(EngineGrant, (node, slot))
        if row is None:
            row = EngineGrant(node_id=node, slot=slot)
            session.add(row)
        row.worker, row.grant, row.reported, row.updated_at = worker, data, False, moment
        session.flush()

    def engine_grant(
        self, session: Session, report: NodeReport, node: str, slot: str, sizes: Sizes | None = None
    ) -> Grant | None:
        if not shared(report):
            return None
        with self.lock:
            sized = sizes or self.sizes(session, pool_of(node))
            found = self.place_engine(session, report, node, slot, sized, "", self.wall())
            if isinstance(found, str):
                raise NoGpuError(found)
            return found

    def resized(
        self, session: Session, report: NodeReport, node: str, slot: str, running: Grant, sizes: Sizes, worker: str
    ) -> Placed:
        asked = self.wanted(session, report, slot_model(slot), sizes)
        if fits_size(running, asked.size):
            return self.reclassed(session, node, slot, running, asked.size.gpu_class)
        holds = self.holds(session, node, skip=slot)
        copies = self.copy_devices(session, node, slot_model(slot), skip=slot)
        fit = engine_fit(report, holds, asked.least, asked.size, asked.count, copies)
        if fit is None:
            return running
        self.reserve(session, node, slot, worker, fit.grant.as_dict(), self.wall())
        return fit.grant

    def reclassed(self, session: Session, node: str, slot: str, running: Grant, gpu_class: GpuClass) -> Grant:
        if running.gpu_class == gpu_class:
            return running
        found = replace(running, gpu_class=gpu_class)
        row = session.get(EngineGrant, (node, slot))
        if row is not None:
            row.grant = found.as_dict()
            session.flush()
        return found

    def copy_devices(self, session: Session, node: str, key: str, skip: str | None = None) -> set[int]:
        grants = self.engine_grants(session, node).items()
        return {
            device for slot, grant in grants if slot_model(slot) == key and slot != skip for device in grant.devices
        }

    def ram_engines(self, node: str) -> list[str]:
        with self.lock:
            keys, stamped = self.in_ram.get(node, ([], 0.0))
            return list(keys) if self.fresh(stamped) else []

    def ram_need(self, session: Session, key: str, report: NodeReport, sizes: Sizes) -> int:
        need = engine_ram(session, key, report)
        size = sizes.of(key)
        return max(need, size.bytes) if size.gpu_class == FIXED else need

    def ram_fitting(
        self, session: Session, jobs: Sequence[Job], report: NodeReport, machine: str, pool: str, moment: datetime
    ) -> tuple[Job | None, list[tuple[Job, str]]]:
        engines = self.ram_engines(machine)
        holds = ram_holds(session, report, machine, engines)
        free = ram_free(report, holds)
        sizes = self.sizes(session, pool)
        loose = [key for key in engines if sizes.of(key).gpu_class == ON_DEMAND and sizes.unloadable(key)]
        refused: list[tuple[Job, str]] = []
        for job in jobs:
            need = job_ram(session, job, report)
            if need is None or need <= free:
                return job, refused
            if need > ram_budget(report):
                others = [found for found in pool_reports(session, pool, moment) if found.host != report.host]
                if not fits_some_machine(others, need):
                    refused.append((job, too_large_text(job_holder(job.id, job.kind).capitalize(), need, report)))
                continue
            purpose = f"run {job_holder(job.id, job.kind)}"
            self.ram_yield_for(session, report, machine, sizes, loose, need - free, purpose)
        return None, refused

    def ram_yield_for(
        self,
        session: Session,
        report: NodeReport,
        machine: str,
        sizes: Sizes,
        loose: list[str],
        short: int,
        purpose: str,
    ) -> None:
        freed = 0
        chosen: list[str] = []
        for key in sorted(loose, key=sizes.used):
            if freed >= short:
                break
            chosen.append(key)
            freed += engine_ram(session, key, report)
        if freed < short:
            return
        pool = pool_of(machine)
        for key in chosen:
            unload_place(session, (key, pool), f"{LEAST_USED}, to {purpose}")
        session.flush()

    def hosted_in_ram(self, session: Session, report: NodeReport, node: str, wanted: list[str]) -> dict[str, Placed]:
        with self.lock:
            before = self.ram_engines(node)
            sizes = self.sizes(session, pool_of(node))
            order = sorted(
                wanted,
                key=lambda key: (-CLASS_RANK[sizes.of(key).gpu_class], -sizes.used(key), key not in before, key),
            )
            holds = ram_job_holds(session, report, node)
            budget = ram_budget(report)
            waits = self.waits[node] = {}
            found: dict[str, Placed] = {}
            admitted: list[str] = []
            for key in order:
                need = self.ram_need(session, key, report, sizes)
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
            loaded = [key for key in admitted if key not in before]
            pushed = [key for key in before if key in wanted and key not in admitted and sizes.rows.get(key)]
            if loaded and pushed:
                names = names_text([sizes.label(key) for key in loaded])
                pool = pool_of(node)
                for key in pushed:
                    if sizes.of(key).gpu_class == ON_DEMAND:
                        unload_place(session, (key, pool), f"{LEAST_USED}, to load {names}")
            session.commit()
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
                dropped = not row.reported and slot not in wanted and not reserved(slot)
                if row.updated_at < moment - FRESH or dropped:
                    session.delete(row)
            session.flush()
            rows = fresh_rows(session, node, moment)
            running = self.engine_grants(session, node)
            waits = self.waits[node] = {}
            short = self.short[node] = {}
            sizes = self.sizes(session, pool_of(node))
            ranked = sorted(wanted, key=lambda slot: -CLASS_RANK[sizes.of(slot_model(slot)).gpu_class])
            for slot in ranked:
                if slot in running and not rows.get(slot, {}).get(AFTER):
                    found[slot] = self.resized(session, report, node, slot, running[slot], sizes, worker)
                    continue
                key = slot_model(slot)
                try:
                    found[slot] = self.place_engine(session, report, node, slot, sizes, worker, moment)
                except NoGpuError as error:
                    found[slot] = str(error)
                    waits[key] = (error.held, self.clock())
                    short[key] = self.clock()
                if isinstance(found[slot], str) and key not in waits:
                    waits[key] = (str(found[slot]), self.clock())
            session.commit()
        return {slot: found[slot] for slot in wanted}

    def node_waits(self, node: str) -> dict[str, str]:
        with self.lock:
            return {key: text for key, (text, stamped) in self.waits.get(node, {}).items() if self.fresh(stamped)}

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

    def room_for(self, session: Session, pool: str, slot: str) -> Room:
        key = slot_model(slot)
        sizes = self.sizes(session, pool)
        best: Room | None = None
        reasons: list[str] = []
        for host in sorted(engine_hosts(session, pool)):
            node = node_id(pool, host)
            found = session.get(Node, node)
            if found is None or not found.hardware:
                continue
            report = NodeReport.from_dict(found.hardware | {"host": host})
            if models_in_ram(report):
                room = self.ram_room(session, report, node, key, sizes)
                if room is not None and not room.unload:
                    return room
                if room is not None and (best is None or len(room.unload) < len(best.unload)):
                    best = room
                continue
            if not shared(report):
                return Room(node, [], None)
            asked = self.wanted(session, report, key, sizes)
            holds = self.holds(session, node, skip=slot)
            copies = self.copy_devices(session, node, key, skip=slot)
            fit = engine_fit(report, holds, asked.least, asked.size, asked.count, copies)
            if fit is not None:
                return Room(node, [], None)
            yielding = self.yielding(session, sizes, slot, asked.size, holds)
            fit = engine_fit(report, holds, asked.least, asked.size, asked.count, copies, yielding)
            if fit is not None and (best is None or len(fit.slots) < len(best.unload)):
                best = Room(node, fit.slots, None)
            elif fit is None:
                each = split_need(asked.least, asked.count) if asked.size.whole else asked.size.bytes
                reasons.append(waiting_text(engine_holder(key), each, report, holds, asked.why, asked.count))
        return best or Room(None, [], " ".join(reasons) or f"No machine in pool {pool} serves models")

    def ram_room(self, session: Session, report: NodeReport, node: str, key: str, sizes: Sizes) -> Room | None:
        engines = [item for item in self.ram_engines(node) if item != key]
        need = self.ram_need(session, key, report, sizes)
        free = ram_free(report, ram_holds(session, report, node, engines))
        if need <= free:
            return Room(node, [])
        loose = [item for item in engines if sizes.of(item).gpu_class == ON_DEMAND and sizes.unloadable(item)]
        mine = sizes.used(key) if sizes.of(key).gpu_class == ON_DEMAND else math.inf
        chosen: list[str] = []
        for item in sorted((item for item in loose if sizes.used(item) < mine), key=sizes.used):
            if free >= need:
                break
            chosen.append(item)
            free += engine_ram(session, item, report)
        return Room(node, chosen) if free >= need else None

    def job_grant(self, session: Session, job: Job, report: NodeReport, node: str) -> Grant | None:
        with self.lock:
            moment = self.wall()
            sharing = self.sharing(session)
            slot = reservation(job.id)
            own = fresh_rows(session, node, moment).get(slot)
            rows = self.grant_rows(session, node)
            pending = [victim for victim in (own or {}).get(AFTER) or [] if victim in rows]
            sizes = self.sizes(session, pool_of(node))
            label = job_holder(job.id, job.kind)
            if own is not None and pending:
                victims = tuple(Hold("", 0, 0, ON_DEMAND, victim) for victim in pending)
                self.unload(session, node, Fit(Grant.from_dict(own), victims), sizes, f"run {label}")
                self.reserve(session, node, slot, "", own, moment)
                return None
            holds = self.holds(session, node, skip=slot)
            reserve = job.kind == JobKind.TRAIN
            yielding = self.yielding(session, sizes, slot, WHOLE, holds)
            fit = first_fit(report, holds, job_needs(session, job, report), sharing, reserve, yielding)
            if fit is None:
                return None
            if fit.unload:
                self.unload(session, node, fit, sizes, f"run {label}")
                data = fit.grant.as_dict() | {AFTER: fit.slots, HOLDER: label}
                self.reserve(session, node, slot, "", data, moment)
                return None
            if own is not None:
                found = session.get(EngineGrant, (node, slot))
                if found is not None:
                    session.delete(found)
            return fit.grant
