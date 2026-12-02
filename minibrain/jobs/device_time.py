from collections.abc import Iterable
from datetime import datetime
from typing import Any

SECONDS_PER_HOUR = 3600.0
CPU = "cpu"
GPU = "gpu"


def device_kind(device: str) -> str:
    return CPU if device.split(":", 1)[0] == CPU else GPU


def device_hours(seconds: float, devices: int) -> float:
    return round(seconds * devices / SECONDS_PER_HOUR, 4)


def device_time(summary: dict[str, Any], seconds: float) -> dict[str, Any]:
    device = str(summary.get("device") or CPU)
    devices = max(1, int(summary.get("devices") or 1))
    return {
        "kind": device_kind(device),
        "devices": devices,
        "seconds": round(seconds, 1),
        "hours": device_hours(seconds, devices),
    }


def span_seconds(started: datetime, finished: datetime) -> float:
    return max(0.0, (finished - started).total_seconds())


def closed_seconds(spans: Iterable[tuple[datetime, datetime | None]]) -> float:
    return sum(span_seconds(started, finished) for started, finished in spans if finished is not None)


def with_earlier(recorded: dict[str, Any] | None, earlier: float) -> dict[str, Any] | None:
    if not recorded or earlier <= 0:
        return recorded
    seconds = float(recorded.get("seconds") or 0.0) + earlier
    devices = max(1, int(recorded.get("devices") or 1))
    return recorded | {"seconds": round(seconds, 1), "hours": device_hours(seconds, devices)}
