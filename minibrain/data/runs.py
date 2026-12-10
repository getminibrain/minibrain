import os
import shutil
import tempfile
import threading
import time
from collections.abc import Hashable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import duckdb
import psutil

from minibrain.data.extensions import home

RunKey = tuple[str, str]

PREVIEW_OUT_OF_MEMORY = (
    "this preview needs more memory than previews are allowed; press Run on a smaller query, or save the dataset to "
    "check the full data"
)

PREVIEW_MEMORY_SHARE = 0.25
PREVIEW_THREAD_SHARE = 0.5
PREVIEW_SLOTS = 2
RUNS_PER_PAGE = 3
PREVIEW_RUNS = PREVIEW_SLOTS * RUNS_PER_PAGE
MIN_RUN_MEMORY_MIB = 256
PREVIEW_SPILL_SHARE = 1.0
PREVIEW_WAIT_SECONDS = 5.0
MIB = 1024 * 1024
GIB = 1024 * MIB
SAVE_SLOTS = 2
SAVE_MEMORY_SHARE = 0.25
SAVE_MIN_MEMORY = GIB
SAVE_MIN_THREADS = 2
SAVE_SPILL_SHARE = 0.25
SAVE_MOST_SPILL = 20 * GIB
SAVE_WAIT_SECONDS = 60.0


class QueryCancelled(Exception):
    def __init__(self) -> None:
        super().__init__("a newer run replaced this query, or it was cancelled")


class PreviewsBusy(Exception):
    def __init__(self) -> None:
        super().__init__("Previews are busy. Press Run to try again.")


class SavesBusy(Exception):
    def __init__(self) -> None:
        super().__init__(
            f"{SAVE_SLOTS} dataset versions are being saved and this one waited {SAVE_WAIT_SECONDS:g} seconds for "
            "its turn; try again in a minute"
        )


@dataclass(eq=False)
class Run:
    key: RunKey
    cancelled: bool = False
    connections: set[duckdb.DuckDBPyConnection] = field(default_factory=set)


@dataclass(frozen=True)
class PreviewCaps:
    memory_mib: int
    threads: int
    spill_mib: int

    @property
    def memory(self) -> str:
        return f"{self.memory_mib}MiB"

    @property
    def spill(self) -> str:
        return f"{self.spill_mib}MiB"


LOCK = threading.Lock()
FREED = threading.Condition(LOCK)
RUNS: dict[RunKey, Run] = {}
SLOTS: dict[Hashable, int] = {}
CURRENT: ContextVar[Run | None] = ContextVar("query_run", default=None)
PREVIEWING: ContextVar[bool] = ContextVar("previewing", default=False)
SAVING: ContextVar[bool] = ContextVar("saving", default=False)
SAVE_SEATS = threading.BoundedSemaphore(SAVE_SLOTS)


def caps_for(memory_bytes: int, cores: int) -> PreviewCaps:
    memory = max(int(memory_bytes * PREVIEW_MEMORY_SHARE) // PREVIEW_RUNS // MIB, MIN_RUN_MEMORY_MIB)
    spill = max(int(memory_bytes * PREVIEW_SPILL_SHARE) // PREVIEW_RUNS // MIB, memory)
    threads = max(int(cores * PREVIEW_THREAD_SHARE) // PREVIEW_SLOTS, 1)
    return PreviewCaps(memory_mib=memory, threads=threads, spill_mib=spill)


@lru_cache(maxsize=1)
def preview_caps() -> PreviewCaps:
    return caps_for(psutil.virtual_memory().total, os.cpu_count() or 1)


def save_caps_for(memory_bytes: int, cores: int, free_disk: int) -> PreviewCaps:
    memory = max(int(memory_bytes * SAVE_MEMORY_SHARE), SAVE_MIN_MEMORY) // MIB
    spill = min(int(free_disk * SAVE_SPILL_SHARE), SAVE_MOST_SPILL) // MIB
    return PreviewCaps(memory_mib=memory, threads=max(cores // 2, SAVE_MIN_THREADS), spill_mib=max(spill, 1))


def save_caps() -> PreviewCaps:
    root = spill_root(preview=False)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return save_caps_for(psutil.virtual_memory().total, os.cpu_count() or 1, shutil.disk_usage(root).free)


def caps() -> PreviewCaps:
    return preview_caps() if PREVIEWING.get() else save_caps()


def previewing() -> bool:
    return PREVIEWING.get()


@contextmanager
def saving() -> Iterator[None]:
    if SAVING.get():
        yield
        return
    if not SAVE_SEATS.acquire(timeout=SAVE_WAIT_SECONDS):
        raise SavesBusy
    token = SAVING.set(True)
    try:
        yield
    finally:
        SAVING.reset(token)
        SAVE_SEATS.release()


@contextmanager
def preview_capped() -> Iterator[None]:
    if PREVIEWING.get():
        yield
        return
    with running("", None):
        yield


def out_of_room(text: str) -> str:
    found = caps()
    if PREVIEWING.get():
        return PREVIEW_OUT_OF_MEMORY
    if "max_temp_directory_size" in text:
        return (
            f"this query needs more than the {found.spill} of temporary disk a dataset save may use (a quarter of "
            f"the free disk, at most {SAVE_MOST_SPILL // GIB} GiB); filter or sample the query"
        )
    return (
        f"this query needs more than the {found.memory} of memory a dataset save may use (a quarter of the "
        "server's memory, at least 1 GiB); filter or sample the query"
    )


def spill_root(preview: bool = True) -> Path:
    return home() / "tmp" / ("previews" if preview else "queries")


def clear_spills() -> None:
    for root in (spill_root(), spill_root(preview=False)):
        if not root.is_dir():
            continue
        for found in root.iterdir():
            owner = found.name.split("-", 1)[0]
            if not (owner.isdigit() and psutil.pid_exists(int(owner))):
                shutil.rmtree(found, ignore_errors=True)


@contextmanager
def spill_space() -> Iterator[Path | None]:
    root = spill_root(PREVIEWING.get())
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    space = Path(tempfile.mkdtemp(prefix=f"{os.getpid()}-", dir=root))
    try:
        yield space
    finally:
        shutil.rmtree(space, ignore_errors=True)


def spill_into(connection: duckdb.DuckDBPyConnection, spill: Path) -> None:
    directory = str(spill).replace("'", "''")
    connection.execute(f"SET temp_directory = '{directory}'")


def cap(connection: duckdb.DuckDBPyConnection, spill: Path | None) -> None:
    found = caps()
    connection.execute(f"SET memory_limit = '{found.memory}'")
    connection.execute(f"SET threads = {found.threads}")
    if spill is None:
        connection.execute("SET temp_directory = ''")
        return
    spill_into(connection, spill)
    connection.execute(f"SET max_temp_directory_size = '{found.spill}'")


def stop(run: Run) -> None:
    with FREED:
        run.cancelled = True
        for connection in run.connections:
            connection.interrupt()
        FREED.notify_all()


def group_of(name: str) -> str:
    return name.rsplit(".", 1)[0]


def slot_of(owner: str, name: str | None) -> Hashable:
    return (owner, group_of(name)) if name is not None else object()


def free_slot(slot: Hashable) -> bool:
    if slot in SLOTS:
        return SLOTS[slot] < RUNS_PER_PAGE
    return len(SLOTS) < PREVIEW_SLOTS


@contextmanager
def held(slot: Hashable) -> Iterator[None]:
    deadline = time.monotonic() + PREVIEW_WAIT_SECONDS
    with FREED:
        while not free_slot(slot):
            if cancelled():
                raise QueryCancelled
            left = deadline - time.monotonic()
            if left <= 0:
                raise PreviewsBusy
            FREED.wait(left)
        SLOTS[slot] = SLOTS.get(slot, 0) + 1
    try:
        yield
    finally:
        with FREED:
            SLOTS[slot] -= 1
            if not SLOTS[slot]:
                del SLOTS[slot]
            FREED.notify_all()


@contextmanager
def registered(owner: str, name: str | None) -> Iterator[None]:
    if name is None:
        yield
        return
    run = Run((owner, name))
    with LOCK:
        previous = RUNS.get(run.key)
        RUNS[run.key] = run
    if previous is not None:
        stop(previous)
    token = CURRENT.set(run)
    try:
        yield
    finally:
        CURRENT.reset(token)
        with LOCK:
            if RUNS.get(run.key) is run:
                del RUNS[run.key]


@contextmanager
def running(owner: str, name: str | None) -> Iterator[None]:
    token = PREVIEWING.set(True)
    try:
        with registered(owner, name), held(slot_of(owner, name)):
            yield
    finally:
        PREVIEWING.reset(token)


def cancel(owner: str, name: str) -> bool:
    with LOCK:
        found = RUNS.get((owner, name))
    if found is not None:
        stop(found)
    return found is not None


def cancelled() -> bool:
    run = CURRENT.get()
    return run is not None and run.cancelled


@contextmanager
def watched(connection: duckdb.DuckDBPyConnection) -> Iterator[None]:
    run = CURRENT.get()
    if run is None:
        yield
        return
    with LOCK:
        if run.cancelled:
            raise QueryCancelled
        run.connections.add(connection)
    try:
        yield
    finally:
        with LOCK:
            run.connections.discard(connection)
