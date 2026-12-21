import os
from collections.abc import Mapping
from pathlib import Path

from minibrain.models.gpus import FRACTION_ENV, STATIC_ENV, granted_share, memory_flags
from minibrain.models.hardware import visible_list
from minibrain.models.machine_metrics import run_tool

FREE_QUERY = ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"]
MIB = 1024**2
WEIGHT_SUFFIXES = (".safetensors", ".bin", ".pt", ".gguf")


def weights_bytes(folder: Path) -> int:
    files = [path for path in folder.rglob("*") if path.is_file()] if folder.is_dir() else []
    weights = [path for path in files if path.suffix in WEIGHT_SUFFIXES]
    return sum(path.stat().st_size for path in weights or files)


def free_gpu_bytes(environ: Mapping[str, str] = os.environ) -> int | None:
    shown = visible_list(environ)
    if not shown:
        return None
    output = run_tool([*FREE_QUERY, "-i", shown[0]])
    try:
        return int(float((output or "").strip().splitlines()[0]) * MIB)
    except (ValueError, IndexError):
        return None


def static_flags(folder: Path, environ: Mapping[str, str] = os.environ) -> list[str]:
    share = granted_share(environ)
    if share is None:
        return memory_flags("--mem-fraction-static", STATIC_ENV, environ)
    return ["--mem-fraction-static", f"{share.static(weights_bytes(folder), free_gpu_bytes(environ)):.4f}"]


def utilization_flags(folder: Path, environ: Mapping[str, str] = os.environ) -> list[str]:
    share = granted_share(environ)
    if share is None:
        return memory_flags("--gpu-memory-utilization", FRACTION_ENV, environ)
    return ["--gpu-memory-utilization", f"{share.utilization(weights_bytes(folder)):.4f}"]
