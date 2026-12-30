import tempfile
from pathlib import Path
from typing import IO

from minibrain.ml.context import JOB_PROCESS, emit
from minibrain.ml.devices import kind_of
from minibrain.ml.planner import VOCABULARY_TILE

TURN_FILE = "minibrain-metal-gpu.lock"
HELD: list[IO[str]] = []


def turn_path() -> Path:
    return Path(tempfile.gettempdir()) / TURN_FILE


def narrow_vocabulary_tiles(device: str) -> None:
    if kind_of(device) != "mps":
        return
    from trl.trainer import utils

    utils._CHUNKED_LOGPROB_CHUNK_SIZE = VOCABULARY_TILE


def take_metal_turn(device: str, path: Path | None = None) -> bool:
    if kind_of(device) != "mps" or HELD or not JOB_PROCESS.is_set():
        return False
    import fcntl

    handle = (path or turn_path()).open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        emit("job.gpu_wait", "Waiting for another job to finish on the Metal GPU", device=device)
        fcntl.flock(handle, fcntl.LOCK_EX)
        emit("job.gpu_turn", "The Metal GPU is free; starting", device=device)
    HELD.append(handle)
    return True
