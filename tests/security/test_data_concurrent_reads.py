import io
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, BinaryIO, cast

from minibrain.encryption.duck import PositionPerThread

ROWS = 300_000
COUNTS = 30
PAUSE = 0.001
DATA = bytes(range(256)) * 64
OFFSETS = (16, 4096, 9000, 15000)
HOME_VARIABLE = "CONCURRENT_READS_HOME"
RUN_VARIABLE = "CONCURRENT_READS_RUN"
SQL = "SELECT text AS input, label FROM tickets WHERE trim(label) <> ''"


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


def slow_plain_staging() -> str:
    from minibrain.artifacts import ArtifactStore
    from minibrain.data import extensions
    from minibrain.data.sources import stage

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
    return staging


def count_plain_staged_rows_with_slow_reads() -> None:
    from minibrain.data.sources import Table, count_rows

    tables = [Table(name="tickets", staging=slow_plain_staging())]
    for _ in range(COUNTS):
        found = count_rows(tables, SQL)
        if found != ROWS:
            raise SystemExit(f"counted {found} rows instead of {ROWS}")


def count_through_register_with_slow_reads() -> None:
    import duckdb

    from minibrain.encryption.duck import register

    staging = slow_plain_staging()
    for _ in range(COUNTS):
        with duckdb.connect(config={"threads": 4}) as connection:
            register(connection)
            connection.execute(f"ATTACH '{staging}' AS staged (READ_ONLY)")
            found = connection.execute(f"SELECT count(*) FROM ({SQL.replace('tickets', 'staged.source')})").fetchall()
        if found != [(ROWS,)]:
            raise SystemExit(f"counted {found} rows instead of {ROWS}")


def run_child(home: Path, function: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import os\n"
            "import tests.security.test_data_concurrent_reads as reads\n"
            "getattr(reads, os.environ['CONCURRENT_READS_RUN'])()\n",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        cwd=Path(__file__).resolve().parents[2],
        env={**os.environ, HOME_VARIABLE: str(home), RUN_VARIABLE: function},
    )


def test_parallel_scans_of_a_plain_staged_file_read_the_right_blocks(tmp_path: Path) -> None:
    done = run_child(tmp_path, "count_plain_staged_rows_with_slow_reads")
    assert done.returncode == 0, (done.returncode, done.stderr[-2000:])


def test_any_connection_given_the_sealed_files_reads_the_right_blocks(tmp_path: Path) -> None:
    done = run_child(tmp_path, "count_through_register_with_slow_reads")
    assert done.returncode == 0, (done.returncode, done.stderr[-2000:])
