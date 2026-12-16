from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.auth.accounts import person_for
from minibrain.auth.clients import client_of
from minibrain.auth.config import AuthConfig
from minibrain.auth.identity import Person
from minibrain.auth.roles import RANK, Role, role_of
from minibrain.gateway.config import Grant, grant_of, groups_held
from minibrain.registry.models import ApiKey, User, now
from minibrain.registry.service import KEY_PREFIX, token_digest

KEY_SIGN_IN = "api_key"
TOUCH_EVERY = timedelta(minutes=1)
UNKNOWN_KEY = "invalid API key"
EXPIRED_KEY = "API key expired"
NO_OWNER = "This API key's creator no longer has an account"
MODELS_ONLY = "This API key calls models on /v1 only. Create one with MCP access under API keys, or ask an admin."


@dataclass(frozen=True)
class KeyUse:
    id: int
    prefix: str
    name: str
    via: str
    grant: Grant
    reads_rows: bool = True

    def audit_detail(self) -> dict[str, str]:
        return {"key": self.prefix, "key_name": self.name, "via": self.via}


CURRENT_KEY: ContextVar[KeyUse | None] = ContextVar("api_key", default=None)


def current_key() -> KeyUse | None:
    return CURRENT_KEY.get()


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


def lower_role(key_role: Role, person_role: Role | None) -> Role | None:
    if person_role is None:
        return None
    return key_role if RANK[key_role] <= RANK[person_role] else person_role


def find_key(session: Session, token: str) -> ApiKey | None:
    if not token.startswith(KEY_PREFIX):
        return None
    return session.scalar(select(ApiKey).where(ApiKey.digest == token_digest(token)))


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
    grant = grant_of(key, groups_held(owner, person.role))
    used = KeyUse(id=key.id, prefix=key.prefix, name=key.name, via=client_of(client), grant=grant)
    return KeyCheck(person=replace(person, role=lower_role(key_role, person.role)), key=used)
