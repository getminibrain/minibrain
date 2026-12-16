import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Protocol

import psutil

RESTART_DELAYS = (1.0, 2.0, 5.0, 10.0, 30.0)
HEALTHY_SECONDS = 60.0
STOP_SECONDS = 30.0
JOIN_SECONDS = 10.0


def signal_group(process: subprocess.Popen[bytes], sent: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, sent)


def kill_tree(process: subprocess.Popen[bytes]) -> None:
    try:
        found = psutil.Process(process.pid).children(recursive=True)
    except psutil.Error:
        found = []
    signal_group(process, signal.SIGKILL)
    for child in found:
        with contextlib.suppress(psutil.Error):
            child.kill()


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
            print(f"minibrain: {self.name} {outcome}; restarting in {delay:.0f}s", file=sys.stderr, flush=True)
            self.stop.wait(delay)

    def shutdown(self) -> None:
        self.stop.set()
        with self.lock:
            process = self.process
        if process is not None and process.poll() is None:
            signal_group(process, signal.SIGTERM)
            try:
                process.wait(timeout=STOP_SECONDS)
            except subprocess.TimeoutExpired:
                kill_tree(process)
                process.wait()
        if self.thread.is_alive() and self.thread is not threading.current_thread():
            self.thread.join(JOIN_SECONDS)
