import json
import os
import platform
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from minibrain.cli_output import BOLD, DIM, coloured, paint
from minibrain.models import gpus
from minibrain.models.graphics import GraphicsChip, graphics_chips
from minibrain.models.hardware import DISCRETE_GPUS, GIB, NodeReport, loaded_bytes, needed_bytes, report

SUPPORTED_PYTHON = ((3, 12), (3, 13))
LOW_DISK_BYTES = 20 * GIB
MIN_DISK_BYTES = 5 * GIB
PROBE_SECONDS = 4
SIZES_BILLIONS = (0.6, 1.7, 4, 8, 14, 32)
HALF_BYTES_PER_PARAMETER = 2
SERVICES = {"Hugging Face": "https://huggingface.co", "PyPI": "https://pypi.org/simple/"}
UNSUPPORTED_SYSTEMS = {("darwin", "x86_64"): "macOS on Intel is not supported: PyTorch has no builds for it"}
SUPPORTED_PLATFORMS = ("linux", "darwin", "win32")
OFFLINE_NOTE = "off (MINIBRAIN_OFFLINE=1)"
TRAINING_NOTE = "see Discover for each model"
LABEL_WIDTH = 10


@dataclass(frozen=True)
class TorchInfo:
    version: str
    build: str


@dataclass
class Check:
    system: dict[str, Any] = field(default_factory=dict)
    device: dict[str, Any] = field(default_factory=dict)
    torch: dict[str, Any] = field(default_factory=dict)
    disk: dict[str, Any] = field(default_factory=dict)
    access: dict[str, Any] = field(default_factory=dict)
    serving: dict[str, Any] = field(default_factory=dict)
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.blockers

    def as_dict(self) -> dict[str, Any]:
        return {
            "system": self.system,
            "device": self.device,
            "torch": self.torch,
            "disk": self.disk,
            "access": self.access,
            "serving": self.serving,
            "training": TRAINING_NOTE,
            "ready": self.ready,
            "blockers": self.blockers,
            "warnings": self.warnings,
        }


def hardware_report() -> NodeReport:
    return report()


def unused_graphics() -> list[GraphicsChip]:
    return graphics_chips()


def torch_info() -> TorchInfo:
    import torch

    cuda = getattr(torch.version, "cuda", None)
    hip = getattr(torch.version, "hip", None)
    if hip:
        build = f"ROCm {hip}"
    elif cuda:
        build = f"CUDA {cuda}"
    elif hasattr(torch, "xpu") and torch.xpu.is_available():
        build = "XPU"
    elif torch.backends.mps.is_built():
        build = "MPS"
    else:
        build = "CPU"
    return TorchInfo(str(torch.__version__).split("+")[0], build)


def home_path() -> Path:
    named = os.environ.get("MINIBRAIN_HOME")
    if named is not None and named.strip():
        return Path(named).expanduser().resolve()
    return (Path.home() / ".minibrain").resolve()


def free_bytes(path: Path) -> int:
    existing = path
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    return shutil.disk_usage(existing).free


def is_offline() -> bool:
    return os.environ.get("MINIBRAIN_OFFLINE", "").strip().lower() in {"1", "true", "yes"}


def answers(url: str) -> bool:
    try:
        httpx.head(url, timeout=PROBE_SECONDS)
    except httpx.HTTPError:
        return False
    return True


def python_version() -> tuple[int, int, int]:
    return sys.version_info[0], sys.version_info[1], sys.version_info[2]


def memory_text(size: int | None) -> str:
    return "unknown" if size is None else f"{size / GIB:.1f} GB"


def serving_budget(node: NodeReport) -> int | None:
    if node.accelerator == "cuda" and node.gpus:
        return gpus.largest_usable(node)
    return node.hardware().model_bytes


def largest_model(node: NodeReport) -> tuple[float | None, int | None]:
    budget = serving_budget(node)
    if budget is None:
        return None, None
    hardware = node.hardware()
    fitting = [
        size
        for size in SIZES_BILLIONS
        if needed_bytes(loaded_bytes(int(size * 1e9 * HALF_BYTES_PER_PARAMETER), True, hardware)) <= budget
    ]
    return (max(fitting) if fitting else None), budget


def system_section(check: Check) -> None:
    major, minor, micro = python_version()
    name, arch = sys.platform, platform.machine()
    check.system = {
        "os": platform.system() or name,
        "release": platform.release(),
        "arch": arch,
        "python": f"{major}.{minor}.{micro}",
        "python_supported": (major, minor) in SUPPORTED_PYTHON,
        "os_supported": name in SUPPORTED_PLATFORMS and (name, arch) not in UNSUPPORTED_SYSTEMS,
    }
    if not check.system["python_supported"]:
        check.blockers.append(f"Python {major}.{minor} is not supported: use 3.12 or 3.13")
    if not check.system["os_supported"]:
        check.blockers.append(UNSUPPORTED_SYSTEMS.get((name, arch), f"{check.system['os']} is not supported"))
    elif name == "win32":
        check.warnings.append("Windows is not tested yet: Docker Desktop or WSL is the supported route")


def device_section(check: Check, node: NodeReport) -> None:
    check.device = {
        "kind": node.accelerator,
        "name": node.accelerator_name,
        "gpus": [{"name": gpu.name, "memory_bytes": gpu.memory_bytes} for gpu in node.gpus],
        "unified_memory": node.accelerator == "mps",
        "memory_bytes": node.usable_bytes,
        "ram_bytes": node.ram_bytes,
        "unused_gpus": [],
    }
    if node.accelerator != "cpu":
        return
    chips = unused_graphics()
    check.device["unused_gpus"] = [
        {"name": chip.name, "vendor": chip.vendor, "integrated": chip.integrated, "label": chip.label} for chip in chips
    ]
    if not chips:
        check.warnings.append("No GPU found: only the smallest models run, and slowly")
    check.warnings += [chip.reason for chip in chips]


def disk_section(check: Check) -> None:
    home = home_path()
    free = free_bytes(home)
    check.disk = {"path": str(home), "free_bytes": free, "low": free < LOW_DISK_BYTES}
    if free < MIN_DISK_BYTES:
        check.blockers.append(f"Only {memory_text(free)} free where minibrain keeps its data: it needs 5 GB to install")
    elif check.disk["low"]:
        check.warnings.append(f"Only {memory_text(free)} free where minibrain keeps its data: models need 20 GB")


def access_section(check: Check) -> None:
    if is_offline():
        check.access = {"offline": True, "services": {}}
        return
    check.access = {"offline": False, "services": {name: answers(url) for name, url in SERVICES.items()}}
    for name, reached in check.access["services"].items():
        if not reached:
            check.warnings.append(f"{name} does not answer: downloads and installs need it")


def serving_section(check: Check, node: NodeReport) -> None:
    size, budget = largest_model(node)
    check.serving = {
        "largest_billions": size,
        "budget_bytes": budget,
        "per_gpu": node.accelerator in DISCRETE_GPUS and bool(node.gpus),
        "half_precision_doubled": node.loads_in_32_bit,
        "half_precision_kept": node.accelerator == "cpu" and not node.loads_in_32_bit,
    }


def hosts_section(check: Check) -> None:
    from minibrain.auth.config import AuthConfigError, load_auth
    from minibrain.auth.hosts import host_warnings, load_hosts

    try:
        check.warnings += host_warnings(load_auth(), load_hosts())
    except AuthConfigError:
        return


def run_check() -> Check:
    check = Check()
    system_section(check)
    node = hardware_report()
    device_section(check, node)
    info = torch_info()
    check.torch = {"version": info.version, "build": info.build}
    disk_section(check)
    access_section(check)
    serving_section(check, node)
    hosts_section(check)
    return check


def device_lines(device: dict[str, Any]) -> list[str]:
    if device["kind"] == "cpu":
        unused = [f"{gpu['label']}, not used" for gpu in device["unused_gpus"]]
        return [f"CPU only, {device['name']}", f"{memory_text(device['ram_bytes'])} RAM", *unused]
    if device["unified_memory"]:
        return [device["name"], f"{memory_text(device['memory_bytes'])} unified memory usable by the GPU"]
    return [f"{gpu['name']}, {memory_text(gpu['memory_bytes'])}" for gpu in device["gpus"]]


def access_lines(access: dict[str, Any]) -> list[str]:
    if access["offline"]:
        return [OFFLINE_NOTE]
    return [f"{name} {'answers' if reached else 'does not answer'}" for name, reached in access["services"].items()]


def serving_text(serving: dict[str, Any]) -> str:
    size = serving["largest_billions"]
    if size is None:
        return "none of the common sizes (0.6B up to 32B) fit"
    where = "one GPU" if serving["per_gpu"] else "this machine"
    note = ", 16-bit weights load in 32-bit here" if serving["half_precision_doubled"] else ""
    if serving.get("half_precision_kept"):
        note = ", 16-bit weights load in bf16 here"
    return f"up to {size:g}B on {where} ({memory_text(serving['budget_bytes'])} usable{note})"


def rows(check: Check) -> list[tuple[str, list[str]]]:
    system = check.system
    device = device_lines(check.device)
    return [
        ("System", [f"{system['os']} {system['arch']}, Python {system['python']}"]),
        ("Device", [f"{check.device['kind']}: {device[0]}", *device[1:]]),
        ("PyTorch", [f"{check.torch['version']} ({check.torch['build']})"]),
        ("Disk", [f"{memory_text(check.disk['free_bytes'])} free at {check.disk['path']}"]),
        ("Access", access_lines(check.access)),
        ("Serving", [serving_text(check.serving)]),
        ("Training", [TRAINING_NOTE]),
    ]


def render(check: Check, styled: bool) -> str:
    lines: list[str] = []
    for label, values in rows(check):
        lines.append(f"{paint(label.ljust(LABEL_WIDTH), BOLD, styled)}{values[0]}")
        lines += [f"{' ' * LABEL_WIDTH}{value}" for value in values[1:]]
    lines += [f"{paint('Warning'.ljust(LABEL_WIDTH), DIM, styled)}{warning}" for warning in check.warnings]
    lines.append("")
    if check.ready:
        lines.append(paint("Ready", BOLD, styled))
    else:
        lines.append(f"{paint('Blocked', BOLD, styled)}: " + "; ".join(check.blockers))
    return "\n".join(lines) + "\n"


def check_command(as_json: bool) -> int:
    result = run_check()
    if as_json:
        sys.stdout.write(json.dumps(result.as_dict(), indent=2) + "\n")
    else:
        sys.stdout.write(render(result, coloured(sys.stdout)))
    sys.stdout.flush()
    return 0 if result.ready else 1
