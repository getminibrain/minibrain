import math
import os
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from minibrain.ml.planner import Shape, gigabytes, lora_params
from minibrain.models.hardware import (
    VISIBLE_DEVICES,
    NodeReport,
    engine_overhead,
    gpus_needed,
    needed_bytes,
    split_need,
    usable,
    visible_list,
)

SHARED_KINDS = frozenset({"cuda"})
FRACTION_ENV = "MINIBRAIN_GPU_FRACTION"
STATIC_ENV = "MINIBRAIN_GPU_STATIC"
CONTEXT_ENV = "MINIBRAIN_ENGINE_CONTEXT"
BUDGET_ENV = "MINIBRAIN_GPU_BYTES"
COUNT_ENV = "MINIBRAIN_GPU_COUNT"
SHARE_ENV = "MINIBRAIN_GPU_SHARE"
MAX_LORA_RANK = 64
MAX_LORAS_PER_BATCH = 8
GRANT_NODE = "node"
COPY_MARK = "#"
AFTER = "after"
HOLDER = "holder"


GpuClass = Literal["always_on", "fixed", "on_demand"]
ALWAYS_ON: GpuClass = "always_on"
FIXED: GpuClass = "fixed"
ON_DEMAND: GpuClass = "on_demand"
GPU_CLASSES: dict[str, GpuClass] = {ALWAYS_ON: ALWAYS_ON, FIXED: FIXED, ON_DEMAND: ON_DEMAND}
CLASS_RANK = {ON_DEMAND: 0, FIXED: 1, ALWAYS_ON: 2}
CLASS_LABELS = {ALWAYS_ON: "Always on", FIXED: "Fixed", ON_DEMAND: "On demand"}


class NoGpuError(RuntimeError):
    def __init__(self, message: str, held: str = "") -> None:
        super().__init__(message)
        self.held = held or message


@dataclass(frozen=True)
class Hold:
    holder: str
    device: int
    bytes: int
    gpu_class: GpuClass | None = None
    slot: str | None = None

    @property
    def kept(self) -> bool:
        return self.gpu_class in (ALWAYS_ON, FIXED)


@dataclass(frozen=True)
class EngineSize:
    gpu_class: GpuClass
    whole: bool
    bytes: int = 0
    longest: int | None = None


WHOLE = EngineSize(ALWAYS_ON, True)


@dataclass(frozen=True)
class Grant:
    device: int
    bytes: int
    total_bytes: int
    beside_bytes: int = 0
    devices: tuple[int, ...] = field(default=())
    gpu_class: GpuClass | None = None
    context: int | None = None

    def __post_init__(self) -> None:
        if not self.devices:
            object.__setattr__(self, "devices", (self.device,))

    @property
    def count(self) -> int:
        return len(self.devices)

    @property
    def fraction(self) -> float:
        return share_of(self.bytes, self.total_bytes)

    @property
    def static(self) -> float:
        return share_of(self.bytes, self.total_bytes - self.beside_bytes)

    @property
    def whole(self) -> bool:
        return self.count > 1 or self.bytes >= usable(self.total_bytes)

    def holds(self, holder: str, slot: str | None = None) -> list[Hold]:
        return [Hold(holder, device, self.bytes, self.gpu_class, slot) for device in self.devices]

    def visible(self, environ: Mapping[str, str]) -> dict[str, str]:
        shown = ",".join(visible_device(device, environ) for device in self.devices)
        return {VISIBLE_DEVICES: shown} | ({COUNT_ENV: str(self.count)} if self.count > 1 else {})

    def engine_env(self, environ: Mapping[str, str]) -> dict[str, str]:
        shares = {FRACTION_ENV: f"{self.fraction:.4f}", STATIC_ENV: f"{self.static:.4f}"}
        part = {} if self.whole else {SHARE_ENV: Share(self.bytes, self.total_bytes, self.beside_bytes).text()}
        limit = {CONTEXT_ENV: str(self.context)} if self.context else {}
        return self.visible(environ) | shares | part | limit

    def job_env(self, environ: Mapping[str, str]) -> dict[str, str]:
        return self.visible(environ) | {BUDGET_ENV: str(self.bytes)}

    def as_dict(self) -> dict[str, Any]:
        found: dict[str, Any] = {
            "device": self.device,
            "bytes": self.bytes,
            "total_bytes": self.total_bytes,
            "beside_bytes": self.beside_bytes,
        }
        found |= {"devices": list(self.devices)} if self.count > 1 else {}
        found |= {"gpu_class": self.gpu_class} if self.gpu_class else {}
        return found | ({"context": self.context} if self.context else {})

    @staticmethod
    def from_dict(data: Mapping[str, Any]) -> "Grant":
        devices = tuple(int(device) for device in data.get("devices") or [data["device"]])
        context = data.get("context")
        gpu_class = data.get("gpu_class")
        return Grant(
            devices[0],
            int(data["bytes"]),
            int(data["total_bytes"]),
            int(data.get("beside_bytes") or 0),
            devices,
            GPU_CLASSES.get(str(gpu_class)) if gpu_class else None,
            int(context) if context else None,
        )


def launch_of(grant: Grant) -> tuple[tuple[int, ...], int, int, int | None]:
    return grant.devices, grant.bytes, grant.total_bytes, grant.context


@dataclass(frozen=True)
class Share:
    bytes: int
    total: int
    beside: int = 0

    def text(self) -> str:
        return f"{self.bytes},{self.total},{self.beside}"

    @staticmethod
    def parse(text: str) -> "Share | None":
        parts = text.split(",")
        if len(parts) != 3 or not all(part.strip().isdigit() for part in parts):
            return None
        found = Share(*(int(part) for part in parts))
        return found if found.total > 0 else None

    def kept(self, weights: int) -> int:
        return max(1, self.bytes - engine_overhead(weights))

    def utilization(self) -> float:
        return share_of(self.bytes, self.total)

    def static(self, weights: int, free: int | None) -> float:
        room = free if free is not None and free > 0 else self.total - self.beside
        return share_of(self.kept(weights), room)


def granted_share(environ: Mapping[str, str] = os.environ) -> Share | None:
    found = environ.get(SHARE_ENV)
    return Share.parse(found) if found else None


def adapter_slots_bytes(shape: Shape) -> int:
    each = lora_params(shape, MAX_LORA_RANK) + 2 * MAX_LORA_RANK * (shape.vocab + shape.hidden)
    return MAX_LORAS_PER_BATCH * each * 2


@dataclass(frozen=True)
class Yielding:
    used: Mapping[str, float] = field(default_factory=dict)
    before: float | None = None

    def can(self, hold: Hold) -> bool:
        if hold.gpu_class != ON_DEMAND or hold.slot is None or hold.slot not in self.used:
            return False
        return self.before is None or self.used[hold.slot] < self.before

    def order(self, hold: Hold) -> float:
        return self.used.get(hold.slot or "", 0.0)


NO_ONE = Yielding(before=-math.inf)


@dataclass(frozen=True)
class Fit:
    grant: Grant
    unload: tuple[Hold, ...] = ()

    @property
    def slots(self) -> list[str]:
        return sorted({hold.slot for hold in self.unload if hold.slot is not None})


def on_gpus(grant: Grant | None) -> str:
    if grant is None:
        return ""
    if grant.count > 1:
        return f" on GPUs {', '.join(str(device) for device in grant.devices)}"
    return f" on GPU {grant.device}"


def copy_slot(key: str, copy: int) -> str:
    return key if copy <= 1 else f"{key}{COPY_MARK}{copy}"


def slot_model(slot: str) -> str:
    return slot.split(COPY_MARK, 1)[0]


def slot_copy(slot: str) -> int:
    _, _, copy = slot.partition(COPY_MARK)
    return int(copy) if copy.isdigit() else 1


def share_of(amount: int, total: int) -> float:
    return min(0.99, max(0.0001, math.floor(amount * 10000 / total) / 10000)) if total > 0 else 0.0001


def visible_device(index: int, environ: Mapping[str, str]) -> str:
    given = visible_list(environ)
    return given[index] if index < len(given) else str(index)


def shared(report: NodeReport) -> bool:
    return report.accelerator in SHARED_KINDS and bool(report.gpus)


def largest_usable(report: NodeReport) -> int:
    return max((usable(gpu.memory_bytes) for gpu in report.gpus), default=0)


def taken_bytes(report: NodeReport, holds: list[Hold]) -> list[int]:
    taken = [0] * len(report.gpus)
    for hold in holds:
        if 0 <= hold.device < len(taken):
            taken[hold.device] += hold.bytes
    return taken


def room_bytes(report: NodeReport, holds: list[Hold]) -> list[int]:
    taken = taken_bytes(report, holds)
    return [usable(gpu.memory_bytes) - taken[index] for index, gpu in enumerate(report.gpus)]


def victims_on(
    report: NodeReport, holds: list[Hold], device: int, need: int, whole: bool, yielding: Yielding
) -> tuple[Hold, ...] | None:
    total = usable(report.gpus[device].memory_bytes)
    if total < need:
        return None
    here = [hold for hold in holds if hold.device == device]
    if whole:
        return tuple(here) if all(yielding.can(hold) for hold in here) else None
    room = total - sum(hold.bytes for hold in here)
    chosen: list[Hold] = []
    for hold in sorted((hold for hold in here if yielding.can(hold)), key=yielding.order):
        if room >= need:
            break
        chosen.append(hold)
        room += hold.bytes
    return tuple(chosen) if room >= need else None


def options_for(
    report: NodeReport,
    holds: list[Hold],
    need: int,
    whole: bool,
    avoid: Collection[int],
    yielding: Yielding,
) -> dict[int, tuple[Hold, ...]]:
    found: dict[int, tuple[Hold, ...]] = {}
    for device in range(len(report.gpus)):
        if device in avoid:
            continue
        victims = victims_on(report, holds, device, need, whole, yielding)
        if victims is not None:
            found[device] = victims
    return found


def evicting_rank(victims: tuple[Hold, ...], yielding: Yielding) -> tuple[float, int]:
    return max((yielding.order(hold) for hold in victims), default=-math.inf), sum(hold.bytes for hold in victims)


def pick_device(
    options: dict[int, tuple[Hold, ...]], taken: list[int], room: list[int], pack: bool, yielding: Yielding
) -> int | None:
    free = [device for device, victims in options.items() if not victims]
    if free:
        busy = [device for device in free if taken[device] > 0]
        idle = [device for device in free if taken[device] == 0]
        if pack and busy:
            return max(busy, key=lambda device: (room[device], -device))
        if idle:
            return idle[0]
        return max(busy, key=lambda device: (room[device], -device))
    if not options:
        return None
    return min(options, key=lambda device: (evicting_rank(options[device], yielding), device))


def fit_whole(
    report: NodeReport, holds: list[Hold], least: int, count: int, avoid: Collection[int], yielding: Yielding
) -> tuple[tuple[int, ...], tuple[Hold, ...]] | None:
    options = options_for(report, holds, least, True, avoid, yielding)
    if len(options) < count:
        return None
    ranked = sorted(
        options, key=lambda device: (bool(options[device]), evicting_rank(options[device], yielding), device)
    )
    chosen = tuple(sorted(ranked[:count]))
    return chosen, tuple(hold for device in chosen for hold in options[device])


def engine_fit(
    report: NodeReport,
    holds: list[Hold],
    least: int,
    size: EngineSize = WHOLE,
    count: int = 1,
    avoid: Collection[int] = (),
    yielding: Yielding = NO_ONE,
) -> Fit | None:
    if size.whole or count > 1:
        found = fit_whole(report, holds, split_need(least, count), count, avoid, yielding)
        if found is None:
            return None
        chosen, victims = found
        total = min(report.gpus[index].memory_bytes for index in chosen)
        return Fit(Grant(chosen[0], usable(total), total, 0, chosen, size.gpu_class), victims)
    need = max(least, size.bytes)
    options = options_for(report, holds, need, False, avoid, yielding)
    device = pick_device(options, taken_bytes(report, holds), room_bytes(report, holds), True, yielding)
    if device is None:
        return None
    victims = options[device]
    beside = sum(hold.bytes for hold in holds if hold.device == device and hold not in victims)
    total = report.gpus[device].memory_bytes
    return Fit(Grant(device, need, total, beside, gpu_class=size.gpu_class, context=size.longest), victims)


def job_fit(
    report: NodeReport, holds: list[Hold], need: int, sharing: bool, reserve: bool, yielding: Yielding = NO_ONE
) -> Fit | None:
    options = options_for(report, holds, need, not sharing, (), yielding)
    device = pick_device(options, taken_bytes(report, holds), room_bytes(report, holds), False, yielding)
    if device is None:
        return None
    victims = options[device]
    beside = sum(hold.bytes for hold in holds if hold.device == device and hold not in victims)
    total = report.gpus[device].memory_bytes
    if beside == 0 and not (reserve and sharing):
        return Fit(Grant(device, total, total), victims)
    amount = need if reserve else usable(total) - beside
    return Fit(Grant(device, amount, total, beside), victims)


def choose_whole(report: NodeReport, holds: list[Hold], least: int, count: int) -> Grant | None:
    found = fit_whole(report, holds, least, count, (), NO_ONE)
    if found is None:
        return None
    chosen, _ = found
    total = min(report.gpus[index].memory_bytes for index in chosen)
    return Grant(chosen[0], total, total, 0, chosen)


def gpus_for(report: NodeReport, need: int, splits: bool) -> int:
    largest = max((gpu.memory_bytes for gpu in report.gpus), default=0)
    return gpus_needed(need, largest, len(report.gpus), splits) or 1


def engine_gpus(report: NodeReport, weights: int) -> int:
    return gpus_for(report, needed_bytes(weights), report.splits_models)


def copies_on(report: NodeReport, weights: int) -> int:
    if not shared(report):
        return 1
    return max(1, len(report.gpus) // engine_gpus(report, weights))


def choose(report: NodeReport, holds: list[Hold], least: int, sharing: bool, reserve: bool = False) -> Grant | None:
    found = job_fit(report, holds, least, sharing, reserve)
    return found.grant if found is not None else None


def choose_engine(
    report: NodeReport,
    holds: list[Hold],
    least: int,
    size: EngineSize = WHOLE,
    count: int = 1,
    avoid: Collection[int] = (),
) -> Grant | None:
    found = engine_fit(report, holds, least, size, count, avoid)
    return found.grant if found is not None else None


def holder_text(hold: Hold) -> str:
    kind = f", {CLASS_LABELS[hold.gpu_class]}" if hold.gpu_class else ""
    return f"{hold.holder} holds {gigabytes(hold.bytes)}{kind}"


def holders_of(device: int, holds: list[Hold]) -> str:
    found = [holder_text(hold) for hold in holds if hold.device == device]
    return f" ({'; '.join(found)})" if found else ""


def gpu_states(report: NodeReport, holds: list[Hold]) -> str:
    room = room_bytes(report, holds)
    return "; ".join(
        f"GPU {index} has {gigabytes(max(0, free))} free{holders_of(index, holds)}" for index, free in enumerate(room)
    )


SHARING_OFF = "GPU sharing is off."
ALWAYS_ON_WHOLE = "Always on takes whole GPUs."


def waiting_text(
    what: str, least: int, report: NodeReport, holds: list[Hold], why: str | None = SHARING_OFF, count: int = 1
) -> str:
    states = gpu_states(report, holds)
    if count > 1:
        return f"Waiting for {count} idle GPUs on {report.host} for {what}: {states}."
    if why is not None:
        return f"Waiting for an idle GPU on {report.host} for {what}: {states}. {why}"
    return f"Waiting for a GPU on {report.host} with {gigabytes(least)} free for {what}: {states}."


def granted_budget(environ: Mapping[str, str] = os.environ) -> int | None:
    found = environ.get(BUDGET_ENV)
    return int(found) if found and found.isdigit() else None


def memory_flags(flag: str, env_name: str, environ: Mapping[str, str] = os.environ) -> list[str]:
    found = environ.get(env_name)
    return [flag, found] if found else []


def ran_granted(environ: Mapping[str, str] = os.environ) -> bool:
    return FRACTION_ENV in environ
