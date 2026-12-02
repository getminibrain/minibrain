import math
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from minibrain.ml.planner import gigabytes
from minibrain.models.hardware import GIB
from minibrain.models.machine_metrics import FRESH, MetricsHistory, Point
from minibrain.registry.models import now

MAX_TIMES = 50_000
KEEP = timedelta(hours=1)
FEWEST_REQUESTS = 20
CPU = "cpu"
MEMORY = "memory"
DISK = "disk"
API = "api"
API_PATH = "/api/"

Clock = Callable[[], float]
FreeDisk = Callable[[], int | None]
Value = Callable[[Point], float | None]


@dataclass(frozen=True)
class Limits:
    busy_percent: int = 90
    busy_minutes: int = 5
    disk_free_gb: int = 10
    api_p95_ms: int = 1000

    @property
    def duration(self) -> timedelta:
        return timedelta(minutes=self.busy_minutes)


def limits_of(values: Any) -> Limits:
    return Limits(
        busy_percent=int(values["main_busy_percent"]),
        busy_minutes=int(values["main_busy_minutes"]),
        disk_free_gb=int(values["main_disk_free_gb"]),
        api_p95_ms=int(values["main_api_p95_ms"]),
    )


@dataclass(frozen=True)
class Cause:
    signal: str
    text: str


@dataclass(frozen=True)
class Shortage:
    node: str
    host: str
    causes: tuple[Cause, ...]
    since: datetime

    @property
    def signals(self) -> frozenset[str]:
        return frozenset(cause.signal for cause in self.causes)


@dataclass(frozen=True)
class Readings:
    cpu: float | None
    memory: float | None
    disk_free: int | None
    api_p95: float | None


class ApiTimes:
    def __init__(self, clock: Clock = time.monotonic, cap: int = MAX_TIMES) -> None:
        self.clock = clock
        self.started = clock()
        self.times: deque[tuple[float, float]] = deque(maxlen=cap)
        self.lock = threading.Lock()

    def record(self, seconds: float) -> None:
        with self.lock:
            self.times.append((self.clock(), seconds))

    def within(self, window: timedelta) -> list[float]:
        moment = self.clock()
        cutoff = moment - window.total_seconds()
        with self.lock:
            while self.times and self.times[0][0] < moment - KEEP.total_seconds():
                self.times.popleft()
            return [seconds for at, seconds in self.times if at >= cutoff]

    def p95(self, window: timedelta, fewest: int = FEWEST_REQUESTS, settled: bool = True) -> float | None:
        if settled and self.clock() - self.started < window.total_seconds():
            return None
        found = sorted(self.within(window))
        if not found or len(found) < fewest:
            return None
        return found[math.ceil(0.95 * len(found)) - 1]


def cpu_of(point: Point) -> float | None:
    return point.sample.cpu_percent


def memory_of(point: Point) -> float | None:
    used, total = point.sample.ram_used_bytes, point.sample.ram_total_bytes
    if used is None or not total:
        return None
    return 100 * used / total


def streak_start(points: list[Point], value: Value, threshold: float) -> datetime | None:
    start = None
    for point in reversed(points):
        reading = value(point)
        if reading is None or reading < threshold:
            break
        start = point.at
    return start


def minutes_text(span: timedelta) -> str:
    minutes = max(1, int(span.total_seconds() // 60))
    hours, rest = divmod(minutes, 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def listed(parts: Iterable[str]) -> str:
    items = list(parts)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def shortage_text(shortage: Shortage, work: str | None) -> str:
    text = (
        f"minibrain is short of resources: {listed(cause.text for cause in shortage.causes)} on {shortage.host}. "
        "The UI and API may be slow."
    )
    return f"{text} Using it: {work}." if work else text


class MainPressure:
    def __init__(self, history: MetricsHistory, times: ApiTimes, node: str, host: str, free_disk: FreeDisk) -> None:
        self.history = history
        self.times = times
        self.node = node
        self.host = host
        self.free_disk = free_disk
        self.since: dict[str, datetime] = {}
        self.lock = threading.Lock()
        self.current: Shortage | None = None
        self.limits = Limits()

    def points(self, at: datetime) -> list[Point]:
        found = self.history.history(self.node, at)
        if not found or at - found[-1].at > FRESH:
            return []
        return found

    def held_since(self, signal: str, points: list[Point], value: Value, threshold: float) -> datetime | None:
        start = streak_start(points, value, threshold)
        if start is None:
            self.since.pop(signal, None)
            return None
        earlier = self.since.get(signal)
        whole = start == points[0].at
        self.since[signal] = earlier if whole and earlier is not None and earlier < start else start
        return self.since[signal]

    def busy(self, limits: Limits, at: datetime) -> list[tuple[Cause, datetime]]:
        points = self.points(at)
        found = []
        for signal, label, value in ((CPU, "CPU", cpu_of), (MEMORY, "memory", memory_of)):
            since = self.held_since(signal, points, value, limits.busy_percent)
            if since is None or at - since < limits.duration:
                continue
            latest = value(points[-1]) or 0.0
            found.append((Cause(signal, f"{label} {round(latest)}% for {minutes_text(at - since)}"), since))
        return found

    def disk(self, limits: Limits, at: datetime) -> list[tuple[Cause, datetime]]:
        free = self.free_disk() if limits.disk_free_gb > 0 else None
        if free is None or free >= limits.disk_free_gb * GIB:
            return []
        return [(Cause(DISK, f"{gigabytes(free)} free disk"), at)]

    def api(self, limits: Limits, at: datetime) -> list[tuple[Cause, datetime]]:
        p95 = self.times.p95(limits.duration) if limits.api_p95_ms > 0 else None
        if p95 is None or p95 * 1000 <= limits.api_p95_ms:
            return []
        text = f"API p95 {p95:.1f} s over {minutes_text(limits.duration)}"
        return [(Cause(API, text), at - limits.duration)]

    def check(self, limits: Limits, at: datetime | None = None) -> Shortage | None:
        moment = at or now()
        with self.lock:
            self.limits = limits
            found = self.busy(limits, moment) + self.disk(limits, moment) + self.api(limits, moment)
            self.current = (
                Shortage(self.node, self.host, tuple(cause for cause, _ in found), min(since for _, since in found))
                if found
                else None
            )
            return self.current

    def readings(self, at: datetime | None = None) -> Readings:
        moment = at or now()
        points = self.points(moment)
        latest = points[-1] if points else None
        return Readings(
            cpu=cpu_of(latest) if latest is not None else None,
            memory=memory_of(latest) if latest is not None else None,
            disk_free=self.free_disk(),
            api_p95=self.times.p95(self.limits.duration, fewest=1, settled=False),
        )


class ApiTimer:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "GET" or not scope["path"].startswith(API_PATH):
            await self.app(scope, receive, send)
            return
        times: ApiTimes = scope["app"].state.api_times
        began = time.monotonic()

        async def sending(message: Message) -> None:
            if message["type"] == "http.response.start":
                times.record(time.monotonic() - began)
            await send(message)

        await self.app(scope, receive, sending)
