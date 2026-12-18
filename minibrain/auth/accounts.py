import hashlib
import hmac
import re
import secrets
import unicodedata
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from minibrain import policy
from minibrain.auth import throttle
from minibrain.auth.config import AuthConfig
from minibrain.auth.identity import Person, handle_of
from minibrain.auth.key_groups import trim_keys_of
from minibrain.auth.passwords import PasswordError, check_strength, hash_password, needs_rehash, verify_password
from minibrain.auth.roles import WITHHELD, Role, role_of
from minibrain.registry.models import AuditEvent, LoginSession, Setting, User, now
from minibrain.registry.service import ConflictError, NotFoundError, token_digest
from minibrain.registry.settings_store import read, write

SESSION_COOKIE = "minibrain_session"
CSRF_HEADER = "x-csrf-token"
CSRF_KEY = "auth.csrf_key"
FIRST_ADMIN = "auth.first_admin"
LOCAL = "local"
OIDC = "oidc"
PROXY = "proxy"
TOKEN_BYTES = 32
RESET_LIFETIME = timedelta(hours=24)
TOUCH_EVERY = timedelta(seconds=60)
WARNED_FOR = 60
AGENT_LENGTH = 300
NAME_LENGTH = 200
MAX_GROUPS = 200
JOINERS = frozenset({"\u200c", "\u200d"})
HIDDEN = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
EMAIL = re.compile(r"[^@\s]+@[^@\s]+")
WRONG = "Wrong email or password"
TURNED_OFF = "This account is turned off. Ask an admin to turn it back on."
TAKEN = "This install already has an admin account; sign in instead"
PROVIDER_ROLE = "account.provider_role"
NO_ROLE = "No group maps to a role"
WRONG_CURRENT = "Your current password is wrong"
UNCHANGED = "Choose a password different from your current one"
SPENT_LINK = "This link has expired or was already used. Ask an admin for a new one."


class AccountError(Exception):
    pass


class SignInError(Exception):
    pass


class WrongPassword(Exception):
    pass


@dataclass(frozen=True)
class Lifetimes:
    idle: timedelta | None
    absolute: timedelta


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def normal_email(email: str) -> str:
    cleaned = email.strip().lower()
    if len(cleaned) > NAME_LENGTH or not EMAIL.fullmatch(cleaned):
        raise AccountError("Enter an email address")
    return cleaned


def printable(text: str) -> str:
    return "".join(" " if unicodedata.category(char) in HIDDEN and char not in JOINERS else char for char in text)


def clean_name(name: str, fallback: str) -> str:
    return " ".join(printable(name).split())[:NAME_LENGTH] or fallback


def admins_exist(session: Session) -> bool:
    return session.scalar(select(User.id).where(User.role == Role.ADMIN.value).limit(1)) is not None


def password_accounts_exist(session: Session) -> bool:
    query = select(User.id).where(User.source == LOCAL, User.password_hash.is_not(None)).limit(1)
    return session.scalar(query) is not None


def get_user(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise NotFoundError(f"No account {user_id}")
    return user


def find_local(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.source == LOCAL, User.subject == email))


def create_local(session: Session, email: str, name: str, role: Role, password: str | None = None) -> User:
    address = normal_email(email)
    if find_local(session, address) is not None:
        raise ConflictError(f"{address} already has an account")
    if password is not None:
        check_strength(password)
    user = User(
        email=address,
        name=clean_name(name, address),
        source=LOCAL,
        subject=address,
        role=role.value,
        groups=[],
        disabled=False,
        password_hash=hash_password(password) if password is not None else None,
    )
    session.add(user)
    session.flush()
    return user


def claim_first_admin(session: Session) -> None:
    if admins_exist(session) or session.get(Setting, FIRST_ADMIN) is not None:
        raise ConflictError(TAKEN)
    session.add(Setting(key=FIRST_ADMIN, value=True, updated_at=now()))
    first_admin_step(session, session.flush)


def commit_first_admin(session: Session) -> None:
    first_admin_step(session, session.commit)


def first_admin_step(session: Session, step: Callable[[], None]) -> None:
    try:
        step()
    except IntegrityError as error:
        session.rollback()
        raise ConflictError(TAKEN) from error


def enabled_admins(session: Session) -> int:
    query = select(func.count(User.id)).where(User.role == Role.ADMIN.value, User.disabled.is_(False))
    return int(session.scalar(query) or 0)


def lifetimes(session: Session) -> Lifetimes:
    idle = int(policy.value(session, "session_idle_minutes"))
    hours = int(policy.value(session, "session_hours"))
    return Lifetimes(idle=timedelta(minutes=idle) if idle else None, absolute=timedelta(hours=hours))


def start_session(session: Session, user: User, ip: str | None, user_agent: str | None) -> tuple[LoginSession, str]:
    token = new_token()
    moment = now()
    row = LoginSession(
        user_id=user.id,
        token_hash=token_digest(token),
        created_at=moment,
        last_seen_at=moment,
        expires_at=moment + lifetimes(session).absolute,
        ip=ip,
        user_agent=(user_agent or "")[:AGENT_LENGTH] or None,
    )
    session.add(row)
    user.last_sign_in_at = moment
    session.flush()
    return row, token


def idle_session(row: LoginSession, limits: Lifetimes, moment: datetime) -> bool:
    return limits.idle is not None and moment - row.last_seen_at > limits.idle


def session_alive(row: LoginSession, limits: Lifetimes, moment: datetime) -> bool:
    ends = min(row.expires_at, row.created_at + limits.absolute)
    return ends > moment and not idle_session(row, limits, moment)


def checked_session(
    session: Session, token: str, used: bool = True
) -> tuple[LoginSession | None, str | None, int | None]:
    row = session.scalar(select(LoginSession).where(LoginSession.token_hash == token_digest(token)))
    if row is None:
        return None, None, None
    moment = now()
    limits = lifetimes(session)
    idle = idle_session(row, limits, moment)
    if not session_alive(row, limits, moment) or row.user.disabled:
        session.delete(row)
        if row.user.disabled:
            return None, None, None
        if idle and limits.idle is not None:
            return None, f"idle:{int(limits.idle.total_seconds() // 60)}", None
        return None, f"expired:{int(limits.absolute.total_seconds() // 3600)}", None
    if used and (moment - row.last_seen_at > touch_interval(limits) or ending(row, limits, moment)):
        row.last_seen_at = moment
    return row, None, idle_seconds_left(row, limits, moment)


def touch_interval(limits: Lifetimes) -> timedelta:
    return min(TOUCH_EVERY, limits.idle / 4) if limits.idle is not None else TOUCH_EVERY


def idle_seconds_left(row: LoginSession, limits: Lifetimes, moment: datetime) -> int | None:
    if limits.idle is None:
        return None
    return max(0, int((row.last_seen_at + limits.idle - moment).total_seconds()))


def ending(row: LoginSession, limits: Lifetimes, moment: datetime) -> bool:
    left = idle_seconds_left(row, limits, moment)
    return left is not None and left <= WARNED_FOR


def end_session(session: Session, token: str) -> None:
    session.execute(delete(LoginSession).where(LoginSession.token_hash == token_digest(token)))


def end_sessions(session: Session, user: User) -> None:
    session.execute(delete(LoginSession).where(LoginSession.user_id == user.id))


def end_other_sessions(session: Session, user: User, keep: int | None) -> list[int]:
    query = select(LoginSession).where(LoginSession.user_id == user.id)
    if keep is not None:
        query = query.where(LoginSession.id != keep)
    rows = list(session.scalars(query))
    moment = now()
    limits = lifetimes(session)
    ended = [row.id for row in rows if session_alive(row, limits, moment)]
    if rows:
        session.execute(delete(LoginSession).where(LoginSession.id.in_([row.id for row in rows])))
    return ended


def live_session_counts(session: Session, user_ids: Collection[int] | None = None) -> dict[int, int]:
    moment = now()
    limits = lifetimes(session)
    counts: dict[int, int] = {}
    query = select(LoginSession)
    if user_ids is not None:
        query = query.where(LoginSession.user_id.in_(user_ids))
    for row in session.scalars(query):
        if session_alive(row, limits, moment):
            counts[row.user_id] = counts.get(row.user_id, 0) + 1
    return counts


def ensure_csrf_key(session: Session) -> bytes:
    stored = read(session, CSRF_KEY)
    if not stored:
        stored = secrets.token_hex(32)
        write(session, CSRF_KEY, stored)
    return bytes.fromhex(stored)


def csrf_for(key: bytes, subject: str) -> str:
    return hmac.new(key, subject.encode(), hashlib.sha256).hexdigest()


def csrf_matches(key: bytes, subject: str, given: str | None) -> bool:
    return given is not None and hmac.compare_digest(csrf_for(key, subject).encode(), given.encode())


def local_for(session: Session, email: str) -> User | None:
    try:
        return find_local(session, normal_email(email))
    except AccountError:
        return None


def sign_in(session: Session, email: str, password: str, address: str | None) -> User:
    moment = now()
    place = address or ""
    typed = email.strip().lower()[:NAME_LENGTH]
    with throttle.one_check():
        attempt, locked = throttle.begin(session, place, typed, moment)
        if locked is not None:
            verify_password(password, None)
            minutes = throttle.minutes_until(moment, locked)
            raise SignInError(f"Too many failed sign-ins. Try again in {minutes} minutes.")
        user = local_for(session, email)
        known = verify_password(password, user.password_hash if user is not None else None)
    if user is None or not known:
        raise SignInError(WRONG)
    throttle.succeeded(session, attempt)
    if user.disabled:
        raise SignInError(TURNED_OFF)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    throttle.forget_failures(session, typed, place)
    return user


def issue_reset(user: User) -> str:
    if user.source != LOCAL:
        raise AccountError("Only local accounts have a password in minibrain")
    if user.disabled:
        raise AccountError("Turn the account on before sending it a password link")
    token = new_token()
    user.reset_hash = token_digest(token)
    user.reset_expires_at = now() + RESET_LIFETIME
    user.updated_at = now()
    return token


def redeem_reset(session: Session, token: str, password: str) -> User:
    digest = token_digest(token)
    user = session.scalar(select(User).where(User.reset_hash == digest))
    expired = user is None or user.reset_expires_at is None or user.reset_expires_at <= now()
    if user is None or expired or user.disabled:
        raise AccountError(SPENT_LINK)
    spent = session.execute(
        update(User)
        .where(User.id == user.id, User.reset_hash == digest)
        .values(reset_hash=None, reset_expires_at=None)
        .execution_options(synchronize_session=False)
    )
    if getattr(spent, "rowcount", 0) != 1:
        raise AccountError(SPENT_LINK)
    set_password(session, user, password)
    return user


def store_password(session: Session, user: User, password: str) -> None:
    check_strength(password)
    user.password_hash = hash_password(password)
    user.reset_hash = None
    user.reset_expires_at = None
    user.updated_at = now()
    if user.email:
        throttle.forget_failures(session, user.email)


def set_password(session: Session, user: User, password: str) -> None:
    store_password(session, user, password)
    end_sessions(session, user)


def check_current_password(session: Session, user: User, password: str, address: str | None) -> None:
    moment = now()
    place = address or ""
    typed = user.subject[:NAME_LENGTH]
    with throttle.one_check():
        attempt, locked = throttle.begin(session, place, typed, moment)
        if locked is not None:
            verify_password(password, None)
            minutes = throttle.minutes_until(moment, locked)
            raise throttle.TooManyAttempts(f"Too many wrong passwords. Try again in {minutes} minutes.")
        known = verify_password(password, user.password_hash)
    if not known:
        raise WrongPassword(WRONG_CURRENT)
    throttle.succeeded(session, attempt)


def change_password(
    session: Session, user: User, current: str, password: str, address: str | None, keep: int | None
) -> list[int]:
    if user.source != LOCAL:
        raise AccountError("Only local accounts have a password in minibrain")
    check_current_password(session, user, current, address)
    check_strength(password)
    if verify_password(password, user.password_hash):
        raise PasswordError(UNCHANGED)
    store_password(session, user, password)
    return end_other_sessions(session, user, keep)


def role_given(user: User, config: AuthConfig, default: Callable[[], Role | None]) -> tuple[Role | None, bool]:
    if config.lists_admin(user.email, user.subject):
        return Role.ADMIN, True
    mapped = config.mapped_role(list(user.groups or []))
    if mapped is not None:
        return mapped, True
    own = role_of(user.role)
    if own is not None or user.source == LOCAL or user.role == WITHHELD:
        return own, False
    return default(), False


def role_for(session: Session, user: User, config: AuthConfig) -> tuple[Role | None, bool]:
    return role_given(user, config, lambda: role_of(str(policy.value(session, "default_role"))))


def roles_for(session: Session, users: Iterable[User], config: AuthConfig) -> dict[int, Role | None]:
    default = role_of(str(policy.value(session, "default_role")))
    return {user.id: role_given(user, config, lambda: default)[0] for user in users}


def person_of(user: User, role: Role | None = None, locked: bool = False) -> Person:
    return Person(
        id=user.id,
        name=user.name,
        email=user.email,
        source=user.source,
        role=role,
        role_locked=locked,
        subject=user.subject,
    )


def person_for(session: Session, user: User, config: AuthConfig) -> Person:
    role, locked = role_for(session, user, config)
    return person_of(user, role, locked)


def unique_groups(items: Iterable[object]) -> list[str]:
    found: list[str] = []
    for item in items:
        group = str(item).strip()[:NAME_LENGTH]
        if group and group not in found:
            found.append(group)
            if len(found) == MAX_GROUPS:
                break
    return found


def groups_of(value: str | None) -> list[str]:
    return unique_groups((value or "").split(","))


def access_groups_of(user: User) -> list[str]:
    return sorted({*(user.access_groups or []), *(user.groups or [])})


def find_external(session: Session, source: str, subject: str) -> User | None:
    return session.scalar(select(User).where(User.source == source, User.subject == subject))


def role_value(role: Role | None) -> str | None:
    return role.value if role is not None else None


def access_of(person: Person) -> dict[str, str | None]:
    found: dict[str, str | None] = {"role": role_value(person.role)}
    if person.role is None:
        found["no_role"] = NO_ROLE
    return found


def provider_role_event(user: User, before: Role | None, after: Role | None) -> AuditEvent:
    person = person_of(user)
    detail = {
        "name": user.name,
        "from": role_value(before),
        "to": role_value(after),
        "sign_in": user.source,
        "groups": list(user.groups or []),
    }
    return AuditEvent(actor=person.actor, actor_id=person.id, action=PROVIDER_ROLE, target=person.actor, detail=detail)


def refresh_external(session: Session, config: AuthConfig, user: User, address: str | None, groups: list[str]) -> None:
    new_email = address != user.email and (address is not None or user.source == OIDC)
    new_groups = groups != list(user.groups or [])
    if not (new_email or new_groups):
        return
    before, _ = role_for(session, user, config)
    if new_email:
        user.email = address
    if new_groups:
        user.groups = groups
    after, _ = role_for(session, user, config)
    if after != before:
        session.add(provider_role_event(user, before, after))
    if (new_groups or before == Role.ADMIN) and after != Role.ADMIN:
        trim_keys_of(session, user.id, set(access_groups_of(user)), person_of(user).actor)


def external_user(
    session: Session,
    config: AuthConfig,
    source: str,
    subject: str,
    email: str | None,
    name: str | None,
    groups: list[str],
) -> tuple[User, bool]:
    address = (email or "").strip().lower()[:NAME_LENGTH] or None
    user = find_external(session, source, subject)
    if user is not None:
        refresh_external(session, config, user, address, groups)
        return user, False
    user = User(
        email=address,
        name=clean_name(name or "", subject),
        source=source,
        subject=subject,
        role=None,
        groups=groups,
        disabled=False,
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        found = find_external(session, source, subject)
        if found is None:
            raise
        return found, False
    return user, True


def users_by_handle(session: Session, handles: set[str]) -> dict[str, User]:
    if not handles:
        return {}
    pairs = [(source, subject) for source, _, subject in (h.partition(":") for h in handles) if source in (OIDC, PROXY)]
    condition = User.email.in_(handles)
    if pairs:
        condition = or_(condition, tuple_(User.source, User.subject).in_(pairs))
    found: dict[str, User] = {}
    for user in session.scalars(select(User).where(condition).order_by(User.id)):
        handle = handle_of(user.email, user.source, user.subject)
        if handle in handles:
            found.setdefault(handle, user)
    return found
