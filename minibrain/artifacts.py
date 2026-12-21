import hashlib
import io
import os
import re
import shutil
import tarfile
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from functools import partial
from pathlib import Path
from typing import Any, BinaryIO, Protocol, cast

from minibrain.encryption import duck
from minibrain.encryption.envelope import EnvelopeError, SealedReader, Sink, read_exact
from minibrain.encryption.sealed import NO_KEYS, KeySource, artifact_context, open_reader, seal_stream, sealed_copy

CHUNK = 1 << 20
STAGED_NAME = "staging.duckdb"
INCOMING = ".incoming"
MAX_NAME_BYTES = 255
SIZES_KEPT = 4096
VERIFIED_KEPT = 4096

type Identity = Callable[[], Hashable | None]


class Packing(StrEnum):
    FILE = "file"
    TAR = "tar"


class ArtifactError(Exception):
    pass


class DamagedArtifactError(ArtifactError):
    def __init__(self, artifact_id: str, message: str) -> None:
        super().__init__(message)
        self.artifact_id = artifact_id


class DamagedSealError(DamagedArtifactError, EnvelopeError):
    pass


DAMAGED = re.compile(r"Damaged(?:Artifact|Seal)Error: artifact ([0-9a-f]{64})")


def damage_in(error: BaseException) -> DamagedArtifactError | None:
    if isinstance(error, DamagedArtifactError):
        return error
    found = DAMAGED.search(str(error))
    return DamagedArtifactError(found.group(1), str(error)) if found else None


class Readable(Protocol):
    def read(self, size: int = -1, /) -> bytes: ...


@dataclass(frozen=True)
class Stored:
    id: str
    size: int


def is_artifact_id(value: str) -> bool:
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def unsafe_character(char: str) -> bool:
    return char in "/\\" or ord(char) < 0x20 or ord(char) == 0x7F


def plain_name(name: str) -> bool:
    if name in ("", ".", "..") or len(name.encode(errors="surrogatepass")) > MAX_NAME_BYTES:
        return False
    return not any(unsafe_character(char) for char in name)


def normalized(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mtime = 0
    info.mode = 0o755 if info.isdir() else 0o644
    return info


def write_tar(directory: Path, sink: BinaryIO) -> None:
    with tarfile.open(fileobj=sink, mode="w|", format=tarfile.PAX_FORMAT) as archive:
        for path in sorted(directory.rglob("*")):
            archive.add(path, arcname=str(path.relative_to(directory)), recursive=False, filter=normalized)


class Packer(threading.Thread):
    def __init__(self, directory: Path, sink: BinaryIO) -> None:
        super().__init__(daemon=True)
        self.directory = directory
        self.sink = sink
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            with self.sink:
                write_tar(self.directory, self.sink)
        except BaseException as error:
            self.error = error


class RemoteBlobs(Protocol):
    def describe(self) -> str: ...

    def has(self, artifact_id: str) -> bool: ...

    def upload(self, source: Path, artifact_id: str) -> None: ...

    def replace(self, source: Path, artifact_id: str) -> None: ...

    def download(self, artifact_id: str, target: Path) -> None: ...

    def open(self, artifact_id: str) -> BinaryIO: ...

    def delete(self, artifact_id: str) -> None: ...

    def ids(self) -> Iterator[str]: ...

    def head(self, artifact_id: str) -> bytes: ...

    def identity(self, stream: BinaryIO) -> Hashable | None: ...

    def rewrite_head(self, artifact_id: str, head: bytes) -> None: ...

    def sign(self, artifact_id: str, seconds: int) -> str: ...


class StreamReader:
    def __init__(self, chunks: Any) -> None:
        self.chunks = iter(chunks)
        self.buffer = b""

    def read(self, size: int = -1) -> bytes:
        while size < 0 or len(self.buffer) < size:
            chunk = next(self.chunks, None)
            if chunk is None:
                break
            self.buffer += chunk
        if size < 0:
            data, self.buffer = self.buffer, b""
        else:
            data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data


def file_identity(handle: BinaryIO) -> Hashable:
    found = os.fstat(handle.fileno())
    return (found.st_dev, found.st_ino, found.st_size, found.st_mtime_ns, found.st_ctime_ns)


class Reading(io.RawIOBase):
    def __init__(self, inner: BinaryIO, artifact_id: str) -> None:
        super().__init__()
        self.inner = inner
        self.artifact_id = artifact_id

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def readall(self) -> bytes:
        return self.read(-1)

    def readinto(self, buffer: Any) -> int:
        data = self.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)

    def named(self, error: EnvelopeError) -> EnvelopeError:
        return DamagedSealError(self.artifact_id, f"artifact {self.artifact_id}: {error}")

    def close(self) -> None:
        if not self.closed:
            self.inner.close()
        super().close()


class Checked(Reading):
    def __init__(self, inner: BinaryIO, artifact_id: str, matched: Callable[[], None]) -> None:
        super().__init__(inner, artifact_id)
        self.on_match = matched
        self.size = inner.seek(0, io.SEEK_END)
        self.digest = hashlib.sha256()
        self.hashed = 0
        self.at = 0
        self.matched = False
        self.failure: str | None = None
        self.lock = threading.Lock()

    @property
    def sealed(self) -> bool:
        return isinstance(self.inner, SealedReader)

    def tell(self) -> int:
        return self.at

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        with self.lock:
            base = {io.SEEK_SET: 0, io.SEEK_CUR: self.at, io.SEEK_END: self.size}[whence]
            if base + offset < 0:
                raise ValueError("negative seek position")
            self.at = base + offset
            return self.at

    def piece(self, start: int, end: int) -> bytes:
        self.inner.seek(start)
        try:
            data = read_exact(self.inner, end - start)
        except EnvelopeError as error:
            raise self.named(error) from error
        if len(data) != end - start:
            raise DamagedArtifactError(
                self.artifact_id, f"artifact {self.artifact_id} changed in storage while it was read"
            )
        return data

    def take(self, data: bytes | memoryview) -> None:
        self.digest.update(data)
        self.hashed += len(data)
        if self.hashed < self.size or self.matched:
            return
        found = self.digest.hexdigest()
        if found != self.artifact_id:
            self.failure = f"artifact {self.artifact_id} was changed in storage: its content hashes to {found}"
            raise DamagedArtifactError(self.artifact_id, self.failure)
        self.matched = True
        self.on_match()

    def hash_until(self, target: int) -> None:
        while self.hashed < target:
            self.take(self.piece(self.hashed, min(target, self.hashed + CHUNK)))

    def check(self) -> None:
        with self.lock:
            if self.failure is not None:
                raise DamagedArtifactError(self.artifact_id, self.failure)
            self.hash_until(self.size)
            self.take(b"")

    def read(self, size: int | None = -1, /) -> bytes:
        if size == 0:
            return b""
        with self.lock:
            if self.failure is not None:
                raise DamagedArtifactError(self.artifact_id, self.failure)
            start = min(self.at, self.size)
            end = self.size if size is None or size < 0 else min(self.size, start + size)
            self.hash_until(start)
            data = self.piece(start, end)
            self.take(memoryview(data)[self.hashed - start :])
            self.at = start + len(data)
            return data


class Unchanged(Reading):
    def __init__(self, inner: BinaryIO, artifact_id: str, same: Callable[[], bool]) -> None:
        super().__init__(inner, artifact_id)
        self.same = same

    def tell(self) -> int:
        return self.inner.tell()

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        return self.inner.seek(offset, whence)

    def read(self, size: int | None = -1, /) -> bytes:
        try:
            data = self.inner.read(-1 if size is None else size)
        except EnvelopeError as error:
            raise self.named(error) from error
        if not self.same():
            raise DamagedArtifactError(
                self.artifact_id, f"artifact {self.artifact_id} changed in storage while it was read"
            )
        return data


def read_to_end(stream: Readable) -> None:
    while stream.read(CHUNK):
        continue


def following(stream: BinaryIO, first: bytes) -> Iterator[bytes]:
    with stream:
        chunk, at = first, len(first)
        while chunk:
            yield chunk
            stream.seek(at)
            chunk = stream.read(CHUNK)
            at += len(chunk)


def staged_context(relative: str) -> bytes:
    return f"minibrain.staging.{relative.split('/', 1)[0]}".encode()


def plain_copy(stream: Readable, sink: Sink) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    while chunk := stream.read(CHUNK):
        digest.update(chunk)
        sink.write(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


def settle(staging: Path, target: Path) -> None:
    try:
        os.replace(staging, target)
        return
    except OSError:
        if (target / ".complete").exists():
            return
    shutil.rmtree(target, ignore_errors=True)
    os.replace(staging, target)


class Recent[K: Hashable, V]:
    def __init__(self, size: int) -> None:
        self.size = size
        self.found: OrderedDict[K, V] = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key: K, make: Callable[[], V]) -> V:
        with self.lock:
            if key in self.found:
                self.found.move_to_end(key)
                return self.found[key]
        value = make()
        self.put(key, value)
        return value

    def put(self, key: K, value: V) -> None:
        with self.lock:
            self.found[key] = value
            self.found.move_to_end(key)
            while len(self.found) > self.size:
                self.found.popitem(last=False)

    def __contains__(self, key: object) -> bool:
        with self.lock:
            return key in self.found

    def forget(self, key: K) -> None:
        with self.lock:
            self.found.pop(key, None)

    def __len__(self) -> int:
        return len(self.found)


class ArtifactStore:
    def __init__(self, root: Path, cache: Path, keys: KeySource | None = None, staging: Path | None = None) -> None:
        self.root = root
        self.cache = cache
        self.keys = keys
        self.staging = staging or root.parent / "staging"
        self.remote: RemoteBlobs | None = None
        self.writes_remote = False
        self.sizes: Recent[str, int] = Recent(SIZES_KEPT)
        self.verified: Recent[tuple[str, Hashable], bool] = Recent(VERIFIED_KEPT)

    def sealing(self) -> bool:
        return self.keys is not None and self.keys.sealing()

    def use(self, remote: RemoteBlobs | None, writes: bool) -> None:
        self.remote = remote
        self.writes_remote = remote is not None and writes

    def path(self, artifact_id: str) -> Path:
        if not is_artifact_id(artifact_id):
            raise ArtifactError(f"not an artifact id: {artifact_id}")
        return self.root / artifact_id[:2] / artifact_id

    def local(self, artifact_id: str) -> bool:
        return self.path(artifact_id).is_file()

    def local_ids(self) -> set[str]:
        stored = {path.name for path in self.root.glob("*/*") if is_artifact_id(path.name)}
        return stored | {path.name for path in self.cache.glob("*") if is_artifact_id(path.name)}

    def has(self, artifact_id: str) -> bool:
        return self.local(artifact_id) or (self.remote is not None and self.remote.has(artifact_id))

    def incoming(self) -> Path:
        folder = self.root / INCOMING
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def put_stream(self, stream: Readable, expected: str | None = None, replace: bool = False) -> Stored:
        with tempfile.NamedTemporaryFile(dir=self.incoming(), delete=False) as temporary:
            try:
                if self.sealing() and self.keys is not None:
                    artifact_id, size = seal_stream(stream, temporary, self.keys, artifact_context)
                else:
                    artifact_id, size = plain_copy(stream, temporary)
            except BaseException:
                Path(temporary.name).unlink(missing_ok=True)
                raise
        if expected is not None and expected != artifact_id:
            Path(temporary.name).unlink(missing_ok=True)
            raise ArtifactError(f"content hashes to {artifact_id}, not {expected}")
        if self.writes_remote and self.remote is not None:
            try:
                if not self.remote.has(artifact_id):
                    self.remote.upload(Path(temporary.name), artifact_id)
                elif replace or not self.intact(artifact_id):
                    self.remote.replace(Path(temporary.name), artifact_id)
            finally:
                Path(temporary.name).unlink(missing_ok=True)
            return Stored(id=artifact_id, size=size)
        target = self.path(artifact_id)
        if target.exists() and not replace and self.intact(artifact_id):
            Path(temporary.name).unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temporary.name, target)
        return Stored(id=artifact_id, size=size)

    def put_file(self, source: Path) -> Stored:
        with source.open("rb") as stream:
            return self.put_stream(stream)

    def put_dir(self, directory: Path) -> Stored:
        reading, writing = os.pipe()
        packer = Packer(directory, os.fdopen(writing, "wb"))
        packer.start()
        source = os.fdopen(reading, "rb")
        try:
            stored = self.put_stream(source)
        finally:
            source.close()
            packer.join()
        if packer.error is not None:
            self.delete(stored.id)
            raise ArtifactError(f"could not pack {directory.name}: {packer.error}") from packer.error
        return stored

    def located(self, artifact_id: str) -> tuple[BinaryIO, Identity]:
        if self.local(artifact_id):
            handle = self.path(artifact_id).open("rb")
            return handle, partial(file_identity, handle)
        if self.remote is not None and self.remote.has(artifact_id):
            handle = self.remote.open(artifact_id)
            found = self.remote.identity(handle)
            return handle, lambda: found
        raise ArtifactError(f"artifact {artifact_id} not found")

    def raw(self, artifact_id: str) -> BinaryIO:
        return self.located(artifact_id)[0]

    def opened(self, artifact_id: str) -> tuple[BinaryIO, Identity, Hashable | None]:
        raw, identity = self.located(artifact_id)
        seen = identity()
        try:
            plain = open_reader(raw, self.keys, artifact_context(artifact_id))
        except EnvelopeError as error:
            if str(error) == NO_KEYS:
                raise EnvelopeError(f"artifact {artifact_id}: {error}") from error
            raise DamagedSealError(artifact_id, f"artifact {artifact_id}: {error}") from error
        return plain, identity, seen

    def open(self, artifact_id: str) -> BinaryIO:
        plain, identity, seen = self.opened(artifact_id)
        if seen is not None and (artifact_id, seen) in self.verified:
            return cast(BinaryIO, Unchanged(plain, artifact_id, lambda: identity() == seen))
        return cast(BinaryIO, Checked(plain, artifact_id, partial(self.remember, artifact_id, identity, seen)))

    def verify(self, artifact_id: str) -> None:
        plain, identity, seen = self.opened(artifact_id)
        with Checked(plain, artifact_id, partial(self.remember, artifact_id, identity, seen)) as stream:
            stream.check()

    def intact(self, artifact_id: str) -> bool:
        try:
            with self.open(artifact_id) as stream:
                if isinstance(stream, Checked):
                    stream.check()
        except DamagedArtifactError:
            return False
        return True

    def remember(self, artifact_id: str, identity: Identity, seen: Hashable | None) -> None:
        if seen is not None and identity() == seen:
            self.verified.put((artifact_id, seen), True)

    def open_head(self, artifact_id: str) -> BinaryIO:
        stream = self.open(artifact_id)
        if isinstance(stream, Checked) and not stream.sealed:
            try:
                stream.check()
                stream.seek(0)
            except BaseException:
                stream.close()
                raise
        return stream

    def plain_size(self, artifact_id: str) -> int:
        return self.sizes.get(artifact_id, partial(self.measured, artifact_id))

    def measured(self, artifact_id: str) -> int:
        with self.open(artifact_id) as stream:
            return stream.seek(0, io.SEEK_END)

    def url(self, artifact_id: str, name: str) -> str:
        if not is_artifact_id(artifact_id):
            raise ArtifactError(f"not an artifact id: {artifact_id}")
        return duck.artifact_url(self, artifact_id, name)

    def staged_path(self, relative: str) -> Path:
        target = (self.staging / relative).resolve()
        if not target.is_relative_to(self.staging.resolve()):
            raise ArtifactError(f"{relative} is outside the staging folder")
        return target

    def staged_writer(self, relative: str) -> BinaryIO:
        target = self.staged_path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        return cast(BinaryIO, duck.SealingFile(target, self.keys, staged_context(relative)))

    def open_staged(self, relative: str) -> BinaryIO:
        return open_reader(self.staged_path(relative).open("rb"), self.keys, staged_context(relative))

    def staged_size(self, relative: str) -> int:
        with self.open_staged(relative) as stream:
            return stream.seek(0, io.SEEK_END)

    def staged_modified(self, relative: str) -> datetime:
        return datetime.fromtimestamp(self.staged_path(relative).stat().st_mtime, tz=UTC)

    def remove_staged(self, relative: str) -> None:
        self.staged_path(relative).unlink(missing_ok=True)

    def staged(self, key: str, build: Callable[[Path], None]) -> str:
        relative = f"{key}/{STAGED_NAME}"
        final = self.staged_path(relative)
        if not final.exists():
            final.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            building = Path(tempfile.mkdtemp(dir=final.parent, prefix=".building-"))
            try:
                plain = building / STAGED_NAME
                build(plain)
                if self.sealing() and self.keys is not None:
                    sealed, _ = sealed_copy(plain, building, self.keys, staged_context(relative))
                    os.replace(sealed, final)
                else:
                    os.replace(plain, final)
            finally:
                shutil.rmtree(building, ignore_errors=True)
        return duck.staged_url(self, relative)

    def chunks(self, artifact_id: str) -> Iterator[bytes]:
        stream = self.open(artifact_id)
        try:
            first = stream.read(CHUNK)
        except BaseException:
            stream.close()
            raise
        return following(stream, first)

    def delete(self, artifact_id: str) -> None:
        self.sizes.forget(artifact_id)
        self.path(artifact_id).unlink(missing_ok=True)
        if self.remote is not None:
            self.remote.delete(artifact_id)
        shutil.rmtree(self.cache / artifact_id, ignore_errors=True)

    def unpacked(self, artifact_id: str, packing: str, name: str, staging: Path) -> None:
        with self.open(artifact_id) as stream:
            if packing == Packing.FILE:
                with (staging / name).open("wb") as target:
                    shutil.copyfileobj(stream, target, CHUNK)
                return
            with tarfile.open(fileobj=stream, mode="r:") as archive:
                archive.extractall(staging / "tree", filter="data")
            read_to_end(stream)

    def materialize(self, artifact_id: str, packing: str, name: str) -> Path:
        if packing == Packing.FILE and not plain_name(name):
            raise ArtifactError(f"artifact {artifact_id} is named {name!r}, which is not a plain file name")
        target = self.cache / artifact_id
        done = target / ".complete"
        result = target / name if packing == Packing.FILE else target / "tree"
        if done.exists():
            return result
        self.cache.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(dir=self.cache))
        try:
            self.unpacked(artifact_id, packing, name, staging)
            (staging / ".complete").touch()
            settle(staging, target)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return result
