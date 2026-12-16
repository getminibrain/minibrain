import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from minibrain.ml.planner import gigabytes
from minibrain.models.hardware import (
    GIB,
    VISIBLE_DEVICES,
    NodeReport,
    gpus_needed,
    needed_bytes,
    split_need,
    usable,
    visible_list,
)

SHARED_KINDS = frozenset({"cuda"})
KV_FLOOR = 2 * GIB
KV_SHARE = 0.25
FRACTION_ENV = "MINIBRAIN_GPU_FRACTION"
CEILING_ENV = "MINIBRAIN_GPU_CEILING"
BUDGET_ENV = "MINIBRAIN_GPU_BYTES"
COUNT_ENV = "MINIBRAIN_GPU_COUNT"
GRANT_NODE = "node"
COPY_MARK = "#"


class NoGpuError(RuntimeError):
    def __init__(self, message: str, held: str = "") -> None:
        super().__init__(message)
        self.held = held or message


@dataclass(frozen=True)
class Hold:
    holder: str
    device: int
    bytes: int


@dataclass(frozen=True)
class Grant:
    device: int
    bytes: int
    total_bytes: int
    beside_bytes: int = 0
    devices: tuple[int, ...] = field(default=())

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
    def ceiling(self) -> float:
        return share_of(self.beside_bytes + self.bytes, self.total_bytes)

    def holds(self, holder: str) -> list[Hold]:
        return [Hold(holder, device, self.bytes) for device in self.devices]

    def visible(self, environ: Mapping[str, str]) -> dict[str, str]:
        shown = ",".join(visible_device(device, environ) for device in self.devices)
        return {VISIBLE_DEVICES: shown} | ({COUNT_ENV: str(self.count)} if self.count > 1 else {})

    def engine_env(self, environ: Mapping[str, str]) -> dict[str, str]:
        shares = {FRACTION_ENV: f"{self.fraction:.2f}", CEILING_ENV: f"{self.ceiling:.2f}"}
        return self.visible(environ) | shares

    def job_env(self, environ: Mapping[str, str]) -> dict[str, str]:
        return self.visible(environ) | {BUDGET_ENV: str(self.bytes)}

    def as_dict(self) -> dict[str, Any]:
        found: dict[str, Any] = {
            "device": self.device,
            "bytes": self.bytes,
            "total_bytes": self.total_bytes,
            "beside_bytes": self.beside_bytes,
        }
        return found | ({"devices": list(self.devices)} if self.count > 1 else {})

    @staticmethod
    def from_dict(data: Mapping[str, Any]) -> "Grant":
        devices = tuple(int(device) for device in data.get("devices") or [data["device"]])
        return Grant(
            devices[0], int(data["bytes"]), int(data["total_bytes"]), int(data.get("beside_bytes") or 0), devices
        )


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
    return min(0.99, max(0.01, math.floor(amount * 100 / total) / 100)) if total > 0 else 0.01


def visible_device(index: int, environ: Mapping[str, str]) -> str:
    given = visible_list(environ)
    return given[index] if index < len(given) else str(index)


def shared(report: NodeReport) -> bool:
    return report.accelerator in SHARED_KINDS and bool(report.gpus)


def serving_bytes(weights: int) -> int:
    return needed_bytes(weights) + max(KV_FLOOR, int(weights * KV_SHARE))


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


def device_for(taken: list[int], room: list[int], least: int, sharing: bool) -> int | None:
    fitting = [index for index, free in enumerate(room) if free >= least]
    idle = [index for index in fitting if taken[index] == 0]
    if idle or not sharing:
        return idle[0] if idle else None
    return max(fitting, key=lambda index: (room[index], -index)) if fitting else None


def idle_devices(report: NodeReport, holds: list[Hold], least: int) -> list[int]:
    taken = taken_bytes(report, holds)
    return [index for index, gpu in enumerate(report.gpus) if taken[index] == 0 and usable(gpu.memory_bytes) >= least]


def choose_whole(report: NodeReport, holds: list[Hold], least: int, count: int, engine: bool) -> Grant | None:
    idle = idle_devices(report, holds, least)
    if len(idle) < count:
        return None
    chosen = tuple(idle[:count])
    total = min(report.gpus[index].memory_bytes for index in chosen)
    return Grant(chosen[0], usable(total) if engine else total, total, 0, chosen)


def gpus_for(report: NodeReport, need: int, splits: bool) -> int:
    largest = max((gpu.memory_bytes for gpu in report.gpus), default=0)
    return gpus_needed(need, largest, len(report.gpus), splits) or 1


def engine_gpus(report: NodeReport, weights: int) -> int:
    return gpus_for(report, needed_bytes(weights), report.splits_models)


def copies_on(report: NodeReport, weights: int) -> int:
    if not shared(report):
        return 1
    return max(1, len(report.gpus) // engine_gpus(report, weights))


def choose(report: NodeReport, holds: list[Hold], least: int, sharing: bool) -> Grant | None:
    taken = taken_bytes(report, holds)
    room = room_bytes(report, holds)
    device = device_for(taken, room, least, sharing)
    if device is None:
        return None
    total = report.gpus[device].memory_bytes
    return Grant(device, total if taken[device] == 0 else room[device], total, taken[device])


def engine_amount(total: int, taken: int, room: int, serving: int, reserve: int, spare: bool) -> int:
    if taken > 0:
        return min(serving, room)
    whole = usable(total)
    return whole if spare or whole - reserve < serving else whole - reserve


def choose_engine(
    report: NodeReport, holds: list[Hold], least: int, serving: int, reserve: int, sharing: bool, count: int = 1
) -> Grant | None:
    if count > 1:
        return choose_whole(report, holds, split_need(least, count), count, engine=True)
    taken = taken_bytes(report, holds)
    room = room_bytes(report, holds)
    device = device_for(taken, room, least, sharing)
    if device is None:
        return None
    total = report.gpus[device].memory_bytes
    if not sharing:
        return Grant(device, usable(total), total)
    spare = any(amount == 0 for index, amount in enumerate(taken) if index != device)
    amount = engine_amount(total, taken[device], room[device], serving, reserve, spare)
    return Grant(device, amount, total, taken[device])


def holders_of(device: int, holds: list[Hold]) -> str:
    found = [f"{hold.holder} holds {gigabytes(hold.bytes)}" for hold in holds if hold.device == device]
    return f" ({', '.join(found)})" if found else ""


def gpu_states(report: NodeReport, holds: list[Hold]) -> str:
    room = room_bytes(report, holds)
    return "; ".join(
        f"GPU {index} has {gigabytes(max(0, free))} free{holders_of(index, holds)}" for index, free in enumerate(room)
    )


def waiting_text(
    what: str, least: int, report: NodeReport, holds: list[Hold], sharing: bool = True, count: int = 1
) -> str:
    states = gpu_states(report, holds)
    if count > 1:
        return f"Waiting for {count} idle GPUs on {report.host} for {what}: {states}."
    if not sharing:
        return f"Waiting for an idle GPU on {report.host} for {what}: {states}. GPU sharing is off."
    return f"Waiting for a GPU on {report.host} with {gigabytes(least)} free for {what}: {states}."


def granted_budget(environ: Mapping[str, str] = os.environ) -> int | None:
    found = environ.get(BUDGET_ENV)
    return int(found) if found and found.isdigit() else None


def memory_flags(flag: str, env_name: str, environ: Mapping[str, str] = os.environ) -> list[str]:
    found = environ.get(env_name)
    return [flag, found] if found else []


def ran_granted(environ: Mapping[str, str] = os.environ) -> bool:
    return FRACTION_ENV in environ
