import contextlib
import logging
import secrets
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from minibrain.encryption.envelope import EnvelopeError
from minibrain.encryption.keys import EncryptionError, keys_for
from minibrain.encryption.providers import KeyUnavailableError
from minibrain.encryption.secrets import open_text, seal_text
from minibrain.registry.models import Setting, now
from minibrain.registry.settings_store import read, write
from minibrain.settings import Settings, place, secret_override

TOKENS = ("gateway_token", "worker_token", "engine_token")
BUCKET_KEY = "storage_s3_secret"
PREFIX = "secret."
ATTEMPTS = 3
UNREADABLE = (KeyUnavailableError, EncryptionError, EnvelopeError, UnicodeDecodeError)

log = logging.getLogger("minibrain.secrets")


def setting_key(name: str) -> str:
    return PREFIX + name


def sealed_value(session: Session, name: str) -> str | None:
    value = read(session, setting_key(name))
    found = value.get("sealed") if isinstance(value, dict) else None
    return str(found) if found else None


def held(session: Session, name: str) -> bool:
    return sealed_value(session, name) is not None


def held_names(session: Session) -> set[str]:
    rows = session.scalars(select(Setting).where(Setting.key.startswith(PREFIX)))
    return {row.key.removeprefix(PREFIX) for row in rows if isinstance(row.value, dict) and row.value.get("sealed")}


def stored(session: Session, settings: Settings, name: str) -> str | None:
    token = sealed_value(session, name)
    return None if token is None else open_text(keys_for(settings), token, setting_key(name))


def sealed(settings: Settings, name: str, plaintext: str) -> dict[str, str]:
    return {"sealed": seal_text(keys_for(settings), plaintext, setting_key(name))}


def store(session: Session, settings: Settings, name: str, plaintext: str) -> None:
    write(session, setting_key(name), sealed(settings, name, plaintext))


def create(session: Session, settings: Settings, name: str, plaintext: str) -> None:
    session.add(Setting(key=setting_key(name), value=sealed(settings, name, plaintext), updated_at=now()))
    session.flush()


def known_values(session: Session, settings: Settings) -> list[str]:
    found: list[str] = []
    for name in sorted(held_names(session)):
        with contextlib.suppress(*UNREADABLE):
            found.append(stored(session, settings, name) or "")
    return [value for value in found if value]


def file_value(settings: Settings, name: str) -> str:
    path = settings.secrets_dir() / name
    return path.read_text().strip() if path.is_file() else ""


def first_value(settings: Settings, name: str) -> str:
    return secret_override(name) or file_value(settings, name) or secrets.token_urlsafe(32)


def token(session: Session, settings: Settings, name: str) -> str:
    found = stored(session, settings, name)
    if found is None:
        found = first_value(settings, name)
        create(session, settings, name, found)
    return found


def move_bucket_key(session: Session, settings: Settings) -> Path | None:
    path = settings.secrets_dir() / BUCKET_KEY
    if not path.is_file() or held(session, BUCKET_KEY):
        return None
    value = path.read_text().strip()
    if value:
        create(session, settings, BUCKET_KEY, value)
    return path


def load(
    settings: Settings, sessions: sessionmaker[Session], attempts: int = ATTEMPTS
) -> tuple[dict[str, str], Path | None]:
    try:
        with sessions() as session:
            found = {name: token(session, settings, name) for name in TOKENS}
            moved = move_bucket_key(session, settings)
            session.commit()
        return found, moved
    except IntegrityError:
        if attempts <= 1:
            raise
        return load(settings, sessions, attempts - 1)


def mirror(path: Path, value: str) -> None:
    if path.is_file() and path.read_text().strip() == value:
        return
    place(path, value)


def adopt(settings: Settings, sessions: sessionmaker[Session]) -> bool:
    try:
        found, moved = load(settings, sessions)
    except UNREADABLE as error:
        log.error(
            "could not read the shared tokens from the database, so this coordinator uses the copies in %s: %s",
            settings.secrets_dir(),
            error,
        )
        return False
    settings.shared.update(found)
    for name, value in found.items():
        if secret_override(name) is None:
            mirror(settings.secrets_dir() / name, value)
    if moved is not None:
        moved.unlink(missing_ok=True)
        log.info("moved the bucket's secret key from %s into the database", moved)
    return True
