import os
import platform
import re
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

GIB = 1024**3
INFERENCE_OVERHEAD = 1.2
FIXED_OVERHEAD = int(0.5 * GIB)
ENGINE_OVERHEAD = int(3.5 * GIB)
ENGINE_OVERHEAD_PER_WEIGHT = 16
ENGINE_BUFFERS = int(0.5 * GIB)
FITS_SHARE = 0.8
LOCAL_POOL = "local"
LOCAL_LABEL = "This machine"
FIT_RANK = {"fits": 0, "limited": 1, "unknown": 2, "insufficient": 3}
MEMORY_LABELS = {"cuda": "GPU memory", "rocm": "GPU memory", "xpu": "GPU memory", "mps": "GPU-usable unified memory"}
DISCRETE_GPUS = ("cuda", "rocm", "xpu")
MEMORY_BUDGETED = ("cpu", "mps")
CPU_BF16_FLAGS = frozenset({"avx512_bf16", "amx_bf16", "bf16"})
CPUINFO = Path("/proc/cpuinfo")
HALF_PRECISIONS = ("bf16", "fp16")
VISIBLE_DEVICES = "CUDA_VISIBLE_DEVICES"
USABLE_SHARE = 0.9
SPLIT_KINDS = ("cuda",)
SPLIT_ENGINES = ("sglang", "vllm")
SPLIT_SIZES = (2, 4, 8, 16)

MachineIdentity = tuple[str, str, str, int, int | None, str]


@dataclass(frozen=True)
class Hardware:
    machine: str
    accelerator: str
    kind: str
    memory_bytes: int | None
    ram_bytes: int | None
    memory_label: str
    gpus: int = 0
    pool: str = ""
    gpu_bytes: int | None = None
    cpu_bf16: bool = False
    splits: bool = False

    @property
    def place(self) -> str:
        return f"pool {self.pool} ({self.machine})" if self.pool else self.machine

    @property
    def known(self) -> bool:
        return self.memory_bytes is not None

    @property
    def per_gpu(self) -> bool:
        return self.kind in DISCRETE_GPUS and self.gpu_bytes is not None

    @property
    def model_bytes(self) -> int | None:
        return self.gpu_bytes if self.per_gpu else self.memory_bytes

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {"known": self.known}


@dataclass(frozen=True)
class Gpu:
    name: str
    memory_bytes: int


@dataclass(frozen=True)
class NodeReport:
    host: str
    system: str
    arch: str
    cpu_count: int
    ram_bytes: int | None
    accelerator: str
    accelerator_name: str
    usable_bytes: int | None
    gpus: list[Gpu] = field(default_factory=list)
    engines: list[str] = field(default_factory=list)
    versions: dict[str, str] = field(default_factory=dict)
    visible_devices: list[str] = field(default_factory=list)
    cpu_bf16: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def machine_identity(self) -> MachineIdentity:
        return self.host, self.system, self.arch, self.cpu_count, self.ram_bytes, self.accelerator

    def shares_gpus_with(self, other: "NodeReport") -> bool:
        if self.visible_devices and other.visible_devices:
            return bool(set(self.visible_devices) & set(other.visible_devices))
        return bool(self.visible_devices or other.visible_devices) or self.gpus == other.gpus

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "NodeReport":
        return NodeReport(
            host=str(data.get("host") or "unknown"),
            system=str(data.get("system") or ""),
            arch=str(data.get("arch") or ""),
            cpu_count=int(data.get("cpu_count") or 0),
            ram_bytes=data.get("ram_bytes"),
            accelerator=str(data.get("accelerator") or "cpu"),
            accelerator_name=str(data.get("accelerator_name") or ""),
            usable_bytes=data.get("usable_bytes"),
            gpus=[Gpu(str(gpu["name"]), int(gpu["memory_bytes"])) for gpu in data.get("gpus") or []],
            engines=[str(engine) for engine in data.get("engines") or []],
            versions={str(name): str(value) for name, value in (data.get("versions") or {}).items()},
            visible_devices=[str(device) for device in data.get("visible_devices") or []],
            cpu_bf16=bool(data.get("cpu_bf16")),
        )

    def hardware(self, pool: str = "") -> Hardware:
        label = MEMORY_LABELS.get(self.accelerator, "RAM")
        return Hardware(
            self.host,
            self.accelerator_name,
            self.accelerator,
            self.usable_bytes,
            self.ram_bytes,
            label,
            len(self.gpus),
            pool,
            max((gpu.memory_bytes for gpu in self.gpus), default=None),
            self.cpu_bf16,
            self.splits_models,
        )

    @property
    def splits_models(self) -> bool:
        return self.accelerator in SPLIT_KINDS and any(engine in SPLIT_ENGINES for engine in self.engines)

    @property
    def loads_in_32_bit(self) -> bool:
        return runs_in_32_bit(self.accelerator, self.cpu_bf16)


def visible_list(environ: Mapping[str, str]) -> list[str]:
    return [part.strip() for part in environ.get(VISIBLE_DEVICES, "").split(",") if part.strip()]


def cpu_flags(cpuinfo: Path = CPUINFO) -> set[str]:
    try:
        text = cpuinfo.read_text()
    except OSError:
        return set()
    found: set[str] = set()
    for line in text.splitlines():
        name, _, value = line.partition(":")
        if name.strip().lower() in ("flags", "features"):
            found.update(value.split())
    return found


def cpu_has_bf16(cpuinfo: Path = CPUINFO) -> bool:
    return bool(cpu_flags(cpuinfo) & CPU_BF16_FLAGS)


def runs_in_32_bit(kind: str, cpu_bf16: bool) -> bool:
    return kind == "mps" or (kind == "cpu" and not cpu_bf16)


def models_in_ram(report: NodeReport) -> bool:
    return report.accelerator in MEMORY_BUDGETED and bool(report.ram_bytes)


def ram_bytes() -> int | None:
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return None


def gpu_report() -> tuple[str, str, list[Gpu], int | None]:
    import torch

    arch = platform.machine()
    if torch.cuda.is_available():
        kind = "rocm" if getattr(torch.version, "hip", None) else "cuda"
        devices = [torch.cuda.get_device_properties(index) for index in range(torch.cuda.device_count())]
        gpus = [Gpu(device.name, int(device.total_memory)) for device in devices]
        first = devices[0]
        name = f"{first.name} (compute {first.major}.{first.minor})"
        return kind, name if len(gpus) == 1 else f"{len(gpus)} x {name}", gpus, sum(gpu.memory_bytes for gpu in gpus)
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        devices = [torch.xpu.get_device_properties(index) for index in range(torch.xpu.device_count())]
        gpus = [Gpu(device.name, int(device.total_memory)) for device in devices]
        name = devices[0].name
        return "xpu", name if len(gpus) == 1 else f"{len(gpus)} x {name}", gpus, sum(gpu.memory_bytes for gpu in gpus)
    if torch.backends.mps.is_available():
        usable = int(torch.mps.recommended_max_memory()) if hasattr(torch.mps, "recommended_max_memory") else None
        name = f"Apple GPU ({arch})"
        return "mps", name, [Gpu(name, usable)] if usable else [], usable
    cpu = platform.processor() or arch or "CPU"
    return "cpu", f"{cpu}, {os.cpu_count() or 1} cores", [], ram_bytes()


NVIDIA_DRIVER = Path("/proc/driver/nvidia/version")
DRIVER_LINE = re.compile(r"Kernel Module.*?\s(\d+\.\d+(?:\.\d+)*)\s")


def nvidia_driver(path: Path) -> str | None:
    try:
        found = DRIVER_LINE.search(path.read_text())
    except OSError:
        return None
    return found.group(1) if found else None


def runtime_versions(kind: str) -> dict[str, str]:
    import torch

    found: dict[str, str] = {}
    if kind == "cuda" and torch.version.cuda:
        found["cuda"] = str(torch.version.cuda)
        driver = nvidia_driver(NVIDIA_DRIVER)
        if driver:
            found["nvidia-driver"] = driver
    hip = getattr(torch.version, "hip", None)
    if kind == "rocm" and hip:
        found["rocm"] = str(hip)
    return found


def report() -> NodeReport:
    from minibrain.serve.select import installed_engines
    from minibrain.versions import installed_versions

    kind, name, gpus, usable = gpu_report()
    system, arch = sys.platform, platform.machine()
    return NodeReport(
        host=platform.node() or "localhost",
        system=system,
        arch=arch,
        cpu_count=os.cpu_count() or 1,
        ram_bytes=ram_bytes(),
        accelerator=kind,
        accelerator_name=name,
        usable_bytes=usable,
        gpus=gpus,
        engines=installed_engines(system, arch, kind),
        versions=installed_versions() | runtime_versions(kind),
        visible_devices=visible_list(os.environ) if kind == "cuda" else [],
        cpu_bf16=cpu_has_bf16(),
    )


def needed_bytes(weights_bytes: int) -> int:
    return int(weights_bytes * INFERENCE_OVERHEAD) + FIXED_OVERHEAD


def engine_overhead(weights_bytes: int) -> int:
    return ENGINE_OVERHEAD + weights_bytes // ENGINE_OVERHEAD_PER_WEIGHT


def usable(total: int) -> int:
    return int(total * USABLE_SHARE)


def split_need(need: int, count: int) -> int:
    return need if count <= 1 else -(-(need - FIXED_OVERHEAD) // count) + FIXED_OVERHEAD


def gpus_needed(need: int, gpu_bytes: int, gpus: int, splits: bool) -> int | None:
    if need <= usable(gpu_bytes):
        return 1
    if not splits:
        return None
    return next(
        (count for count in SPLIT_SIZES if count <= gpus and split_need(need, count) <= usable(gpu_bytes)), None
    )


def split_count(hardware: Hardware, need: int) -> int:
    if not hardware.per_gpu or hardware.gpu_bytes is None:
        return 1
    return gpus_needed(need, hardware.gpu_bytes, hardware.gpus, hardware.splits) or 1


def loaded_bytes(weights_bytes: int, half: bool, hardware: Hardware | None) -> int:
    doubled = half and hardware is not None and runs_in_32_bit(hardware.kind, hardware.cpu_bf16)
    return weights_bytes * 2 if doubled else weights_bytes


def fit(weights_bytes: int, requires: dict[str, Any], hardware: Hardware | None, half: bool = False) -> dict[str, Any]:
    loaded = loaded_bytes(weights_bytes, half, hardware)
    need = needed_bytes(loaded)
    weights = loaded / GIB
    basis = f"Needs about {need / GIB:.1f} GB to serve: {weights:.1f} GB weights x {INFERENCE_OVERHEAD} + 0.5 GB."
    if loaded != weights_bytes:
        basis = (
            f"Needs about {need / GIB:.1f} GB to score and serve here: its {weights_bytes / GIB:.1f} GB of 16-bit "
            f"weights load in 32-bit on this machine, so {weights:.1f} GB x {INFERENCE_OVERHEAD} + 0.5 GB."
        )
    available = hardware.model_bytes if hardware is not None else None
    if hardware is None or not hardware.known or available is None:
        return {
            "level": "unknown",
            "needed_bytes": need,
            "available_bytes": None,
            "basis": basis,
            "per_gpu": False,
            "gpus": 1,
            "each_bytes": need,
        }
    accelerator = requires.get("accelerator")
    if accelerator and accelerator != hardware.kind:
        refusal = requires.get("note") or f"Needs a {accelerator.upper()} accelerator."
        return {
            "level": "insufficient",
            "needed_bytes": need,
            "available_bytes": available,
            "basis": refusal,
            "per_gpu": hardware.per_gpu,
            "gpus": 1,
            "each_bytes": need,
        }
    count = split_count(hardware, need)
    if count > 1:
        return split_fit(need, count, available, basis, hardware)
    level = "fits" if need <= available * FITS_SHARE else "limited" if need <= available else "insufficient"
    return {
        "level": level,
        "needed_bytes": need,
        "available_bytes": available,
        "basis": f"{basis} {room_text(hardware, available, need <= available)}",
        "per_gpu": hardware.per_gpu,
        "gpus": 1,
        "each_bytes": need,
    }


def split_fit(need: int, count: int, available: int, basis: str, hardware: Hardware) -> dict[str, Any]:
    each = split_need(need, count)
    level = "fits" if each <= available * FITS_SHARE else "limited"
    split = (
        f"It splits across {count} GPUs with tensor parallelism, about {each / GIB:.1f} GB on each, and each GPU in "
        f"{hardware.place} has {available / GIB:.1f} GB."
    )
    return {
        "level": level,
        "needed_bytes": need,
        "available_bytes": available,
        "basis": f"{basis} {split}",
        "per_gpu": True,
        "gpus": count,
        "each_bytes": each,
    }


def room_text(hardware: Hardware, available: int, holds: bool) -> str:
    amount = f"{available / GIB:.1f} GB"
    if not hardware.per_gpu:
        return f"{hardware.place} has {amount} {hardware.memory_label}."
    if hardware.gpus > 1 and holds:
        return f"The largest GPU in {hardware.place} has {amount}."
    if hardware.gpus > 1 and not hardware.splits:
        return (
            f"Without SGLang or vLLM minibrain runs each model on one GPU, and the largest GPU in {hardware.place} "
            f"has {amount}."
        )
    if hardware.gpus > 1:
        return f"The largest GPU in {hardware.place} has {amount}, and {hardware.gpus} GPUs together do not hold it."
    return f"{hardware.place} has {amount} GPU memory on its one GPU."


def pool_fit(
    weights_bytes: int, requires: dict[str, Any], machines: list[Hardware], half: bool = False
) -> dict[str, Any]:
    if not machines:
        unknown = fit(weights_bytes, requires, None)
        return unknown | {"basis": f"{unknown['basis']} No machine in this pool has reported its hardware yet."}
    return min(
        (fit(weights_bytes, requires, machine, half) for machine in machines),
        key=lambda found: FIT_RANK[found["level"]],
    )


def half_precision(weights_format: str, precision: str) -> bool:
    return weights_format == "safetensors" and precision in HALF_PRECISIONS
