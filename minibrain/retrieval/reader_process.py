import atexit
import contextlib
import json
import os
import resource
import select
import signal
import struct
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from typing import Any, BinaryIO

from minibrain.child_env import only_runtime
from minibrain.retrieval.chunks import Break, Readable
from minibrain.retrieval.extract import Unreadable, extracted
from minibrain.supervise import python_module

FILE_SECONDS = 120.0
MEMORY_BYTES = 2 * 1024**3
FRAME = struct.Struct(">Q")
CHUNK = 1 << 20
TOO_SLOW = f"Reading this file took longer than {FILE_SECONDS:g} seconds, so it was stopped; split it or save it again."
TOO_LARGE = "Reading this file used more memory than minibrain allows a document (2 GiB), so it was stopped; split it."
STOPPED = "The document reader stopped while reading this file; save it again or split it."
MEMORY_LIMITED = sys.platform.startswith("linux")
MEMORY_SIGNS = ("out of memory", "memory allocation failed", "cannot allocate memory")
NEAR_LIMIT = 0.9
READER_ENV = {"PYTHONUNBUFFERED": "1", "OMP_NUM_THREADS": "1"}
READ = "read"
TEMPLATE = "template"


class ReaderFailed(Exception):
    pass


def frame(payload: bytes) -> bytes:
    return FRAME.pack(len(payload)) + payload


def read_exact(stream: BinaryIO, size: int) -> bytes | None:
    found = bytearray()
    while len(found) < size:
        block = stream.read(size - len(found))
        if not block:
            return None
        found += block
    return bytes(found)


def readable_of(data: dict[str, Any]) -> Readable:
    breaks = tuple(Break(int(item["start"]), item.get("page")) for item in data.get("breaks") or [])
    return Readable(str(data["title"]), str(data["text"]), breaks, data.get("pages"))


class Reader:
    def __init__(self, seconds: float = FILE_SECONDS) -> None:
        self.seconds = seconds
        self.process: subprocess.Popen[bytes] | None = None
        self.lock = threading.Lock()

    def started(self) -> subprocess.Popen[bytes]:
        if self.process is None or self.process.poll() is not None:
            self.process = subprocess.Popen(
                python_module(__name__),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env=only_runtime(READER_ENV),
            )
        return self.process

    def stop(self) -> None:
        process, self.process = self.process, None
        if process is None:
            return
        if process.poll() is None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                with contextlib.suppress(OSError):
                    stream.close()

    def send(self, process: subprocess.Popen[bytes], deadline: float, payload: bytes) -> None:
        stream = process.stdin
        if stream is None:
            raise ReaderFailed(STOPPED)
        descriptor = stream.fileno()
        os.set_blocking(descriptor, False)
        left = memoryview(payload)
        while left:
            wait = deadline - time.monotonic()
            if wait <= 0:
                raise ReaderFailed(TOO_SLOW)
            _, ready, _ = select.select([], [descriptor], [], wait)
            if not ready:
                continue
            try:
                left = left[os.write(descriptor, left[:CHUNK]) :]
            except BlockingIOError:
                continue

    def receive(self, process: subprocess.Popen[bytes], deadline: float, size: int) -> bytes:
        stream = process.stdout
        if stream is None:
            raise ReaderFailed(STOPPED)
        found = bytearray()
        while len(found) < size:
            left = deadline - time.monotonic()
            if left <= 0:
                raise ReaderFailed(TOO_SLOW)
            ready, _, _ = select.select([stream], [], [], left)
            if not ready:
                continue
            block = os.read(stream.fileno(), min(CHUNK, size - len(found)))
            if not block:
                raise ReaderFailed(TOO_LARGE if MEMORY_LIMITED and process.wait() != 0 else STOPPED)
            found += block
        return bytes(found)

    def exchange(self, name: str, raw: bytes, task: str = READ) -> dict[str, Any]:
        process = self.started()
        deadline = time.monotonic() + self.seconds
        try:
            self.send(process, deadline, frame(json.dumps({"name": name, "task": task}).encode()) + frame(raw))
        except OSError as error:
            raise ReaderFailed(STOPPED) from error
        size = FRAME.unpack(self.receive(process, deadline, FRAME.size))[0]
        return json.loads(self.receive(process, deadline, size))

    def read(self, name: str, raw: bytes) -> Readable:
        with self.lock:
            try:
                answer = self.exchange(name, raw)
            except ReaderFailed:
                self.stop()
                raise
            except (ValueError, KeyError, TypeError, struct.error) as error:
                self.stop()
                raise ReaderFailed(STOPPED) from error
            if answer.get("restart"):
                self.stop()
            if "error" in answer:
                raise ReaderFailed(str(answer["error"]))
            try:
                return readable_of(answer["readable"])
            except (ValueError, KeyError, TypeError) as error:
                self.stop()
                raise ReaderFailed(STOPPED) from error

    def template_problem(self, template: str, tokens: dict[str, str], spec: dict[str, Any]) -> str | None:
        raw = json.dumps({"template": template, "tokens": tokens, "spec": spec}).encode()
        with self.lock:
            try:
                answer = self.exchange("chat template", raw, TEMPLATE)
            except ReaderFailed:
                self.stop()
                raise
            except (ValueError, KeyError, TypeError, struct.error) as error:
                self.stop()
                raise ReaderFailed(STOPPED) from error
            if answer.get("restart"):
                self.stop()
            if "error" in answer:
                raise ReaderFailed(str(answer["error"]))
            found = answer.get("problem")
            return str(found) if found is not None else None


READER = Reader()
atexit.register(READER.stop)


def shared_reader() -> Reader:
    return READER


def limit_memory() -> None:
    if MEMORY_LIMITED:
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))


def ran_out_of_memory(error: BaseException) -> bool:
    seen: set[int] = set()
    found: BaseException | None = error
    while found is not None and id(found) not in seen:
        seen.add(id(found))
        if isinstance(found, MemoryError) or any(sign in str(found).lower() for sign in MEMORY_SIGNS):
            return True
        found = found.__cause__ or found.__context__
    return False


def peak_bytes() -> int | None:
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("VmPeak:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def near_limit() -> bool:
    found = peak_bytes() if MEMORY_LIMITED else None
    return found is not None and found >= MEMORY_BYTES * NEAR_LIMIT


def answer_for(name: str, raw: bytes) -> dict[str, Any]:
    try:
        found = extracted(name, raw)
    except Unreadable as error:
        if near_limit() or ran_out_of_memory(error):
            return {"error": TOO_LARGE, "restart": True}
        return {"error": str(error)}
    except MemoryError:
        return {"error": TOO_LARGE, "restart": True}
    except RecursionError:
        return {"error": STOPPED, "restart": True}
    answer: dict[str, Any] = {"readable": asdict(found)}
    return answer | {"restart": True} if near_limit() else answer


def template_answer(raw: bytes) -> dict[str, Any]:
    from minibrain.models.template_parity import rendered_problem

    try:
        return {"problem": rendered_problem(json.loads(raw))}
    except MemoryError:
        return {"error": TOO_LARGE, "restart": True}
    except RecursionError:
        return {"error": STOPPED, "restart": True}


def serve(requests: BinaryIO, answers: BinaryIO) -> None:
    while (header := read_exact(requests, FRAME.size)) is not None:
        request = read_exact(requests, FRAME.unpack(header)[0])
        body_size = read_exact(requests, FRAME.size)
        if request is None or body_size is None:
            return
        raw = read_exact(requests, FRAME.unpack(body_size)[0])
        if raw is None:
            return
        asked = json.loads(request)
        answer = template_answer(raw) if asked.get("task") == TEMPLATE else answer_for(str(asked["name"]), raw)
        answers.write(frame(json.dumps(answer).encode()))
        answers.flush()
        if answer.get("restart"):
            return


def main() -> None:
    limit_memory()
    answers = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    serve(sys.stdin.buffer, answers)


if __name__ == "__main__":
    main()
