from dataclasses import dataclass, replace
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.auth.accounts import person_for
from minibrain.auth.clients import client_of
from minibrain.auth.config import AuthConfig
from minibrain.auth.identity import Person
from minibrain.auth.roles import RANK, Role, role_of
from minibrain.registry.models import ApiKey, User, now
from minibrain.registry.service import KEY_PREFIX, key_digest

KEY_SIGN_IN = "api_key"
TOUCH_EVERY = timedelta(minutes=1)
UNKNOWN_KEY = "invalid API key"
EXPIRED_KEY = "API key expired"
NO_OWNER = "This API key's creator no longer has an account"
MODELS_ONLY = "This API key calls models on /v1 only. Ask an admin for a key with MCP access."
CLOSED_TO_KEYS = "An API key cannot manage API keys, accounts or sign-ins. Sign in to do that."
OPEN_TO_KEYS = frozenset({("GET", "/api/auth/session")})
CLOSED_PREFIXES = ("/api/keys", "/api/accounts", "/api/auth/", "/api/me")


@dataclass(frozen=True)
class KeyUse:
    id: int
    prefix: str
    name: str
    via: str

    def audit_detail(self) -> dict[str, str]:
        return {"key": self.prefix, "key_name": self.name, "via": self.via}


@dataclass(frozen=True)
class KeyCheck:
    person: Person | None = None
    key: KeyUse | None = None
    unknown: str | None = None
    refused: str | None = None


def bearer_token(authorization: str | None) -> str | None:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def closed_to_keys(method: str, path: str) -> bool:
    if (method, path) in OPEN_TO_KEYS:
        return False
    return any(path == prefix.rstrip("/") or path.startswith(prefix.rstrip("/") + "/") for prefix in CLOSED_PREFIXES)


def lower_role(key_role: Role, person_role: Role | None) -> Role | None:
    if person_role is None:
        return None
    return key_role if RANK[key_role] <= RANK[person_role] else person_role


def find_key(session: Session, token: str) -> ApiKey | None:
    if not token.startswith(KEY_PREFIX):
        return None
    return session.scalar(select(ApiKey).where(ApiKey.digest == key_digest(token)))


def touch(key: ApiKey) -> None:
    moment = now()
    if key.last_used_at is None or moment - key.last_used_at > TOUCH_EVERY:
        key.last_used_at = moment


def check_key(session: Session, config: AuthConfig, token: str, client: str | None = None) -> KeyCheck:
    key = find_key(session, token)
    if key is None:
        return KeyCheck(unknown=UNKNOWN_KEY)
    if key.expires_at is not None and key.expires_at <= now():
        return KeyCheck(unknown=EXPIRED_KEY)
    key_role = role_of(key.role)
    if key_role is None:
        return KeyCheck(refused=MODELS_ONLY)
    owner = session.get(User, key.created_by_id) if key.created_by_id is not None else None
    if owner is None or owner.disabled:
        return KeyCheck(unknown=NO_OWNER)
    person = person_for(session, owner, config)
    touch(key)
    used = KeyUse(id=key.id, prefix=key.prefix, name=key.name, via=client_of(client))
    return KeyCheck(person=replace(person, role=lower_role(key_role, person.role)), key=used)
