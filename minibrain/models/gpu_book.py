import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from minibrain.ml.planner import HEADROOM, REFERENCE_SEQ, Base, Machine, settings_of, smallest_peak, smallest_run
from minibrain.ml.planner import Settings as PlanSettings
from minibrain.models.full_versions import base_key_of
from minibrain.models.gpus import (
    GRANT_NODE,
    Grant,
    Hold,
    NoGpuError,
    choose,
    choose_engine,
    gpu_states,
    largest_usable,
    room_bytes,
    serving_bytes,
    shared,
    waiting_text,
)
from minibrain.models.hardware import FIXED_OVERHEAD, NodeReport, needed_bytes
from minibrain.models.placement import weights_of
from minibrain.models.train_facts import base_facts
from minibrain.policy import load as load_policy
from minibrain.registry.models import Job, JobKind, JobStatus
from minibrain.registry.service import NotFoundError
from minibrain.settings import Settings

FRESH_SECONDS = 60.0
JOB_NOUNS: dict[str, str] = {
    JobKind.TRAIN: "training",
    JobKind.EVAL: "scoring",
    JobKind.JUDGE: "judging",
    JobKind.GENERAL: "general ability",
    JobKind.EXPORT: "export",
}
Placed = Grant | str | None


@dataclass(frozen=True)
class EngineRoom:
    held: dict[str, int]
    room: int
    waits: bool


def engine_holder(key: str) -> str:
    return f"the engine for {key}"


def job_holder(job_id: int, kind: str) -> str:
    return f"{JOB_NOUNS.get(kind, kind)} job {job_id}"


def job_holds(session: Session, node: str) -> list[Hold]:
    running = session.execute(select(Job.id, Job.kind, Job.gpu).where(Job.status == JobStatus.RUNNING))
    return [
        Grant.from_dict(gpu).hold(job_holder(job_id, kind))
        for job_id, kind, gpu in running
        if isinstance(gpu, dict) and gpu.get(GRANT_NODE) == node
    ]


def planned_peak(params: Mapping[str, Any]) -> int | None:
    recipe = params.get("recipe")
    plan = recipe.get("plan") if isinstance(recipe, dict) else None
    peak = plan.get("peak_bytes") if isinstance(plan, dict) else None
    return int(peak) if isinstance(peak, int | float) and not isinstance(peak, bool) and peak > 0 else None


def smallest_training(params: Mapping[str, Any], machine: Machine) -> int | None:
    recipe = params.get("recipe")
    found = params.get("plan_base")
    if not isinstance(recipe, dict) or not isinstance(found, dict):
        return None
    try:
        settings = settings_of(recipe, ())
        base = Base.from_dict(found)
    except (KeyError, TypeError, ValueError):
        return None
    seq = recipe.get("seq_len")
    peak = smallest_peak(base, machine, settings, int(seq) if isinstance(seq, int) and seq > 0 else REFERENCE_SEQ)
    return None if peak is None else int(peak / HEADROOM)


def job_estimate(session: Session, job: Job, machine: Machine) -> int:
    params = job.params or {}
    if job.kind == JobKind.TRAIN:
        least = smallest_training(params, machine)
        peak = planned_peak(params)
        if least is not None:
            return least
        if peak is not None:
            return int(peak / HEADROOM)
    key = params.get("base_model") or job.base_model_key
    return needed_bytes(weights_of(session, str(key))[0]) if key else FIXED_OVERHEAD


def job_least(session: Session, job: Job, report: NodeReport) -> int:
    return min(job_estimate(session, job, Machine.from_report(report)), largest_usable(report))


def training_least(base: Base, settings: PlanSettings, seq: int, report: NodeReport) -> int | None:
    peak = smallest_peak(base, Machine.from_report(report), settings, seq)
    return None if peak is None else min(int(peak / HEADROOM), largest_usable(report))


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


class GpuBook:
    def __init__(
        self, sessions: sessionmaker[Session], settings: Settings, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.sessions = sessions
        self.settings = settings
        self.clock = clock
        self.lock = threading.RLock()
        self.reports: dict[str, dict[str, tuple[dict[str, Grant], float]]] = {}
        self.pending: dict[str, dict[str, tuple[Grant, float]]] = {}
        self.waits: dict[str, dict[str, tuple[str, float]]] = {}
        self.short: dict[str, dict[str, float]] = {}

    def fresh(self, stamped: float) -> bool:
        return self.clock() - stamped < FRESH_SECONDS

    def engine_grants(self, node: str) -> dict[str, Grant]:
        found: dict[str, Grant] = {}
        for grants, stamped in self.reports.get(node, {}).values():
            if self.fresh(stamped):
                found |= grants
        waiting = self.pending.get(node, {})
        return found | {
            key: grant for key, (grant, stamped) in waiting.items() if key not in found and self.fresh(stamped)
        }

    def holds(self, session: Session, node: str) -> list[Hold]:
        engines = [grant.hold(engine_holder(key)) for key, grant in sorted(self.engine_grants(node).items())]
        return engines + job_holds(session, node)

    def reported(self, node: str, worker: str, running: dict[str, Grant]) -> None:
        with self.lock:
            self.reports.setdefault(node, {})[worker] = (dict(running), self.clock())
            waiting = self.pending.get(node, {})
            self.pending[node] = {key: entry for key, entry in waiting.items() if key not in running}

    def sharing(self, session: Session) -> bool:
        return bool(load_policy(session)["gpu_sharing"])

    def engine_grant(self, session: Session, report: NodeReport, node: str, key: str) -> Grant | None:
        if not shared(report):
            return None
        with self.lock:
            weights = weights_of(session, key)[0]
            holds = self.holds(session, node)
            least = needed_bytes(weights)
            sharing = self.sharing(session)
            reserve = training_reserve(session, self.settings, key, weights, report) if sharing else 0
            grant = choose_engine(report, holds, least, serving_bytes(weights), reserve, sharing)
            if grant is None:
                held = f"{report.host}: {gpu_states(report, holds)}"
                raise NoGpuError(waiting_text(engine_holder(key), least, report, holds, sharing), held)
            return grant

    def hosted(self, session: Session, report: NodeReport, node: str, wanted: list[str]) -> dict[str, Placed]:
        found: dict[str, Placed] = {}
        with self.lock:
            running = self.engine_grants(node)
            waiting = self.pending.setdefault(node, {})
            for key in [key for key in waiting if key not in wanted or not self.fresh(waiting[key][1])]:
                waiting.pop(key)
            waits = self.waits[node] = {}
            short = self.short[node] = {}
            for key in wanted:
                if key in running:
                    found[key] = running[key]
                    continue
                try:
                    grant = self.engine_grant(session, report, node, key)
                except NoGpuError as error:
                    found[key] = str(error)
                    waits[key] = (error.held, self.clock())
                    short[key] = self.clock()
                    continue
                if grant is not None:
                    waiting[key] = (grant, self.clock())
                found[key] = grant
        return found

    def engines_waiting(self, node: str) -> list[str]:
        with self.lock:
            return sorted(key for key, stamped in self.short.get(node, {}).items() if self.fresh(stamped))

    def give_way(self, node: str, keys: list[str], held: str) -> None:
        with self.lock:
            moment = self.clock()
            self.waits.setdefault(node, {}).update({key: (held, moment) for key in keys})

    def waiting(self, pool: str, key: str) -> str | None:
        with self.lock:
            for node, waits in sorted(self.waits.items()):
                found = waits.get(key)
                if node.startswith(f"{pool}/") and found is not None and self.fresh(found[1]):
                    return found[0]
        return None

    def engine_room(self, report: NodeReport, node: str, least: int) -> EngineRoom | None:
        if not shared(report):
            return None
        with self.sessions() as session:
            sharing = self.sharing(session)
        with self.lock:
            grants = self.engine_grants(node)
        holds = [grant.hold(engine_holder(key)) for key, grant in grants.items()]
        grant = choose(report, holds, least, sharing)
        room = room_bytes(report, holds)
        device = grant.device if grant is not None else roomiest(room)
        held = {key: found.bytes for key, found in sorted(grants.items()) if found.device == device}
        if not held:
            return None
        return EngineRoom(held, max(0, room[device]), grant is None)

    def job_grant(self, session: Session, job: Job, report: NodeReport, node: str) -> Grant | None:
        with self.lock:
            least = job_least(session, job, report)
            return choose(report, self.holds(session, node), least, self.sharing(session))
