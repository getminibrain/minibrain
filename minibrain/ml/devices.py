import os
import platform
from collections.abc import Mapping

import torch

from minibrain.ml.ranks import LOCAL_RANK_ENV
from minibrain.models.gpus import COUNT_ENV, granted_budget
from minibrain.models.hardware import cpu_has_bf16

TRAIN_DEVICE_ENV = "MINIBRAIN_TRAIN_DEVICE"


def kind_of(device: str) -> str:
    return device.split(":", 1)[0]


def xpu_available() -> bool:
    xpu = getattr(torch, "xpu", None)
    return bool(xpu is not None and xpu.is_available())


def pick_device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    if xpu_available():
        return "xpu"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def forced_training_device() -> str | None:
    return os.environ.get(TRAIN_DEVICE_ENV) or None


def training_device() -> str:
    return forced_training_device() or pick_device()


def half_dtype(device: str) -> torch.dtype | None:
    kind = kind_of(device)
    if kind == "cuda":
        return torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    if kind == "xpu":
        return torch.bfloat16 if torch.xpu.is_bf16_supported() else torch.float16
    return None


def weights_dtype(device: str) -> torch.dtype:
    return half_dtype(device) or torch.float32


def inference_dtype(device: str) -> torch.dtype:
    if kind_of(device) == "cpu" and cpu_has_bf16():
        return torch.bfloat16
    return weights_dtype(device)


def device_name(device: str) -> str:
    kind = kind_of(device)
    if kind == "cuda" and torch.cuda.is_available():
        return torch.cuda.get_device_name(torch.device(device))
    if kind == "xpu" and xpu_available():
        return torch.xpu.get_device_name(torch.device(device))
    if kind == "mps":
        return f"Apple GPU ({platform.machine()})"
    return platform.processor() or platform.machine() or "CPU"


def granted_count(environ: Mapping[str, str] = os.environ) -> int:
    found = environ.get(COUNT_ENV, "")
    return int(found) if found.isdigit() and int(found) > 1 else 1


def rank_device(environ: Mapping[str, str] = os.environ) -> int | None:
    found = environ.get(LOCAL_RANK_ENV, "")
    return int(found) if found.isdigit() else None


def spread_map(device: str, environ: Mapping[str, str] = os.environ) -> str:
    spread = kind_of(device) == "cuda" and granted_count(environ) > 1 and rank_device(environ) is None
    return "auto" if spread else device


def capped_devices(environ: Mapping[str, str]) -> list[int]:
    own = rank_device(environ)
    return [own] if own is not None else list(range(granted_count(environ)))


def cap_to_grant(environ: Mapping[str, str] = os.environ) -> float | None:
    budget = granted_budget(environ)
    if budget is None or not torch.cuda.is_available():
        return None
    share = 1.0
    for index in capped_devices(environ):
        share = min(1.0, budget / torch.cuda.get_device_properties(index).total_memory)
        torch.cuda.set_per_process_memory_fraction(share, index)
    return share
