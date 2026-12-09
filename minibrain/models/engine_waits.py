import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

PORTS = "ports"
FRESH_SECONDS = 60.0
FULL_SECONDS = 600.0

WaitReason = Literal["ports"]


@dataclass(frozen=True)
class EngineWait:
    pool: str
    host: str
    reason: str


@dataclass(frozen=True)
class HostPorts:
    capacity: int | None
    running: frozenset[str]
    full_at: int | None
    full_since: float | None
    stamp: float

    def limit(self, moment: float) -> int | None:
        full = self.full_at if self.full_since is not None and moment - self.full_since < FULL_SECONDS else None
        limits = [limit for limit in (self.capacity, full) if limit is not None]
        return min(limits) if limits else None


def wait_label(wait: EngineWait) -> str:
    return f"Waiting for a free port on {wait.host}"


def wait_fix(wait: EngineWait) -> str:
    return f"Undeploy another model in pool {wait.pool}, or restart the worker on {wait.host} with more --engine-ports."


class EngineWaits:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.lock = threading.Lock()
        self.nodes: dict[tuple[str, str], tuple[dict[str, str], float]] = {}
        self.ports: dict[tuple[str, str], HostPorts] = {}

    def checked_in(self, pool: str, host: str, capacity: int | None, running: list[str], waits: dict[str, str]) -> None:
        held = frozenset(running)
        with self.lock:
            moment = self.clock()
            previous = self.ports.get((pool, host))
            if PORTS in waits.values():
                full_at, since = len(held), moment
            elif previous is not None and previous.full_at is not None and previous.running <= held:
                full_at, since = previous.full_at, previous.full_since
            else:
                full_at, since = None, None
            self.ports[(pool, host)] = HostPorts(capacity, held, full_at, since, moment)

    def has_room(self, pool: str, host: str, key: str) -> bool:
        with self.lock:
            moment = self.clock()
            found = self.ports.get((pool, host))
            if found is None or moment - found.stamp >= FRESH_SECONDS:
                return True
            limit = found.limit(moment)
            return limit is None or key in found.running or len(found.running) < limit

    def reported(self, pool: str, host: str, waits: dict[str, str]) -> None:
        with self.lock:
            self.nodes[(pool, host)] = (dict(waits), self.clock())

    def held_on(self, pool: str, host: str) -> list[str]:
        with self.lock:
            found = self.nodes.get((pool, host))
            if found is None or self.clock() - found[1] >= FRESH_SECONDS:
                return []
            return sorted(found[0])

    def of(self, pool: str, key: str) -> EngineWait | None:
        with self.lock:
            moment = self.clock()
            for (found, host), (waits, stamp) in sorted(self.nodes.items()):
                if found == pool and key in waits and moment - stamp < FRESH_SECONDS:
                    return EngineWait(pool, host, waits[key])
        return None
