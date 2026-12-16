import threading
import time
from collections.abc import Callable, Sequence
from typing import Any

STOPPING = threading.Event()
SHUTDOWN_SECONDS = 10.0

Loop = tuple[Callable[..., Any], tuple[Any, ...]]


def started(loops: Sequence[Loop]) -> list[threading.Thread]:
    threads = [threading.Thread(target=target, args=args, daemon=True) for target, args in loops]
    for thread in threads:
        thread.start()
    return threads


def joined(threads: Sequence[threading.Thread], seconds: float = SHUTDOWN_SECONDS) -> None:
    deadline = time.monotonic() + seconds
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
