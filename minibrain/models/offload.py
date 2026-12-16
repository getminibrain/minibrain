from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from minibrain.base_models import ExpertLayout
from minibrain.ml.planner import HEADROOM, gigabytes
from minibrain.models.hardware import FIT_RANK, FITS_SHARE, Hardware, fit, needed_bytes, pool_fit

HEADROOM_PERCENT = round((1 - HEADROOM) * 100)


@dataclass(frozen=True)
class Offload:
    layers: int
    gpu_bytes: int
    ram_bytes: int


def gpu_need(layout: ExpertLayout, layers: int) -> int:
    return needed_bytes(layout.weights - layout.in_ram - layout.offloaded(layers))


def ram_need(layout: ExpertLayout, layers: int) -> int:
    return layout.in_ram + layout.offloaded(layers)


def offload(layout: ExpertLayout, room: int) -> Offload | None:
    for layers in range(layout.layers + 1):
        need = gpu_need(layout, layers)
        if need <= room:
            return Offload(layers, need, ram_need(layout, layers))
    return None


def engine_offload(layout: ExpertLayout, gpu_bytes: int, share: float) -> Offload:
    found = offload(layout, int(gpu_bytes * min(share, FITS_SHARE)))
    every = layout.layers
    return found or Offload(every, gpu_need(layout, every), ram_need(layout, every))


def least_gpu(layout: ExpertLayout) -> int:
    return gpu_need(layout, layout.layers)


def placed_text(plan: Offload, layout: ExpertLayout, available: int) -> str:
    gpu = f"about {gigabytes(plan.gpu_bytes)} of {gigabytes(available)}"
    table = f"its {gigabytes(layout.in_ram)} lookup table"
    if plan.layers == 0:
        return f"llama.cpp keeps the whole model on the GPU, {gpu}" + (f", and {table} in RAM" if layout.in_ram else "")
    kept = layout.layers - plan.layers
    others = f"the experts of the other {plan.layers}" + (f" and {table}" if layout.in_ram else "")
    return (
        f"llama.cpp keeps the shared layers and the experts of {kept} layers on the GPU, {gpu}, and {others} in RAM, "
        f"about {gigabytes(plan.ram_bytes)}"
    )


def ram_text(hardware: Hardware) -> str:
    ram = hardware.ram_bytes or 0
    budget = gigabytes(ram * HEADROOM)
    return f"{hardware.place} has {gigabytes(ram)} of RAM ({budget} after {HEADROOM_PERCENT}% headroom)."


def offload_fit(layout: ExpertLayout, hardware: Hardware, available: int) -> dict[str, Any]:
    level = "fits"
    plan = offload(layout, int(available * FITS_SHARE))
    if plan is None:
        level, plan = "limited", offload(layout, available)
    found: dict[str, Any] = {"available_bytes": available, "per_gpu": True, "gpus": 1, "expert_layers": layout.layers}
    if plan is None:
        need = least_gpu(layout)
        basis = (
            f"Even with the experts of all {layout.layers} layers in RAM, llama.cpp needs about {gigabytes(need)} on "
            f"the GPU, and each GPU in {hardware.place} has {gigabytes(available)}."
        )
        return found | {"level": "insufficient", "needed_bytes": need, "basis": basis}
    basis = f"{placed_text(plan, layout, available)}."
    budget = int((hardware.ram_bytes or 0) * HEADROOM)
    if hardware.ram_bytes and plan.ram_bytes > budget:
        return found | {
            "level": "insufficient",
            "needed_bytes": plan.gpu_bytes,
            "basis": f"{basis} {ram_text(hardware)}",
        }
    return found | {
        "level": level,
        "needed_bytes": plan.gpu_bytes,
        "basis": basis,
        "experts_in_ram": plan.layers,
        "ram_bytes": plan.ram_bytes,
    }


def offloads(found: dict[str, Any], requires: dict[str, Any], hardware: Hardware) -> bool:
    mismatched = bool(requires.get("accelerator")) and requires["accelerator"] != hardware.kind
    whole = found["level"] == "fits" and found["gpus"] == 1
    return hardware.per_gpu and hardware.gpu_bytes is not None and not mismatched and not whole


def machine_fit(
    weights: int, requires: dict[str, Any], hardware: Hardware | None, layout: ExpertLayout | None
) -> dict[str, Any]:
    found = fit(weights, requires, hardware)
    if layout is None or hardware is None or hardware.gpu_bytes is None or not offloads(found, requires, hardware):
        return found
    return offload_fit(layout, hardware, hardware.gpu_bytes)


def experts_pool_fit(
    weights: int,
    requires: dict[str, Any],
    machines: Sequence[Hardware],
    layout: ExpertLayout | None,
    half: bool = False,
) -> dict[str, Any]:
    if layout is None or not machines:
        return pool_fit(weights, requires, list(machines), half)
    fits = (machine_fit(weights, requires, machine, layout) for machine in machines)
    return min(fits, key=lambda found: FIT_RANK[found["level"]])
