import subprocess
from collections.abc import Callable
from typing import Protocol

from minibrain.child_env import without_credentials
from minibrain.models.gpus import Grant
from minibrain.supervise import Run, Supervisor


class Running(Protocol):
    def shutdown(self) -> None: ...


class Runner(Protocol):
    def engine(
        self, name: str, command: list[str], env: dict[str, str], gpus: Grant | None, runs: Callable[[], Run]
    ) -> Running: ...

    def job(
        self, command: list[str], env: dict[str, str], gpus: Grant | None, stdin: bool
    ) -> subprocess.Popen[bytes]: ...


class Processes:
    def engine(
        self, name: str, command: list[str], env: dict[str, str], gpus: Grant | None, runs: Callable[[], Run]
    ) -> Running:
        supervisor = Supervisor(name, command, without_credentials(env), runs=runs)
        supervisor.start()
        return supervisor

    def job(self, command: list[str], env: dict[str, str], gpus: Grant | None, stdin: bool) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            command,
            stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=without_credentials(env),
        )
