import contextlib
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATABASE_FILE = "minibrain.db"
DATABASE_SIDE_FILES = ("-wal", "-shm", "-journal")
PRIVATE_FOLDER = 0o700
PRIVATE_FILE = 0o600
GATEWAY_CONCURRENCY = 64
GATEWAY_CONCURRENCY_ENV = "MINIBRAIN_GATEWAY_CONCURRENCY"


GATEWAY_URL_ENV = "MINIBRAIN_GATEWAY_URL"
LOCAL_SERVING_ENV = "MINIBRAIN_LOCAL_SERVING"


@dataclass(frozen=True)
class Settings:
    home: Path
    web_dist: Path
    database: str | None = None
    ui_url: str | None = None
    gateway_url: str | None = None
    local_serving: bool = True
    gateway_concurrency: int = GATEWAY_CONCURRENCY
    shared: dict[str, str] = field(default_factory=dict, compare=False, repr=False)

    @property
    def database_url(self) -> str:
        return self.database or f"sqlite:///{self.home / DATABASE_FILE}"

    def artifacts_dir(self) -> Path:
        return self.home / "artifacts"

    def cache_dir(self) -> Path:
        return self.home / "cache"

    def work_dir(self) -> Path:
        return self.home / "work"

    def secrets_dir(self) -> Path:
        return self.home / "secrets"

    def secret(self, name: str) -> str:
        override = secret_override(name)
        if override:
            return override
        if name in self.shared:
            return self.shared[name]
        path = self.secrets_dir() / name
        if not path.exists():
            place_once(path, secrets.token_urlsafe(32))
        return path.read_text().strip()


def secret_override(name: str) -> str | None:
    return os.environ.get(f"MINIBRAIN_{name.upper()}") or None


def private_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True, mode=PRIVATE_FOLDER)
    with contextlib.suppress(PermissionError):
        path.chmod(PRIVATE_FOLDER)


def private_draft(path: Path, text: str) -> Path:
    private_folder(path.parent)
    draft = path.with_name(f".{path.name}.{secrets.token_hex(8)}")
    descriptor = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_FILE)
    try:
        with os.fdopen(descriptor, "w") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        draft.unlink(missing_ok=True)
        raise
    return draft


def place_once(path: Path, text: str) -> None:
    draft = private_draft(path, text)
    try:
        with contextlib.suppress(FileExistsError):
            os.link(draft, path)
    finally:
        draft.unlink()


def place(path: Path, text: str) -> None:
    draft = private_draft(path, text)
    try:
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


def secure_home(home: Path, database: str | None) -> None:
    private_folder(home)
    if (home / "secrets").is_dir():
        private_folder(home / "secrets")
    if database is not None:
        return
    db = home / DATABASE_FILE
    with contextlib.suppress(FileExistsError):
        os.close(os.open(db, os.O_WRONLY | os.O_CREAT | os.O_EXCL, PRIVATE_FILE))
    for path in (db, *(db.with_name(db.name + suffix) for suffix in DATABASE_SIDE_FILES)):
        if path.exists():
            with contextlib.suppress(PermissionError):
                path.chmod(PRIVATE_FILE)


def demo_file(name: str) -> Path:
    packaged = Path(__file__).resolve().parent / "demo_data" / name
    return packaged if packaged.is_file() else REPO_ROOT / "demo_data" / name


def demo_folder_path(name: str) -> Path:
    packaged = Path(__file__).resolve().parent / "demo_data" / name
    return packaged if packaged.is_dir() else REPO_ROOT / "demo_data" / name


def default_web_dist() -> Path:
    packaged = Path(__file__).resolve().parent / "web"
    return packaged if (packaged / "index.html").is_file() else REPO_ROOT / "web" / "dist"


def gateway_concurrency() -> int:
    raw = os.environ.get(GATEWAY_CONCURRENCY_ENV, "").strip()
    if not raw:
        return GATEWAY_CONCURRENCY
    try:
        found = int(raw)
    except ValueError:
        found = 0
    if found < 1:
        raise ValueError(f"{GATEWAY_CONCURRENCY_ENV} must be a whole number of 1 or more, not {raw}")
    return found


def home_folder() -> Path:
    named = os.environ.get("MINIBRAIN_HOME")
    if named is None:
        return Path.home() / ".minibrain"
    if not named.strip():
        raise SystemExit("MINIBRAIN_HOME is set but empty: name a folder, or unset it to use ~/.minibrain")
    return Path(named).expanduser()


def load_settings() -> Settings:
    home = home_folder()
    web_dist = Path(os.environ.get("MINIBRAIN_WEB_DIST", default_web_dist()))
    database = os.environ.get("MINIBRAIN_DATABASE_URL") or None
    secure_home(home, database)
    return Settings(
        home=home,
        web_dist=web_dist,
        database=database,
        ui_url=os.environ.get("MINIBRAIN_UI_URL", "").rstrip("/") or None,
        gateway_url=os.environ.get(GATEWAY_URL_ENV, "").rstrip("/") or None,
        local_serving=os.environ.get(LOCAL_SERVING_ENV, "1") != "0",
        gateway_concurrency=gateway_concurrency(),
    )
