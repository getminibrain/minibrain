from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy.orm import Session

from minibrain.auth.accounts import (
    NAME_LENGTH,
    PROXY,
    TURNED_OFF,
    access_of,
    checked_session,
    external_user,
    groups_of,
    person_for,
    role_value,
)
from minibrain.auth.config import AuthConfig
from minibrain.auth.identity import Person
from minibrain.auth.key_access import KeyUse, check_key
from minibrain.registry.models import AuditEvent, now

PROXY_SIGN_IN_GAP = timedelta(minutes=30)


@dataclass(frozen=True)
class RequestFacts:
    path: str
    method: str
    token: str | None = None
    csrf: str | None = None
    via_proxy: bool = False
    headers: dict[str, str] = field(default_factory=dict)
    bearer: str | None = None
    client: str | None = None
    background: bool = False


@dataclass(frozen=True)
class Identity:
    person: Person | None
    csrf_subject: str | None = None
    refused: str | None = None
    ended: str | None = None
    key: KeyUse | None = None
    unknown: str | None = None
    idle_left: int | None = None


def proxy_identity(session: Session, config: AuthConfig, facts: RequestFacts) -> Identity | None:
    proxy = config.proxy
    if proxy is None or not facts.via_proxy:
        return None
    subject = facts.headers.get(proxy.user_header, "").strip()[:NAME_LENGTH]
    if not subject:
        return None
    email = facts.headers.get(proxy.email_header)
    name = facts.headers.get(proxy.name_header)
    user, created = external_user(
        session, config, PROXY, subject, email, name, groups_of(facts.headers.get(proxy.groups_header))
    )
    if user.disabled:
        return Identity(person=None, refused=TURNED_OFF)
    person = person_for(session, user, config)
    if created:
        detail = {
            "name": user.name,
            "source": PROXY,
            "groups": list(user.groups or []),
            "role": role_value(person.role),
        }
        session.add(
            AuditEvent(
                actor=person.actor, actor_id=person.id, action="account.create", target=person.actor, detail=detail
            )
        )
    moment = now()
    if user.last_sign_in_at is None or moment - user.last_sign_in_at > PROXY_SIGN_IN_GAP:
        user.last_sign_in_at = moment
        session.add(
            AuditEvent(
                actor=person.actor,
                actor_id=person.id,
                action="auth.sign_in",
                target=person.actor,
                detail={"sign_in": PROXY} | access_of(person),
            )
        )
    return Identity(person=person, csrf_subject=f"proxy:{user.id}")


def key_identity(session: Session, facts: RequestFacts, config: AuthConfig, token: str) -> Identity:
    found = check_key(session, config, token, facts.client)
    return Identity(person=found.person, key=found.key, unknown=found.unknown, refused=found.refused)


def identify(session: Session, facts: RequestFacts, config: AuthConfig) -> Identity:
    if facts.bearer is not None:
        return key_identity(session, facts, config, facts.bearer)
    proxied = proxy_identity(session, config, facts)
    if proxied is not None:
        return proxied
    if facts.token:
        row, ended, left = checked_session(session, facts.token, used=not facts.background)
        if row is not None:
            person = person_for(session, row.user, config)
            return Identity(person=person, csrf_subject=f"session:{row.token_hash}", idle_left=left)
        return Identity(person=None, ended=ended)
    return Identity(person=None)
