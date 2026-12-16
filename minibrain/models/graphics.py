import re
import shlex
from dataclasses import dataclass
from pathlib import Path

from minibrain.models.hardware import GIB
from minibrain.models.machine_metrics import run_tool

PCI_DEVICES = Path("/sys/bus/pci/devices")
DISPLAY_CLASSES = ("0x0300", "0x0302", "0x0380")
VENDORS = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel"}
INTEL_DISCRETE = re.compile(r"^0x(56|e2)", re.IGNORECASE)
AMD_INTEGRATED_VRAM = 2 * GIB
BRACKETED = re.compile(r"\[([^\]]+)\]")
FIXES = {
    "NVIDIA": "install the NVIDIA driver, then run the installer again",
    "AMD": "install ROCm, then run the installer again",
    "Intel": "run the installer again with UV_TORCH_BACKEND=xpu",
}


@dataclass(frozen=True)
class GraphicsChip:
    vendor: str
    name: str
    integrated: bool

    @property
    def label(self) -> str:
        return f"{self.name} ({'integrated' if self.integrated else 'graphics card'})"

    @property
    def reason(self) -> str:
        if self.integrated:
            return f"{self.name} is an integrated GPU: minibrain runs models on the CPU here"
        return f"{self.name} found, but PyTorch cannot use it: {FIXES[self.vendor]}"


def read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def lspci_name(slot: str) -> str | None:
    output = run_tool(["lspci", "-mm", "-s", slot])
    if not output:
        return None
    try:
        fields = shlex.split(output.splitlines()[0])
    except ValueError:
        return None
    if len(fields) < 4:
        return None
    found = BRACKETED.search(fields[3])
    return found.group(1) if found else fields[3]


def integrated(vendor: str, device: Path) -> bool:
    if vendor == "NVIDIA":
        return False
    if vendor == "Intel":
        return not INTEL_DISCRETE.match(read(device / "device"))
    vram = read(device / "mem_info_vram_total")
    return vram.isdigit() and int(vram) < AMD_INTEGRATED_VRAM


def graphics_chips(root: Path = PCI_DEVICES) -> list[GraphicsChip]:
    if not root.is_dir():
        return []
    chips: list[GraphicsChip] = []
    for device in sorted(root.iterdir()):
        if not read(device / "class").startswith(DISPLAY_CLASSES):
            continue
        vendor = VENDORS.get(read(device / "vendor").lower())
        if vendor is None:
            continue
        model = lspci_name(device.name)
        name = f"{vendor} {model}" if model else f"{vendor} GPU"
        chips.append(GraphicsChip(vendor, name, integrated(vendor, device)))
    return chips
