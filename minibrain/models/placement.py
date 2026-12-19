import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.base_models import ExpertLayout
from minibrain.models.deployments import owner_key, owner_row, pools_of, served_base
from minibrain.models.full_versions import base_key_of
from minibrain.models.gpus import copies_on, copy_slot
from minibrain.models.hardware import LOCAL_POOL, Hardware, NodeReport, needed_bytes
from minibrain.models.offload import experts_pool_fit, machine_fit
from minibrain.registry.compute import (
    DRAINING,
    Pool,
    held_hosts,
    live_engines,
    node_id,
    node_state,
    pools,
    replica_host,
)
from minibrain.registry.models import BaseModel, CatalogVariant, Deployment, Node, Worker, now
from minibrain.registry.pool_settings import ANY, SERVING, all_workloads, refusal

AUTO = "auto"
RUNS = ("fits", "limited")
HOST_FRESH = timedelta(seconds=30)
NO_LOCAL_WORKER = (
    "No worker runs on the coordinator's machine, so pool local serves nothing here; pick another pool, or run "
    "minibrain serve instead of minibrain coordinator"
)
WEIGHT_SUFFIXES = (".safetensors", ".gguf")


class PlacementError(ValueError):
    pass


@dataclass(frozen=True)
class PoolOption:
    name: str
    label: str
    fit: dict[str, Any]
    free_bytes: int | None
    machines: int
    room: int = 1
    refused: str | None = None
    description: str | None = None
    cpu_only: bool = False
    llama_cpp: bool = False
    hardware: tuple[Hardware, ...] = ()

    @property
    def runs(self) -> bool:
        return self.fit["level"] in RUNS and self.refused is None


def weights_of(session: Session, engine: str) -> tuple[int, dict[str, Any]]:
    key = base_key_of(session, engine)
    base = session.get(BaseModel, key)
    if base is not None:
        weights = sum(int(entry["size"]) for entry in base.files if str(entry["path"]).endswith(WEIGHT_SUFFIXES))
        requires = dict(base.variant.requires) if base.variant is not None else {}
        return weights or base.size_bytes, requires
    query = select(CatalogVariant).where(CatalogVariant.catalog_id == key).order_by(CatalogVariant.position).limit(1)
    variant = session.scalar(query)
    return (variant.weights_bytes, dict(variant.requires)) if variant is not None else (0, {})


def layout_of(session: Session, engine: str) -> ExpertLayout | None:
    key = base_key_of(session, engine)
    base = session.get(BaseModel, key)
    if base is not None:
        return ExpertLayout.of(base.files)
    query = select(CatalogVariant).where(CatalogVariant.catalog_id == key).order_by(CatalogVariant.position).limit(1)
    variant = session.scalar(query)
    return ExpertLayout.of(variant.files) if variant is not None else None


def key_of(found: Deployment) -> str:
    return served_base(owner_row(found))


def deployments(session: Session) -> Iterable[tuple[str, str, str]]:
    for found in session.scalars(select(Deployment).order_by(Deployment.id)):
        for pool in pools_of(found):
            yield owner_key(owner_row(found)), key_of(found), pool


def placed_bytes(session: Session, skip: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for owner, key, pool in deployments(session):
        if owner != skip:
            found[pool] = found.get(pool, 0) + needed_bytes(weights_of(session, key)[0])
    return found


def option_of(
    pool: Pool, weights: int, requires: dict[str, Any], placed: int, layout: ExpertLayout | None = None
) -> PoolOption:
    machines = pool.machines()
    memory = [machine.memory_bytes for machine in machines if machine.memory_bytes is not None]
    free = max(memory) - placed if memory else None
    fit = experts_pool_fit(weights, requires, machines, layout)
    online = [node.report for node in pool.nodes if node.online]
    return PoolOption(
        pool.name,
        pool.label,
        fit,
        free,
        len(machines),
        description=pool.description,
        cpu_only=bool(online) and all(report.accelerator == "cpu" for report in online),
        llama_cpp=any("llamacpp" in report.engines for report in online),
        hardware=tuple(machines),
    )


def pool_options(
    session: Session, local: NodeReport, key: str, owner: str, local_serving: bool = True
) -> list[PoolOption]:
    weights, requires = weights_of(session, key)
    layout = layout_of(session, key)
    placed = placed_bytes(session, owner)
    uses = all_workloads(session)
    return [
        replace(
            option_of(pool, weights, requires, placed.get(pool.name, 0), layout),
            room=replica_room(session, pool.name, key),
            refused=serving_refusal(pool.name, uses.get(pool.name, ANY))
            or (NO_LOCAL_WORKER if pool.name == LOCAL_POOL and not local_serving else None),
        )
        for pool in pools(session, local)
    ]


def serving_refusal(pool: str, workloads: frozenset[str]) -> str | None:
    return None if SERVING in workloads else refusal(pool, SERVING, workloads)


def automatic(options: list[PoolOption]) -> PoolOption | None:
    local = next((option for option in options if option.name == LOCAL_POOL), None)
    if local is not None and local.fit["level"] == "fits" and local.refused is None:
        return local
    running = [option for option in options if option.runs]
    if not running:
        return None
    return max(running, key=lambda option: (option.fit["level"] == "fits", option.free_bytes or 0))


def choose_pool(options: list[PoolOption], asked: str | None, name: str, current: str | None = None) -> str:
    if asked is None or asked == AUTO:
        found = automatic(options)
        if found is None:
            raise PlacementError(f"{name} fits in no compute pool used for serving; add a machine or pick a pool")
        return found.name
    option = next((option for option in options if option.name == asked), None)
    if option is None:
        raise PlacementError(f"There is no compute pool named {asked}")
    if option.refused is not None and option.name != current:
        raise PlacementError(option.refused)
    if option.fit["level"] == "insufficient":
        raise PlacementError(f"{name} does not fit in pool {asked}: {option.fit['basis']}")
    return option.name


def resolve_pool(
    session: Session,
    local: NodeReport,
    key: str,
    owner: str,
    name: str,
    asked: str | None,
    current: str | None,
    local_serving: bool = True,
) -> str:
    if asked is None and current is not None:
        return current
    return choose_pool(pool_options(session, local, key, owner, local_serving), asked, name, current)


@dataclass(frozen=True)
class GpuAsked:
    gpu_class: str | None = None
    memory_gb: float | None = None
    longest_request: int | None = None
    memory_given: bool = False
    longest_given: bool = False


@dataclass(frozen=True)
class Asked:
    pool: str | None = None
    replicas: int | None = None
    local_serving: bool = True
    gpu: GpuAsked = GpuAsked()


def engine_hosts(session: Session, pool: str) -> dict[str, str]:
    fresh = Worker.seen_at >= now() - HOST_FRESH
    held = held_hosts(session, pool)
    hosts: dict[str, str] = {}
    serving = select(Worker).where(Worker.pool == pool, Worker.serves.is_(True), fresh).order_by(Worker.id)
    for worker in session.scalars(serving):
        if worker.host not in held:
            hosts.setdefault(worker.host, worker.id)
    return hosts


def rank(key: str, host: str) -> bytes:
    return hashlib.sha256(f"{key}|{host}".encode(), usedforsecurity=False).digest()


def host_copies(session: Session, pool: str, hosts: list[str], key: str) -> dict[str, int]:
    weights, requires = weights_of(session, key)
    layout = layout_of(session, key)
    found: dict[str, int] = {}
    for host in hosts:
        node = session.get(Node, node_id(pool, host))
        report = NodeReport.from_dict(node.hardware | {"host": host}) if node is not None and node.hardware else None
        hardware = report.hardware(pool) if report is not None else None
        level = machine_fit(weights, requires, hardware, layout)["level"] if hardware is not None else "unknown"
        if level != "insufficient":
            found[host] = copies_on(report, weights) if report is not None else 1
    return found


def fitting_hosts(session: Session, pool: str, hosts: list[str], key: str) -> list[str]:
    return list(host_copies(session, pool, hosts, key))


def host_zones(session: Session, pool: str) -> dict[str, str]:
    fresh = Worker.seen_at >= now() - HOST_FRESH
    found = session.execute(select(Worker.host, Worker.zone).where(Worker.pool == pool, fresh).order_by(Worker.id))
    return {host: zone for host, zone in found if zone}


class PortRoom(Protocol):
    def has_room(self, pool: str, host: str, key: str) -> bool: ...


def running_hosts(session: Session, pool: str, key: str) -> set[str]:
    return {
        replica_host(replica)
        for replica in live_engines(session)
        if replica.pool == pool and replica.base_model == key and replica.state != "failed"
    }


def across_zones(hosts: list[str], zones: dict[str, str], key: str, running: set[str] | None = None) -> list[str]:
    kept = running or set()
    by_zone: dict[str, list[str]] = {}
    for host in sorted(hosts, key=lambda host: (host not in kept, rank(key, host))):
        by_zone.setdefault(zones.get(host, ""), []).append(host)
    queues = list(by_zone.values())
    order: list[str] = []
    while any(queues):
        order += [queue.pop(0) for queue in queues if queue]
    return order


def spread(order: list[str], capacity: dict[str, int], replicas: int) -> dict[str, int]:
    found: dict[str, int] = {}
    while sum(found.values()) < replicas:
        before = sum(found.values())
        for host in order:
            if sum(found.values()) < replicas and found.get(host, 0) < capacity[host]:
                found[host] = found.get(host, 0) + 1
        if sum(found.values()) == before:
            break
    return found


def assigned(session: Session, pool: str, key: str, replicas: int, room: PortRoom | None = None) -> dict[str, int]:
    hosts = sorted(engine_hosts(session, pool))
    capacity = host_copies(session, pool, hosts, key)
    order = across_zones(list(capacity), host_zones(session, pool), key, running_hosts(session, pool, key))
    if room is not None:
        free = [host for host in order if room.has_room(pool, host, key)]
        order = free + [host for host in order if host not in free]
    return spread(order, capacity, replicas)


def replica_room(session: Session, pool: str, key: str) -> int:
    return max(1, sum(host_copies(session, pool, sorted(engine_hosts(session, pool)), key).values()))


def room_text(pool: str, room: int, name: str) -> str:
    noun = "replica" if room == 1 else "replicas"
    return (
        f"Pool {pool} has room for {room} {noun} of {name}: one per online machine where it fits, or on NVIDIA "
        "machines one per GPU or group of GPUs it needs"
    )


def replica_count(session: Session, pool: str, key: str, name: str, asked: int | None, kept: int) -> int:
    room = replica_room(session, pool, key)
    if asked is not None and asked > room:
        raise PlacementError(room_text(pool, room, name))
    return asked if asked is not None else min(kept, room)


def slots_of(key: str, copies: int) -> list[str]:
    return [copy_slot(key, copy) for copy in range(1, copies + 1)]


def desired_engines(
    session: Session,
    placements: dict[str, dict[str, int]],
    pool: str,
    host: str,
    worker: str,
    local: list[str] | None = None,
    room: PortRoom | None = None,
) -> list[str]:
    if pool == LOCAL_POOL:
        return local_slots(session, placements, host, local) if engine_hosts(session, pool).get(host) == worker else []
    if node_state(session, pool, host) == DRAINING:
        return kept_while_draining(session, placements, pool, host)
    if engine_hosts(session, pool).get(host) != worker:
        return []
    wanted = [key for key, pools_of in placements.items() if pools_of.get(pool)]
    found: list[str] = []
    for key in sorted(wanted):
        found += slots_of(key, assigned(session, pool, key, placements[key][pool], room).get(host, 0))
    return found


def local_slots(
    session: Session, placements: dict[str, dict[str, int]], host: str, local: list[str] | None
) -> list[str]:
    found: list[str] = []
    for key in local or []:
        asked = placements.get(key, {}).get(LOCAL_POOL, 1)
        capacity = host_copies(session, LOCAL_POOL, [host], key).get(host, 1)
        found += slots_of(key, max(1, min(asked, capacity)))
    return found


def kept_while_draining(session: Session, placements: dict[str, dict[str, int]], pool: str, host: str) -> list[str]:
    here = node_id(pool, host)
    held = {node_id(pool, other) for other in held_hosts(session, pool)}
    running: set[str] = set()
    ready_elsewhere: set[str] = set()
    for replica in live_engines(session):
        if replica.pool != pool:
            continue
        if replica.node_id == here:
            running.add(replica.base_model)
        elif replica.state == "ready" and replica.node_id not in held:
            ready_elsewhere.add(replica.base_model)
    wanted = [key for key, pools_of in placements.items() if pools_of.get(pool)]
    return sorted(key for key in wanted if key in running and key not in ready_elsewhere)


STATE_ORDER = ("ready", "fetching", "loading", "failed")
HEALTH_OF = {"ready": "running", "fetching": "fetching", "loading": "starting", "failed": "unhealthy"}


@dataclass(frozen=True)
class PoolEngines:
    states: dict[str, set[str]]
    hosts: int

    def health(self, key: str) -> str:
        found = self.states.get(key, set())
        best = next((state for state in STATE_ORDER if state in found), None)
        if best is not None:
            return HEALTH_OF[best]
        return "starting" if self.hosts else "waiting"


def pool_engines(session: Session, pool: str) -> PoolEngines:
    states: dict[str, set[str]] = {}
    for replica in live_engines(session):
        if replica.pool == pool:
            states.setdefault(replica.base_model, set()).add(replica.state)
    return PoolEngines(states, len(engine_hosts(session, pool)))
