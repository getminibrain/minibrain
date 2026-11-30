import hashlib
import json
import string
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import Any, BinaryIO

FORMAT = 1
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


class BackupError(Exception):
    pass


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


def allowed(path: PurePosixPath) -> bool:
    if str(path) in (MANIFEST, CHECKSUMS, CONFIG, *DATABASE_FILES.values()):
        return True
    return len(path.parts) >= 3 and path.parts[0] == HOME and path.parts[1] in HOME_PARTS


def safe_name(name: str) -> str:
    path = PurePosixPath(name)
    plain = not path.is_absolute() and str(path) == name and not any(part in ("", ".", "..") for part in path.parts)
    if not plain or "\\" in name or "\n" in name or not allowed(path):
        raise BackupError(f"{name!r} is not a file a minibrain backup holds")
    return name


class Hashing:
    def __init__(self, stream: BinaryIO) -> None:
        self.stream = stream
        self.digest = hashlib.sha256()
        self.size = 0

    def read(self, size: int = -1) -> bytes:
        block = self.stream.read(size)
        self.digest.update(block)
        self.size += len(block)
        return block

    def hexdigest(self) -> str:
        return self.digest.hexdigest()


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
