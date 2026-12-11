import io
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, BinaryIO, cast

from minibrain.data.duckfs import PositionPerThread

ROWS = 300_000
COUNTS = 30
PAUSE = 0.001
DATA = bytes(range(256)) * 64
OFFSETS = (16, 4096, 9000, 15000)
HOME_VARIABLE = "CONCURRENT_READS_HOME"


class UnsafeFile(io.RawIOBase):
    def __init__(self, data: bytes, pause: float) -> None:
        super().__init__()
        self.data = data
        self.pause = pause
        self.at = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.at

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        self.at = {io.SEEK_SET: 0, io.SEEK_CUR: self.at, io.SEEK_END: len(self.data)}[whence] + offset
        return self.at

    def read(self, size: int | None = -1, /) -> bytes:
        time.sleep(self.pause)
        end = len(self.data) if size is None or size < 0 else self.at + size
        found = self.data[self.at : end]
        self.at += len(found)
        return found


def misreads(handle: Any) -> int:
    wrong = [0]

    def reader(offset: int) -> None:
        for _ in range(10):
            handle.seek(offset)
            if handle.read(8) != DATA[offset : offset + 8]:
                wrong[0] += 1

    threads = [threading.Thread(target=reader, args=(offset,)) for offset in OFFSETS]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return wrong[0]


def test_each_thread_reads_at_the_offset_it_sought() -> None:
    assert misreads(UnsafeFile(DATA, 0.002)) > 0
    assert misreads(PositionPerThread(cast(BinaryIO, UnsafeFile(DATA, 0.002)))) == 0


def test_sequential_reads_continue_where_the_last_read_ended() -> None:
    handle = PositionPerThread(cast(BinaryIO, UnsafeFile(DATA, 0)))
    assert handle.read(4) == DATA[:4]
    found: list[bytes] = []
    thread = threading.Thread(target=lambda: found.append(handle.read(4)))
    thread.start()
    thread.join()
    assert found == [DATA[4:8]]
    assert handle.seek(-2, io.SEEK_END) == len(DATA) - 2
    assert handle.read() == DATA[-2:]


def count_plain_staged_rows_with_slow_reads() -> None:
    from minibrain.artifacts import ArtifactStore
    from minibrain.data import extensions
    from minibrain.data.sources import Table, count_rows, stage

    home = Path(os.environ[HOME_VARIABLE])
    extensions.configure(home)
    store = ArtifactStore(home / "artifacts", home / "cache")
    csv = home / "tickets.csv"
    csv.write_text("text,label\n" + "".join(f"ticket {index},label{index % 7}\n" for index in range(ROWS)))
    staging = store.staged("tickets/tickets.csv", lambda target: stage(csv, target))
    opened = ArtifactStore.open_staged

    def slow_staged(self: ArtifactStore, relative: str) -> BinaryIO:
        with opened(self, relative) as handle:
            return cast(BinaryIO, UnsafeFile(handle.read(), PAUSE))

    ArtifactStore.open_staged = slow_staged
    tables = [Table(name="tickets", staging=staging)]
    sql = "SELECT text AS input, label FROM tickets WHERE trim(label) <> ''"
    for _ in range(COUNTS):
        found = count_rows(tables, sql)
        if found != ROWS:
            raise SystemExit(f"counted {found} rows instead of {ROWS}")


def test_parallel_scans_of_a_plain_staged_file_read_the_right_blocks(tmp_path: Path) -> None:
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            "from tests.security.test_data_concurrent_reads import count_plain_staged_rows_with_slow_reads as run\n"
            "run()\n",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, HOME_VARIABLE: str(tmp_path)},
    )
    assert done.returncode == 0, (done.returncode, done.stderr[-2000:])
