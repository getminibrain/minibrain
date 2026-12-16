from collections.abc import Collection, Iterator
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, SQLColumnExpression, String, func, literal, or_, select
from sqlalchemy.orm import Session

from minibrain import policy
from minibrain.api.access import admin
from minibrain.api.deps import AuthDep, SessionDep
from minibrain.api.keys import revoke_keys_of
from minibrain.api.schemas import AccessGroup
from minibrain.api.sorting import CURSOR_PATTERN, FILTER_VALUES, Keyset, Order, keyset_rows
from minibrain.auth.accounts import (
    LOCAL,
    AccountError,
    access_groups_of,
    clean_name,
    create_local,
    end_sessions,
    get_user,
    issue_reset,
    live_session_counts,
    person_for,
    person_of,
    role_given,
    roles_for,
)
from minibrain.auth.config import AuthConfig
from minibrain.auth.email_trust import email_trusted
from minibrain.auth.identity import current_actor, current_person
from minibrain.auth.key_groups import trim_keys_of
from minibrain.auth.roles import WITHHELD, Role, role_of
from minibrain.registry.models import ApiKey, AuditEvent, User, now

router = APIRouter(prefix="/api/accounts")

RESET_PATH = "/reset-password"
ROLE_LOCKED = "This role comes from the identity provider's groups and is set in minibrain.yaml"
ADMIN_LISTED = "This person is listed in auth.admins in minibrain.yaml, so they stay an admin"
LAST_ADMIN = "Keep at least one admin: give someone else the Admin role first"
RoleChoice = Literal["viewer", "builder", "admin", "none"]
AccountStatus = Literal["active", "invited", "no_role", "off"]
AccountSort = Literal["name", "source", "last", "created"]
BULK_MAX = 500
PEOPLE_PAGE = 50
PEOPLE_PAGE_MAX = 200
NEVER = datetime(1970, 1, 1, tzinfo=UTC)


class AccountInfo(BaseModel):
    id: int
    email: str | None
    name: str
    source: str
    role: Role | None
    role_locked: bool
    admin_listed: bool = False
    groups: list[str] = Field(description="The groups the identity provider sent at the last sign-in.")
    access_groups: list[str] = Field(
        description="The access groups an admin gave the account. It reads documents in these and in its provider "
        "groups, and documents with no access group; admins read every document."
    )
    disabled: bool
    password_set: bool
    link_pending: bool
    sessions: int
    api_keys: int
    last_sign_in_at: datetime | None
    created_at: datetime


class RoleMapping(BaseModel):
    group: str
    role: Role


class AccountsInfo(BaseModel):
    people: list[AccountInfo] = Field(description="One page of accounts in the order asked for.")
    next_cursor: str | None = Field(description="Pass as cursor for the next page; null on the last page.")
    total: int = Field(description="Accounts that match q, role and status, across every page.")
    all: int = Field(default=0, description="Every account, whatever the filters.")
    roles: dict[str, int] = Field(
        default_factory=dict, description="Accounts per role (viewer, builder, admin, none) that match q and status."
    )
    statuses: dict[str, int] = Field(
        default_factory=dict, description="Accounts per status (active, invited, no_role, off) that match q and role."
    )
    groups: list[str] = Field(default=[], description="Every access group given to an account, for picking.")
    mapping: list[RoleMapping]
    default_role: RoleChoice
    default_role_locked: bool
    proxy_addresses: list[str]
    oidc_issuer: str | None
    oidc_groups_claim: str | None
    oidc_trust_email: bool


class AccountCreate(BaseModel):
    email: str
    name: str = ""
    role: Role


class AccountUpdate(BaseModel):
    role: RoleChoice | None = None
    disabled: bool | None = None
    name: str | None = None
    access_groups: list[AccessGroup] | None = Field(default=None, max_length=50)


class AccountsBulk(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=BULK_MAX)
    role: RoleChoice | None = None
    disabled: bool | None = None


class BulkRefusal(BaseModel):
    id: int
    name: str
    reason: str


class BulkResult(BaseModel):
    changed: int = Field(description="Accounts changed.")
    unchanged: int = Field(description="Accounts already as asked.")
    refused: list[BulkRefusal] = Field(description="Accounts left as they were, each with why.")


class PasswordLink(BaseModel):
    account: AccountInfo
    path: str
    expires_at: datetime


def key_counts(session: Session, user_id: int | None = None, user_ids: Collection[int] | None = None) -> dict[int, int]:
    query = select(ApiKey.created_by_id, func.count()).group_by(ApiKey.created_by_id)
    if user_id is not None:
        query = query.where(ApiKey.created_by_id == user_id)
    if user_ids is not None:
        query = query.where(ApiKey.created_by_id.in_(user_ids))
    return {owner: count for owner, count in session.execute(query) if owner is not None}


def account_info(session: Session, config: AuthConfig, user: User, sessions: int, keys: int) -> AccountInfo:
    person = person_for(session, user, config)
    pending = user.reset_expires_at is not None and user.reset_expires_at > now()
    return AccountInfo(
        id=user.id,
        email=user.email,
        name=user.name,
        source=user.source,
        role=person.role,
        role_locked=person.role_locked,
        admin_listed=config.lists_admin(user.email, user.subject),
        groups=list(user.groups or []),
        access_groups=list(user.access_groups or []),
        disabled=user.disabled,
        password_set=user.password_hash is not None,
        link_pending=pending,
        sessions=sessions,
        api_keys=keys,
        last_sign_in_at=user.last_sign_in_at,
        created_at=user.created_at,
    )


def one_account(session: Session, config: AuthConfig, user: User) -> AccountInfo:
    sessions = live_session_counts(session).get(user.id, 0)
    return account_info(session, config, user, sessions, key_counts(session, user.id).get(user.id, 0))


def cleaned(name: str | None) -> str:
    return clean_name(name or "", "")


def audit(session: Session, action: str, user: User, detail: dict[str, Any]) -> None:
    target = person_of(user).actor
    session.add(AuditEvent(actor=current_actor(), action=action, target=target, detail={"name": user.name} | detail))


def password_link(
    session: Session, config: AuthConfig, user: User, action: str, detail: dict[str, Any]
) -> PasswordLink:
    token = issue_reset(user)
    expires = user.reset_expires_at or now()
    audit(session, action, user, detail | {"link_expires_at": expires.isoformat()})
    session.commit()
    account = one_account(session, config, user)
    return PasswordLink(account=account, path=f"{RESET_PATH}#token={token}", expires_at=expires)


def other_accounts(session: Session, user: User) -> Iterator[User]:
    others = select(User).where(User.id != user.id, User.disabled.is_(False))
    yield from session.scalars(others.where(User.role == Role.ADMIN.value))
    yield from session.scalars(others.where(or_(User.role.is_(None), User.role != Role.ADMIN.value)))


def is_last_admin(session: Session, config: AuthConfig, user: User) -> bool:
    default = role_of(str(policy.value(session, "default_role")))

    def held(found: User) -> Role | None:
        return role_given(found, config, lambda: default)[0]

    if user.disabled or held(user) != Role.ADMIN:
        return False
    return not any(held(found) == Role.ADMIN for found in other_accounts(session, user))


def lowered_name() -> ColumnElement[str]:
    return func.lower(User.name, type_=String)


ACCOUNT_SORTS: dict[str, tuple[SQLColumnExpression[Any], ...]] = {
    "name": (lowered_name(), User.id),
    "source": (User.source, lowered_name(), User.id),
    "last": (func.coalesce(User.last_sign_in_at, literal(NEVER, User.last_sign_in_at.type)), User.id),
    "created": (User.created_at, User.id),
}


def account_status(user: User, role: Role | None, moment: datetime) -> AccountStatus:
    if user.disabled:
        return "off"
    if user.reset_expires_at is not None and user.reset_expires_at > moment and user.password_hash is None:
        return "invited"
    return "no_role" if role is None else "active"


def role_key(role: Role | None) -> str:
    return role.value if role is not None else "none"


def facets_of(session: Session, config: AuthConfig, where: list[ColumnElement[bool]]) -> dict[int, tuple[str, str]]:
    users = list(session.scalars(select(User).where(*where)))
    roles = roles_for(session, users, config)
    moment = now()
    return {user.id: (role_key(roles[user.id]), account_status(user, roles[user.id], moment)) for user in users}


def tally(found: dict[int, tuple[str, str]], position: int, keep: Collection[str], other: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    for facets in found.values():
        if not keep or facets[other] in keep:
            counts[facets[position]] = counts.get(facets[position], 0) + 1
    return counts


def given_groups(session: Session) -> list[str]:
    found: set[str] = set()
    for groups in session.scalars(select(User.access_groups).where(User.access_groups.is_not(None))):
        found.update(groups or [])
    return sorted(found)


def account_match(q: str) -> list[ColumnElement[bool]]:
    term = q.strip()
    if not term:
        return []
    return [or_(User.name.icontains(term, autoescape=True), User.email.icontains(term, autoescape=True))]


@router.get(
    "",
    dependencies=[Depends(admin)],
    summary="List accounts",
    description="A page of accounts, by name unless sort says otherwise, with the install's sign-in settings. "
    "q matches the name or email; role and status keep only those, and each can repeat. A role set by the "
    "identity provider's groups or auth.admins counts as that role.",
)
def accounts(
    session: SessionDep,
    config: AuthDep,
    q: Annotated[str, Query(max_length=200)] = "",
    role: Annotated[list[RoleChoice] | None, Query(max_length=FILTER_VALUES)] = None,
    status: Annotated[list[AccountStatus] | None, Query(max_length=FILTER_VALUES)] = None,
    sort: AccountSort = "name",
    order: Order = "asc",
    limit: Annotated[int, Query(ge=1)] = PEOPLE_PAGE,
    cursor: Annotated[str | None, Query(pattern=CURSOR_PATTERN)] = None,
) -> AccountsInfo:
    where = account_match(q)
    roles, statuses = set(role or []), set(status or [])
    facets = facets_of(session, config, where)
    if roles or statuses:
        kept = [
            key
            for key, (held, state) in facets.items()
            if (not roles or held in roles) and (not statuses or state in statuses)
        ]
        where.append(User.id.in_(kept))
    keyset = Keyset(columns=ACCOUNT_SORTS[sort], descending=order == "desc")
    found = keyset_rows(session, select(User).where(*where), keyset, cursor, min(limit, PEOPLE_PAGE_MAX))
    people: list[User] = [row[0] for row in found.rows]
    ids = [user.id for user in people]
    counts = live_session_counts(session, ids)
    keys = key_counts(session, user_ids=ids)
    proxy = config.proxy
    return AccountsInfo(
        people=[account_info(session, config, user, counts.get(user.id, 0), keys.get(user.id, 0)) for user in people],
        next_cursor=keyset.encode(found.last) if found.more and found.last is not None else None,
        total=session.scalar(select(func.count()).select_from(User).where(*where)) or 0,
        all=session.scalar(select(func.count()).select_from(User)) or 0,
        roles=tally(facets, 0, statuses, 1),
        statuses=tally(facets, 1, roles, 0),
        groups=given_groups(session),
        mapping=[RoleMapping(group=group, role=role) for group, role in sorted(config.roles.items())],
        default_role=policy.value(session, "default_role"),
        default_role_locked="default_role" in policy.locked_sources(),
        proxy_addresses=[str(network) for network in proxy.networks] if proxy else [],
        oidc_issuer=config.oidc.issuer if config.oidc else None,
        oidc_groups_claim=config.oidc.groups_claim if config.oidc else None,
        oidc_trust_email=email_trusted(config),
    )


@router.post("", status_code=201, dependencies=[Depends(admin)], summary="Add an account")
def add_account(body: AccountCreate, session: SessionDep, config: AuthDep) -> PasswordLink:
    user = create_local(session, body.email, body.name, body.role)
    return password_link(session, config, user, "account.create", {"role": body.role.value, "source": LOCAL})


def change_role(session: Session, config: AuthConfig, user: User, choice: RoleChoice) -> tuple[Any, Any] | None:
    wanted = role_of(choice)
    value = wanted.value if wanted else None if user.source == LOCAL else WITHHELD
    if config.lists_admin(user.email, user.subject):
        raise AccountError(ADMIN_LISTED)
    person = person_for(session, user, config)
    if person.role_locked:
        raise AccountError(ROLE_LOCKED)
    if value == user.role:
        return None
    if wanted != Role.ADMIN and is_last_admin(session, config, user):
        raise AccountError(LAST_ADMIN)
    before = user.role
    user.role = value
    if person.role == Role.ADMIN and wanted != Role.ADMIN:
        trim_keys_of(session, user.id, set(access_groups_of(user)), current_actor())
    return before, value


def change_disabled(session: Session, config: AuthConfig, user: User, disabled: bool) -> tuple[Any, Any] | None:
    if disabled == user.disabled:
        return None
    me = current_person()
    if disabled and me is not None and me.id == user.id:
        raise AccountError("You cannot turn off your own account")
    if disabled and is_last_admin(session, config, user):
        raise AccountError(LAST_ADMIN)
    user.disabled = disabled
    if disabled:
        end_sessions(session, user)
        revoke_keys_of(session, user.id)
    return not disabled, disabled


def change_access_groups(session: Session, config: AuthConfig, user: User, wanted: list[str]) -> tuple[Any, Any] | None:
    before = list(user.access_groups or [])
    after = sorted({group.strip() for group in wanted if group.strip()})
    if after == before:
        return None
    user.access_groups = after or None
    if person_for(session, user, config).role != Role.ADMIN:
        trim_keys_of(session, user.id, set(access_groups_of(user)), current_actor())
    return before, after


@router.patch(
    "/{account_id}", dependencies=[Depends(admin)], summary="Change an account's role, status or access groups"
)
def update_account(account_id: int, body: AccountUpdate, session: SessionDep, config: AuthDep) -> AccountInfo:
    user = get_user(session, account_id)
    changes: dict[str, tuple[Any, Any]] = {}
    name = cleaned(body.name)
    if name and name != user.name:
        changes["name"] = (user.name, name)
        user.name = name
    if body.role is not None and (changed := change_role(session, config, user, body.role)):
        changes["role"] = changed
    if body.disabled is not None and (changed := change_disabled(session, config, user, body.disabled)):
        changes["disabled"] = changed
    if body.access_groups is not None and (changed := change_access_groups(session, config, user, body.access_groups)):
        changes["access_groups"] = changed
    if changes:
        user.updated_at = now()
        detail = {"from": {key: value[0] for key, value in changes.items()}}
        audit(session, "account.update", user, detail | {"to": {key: value[1] for key, value in changes.items()}})
    session.commit()
    return one_account(session, config, user)


@router.post(
    "/bulk",
    dependencies=[Depends(admin)],
    summary="Change the role of, turn off or turn on many accounts",
    description=f"Up to {BULK_MAX} accounts at once. Each change is checked as PATCH checks it, so an account whose "
    "role comes from minibrain.yaml, your own account and the last admin are left as they were and listed with "
    "why; the others change. Turning an account off signs it out and deletes the API keys it created.",
)
def bulk_update(body: AccountsBulk, session: SessionDep, config: AuthDep) -> BulkResult:
    changed, unchanged, refused = 0, 0, []
    for account_id in dict.fromkeys(body.ids):
        user = get_user(session, account_id)
        changes: dict[str, tuple[Any, Any]] = {}
        step = session.begin_nested()
        try:
            if body.role is not None and (found := change_role(session, config, user, body.role)):
                changes["role"] = found
            if body.disabled is not None and (found := change_disabled(session, config, user, body.disabled)):
                changes["disabled"] = found
        except AccountError as error:
            step.rollback()
            refused.append(BulkRefusal(id=user.id, name=user.email or user.name, reason=str(error)))
            continue
        if not changes:
            step.commit()
            unchanged += 1
            continue
        changed += 1
        user.updated_at = now()
        detail = {"from": {key: value[0] for key, value in changes.items()}, "bulk": True}
        audit(session, "account.update", user, detail | {"to": {key: value[1] for key, value in changes.items()}})
        step.commit()
    session.commit()
    return BulkResult(changed=changed, unchanged=unchanged, refused=refused)


@router.post("/{account_id}/password-link", dependencies=[Depends(admin)], summary="Make a password reset link")
def reset_password(account_id: int, session: SessionDep, config: AuthDep) -> PasswordLink:
    return password_link(session, config, get_user(session, account_id), "account.reset", {})
