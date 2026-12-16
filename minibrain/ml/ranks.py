import os
import signal
import socket
import subprocess
import time
from collections.abc import Callable, Mapping
from types import FrameType
from typing import Protocol

from minibrain.ml.context import PAUSED_EXIT, RANK_ENV
from minibrain.supervise import python_module

LOCAL_RANK_ENV = "LOCAL_RANK"
WORLD_ENV = "WORLD_SIZE"
POLL_SECONDS = 0.5
STOP_SECONDS = 30.0
FORWARDED = (signal.SIGUSR1, signal.SIGTERM, signal.SIGINT)


class Child(Protocol):
    def poll(self) -> int | None: ...

    def send_signal(self, sig: int, /) -> None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


Start = Callable[[list[str], dict[str, str]], Child]


def world_size(environ: Mapping[str, str] = os.environ) -> int:
    found = environ.get(WORLD_ENV, "")
    return int(found) if found.isdigit() else 1


def rank(environ: Mapping[str, str] = os.environ) -> int:
    found = environ.get(RANK_ENV, "")
    return int(found) if found.isdigit() else 0


def in_ranks(environ: Mapping[str, str] = os.environ) -> bool:
    return world_size(environ) > 1


def leads(environ: Mapping[str, str] = os.environ) -> bool:
    return rank(environ) == 0


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def rank_env(index: int, count: int, port: int) -> dict[str, str]:
    return {
        RANK_ENV: str(index),
        LOCAL_RANK_ENV: str(index),
        WORLD_ENV: str(count),
        "LOCAL_WORLD_SIZE": str(count),
        "MASTER_ADDR": "127.0.0.1",
        "MASTER_PORT": str(port),
        "ACCELERATE_USE_FSDP": "true",
        "FSDP_CPU_RAM_EFFICIENT_LOADING": "true",
    }


def started(command: list[str], env: dict[str, str]) -> Child:
    return subprocess.Popen(command, env=env)


def outcome(codes: list[int]) -> int:
    failed = [code for code in codes if code not in (0, PAUSED_EXIT)]
    if failed:
        return failed[0]
    return PAUSED_EXIT if PAUSED_EXIT in codes else 0


def stop_all(children: list[Child], wait: float = STOP_SECONDS) -> None:
    for child in children:
        if child.poll() is None:
            child.terminate()
    deadline = time.monotonic() + wait
    for child in children:
        try:
            child.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


class Ranks:
    def __init__(self, module: str, arguments: list[str], count: int, start: Start = started) -> None:
        self.command = python_module(module, *arguments)
        self.count = count
        self.start = start
        self.children: list[Child] = []

    def forward(self, sent: int, _frame: FrameType | None) -> None:
        for child in self.children:
            if child.poll() is None:
                child.send_signal(sent)

    def run(self, environ: Mapping[str, str] = os.environ) -> int:
        port = free_port()
        for sent in FORWARDED:
            signal.signal(sent, self.forward)
        envs = [dict(environ) | rank_env(index, self.count, port) for index in range(self.count)]
        self.children = [self.start(self.command, env) for env in envs]
        try:
            return self.wait()
        finally:
            stop_all(self.children)

    def wait(self) -> int:
        while True:
            codes = [child.poll() for child in self.children]
            failed = [code for code in codes if code is not None and code not in (0, PAUSED_EXIT)]
            if failed:
                return failed[0]
            if all(code is not None for code in codes):
                return outcome([int(code) for code in codes if code is not None])
            time.sleep(POLL_SECONDS)


def exit_as(code: int) -> int:
    if code < 0:
        signal.signal(-code, signal.SIG_DFL)
        os.kill(os.getpid(), -code)
    return code
