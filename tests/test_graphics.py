from pathlib import Path

import pytest

from minibrain.models import graphics
from minibrain.models.graphics import GraphicsChip, graphics_chips

LSPCI = {
    "0000:01:00.0": '01:00.0 "VGA compatible controller" "NVIDIA Corporation" "AD102 [GeForce RTX 4090]" -ra1 "" ""\n',
    "0000:c5:00.0": 'c5:00.0 "Display controller" "Advanced Micro Devices, Inc. [AMD/ATI]" "Phoenix1" -rc4 "" ""\n',
}


def pci(root: Path, slot: str, vendor: str, kind: str = "0x030000", **files: str) -> None:
    device = root / slot
    device.mkdir(parents=True)
    (device / "class").write_text(f"{kind}\n")
    (device / "vendor").write_text(f"{vendor}\n")
    for name, text in files.items():
        (device / name).write_text(f"{text}\n")


@pytest.fixture
def lspci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graphics, "run_tool", lambda command: LSPCI.get(command[-1]))


def test_an_nvidia_card_and_an_amd_integrated_gpu_are_named_from_lspci(tmp_path: Path, lspci: None) -> None:
    pci(tmp_path, "0000:01:00.0", "0x10de")
    pci(tmp_path, "0000:c5:00.0", "0x1002", "0x038000", mem_info_vram_total=str(512 * 1024**2))
    assert graphics_chips(tmp_path) == [
        GraphicsChip("NVIDIA", "NVIDIA GeForce RTX 4090", False),
        GraphicsChip("AMD", "AMD Phoenix1", True),
    ]


def test_other_devices_and_vendors_are_skipped_and_a_missing_name_falls_back_to_the_vendor(
    tmp_path: Path, lspci: None
) -> None:
    pci(tmp_path, "0000:00:1f.0", "0x8086", "0x060100")
    pci(tmp_path, "0000:00:08.0", "0x1414")
    pci(tmp_path, "0000:03:00.0", "0x1002", mem_info_vram_total=str(24 * 1024**3))
    pci(tmp_path, "0000:00:02.0", "0x8086", device="0x9a49")
    assert graphics_chips(tmp_path) == [
        GraphicsChip("Intel", "Intel GPU", True),
        GraphicsChip("AMD", "AMD GPU", False),
    ]


def test_a_machine_without_pci_devices_reports_none(tmp_path: Path) -> None:
    assert graphics_chips(tmp_path / "missing") == []


def test_each_chip_says_why_it_is_not_used() -> None:
    assert GraphicsChip("AMD", "AMD Phoenix1", True).reason == (
        "AMD Phoenix1 is an integrated GPU: minibrain runs models on the CPU here"
    )
    assert GraphicsChip("AMD", "AMD Radeon RX 7900 XTX", False).reason.endswith(
        "install ROCm, then run the installer again"
    )
    assert GraphicsChip("Intel", "Intel Arc A770", False).reason.endswith("UV_TORCH_BACKEND=xpu")
