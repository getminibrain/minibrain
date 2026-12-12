import hashlib
import io
import json
import string
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import Any, BinaryIO

from minibrain.artifacts import is_artifact_id, plain_name
from minibrain.data.fakes import KEY_NAME as FAKE_KEY
from minibrain.encryption.keys import KEY_FILE
from minibrain.models.copies import MANIFEST as MODEL_MANIFEST
from minibrain.models.rules import needed
from minibrain.shared_secrets import BUCKET_KEY, TOKENS

FORMAT = 1
GGUF = ".gguf"
SECRET_FILES = frozenset({*TOKENS, BUCKET_KEY, FAKE_KEY})
MANIFEST = "manifest.json"
CHECKSUMS = "SHA256SUMS"
HOME = "home"
CONFIG = "config/minibrain.yaml"
SQLITE = "sqlite"
POSTGRES = "postgresql"
DATABASE_FILES = {SQLITE: "database/minibrain.db", POSTGRES: "database/minibrain.dump"}
DATABASE_LABELS = {SQLITE: "SQLite", POSTGRES: "Postgres"}
HOME_PARTS = ("keys", "secrets", "artifacts", "models")
CHUNK = 1 << 20
HEX = frozenset(string.hexdigits.lower())
MAX_MANIFEST = 16 << 20
MAX_CHECKSUMS = 1 << 30


Stage = Callable[[str], None]
Moved = Callable[[int, int | None], None]


class BackupError(Exception):
    pass


def unwatched(*_: object) -> None:
    return None


@dataclass(frozen=True)
class Watch:
    stage: Stage = unwatched
    moved: Moved = unwatched


class Meter:
    def __init__(self, total: int | None, moved: Moved) -> None:
        self.total = total
        self.done = 0
        self.moved = moved

    def add(self, count: int) -> None:
        self.done += count
        self.moved(self.done, self.total)


@dataclass(frozen=True)
class Manifest:
    minibrain: str
    created_at: str
    schema_revision: str
    database: str
    storage: dict[str, str]
    master_key: dict[str, Any]
    not_copied: list[str] = field(default_factory=list)
    format: int = FORMAT

    def to_bytes(self) -> bytes:
        return json.dumps(asdict(self), indent=2, sort_keys=True).encode() + b"\n"

    @property
    def database_file(self) -> str:
        return DATABASE_FILES[self.database]


def manifest_from(data: bytes) -> Manifest:
    try:
        raw = json.loads(data)
        found = Manifest(
            minibrain=str(raw["minibrain"]),
            created_at=str(raw["created_at"]),
            schema_revision=str(raw["schema_revision"]),
            database=str(raw["database"]),
            storage={str(key): str(value) for key, value in dict(raw["storage"]).items()},
            master_key=dict(raw["master_key"]),
            not_copied=[str(item) for item in raw.get("not_copied", [])],
            format=int(raw["format"]),
        )
    except (ValueError, KeyError, TypeError) as error:
        raise BackupError(f"{MANIFEST} is not a minibrain backup manifest") from error
    if found.format > FORMAT:
        raise BackupError(f"this backup uses format {found.format}; this release reads format {FORMAT} only")
    if found.database not in DATABASE_FILES:
        raise BackupError(f"{MANIFEST} names an unknown database kind, {found.database}")
    return found


def home_member(relative: PurePosixPath) -> str:
    return str(PurePosixPath(HOME) / relative)


def model_file(name: str) -> bool:
    return needed(name) or name == MODEL_MANIFEST or (plain_name(name) and name.endswith(GGUF))


def home_file(part: str, rest: tuple[str, ...]) -> bool:
    if part == "artifacts":
        return len(rest) == 2 and is_artifact_id(rest[1]) and rest[0] == rest[1][:2]
    if part == "keys":
        return rest == (KEY_FILE,)
    if part == "secrets":
        return len(rest) == 1 and rest[0] in SECRET_FILES
    if part == "models":
        return len(rest) in (2, 3) and plain_name(rest[0]) and model_file("/".join(rest[1:]))
    return False


def allowed(path: PurePosixPath) -> bool:
    if str(path) in (MANIFEST, CHECKSUMS, CONFIG, *DATABASE_FILES.values()):
        return True
    parts = path.parts
    return len(parts) >= 3 and parts[0] == HOME and parts[1] in HOME_PARTS and home_file(parts[1], parts[2:])


def safe_name(name: str) -> str:
    path = PurePosixPath(name)
    plain = not path.is_absolute() and str(path) == name and not any(part in ("", ".", "..") for part in path.parts)
    if not plain or "\\" in name or "\n" in name or not allowed(path):
        raise BackupError(f"{name!r} is not a file a minibrain backup holds")
    return name


class Hashing:
    def __init__(self, stream: BinaryIO, meter: Meter | None = None) -> None:
        self.stream = stream
        self.digest = hashlib.sha256()
        self.size = 0
        self.meter = meter

    def read(self, size: int = -1) -> bytes:
        block = self.stream.read(size)
        self.digest.update(block)
        self.size += len(block)
        if self.meter is not None:
            self.meter.add(len(block))
        return block

    def hexdigest(self) -> str:
        return self.digest.hexdigest()


class Metered(io.BufferedIOBase):
    def __init__(self, stream: BinaryIO, meter: Meter) -> None:
        super().__init__()
        self.stream = stream
        self.meter = meter

    def readable(self) -> bool:
        return True

    def read(self, size: int | None = -1, /) -> bytes:
        block = self.stream.read(-1 if size is None else size)
        self.meter.add(len(block))
        return block


def checksums_text(digests: dict[str, str]) -> bytes:
    return "".join(f"{digest}  {name}\n" for name, digest in digests.items()).encode()


def parse_checksums(data: bytes) -> dict[str, str]:
    found: dict[str, str] = {}
    try:
        lines = data.decode().splitlines()
    except UnicodeDecodeError as error:
        raise BackupError(f"{CHECKSUMS} is damaged") from error
    for line in lines:
        digest, separator, name = line.partition("  ")
        if not separator or len(digest) != 64 or not set(digest) <= HEX or name in found:
            raise BackupError(f"{CHECKSUMS} is damaged")
        found[safe_name(name)] = digest
    return found
