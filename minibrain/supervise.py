import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Collection
from typing import Protocol

import psutil

RESTART_DELAYS = (1.0, 2.0, 5.0, 10.0, 30.0)
HEALTHY_SECONDS = 60.0
STOP_SECONDS = 30.0
JOIN_SECONDS = 10.0
REAP_SECONDS = 10.0
OWNER_ENV = "MINIBRAIN_ENGINE_OWNER"
SLOT_ENV = "MINIBRAIN_ENGINE_SLOT"


def signal_group(process: subprocess.Popen[bytes], sent: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, sent)


def descendants(process: subprocess.Popen[bytes]) -> list[psutil.Process]:
    try:
        return psutil.Process(process.pid).children(recursive=True)
    except psutil.Error:
        return []


def kill_tree(process: subprocess.Popen[bytes]) -> None:
    found = descendants(process)
    signal_group(process, signal.SIGKILL)
    for child in found:
        with contextlib.suppress(psutil.Error):
            child.kill()


def marks_of(process: psutil.Process) -> tuple[str, str] | None:
    try:
        found = process.environ()
    except (psutil.Error, OSError):
        return None
    owner = found.get(OWNER_ENV)
    return (owner, found.get(SLOT_ENV, "")) if owner is not None else None


def strays(owner: str, keep: Collection[str]) -> list[tuple[psutil.Process, str]]:
    mine = os.getpid()
    found: list[tuple[psutil.Process, str]] = []
    for process in psutil.process_iter():
        if process.pid == mine:
            continue
        marks = marks_of(process)
        if marks is not None and marks[0] == owner and marks[1] not in keep:
            found.append((process, marks[1]))
    return found


def end_all(found: list[psutil.Process], grace: float = REAP_SECONDS) -> None:
    for process in found:
        with contextlib.suppress(psutil.Error):
            process.terminate()
    _, alive = psutil.wait_procs(found, timeout=grace)
    for process in alive:
        with contextlib.suppress(psutil.Error):
            process.kill()
    psutil.wait_procs(alive, timeout=grace)


def reap(owner: str, keep: Collection[str], grace: float = REAP_SECONDS) -> dict[str, int]:
    found = strays(owner, keep)
    counts: dict[str, int] = {}
    for _, slot in found:
        counts[slot] = counts.get(slot, 0) + 1
    end_all([process for process, _ in found], grace)
    return counts


def tell(text: str) -> None:
    print(f"minibrain: {text}", file=sys.stderr, flush=True)


def python_module(module: str, *arguments: str) -> list[str]:
    return [sys.executable, "-P", "-m", module, *arguments]


class Run(Protocol):
    arguments: list[str]

    def attach(self, process: subprocess.Popen[bytes]) -> None: ...

    def ended(self, code: int, stopping: bool) -> None: ...


class Supervisor:
    def __init__(
        self,
        name: str,
        command: list[str],
        env: dict[str, str],
        runs: Callable[[], Run] | None = None,
        prepare: Callable[[], None] | None = None,
    ) -> None:
        self.name = name
        self.command = command
        self.env = env
        self.runs = runs
        self.prepare = prepare
        self.stop = threading.Event()
        self.process: subprocess.Popen[bytes] | None = None
        self.restarts = 0
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.loop, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def spawn(self, run: Run | None) -> subprocess.Popen[bytes]:
        if run is None:
            return subprocess.Popen(self.command, env=self.env, start_new_session=True)
        return subprocess.Popen(
            [*self.command, *run.arguments],
            env=self.env,
            start_new_session=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

    def run_once(self) -> int | None:
        if self.prepare is not None:
            self.prepare()
        run = self.runs() if self.runs is not None else None
        with self.lock:
            if self.stop.is_set():
                return None
            process = self.process = self.spawn(run)
        if run is not None:
            run.attach(process)
        code = process.wait()
        if run is not None:
            run.ended(code, self.stop.is_set())
        return code

    def loop(self) -> None:
        failures = 0
        while not self.stop.is_set():
            started = time.monotonic()
            try:
                outcome = f"exited with {self.run_once()}"
            except Exception as error:
                outcome = f"could not start: {error}"
            if self.stop.is_set():
                return
            self.restarts += 1
            failures = 0 if time.monotonic() - started > HEALTHY_SECONDS else failures + 1
            delay = RESTART_DELAYS[min(failures, len(RESTART_DELAYS) - 1)]
            tell(f"{self.name} {outcome}; restarting in {delay:.0f}s")
            self.stop.wait(delay)

    def shutdown(self) -> None:
        self.stop.set()
        with self.lock:
            process = self.process
        if process is not None and process.poll() is None:
            tree = descendants(process)
            signal_group(process, signal.SIGTERM)
            try:
                process.wait(timeout=STOP_SECONDS)
            except subprocess.TimeoutExpired:
                kill_tree(process)
                process.wait()
            end_all([child for child in tree if child.is_running()])
        if self.thread.is_alive() and self.thread is not threading.current_thread():
            self.thread.join(JOIN_SECONDS)
