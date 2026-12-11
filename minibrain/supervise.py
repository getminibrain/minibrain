import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Protocol

RESTART_DELAYS = (1.0, 2.0, 5.0, 10.0, 30.0)
HEALTHY_SECONDS = 60.0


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

    def loop(self) -> None:
        failures = 0
        while not self.stop.is_set():
            started = time.monotonic()
            if self.prepare is not None:
                self.prepare()
            run = self.runs() if self.runs is not None else None
            self.process = self.spawn(run)
            if run is not None:
                run.attach(self.process)
            code = self.process.wait()
            if run is not None:
                run.ended(code, self.stop.is_set())
            if self.stop.is_set():
                return
            self.restarts += 1
            failures = 0 if time.monotonic() - started > HEALTHY_SECONDS else failures + 1
            delay = RESTART_DELAYS[min(failures, len(RESTART_DELAYS) - 1)]
            print(f"minibrain: {self.name} exited with {code}; restarting in {delay:.0f}s", file=sys.stderr, flush=True)
            self.stop.wait(delay)

    def shutdown(self) -> None:
        self.stop.set()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.process.kill()
