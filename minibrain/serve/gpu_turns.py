import contextlib
import fcntl
import os
import sys
import tempfile
import threading
from collections.abc import Iterator, Sequence
from pathlib import Path

from minibrain.serve.backend import EngineStoppingError

TURN_POLL_SECONDS = 0.5


def turns_folder() -> Path:
    return Path(tempfile.gettempdir()) / f"minibrain-gpu-turns-{os.getuid()}"


def turn_file(folder: Path, device: str) -> Path:
    safe = "".join(char if char.isalnum() or char in "-_" else "_" for char in device)
    return folder / f"gpu-{safe}.lock"


def devices_text(devices: Sequence[str]) -> str:
    return f"GPU {devices[0]}" if len(devices) == 1 else f"GPUs {', '.join(devices)}"


class GpuTurns:
    def __init__(self, folder: Path | None = None, poll: float = TURN_POLL_SECONDS) -> None:
        self.folder = folder or turns_folder()
        self.poll = poll

    @contextlib.contextmanager
    def taken(self, devices: Sequence[str], stop: threading.Event, who: str) -> Iterator[None]:
        held: list[int] = []
        try:
            for device in sorted(set(devices)):
                held.append(self.take(device, stop, who))
            yield
        finally:
            for handle in reversed(held):
                with contextlib.suppress(OSError):
                    fcntl.flock(handle, fcntl.LOCK_UN)
                os.close(handle)

    def take(self, device: str, stop: threading.Event, who: str) -> int:
        self.folder.mkdir(parents=True, exist_ok=True)
        handle = os.open(turn_file(self.folder, device), os.O_RDONLY | os.O_CREAT, 0o600)
        told = False
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return handle
            except BlockingIOError:
                if not told:
                    note(f"{who} waits for another engine on {devices_text([device])} to finish starting")
                    told = True
                if stop.wait(self.poll):
                    os.close(handle)
                    raise EngineStoppingError(f"{who} stopped while it waited for {devices_text([device])}") from None


def note(text: str) -> None:
    print(f"minibrain: {text}", file=sys.stderr, flush=True)
