from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

from sqlalchemy.orm import Session

from minibrain.gateway.config import GatewayConfig
from minibrain.models.deployments import pinned_pool
from minibrain.models.full_versions import full_version
from minibrain.models.gpu_book import GpuBook
from minibrain.models.hardware import NodeReport
from minibrain.models.placement import PoolOption, automatic, engine_hosts, pool_options, weights_of
from minibrain.models.trial_placements import place, trial_pool
from minibrain.registry.compute import live_engines
from minibrain.registry.engine_failures import FAILED, label_of
from minibrain.registry.models import BaseModel, BaseModelStatus, EngineReplica
from minibrain.serve.engines import IDLE_SECONDS, Demand, Demanded

State = Literal["ready", "loading", "waiting", "loads", "unavailable"]
WaitingFor = Literal["gpu", "machine"]
TRIAL_OWNER = "playground"
READY: State = "ready"
LOADING: State = "loading"
WAITING: State = "waiting"
LOADS: State = "loads"
UNAVAILABLE: State = "unavailable"
GPU: WaitingFor = "gpu"
MACHINE: WaitingFor = "machine"
FETCHING = "fetching"
STARTING = (FETCHING, LOADING)
RANK = {READY: 0, FETCHING: 1, LOADING: 1}
IDLE_MINUTES = int(IDLE_SECONDS // 60)
NO_SERVING_MACHINE = "no machine that serves models is online"
GIVES_WAY = "a model loaded for trying gives way to a live model waiting for a GPU here"


@dataclass(frozen=True)
class Standing:
    state: State
    pool: str | None = None
    reason: str | None = None
    waiting_for: WaitingFor | None = None
    fetching: bool = False
    kept: bool = False
    size_bytes: int | None = None

    def demanded(self, key: str) -> Demanded:
        if self.state == UNAVAILABLE:
            return Demanded(False, f"{key} cannot load now: {self.reason}")
        if self.waiting_for == MACHINE:
            return Demanded(False, f"no machine in pool {self.pool} is online to start {key}")
        if self.waiting_for == GPU:
            return Demanded(True, f"{key} waits for a free GPU in pool {self.pool}: {self.reason}")
        return Demanded(True)


def servable(session: Session, config: GatewayConfig, key: str) -> bool:
    if key in config.problems:
        return False
    if key in config.bases:
        return True
    base = session.get(BaseModel, key)
    return base is not None and base.status == BaseModelStatus.AVAILABLE


def trial_keys(session: Session, config: GatewayConfig, keys: Iterable[str], pool: str) -> set[str]:
    placed = config.placements
    return {key for key in keys if pool not in placed.get(key, {}) and servable(session, config, key)}


def pinned_for(session: Session, key: str) -> str | None:
    version = full_version(session, key)
    return pinned_pool(session, version.model) if version is not None else None


def no_pool(options: list[PoolOption]) -> str:
    if not options:
        return NO_SERVING_MACHINE
    open_options = [option for option in options if option.refused is None]
    if not open_options:
        return str(options[0].refused)
    return f"it fits in no pool that serves models. {open_options[0].fit['basis']}"


def failed_text(replica: EngineReplica) -> str:
    return f"its engine in pool {replica.pool} failed: {label_of(replica.reason)}"


def placed_pool(config: GatewayConfig, key: str) -> str | None:
    found = config.placements.get(key)
    return sorted(found)[0] if found else None


class Standings:
    def __init__(
        self,
        session: Session,
        config: GatewayConfig,
        demand: Demand,
        gpus: GpuBook,
        local: NodeReport,
        local_serving: bool,
    ) -> None:
        self.session = session
        self.config = config
        self.demand = demand
        self.gpus = gpus
        self.local = local
        self.local_serving = local_serving
        self.engines = live_engines(session)
        self.hosts: dict[str, bool] = {}
        self.chosen: dict[str, tuple[str | None, str]] = {}

    def serving(self, pool: str) -> bool:
        if pool not in self.hosts:
            self.hosts[pool] = bool(engine_hosts(self.session, pool))
        return self.hosts[pool]

    def choose(self, key: str) -> tuple[str | None, str]:
        if key not in self.chosen:
            options = pool_options(self.session, self.local, key, TRIAL_OWNER, self.local_serving)
            serving = [option for option in options if self.serving(option.name)]
            found = automatic(serving)
            self.chosen[key] = (found.name, "") if found is not None else (None, no_pool(serving))
        return self.chosen[key]

    def of(self, key: str, pool: str | None = None) -> Standing:
        kept = pool is not None or key in self.config.placements
        if not servable(self.session, self.config, key):
            reason = self.config.problems.get(key, f"{key} is not on this install")
            return Standing(UNAVAILABLE, pool, reason, kept=kept)
        replicas = [found for found in self.engines if found.base_model == key and pool in (None, found.pool)]
        best = min(replicas, key=lambda found: RANK.get(found.state, len(RANK)), default=None)
        if best is not None and best.state == READY:
            return Standing(READY, best.pool, kept=kept)
        if best is not None and best.state in STARTING:
            return Standing(LOADING, best.pool, fetching=best.state == FETCHING, kept=kept)
        if best is not None and best.state == FAILED:
            return Standing(UNAVAILABLE, best.pool, failed_text(best), kept=kept)
        unloaded = self.config.unloaded.get(key, [])
        if unloaded and (pool is None or pool in unloaded):
            return Standing(LOADS, pool or unloaded[0], kept=True, size_bytes=weights_of(self.session, key)[0] or None)
        where = pool or placed_pool(self.config, key) or trial_pool(self.session, key) or self.demand.pool_of(key)
        if where is not None:
            return self.pending(key, where, kept)
        chosen, reason = self.choose(key)
        if chosen is None:
            return Standing(UNAVAILABLE, None, reason)
        return Standing(LOADS, chosen, size_bytes=weights_of(self.session, key)[0] or None)

    def pending(self, key: str, pool: str, kept: bool) -> Standing:
        held = self.gpus.waiting(pool, key)
        if held is not None:
            return Standing(WAITING, pool, held, GPU, kept=kept)
        if not self.serving(pool):
            return Standing(WAITING, pool, waiting_for=MACHINE, kept=kept)
        return Standing(LOADING, pool, kept=kept)

    def asked(self, key: str, pool: str | None = None) -> Standing:
        held = pool or pinned_for(self.session, key)
        deployed = self.config.placements.get(key, {})
        if not servable(self.session, self.config, key) or (deployed and (held is None or held in deployed)):
            self.demand.ask(key)
            return self.of(key, held) if held is not None else self.of(key)
        if held is not None:
            place(self.session, key, held)
            self.demand.ask(key, held)
            return replace(self.of(key, held), kept=False)
        current = trial_pool(self.session, key)
        pool = current if current is not None and self.serving(current) else self.choose(key)[0]
        if pool is not None:
            place(self.session, key, pool)
            self.demand.ask(key, pool)
        return self.of(key)
