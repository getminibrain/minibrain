import os
import stat
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


class FolderChanged(Exception):
    pass


FOLDER_CHANGED = "the folder changed while it was read"

Identity = tuple[int, int, int, int]


def identity_of(path: str | Path) -> Identity | None:
    try:
        found = os.lstat(path)
    except OSError:
        return None
    if stat.S_ISLNK(found.st_mode):
        return None
    return (found.st_dev, found.st_ino, found.st_ctime_ns, found.st_size)


def folders_between(path: Path, top: Path) -> Iterator[Path]:
    current = path.parent
    while True:
        yield current
        if current == top or current == current.parent or not current.is_relative_to(top):
            return
        current = current.parent


@dataclass(frozen=True)
class Watched:
    entries: tuple[tuple[str, Identity | None], ...] = ()

    def changed(self) -> bool:
        return any(identity is None or identity_of(path) != identity for path, identity in self.entries)


def watch(files: Iterable[Path], top: Path) -> Watched:
    seen: dict[str, Identity | None] = {}
    for file in files:
        seen.setdefault(str(file), identity_of(file))
        for folder in folders_between(file, top):
            if str(folder) in seen:
                break
            seen[str(folder)] = identity_of(folder)
    return Watched(tuple(seen.items()))


@contextmanager
def verified(watched: Iterable[Watched]) -> Iterator[None]:
    guards = [found for found in watched if found.entries]
    failed: Exception | None = None
    try:
        yield
    except Exception as error:
        failed = error
    if any(guard.changed() for guard in guards):
        raise FolderChanged(FOLDER_CHANGED)
    if failed is not None:
        raise failed
