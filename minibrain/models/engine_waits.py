import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

PORTS = "ports"
FRESH_SECONDS = 60.0

WaitReason = Literal["ports"]


@dataclass(frozen=True)
class EngineWait:
    pool: str
    host: str
    reason: str


def wait_label(wait: EngineWait) -> str:
    return f"Waiting for a free port on {wait.host}"


def wait_fix(wait: EngineWait) -> str:
    return f"Undeploy another model in pool {wait.pool}, or restart the worker on {wait.host} with more --engine-ports."


class EngineWaits:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.lock = threading.Lock()
        self.nodes: dict[tuple[str, str], tuple[dict[str, str], float]] = {}

    def reported(self, pool: str, host: str, waits: dict[str, str]) -> None:
        with self.lock:
            self.nodes[(pool, host)] = (dict(waits), self.clock())

    def of(self, pool: str, key: str) -> EngineWait | None:
        with self.lock:
            moment = self.clock()
            for (found, host), (waits, stamp) in sorted(self.nodes.items()):
                if found == pool and key in waits and moment - stamp < FRESH_SECONDS:
                    return EngineWait(pool, host, waits[key])
        return None
