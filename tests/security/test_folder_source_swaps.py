import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from minibrain.data.folders import scan
from minibrain.data.sources import READERS, SourceError, Table, run_query, sandbox
from minibrain.data.transcoded import folder_build
from minibrain.data.watched import FOLDER_CHANGED, watch
from minibrain.retrieval.documents import DocumentError, folder_reader

SECRET = "MASTER-KEY-NEVER-SHOWN-91c2"


@dataclass(frozen=True)
class Layout:
    allowed: Path
    root: Path
    sub: Path
    file: Path
    secret: Path


@pytest.fixture
def layout(tmp_path: Path) -> Layout:
    allowed = tmp_path / "exports"
    sub = allowed / "crm" / "daily"
    sub.mkdir(parents=True)
    file = sub / "a.csv"
    file.write_text("text,label\nhello,a\n")
    secret = tmp_path / "home" / "secrets" / "master.csv"
    secret.parent.mkdir(parents=True)
    secret.write_text(f"text,label\n{SECRET},x\n")
    return Layout(allowed=allowed, root=allowed / "crm", sub=sub, file=file, secret=secret)


def table_of(layout: Layout) -> Table:
    found = scan(layout.root, ".csv", layout.allowed)
    return Table(
        name="exports",
        files=tuple(item.path for item in found.files),
        reader=READERS[".csv"],
        fingerprint=found.fingerprint,
        watched=found.watched,
    )


def swap_file(layout: Layout) -> Callable[[], None]:
    aside = layout.file.with_name("a.csv.real")
    layout.file.rename(aside)
    layout.file.symlink_to(layout.secret)

    def restore() -> None:
        layout.file.unlink()
        aside.rename(layout.file)

    return restore


def swap_folder(layout: Layout) -> Callable[[], None]:
    aside = layout.sub.with_name("daily.real")
    layout.sub.rename(aside)
    layout.sub.mkdir()
    os.link(layout.secret, layout.sub / "a.csv")

    def restore() -> None:
        (layout.sub / "a.csv").unlink()
        layout.sub.rmdir()
        aside.rename(layout.sub)

    return restore


SWAPS = {"file": swap_file, "folder": swap_folder}


def chain(error: BaseException | None) -> list[BaseException]:
    found: list[BaseException] = []
    while error is not None and len(found) < 20:
        found.append(error)
        error = error.__cause__ or error.__context__
    return found


def refused_cleanly(raised: pytest.ExceptionInfo[SourceError]) -> None:
    assert str(raised.value) == FOLDER_CHANGED
    assert all(SECRET not in str(error) and FOLDER_CHANGED in str(error) for error in chain(raised.value))


@pytest.mark.parametrize("swap", SWAPS)
def test_a_swap_after_the_scan_is_refused_and_nothing_is_shown(layout: Layout, swap: str) -> None:
    table = table_of(layout)
    SWAPS[swap](layout)
    with pytest.raises(SourceError) as raised:
        run_query([table], "SELECT * FROM exports", 5)
    refused_cleanly(raised)


@pytest.mark.parametrize("swap", SWAPS)
def test_a_swap_put_back_before_the_check_is_still_refused(layout: Layout, swap: str) -> None:
    table = table_of(layout)
    restore = SWAPS[swap](layout)
    seen: list[list[object]] = []
    with pytest.raises(SourceError) as raised, sandbox([table]) as connection:
        seen += [list(row) for row in connection.execute("SELECT * FROM exports").fetchall()]
        restore()
    refused_cleanly(raised)
    assert seen and SECRET in str(seen)


@pytest.mark.parametrize("swap", SWAPS)
def test_an_error_during_a_swapped_read_is_replaced(layout: Layout, swap: str) -> None:
    table = table_of(layout)
    SWAPS[swap](layout)
    layout.secret.write_text(f'{SECRET}\n\x00\x01not,csv,"broken\n')
    with pytest.raises(SourceError) as raised:
        run_query([table], "SELECT * FROM exports", 5)
    refused_cleanly(raised)


@pytest.mark.parametrize("swap", SWAPS)
def test_a_staged_folder_build_refuses_a_swap(layout: Layout, swap: str, tmp_path: Path) -> None:
    found = scan(layout.root, ".csv", layout.allowed)
    SWAPS[swap](layout)
    target = tmp_path / "staged.duckdb"
    with pytest.raises(SourceError) as raised:
        folder_build(found, ["windows-1252"])(target)
    refused_cleanly(raised)
    assert not target.exists()


@pytest.mark.parametrize("swap", SWAPS)
def test_an_index_read_refuses_a_swap(layout: Layout, swap: str) -> None:
    reader = folder_reader(layout.file, "daily/a.csv", (), watch([layout.file], layout.allowed))
    SWAPS[swap](layout)
    with pytest.raises(DocumentError) as raised:
        reader()
    assert FOLDER_CHANGED in str(raised.value) and SECRET not in str(raised.value)


def test_an_untouched_folder_still_reads(layout: Layout) -> None:
    assert run_query([table_of(layout)], "SELECT * FROM exports", 5).rows == [["hello", "a"]]
