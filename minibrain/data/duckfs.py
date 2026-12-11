import io
import threading
from typing import Any, BinaryIO

from minibrain.encryption.duck import SealedFiles


class PositionPerThread(io.RawIOBase):
    def __init__(self, inner: BinaryIO) -> None:
        super().__init__()
        self.inner = inner
        self.lock = threading.Lock()
        self.local = threading.local()
        self.shared = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return getattr(self.local, "at", self.shared)

    def moved(self, at: int) -> int:
        self.local.at = at
        self.shared = at
        return at

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        with self.lock:
            self.inner.seek(self.tell())
            return self.moved(self.inner.seek(offset, whence))

    def read(self, size: int | None = -1, /) -> bytes:
        with self.lock:
            start = self.tell()
            self.inner.seek(start)
            data = self.inner.read(-1 if size is None else size)
            self.moved(start + len(data))
            return data

    def readall(self) -> bytes:
        return self.read(-1)

    def readinto(self, buffer: Any) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)

    def close(self) -> None:
        if not self.closed:
            self.inner.close()
        super().close()


class DuckFiles(SealedFiles):
    def _open(self, path: str, mode: str = "rb", *args: Any, **kwargs: Any) -> Any:
        opened = super()._open(path, mode, *args, **kwargs)
        return opened if "w" in mode else PositionPerThread(opened)


FILES = DuckFiles()


def register(connection: Any) -> None:
    connection.register_filesystem(FILES)
