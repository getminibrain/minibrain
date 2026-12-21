import contextlib
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from minibrain.jobs.output import guess_level
from minibrain.models.health import CANT_RUN, NO_MEMORY
from minibrain.supervise import kill_tree

LOG_FOLDER = "engine-logs"
LOG_LIMIT = 1024 * 1024
TAIL_LINES = 50
TAIL_BYTES = 64 * 1024
KEEP_LOGS_SECONDS = 7 * 24 * 3600.0
DRAIN_SECONDS = 5.0
DETAIL_LIMIT = 300
UNKNOWN_ENGINE = "unknown"
BEAT_SECONDS = 5.0
SILENT_SECONDS = 120.0

CRASHED = "crashed"
KILLED = "killed"
FETCH_FAILED = "fetch_failed"
DISK_FULL = "disk_full"
WEIGHTS_MISSING = "weights_missing"
PORT_IN_USE = "port_in_use"
START_TIMEOUT = "start_timeout"
UNRESPONSIVE = "unresponsive"
REASONS = (
    NO_MEMORY,
    WEIGHTS_MISSING,
    FETCH_FAILED,
    DISK_FULL,
    PORT_IN_USE,
    CANT_RUN,
    START_TIMEOUT,
    UNRESPONSIVE,
    KILLED,
    CRASHED,
)

STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z)\t")
CAUSES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (PORT_IN_USE, re.compile(r"address already in use|\[Errno (?:48|98)\]", re.IGNORECASE)),
    (DISK_FULL, re.compile(r"No space left on device|\[Errno 28\]", re.IGNORECASE)),
    (
        NO_MEMORY,
        re.compile(
            r"out of memory|OutOfMemoryError|\bMemoryError\b|Cannot allocate memory|bad_alloc|Insufficient Memory|"
            r"(?:no|not enough) (?:available |GPU )?memory|KV cache is needed|less than desired GPU memory",
            re.IGNORECASE,
        ),
    ),
    (
        WEIGHTS_MISSING,
        re.compile(
            r"does not appear to have a file named|is not a local folder|no file named|SafetensorError|"
            r"Error while deserializing header|FileNotFoundError|No such file or directory",
            re.IGNORECASE,
        ),
    ),
    (CANT_RUN, re.compile(r"ModuleNotFoundError|No module named|ImportError")),
)

log = logging.getLogger("minibrain.engines")


def log_path(folder: Path, identity: str) -> Path:
    return folder / f"{identity}.log"


def beat_path(folder: Path, identity: str) -> Path:
    return folder / f"{identity}.alive"


def beat_forever(path: Path, stop: threading.Event, every: float = BEAT_SECONDS) -> None:
    while True:
        with contextlib.suppress(OSError):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        if stop.wait(every):
            return


def beat_of(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


class Pulse:
    def __init__(self, path: Path, silence: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.path = path
        self.silence = silence
        self.clock = clock
        self.beat = beat_of(path)
        self.since = clock()

    def silent(self) -> bool:
        beat, moment = beat_of(self.path), self.clock()
        if beat != self.beat:
            self.beat, self.since = beat, moment
        return moment - self.since > self.silence


def older(path: Path) -> Path:
    return path.with_name(f"{path.name}.1")


def stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def unstamped(line: str) -> tuple[datetime | None, str]:
    found = STAMP.match(line)
    if found is None:
        return None, line
    return datetime.fromisoformat(found.group(1).replace("Z", "+00:00")), line[found.end() :]


class OutputLog:
    def __init__(self, path: Path, limit: int = LOG_LIMIT) -> None:
        self.path = path
        self.limit = limit
        path.parent.mkdir(parents=True, exist_ok=True)
        self.size = path.stat().st_size if path.exists() else 0

    def write(self, line: str) -> None:
        data = f"{stamp(datetime.now(UTC))}\t{line}\n".encode()
        if self.size and self.size + len(data) > self.limit:
            os.replace(self.path, older(self.path))
            self.size = 0
        with self.path.open("ab") as file:
            file.write(data)
        self.size += len(data)


class Capture:
    def __init__(
        self, stream: IO[bytes], output: OutputLog | None, echo: IO[bytes] | None, keep: int = TAIL_LINES
    ) -> None:
        self.stream = stream
        self.output = output
        self.echo = echo
        self.tail: deque[str] = deque(maxlen=keep)
        self.thread = threading.Thread(target=self.pump, daemon=True)
        self.thread.start()

    def pump(self) -> None:
        for raw in iter(self.stream.readline, b""):
            line = raw.decode(errors="replace").rstrip("\r\n")
            self.tail.append(line)
            if self.echo is not None:
                with contextlib.suppress(OSError, ValueError):
                    self.echo.write(raw)
                    self.echo.flush()
            if self.output is not None:
                try:
                    self.output.write(line)
                except OSError:
                    log.warning("could not write the engine log %s; keeping only its last lines", self.output.path)
                    self.output = None

    def lines(self) -> list[str]:
        self.thread.join(DRAIN_SECONDS)
        return list(self.tail)


def read_log(path: Path, limit: int = LOG_LIMIT) -> str | None:
    parts = [part.read_bytes() for part in (older(path), path) if part.is_file()]
    if not parts:
        return None
    data = b"".join(parts)
    if len(data) <= limit:
        return data.decode(errors="replace")
    cut = data[-limit:]
    return cut[cut.find(b"\n") + 1 :].decode(errors="replace")


def read_tail(path: Path, count: int = TAIL_LINES) -> list[str]:
    text = read_log(path, TAIL_BYTES) or ""
    return [unstamped(line)[1] for line in text.splitlines()[-count:]]


def log_size(path: Path) -> int:
    return sum(part.stat().st_size for part in (older(path), path) if part.is_file())


def prune_logs(folder: Path, keep: float = KEEP_LOGS_SECONDS) -> None:
    if not folder.is_dir():
        return
    cutoff = time.time() - keep
    for entry in folder.iterdir():
        with contextlib.suppress(OSError):
            if entry.is_file() and entry.stat().st_mtime < cutoff:
                entry.unlink()


def cause_line(lines: Iterable[str]) -> tuple[str, str] | None:
    for line in reversed(list(lines)):
        error = guess_level(line.strip()) == "error"
        for reason, pattern in CAUSES:
            if (error or reason == NO_MEMORY) and pattern.search(line):
                return reason, line.strip()[:DETAIL_LIMIT].rstrip(".")
    return None


def cause_in(lines: Iterable[str]) -> str | None:
    found = cause_line(lines)
    return found[0] if found is not None else None


def last_error(lines: Iterable[str]) -> str | None:
    for line in reversed(list(lines)):
        text = line.strip()
        if text and not line[:1].isspace() and guess_level(text) == "error":
            return text[:DETAIL_LIMIT].rstrip(".")
    return None


def exit_text(code: int) -> str:
    if code < 0:
        try:
            return f"was stopped by {signal.Signals(-code).name}"
        except ValueError:
            return f"was stopped by signal {-code}"
    return f"exited with code {code}"


def killed(code: int) -> bool:
    return code in (-signal.SIGKILL, 128 + signal.SIGKILL)


def deliberate(code: int) -> bool:
    stops = (signal.SIGTERM, signal.SIGINT)
    return code == 0 or any(code in (-stop, 128 + stop) for stop in stops)


@dataclass(frozen=True)
class Failure:
    reason: str
    error: str


@dataclass(frozen=True)
class FailureReport:
    id: str
    base_model: str
    pool: str
    host: str
    url: str
    reason: str
    error: str
    exit_code: int | None = None
    tail: list[str] = field(default_factory=list)
    log: str | None = None
    engine: str = UNKNOWN_ENGINE


def place_of(pool: str, host: str) -> str:
    return f"pool {pool} ({host})"


def silent_failure(seconds: float, key: str, where: str) -> Failure:
    message = f"The engine for {key} in {where} did not respond for {seconds:.0f} s, so minibrain stopped it."
    return Failure(UNRESPONSIVE, message)


def exit_failure(code: int, tail: list[str], key: str, where: str) -> Failure:
    reason = cause_in(tail) or (KILLED if killed(code) else CRASHED)
    detail = last_error(tail)
    if reason == KILLED and detail is None:
        detail = "the system ends a process this way most often when the machine runs out of memory"
    message = f"The engine for {key} in {where} {exit_text(code)}"
    return Failure(reason, f"{message}: {detail}." if detail else f"{message}.")


@dataclass(frozen=True)
class Ended:
    identity: str
    code: int
    tail: list[str]
    log: str | None
    silent_for: float | None = None


Report = Callable[[Ended], None]


class EngineRun:
    def __init__(
        self,
        folder: Path,
        report: Report,
        echo: IO[bytes] | None = None,
        silence: float = SILENT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.identity = uuid.uuid4().hex
        self.path = log_path(folder, self.identity)
        self.alive = beat_path(folder, self.identity)
        self.report = report
        self.echo = echo if echo is not None else getattr(sys.stderr, "buffer", None)
        self.silence = silence
        self.clock = clock
        self.silent = False
        self.arguments = ["--identity", self.identity, "--log", str(self.path), "--alive", str(self.alive)]
        self.capture: Capture | None = None

    def attach(self, process: subprocess.Popen[bytes]) -> None:
        if process.stdout is None:
            return
        try:
            output: OutputLog | None = OutputLog(self.path)
        except OSError:
            log.warning("could not open the engine log %s; keeping only its last lines", self.path)
            output = None
        self.capture = Capture(process.stdout, output, self.echo)
        threading.Thread(target=self.watch, args=(process,), daemon=True).start()

    def watch(self, process: subprocess.Popen[bytes]) -> None:
        pulse = Pulse(self.alive, self.silence, self.clock)
        while process.poll() is None:
            if pulse.silent():
                log.error("the engine %s did not respond for %.0f s; stopping it", self.identity, self.silence)
                self.silent = True
                kill_tree(process)
                return
            time.sleep(min(BEAT_SECONDS, self.silence / 4))

    def ended(self, code: int, stopping: bool) -> None:
        tail = self.capture.lines() if self.capture is not None else []
        with contextlib.suppress(OSError):
            self.alive.unlink(missing_ok=True)
        if stopping or (deliberate(code) and not self.silent):
            return
        silent_for = self.silence if self.silent else None
        try:
            self.report(Ended(self.identity, code, tail, read_log(self.path), silent_for))
        except Exception:
            log.exception("could not report why the engine %s stopped", self.identity)


def engine_runs(
    folder: Path, report: Report, silence: float = SILENT_SECONDS, clock: Callable[[], float] = time.monotonic
) -> Callable[[], EngineRun]:
    def begin() -> EngineRun:
        prune_logs(folder)
        return EngineRun(folder, report, silence=silence, clock=clock)

    return begin


Reporter = Callable[[FailureReport], None]


def exits_of(key: str, pool: str, host: str, url: str, reporter: Reporter) -> Report:
    def report(ended: Ended) -> None:
        where = place_of(pool, host)
        failure = (
            exit_failure(ended.code, ended.tail, key, where)
            if ended.silent_for is None
            else silent_failure(ended.silent_for, key, where)
        )
        reporter(
            FailureReport(
                ended.identity, key, pool, host, url, failure.reason, failure.error, ended.code, ended.tail, ended.log
            )
        )

    return report
