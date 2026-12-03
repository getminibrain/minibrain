import logging
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from minibrain import policy
from minibrain.api.access import IdentityDep, public, signed_in
from minibrain.api.deps import SessionDep
from minibrain.auth import throttle
from minibrain.auth.accounts import (
    LOCAL,
    OIDC,
    SESSION_COOKIE,
    TURNED_OFF,
    SignInError,
    access_of,
    claim_first_admin,
    commit_first_admin,
    create_local,
    csrf_for,
    end_session,
    external_user,
    lifetimes,
    password_accounts_exist,
    person_for,
    person_of,
    redeem_reset,
    role_value,
    sign_in,
    start_session,
)
from minibrain.auth.addresses import loopback_name
from minibrain.auth.config import AuthConfig
from minibrain.auth.first_run import SETUP_LINK, redeem_setup_token, setup_open
from minibrain.auth.identity import Person
from minibrain.auth.oidc import (
    PENDING_COOKIE,
    PENDING_PATH,
    PENDING_SECONDS,
    REASONS,
    TURNED_OFF_CODE,
    OidcClaims,
    OidcClient,
    OidcError,
    seal,
    unseal,
)
from minibrain.auth.roles import Role
from minibrain.auth.throttle import TooManyAttempts
from minibrain.registry.models import AuditEvent, LoginSession, User, now, peer_address
from minibrain.telemetry.usage import status as usage_status
from minibrain.versions import library_version

router = APIRouter(prefix="/api/auth")
log = logging.getLogger("minibrain.auth")

FAILED_ACTOR_LENGTH = 200
UNKNOWN = "unknown"
UNVERIFIED_EMAIL = "Not marked verified by the identity provider, so left out"
PROVIDER_ERRORS = {
    "access_denied": "denied",
    "login_required": "sign_in_there",
    "interaction_required": "sign_in_there",
    "consent_required": "sign_in_there",
    "account_selection_required": "sign_in_there",
    "server_error": "unavailable",
    "temporarily_unavailable": "unavailable",
}


class PersonInfo(BaseModel):
    id: int
    name: str
    email: str | None
    source: str
    role: Role | None
    role_locked: bool


class SignInMethods(BaseModel):
    local: bool = Field(
        default=True,
        description="Whether sign-in offers email and password: false with single sign-on and no account that has one",
    )
    oidc: str | None = None
    proxy: bool = False


class SessionInfo(BaseModel):
    setup: bool
    person: PersonInfo | None
    csrf_token: str | None
    methods: SignInMethods
    version: str | None = Field(description="The installed minibrain version, for signed-in people only")
    usage_statistics: bool = Field(description="Whether this install sends anonymous usage counts")
    install_name: str | None = Field(description="The name an admin gave this install, shown at sign-in")


class SignInBody(BaseModel):
    email: str = Field(max_length=FAILED_ACTOR_LENGTH)
    password: str = Field(max_length=1024)


class SetupBody(BaseModel):
    token: str = Field(max_length=200)
    email: str
    name: str = ""
    password: str


class ResetBody(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    password: str


def person_info(person: Person | None) -> PersonInfo | None:
    if person is None:
        return None
    return PersonInfo(
        id=person.id,
        name=person.name,
        email=person.email,
        source=person.source,
        role=person.role,
        role_locked=person.role_locked,
    )


def methods_of(request: Request, session: Session) -> SignInMethods:
    config: AuthConfig = request.app.state.auth
    return SignInMethods(
        local=config.oidc is None or password_accounts_exist(session),
        proxy=config.proxy is not None,
        oidc=config.oidc.label if config.oidc else None,
    )


def session_info(
    request: Request, session: Session, setup: bool, person: Person | None, csrf_subject: str | None
) -> SessionInfo:
    key: bytes = request.app.state.csrf_key
    return SessionInfo(
        setup=setup,
        person=person_info(person),
        csrf_token=csrf_for(key, csrf_subject) if csrf_subject else None,
        methods=methods_of(request, session),
        version=library_version("minibrain") if person is not None else None,
        usage_statistics=usage_status(session).on,
        install_name=str(policy.value(session, "install_name")) or None,
    )


def secure_cookie(request: Request) -> bool:
    if request.url.scheme == "https" or urlparse(request.headers.get("origin", "")).scheme == "https":
        return True
    return not loopback_name(request.url.hostname)


def set_session_cookie(request: Request, response: Response, token: str, seconds: int) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=seconds,
        httponly=True,
        secure=secure_cookie(request),
        samesite="lax",
        path="/",
    )


def clear_session_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=secure_cookie(request), samesite="lax", path="/")


def signed_in_info(
    request: Request, response: Response, session: SessionDep, user: User, noted: dict[str, Any] | None = None
) -> SessionInfo:
    row, token = start_session(session, user, peer_address(), request.headers.get("user-agent"))
    audit_sign_in(session, user, row, noted or {})
    session.commit()
    set_session_cookie(request, response, token, int(lifetimes(session).absolute.total_seconds()))
    person = person_for(session, user, request.app.state.auth)
    return session_info(request, session, False, person, f"session:{row.token_hash}")


def audit_sign_in(session: SessionDep, user: User, row: LoginSession, noted: dict[str, Any]) -> None:
    person = person_of(user)
    detail = {"sign_in": user.source, "session": row.id} | noted
    session.add(
        AuditEvent(actor=person.actor, actor_id=person.id, action="auth.sign_in", target=person.actor, detail=detail)
    )


@router.get("/session", dependencies=[Depends(public)], summary="Read the current session")
def current_session(request: Request, session: SessionDep, found: IdentityDep) -> SessionInfo:
    setup = found.person is None and setup_open(session, request.app.state.auth)
    return session_info(request, session, setup, found.person, found.csrf_subject)


@router.post("/login", dependencies=[Depends(public)], summary="Sign in with a password")
def login(body: SignInBody, request: Request, response: Response, session: SessionDep) -> SessionInfo:
    try:
        user = sign_in(session, body.email, body.password, peer_address())
    except SignInError as error:
        typed = body.email.strip().lower()[:FAILED_ACTOR_LENGTH] or UNKNOWN
        detail = {"sign_in": LOCAL, "reason": str(error)}
        session.add(AuditEvent(actor=typed, action="auth.sign_in_failed", target=typed, detail=detail))
        session.commit()
        raise
    return signed_in_info(request, response, session, user)


@router.post("/logout", status_code=204, dependencies=[Depends(signed_in)], summary="Sign out")
def logout(request: Request, response: Response, session: SessionDep, found: IdentityDep) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    person = found.person
    if token:
        end_session(session, token)
    if person is not None:
        session.add(
            AuditEvent(actor=person.actor, actor_id=person.id, action="auth.sign_out", target=person.actor, detail={})
        )
    session.commit()
    clear_session_cookie(request, response)


@router.post("/setup", dependencies=[Depends(public)], summary="Create the first admin from a setup link")
def setup(body: SetupBody, request: Request, response: Response, session: SessionDep) -> SessionInfo:
    claim_first_admin(session)
    redeem_setup_token(session, body.token)
    user = create_local(session, body.email, body.name, Role.ADMIN, body.password)
    person = person_of(user)
    detail = {"name": user.name, "role": Role.ADMIN.value, "source": LOCAL, "first_admin": True, "via": SETUP_LINK}
    session.add(
        AuditEvent(actor=person.actor, actor_id=person.id, action="account.create", target=person.actor, detail=detail)
    )
    commit_first_admin(session)
    return signed_in_info(request, response, session, user)


@router.post("/reset", dependencies=[Depends(public)], summary="Set a password from a reset link")
def reset(body: ResetBody, request: Request, response: Response, session: SessionDep) -> SessionInfo:
    user = redeem_reset(session, body.token, body.password)
    person = person_of(user)
    session.add(
        AuditEvent(actor=person.actor, actor_id=person.id, action="account.password", target=person.actor, detail={})
    )
    session.flush()
    return signed_in_info(request, response, session, user)


def oidc_client(request: Request) -> OidcClient:
    client: OidcClient | None = request.app.state.oidc
    if client is None:
        raise OidcError("Single sign-on is not set up on this install", "not_set_up")
    return client


def callback_url(request: Request, client: OidcClient) -> str:
    return client.config.redirect_url or str(request.url_for("oidc_callback"))


def failed_sign_in(session: Session, failure: OidcError, person: Person | None = None) -> RedirectResponse:
    log.warning("single sign-on failed (%s): %s", failure.code, failure)
    if failure.code in REASONS:
        audit_sso_failure(session, failure.code, person)
    response = RedirectResponse(f"/?sign_in_error={failure.code}", status_code=303)
    response.delete_cookie(PENDING_COOKIE, path=PENDING_PATH)
    return response


def audit_sso_failure(session: Session, code: str, person: Person | None) -> None:
    moment = now()
    place = peer_address() or ""
    throttle.forget_old(session, moment)
    try:
        throttle.check_address(session, place, moment)
    except TooManyAttempts:
        log.warning("single sign-on failures from %s are over the limit; not audited until it clears", place)
        return
    throttle.record(session, place, "", moment)
    actor = person.actor if person is not None else UNKNOWN
    detail = {"sign_in": OIDC, "reason": REASONS[code], "code": code}
    session.add(
        AuditEvent(
            actor=actor,
            actor_id=person.id if person is not None else None,
            action="auth.sign_in_failed",
            target=actor,
            detail=detail,
        )
    )
    session.commit()


def sso_noted(person: Person, claims: OidcClaims) -> dict[str, Any]:
    noted: dict[str, Any] = access_of(person)
    if claims.unverified_email:
        noted["email_unverified"] = UNVERIFIED_EMAIL
    return noted


def provider_error(error: str, description: str) -> OidcError:
    if not error:
        return OidcError("The identity provider sent no sign-in code", "no_code")
    told = f"{error[:100]}: {description[:300]}" if description else error[:100]
    return OidcError(f"The identity provider sent an error: {told!r}", PROVIDER_ERRORS.get(error, "refused"))


@router.get(
    "/oidc/start", dependencies=[Depends(public)], response_class=RedirectResponse, summary="Start single sign-on"
)
def oidc_start(request: Request, session: SessionDep, next: str = "/") -> RedirectResponse:
    try:
        client = oidc_client(request)
        url, pending = client.start(callback_url(request, client), next)
    except OidcError as error:
        return failed_sign_in(session, error)
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(
        PENDING_COOKIE,
        seal(request.app.state.csrf_key, pending),
        max_age=PENDING_SECONDS,
        httponly=True,
        secure=secure_cookie(request),
        samesite="lax",
        path=PENDING_PATH,
    )
    return response


@router.get(
    "/oidc/callback",
    dependencies=[Depends(public)],
    response_class=RedirectResponse,
    name="oidc_callback",
    summary="Finish single sign-on",
)
def oidc_callback(
    request: Request,
    session: SessionDep,
    code: str = "",
    state: str = "",
    error: str = "",
    error_description: str = "",
) -> RedirectResponse:
    try:
        client = oidc_client(request)
        if error or not code:
            raise provider_error(error, error_description)
        pending = unseal(request.app.state.csrf_key, request.cookies.get(PENDING_COOKIE))
        claims = client.finish(callback_url(request, client), pending, code, state)
    except OidcError as failure:
        return failed_sign_in(session, failure)
    config: AuthConfig = request.app.state.auth
    user, created = external_user(session, config, OIDC, claims.subject, claims.email, claims.name, claims.groups)
    person = person_for(session, user, config)
    if created:
        detail = {"name": user.name, "source": OIDC, "groups": list(user.groups or []), "role": role_value(person.role)}
        session.add(
            AuditEvent(
                actor=person.actor, actor_id=person.id, action="account.create", target=person.actor, detail=detail
            )
        )
    if user.disabled:
        session.commit()
        return failed_sign_in(session, OidcError(TURNED_OFF, TURNED_OFF_CODE), person)
    response = RedirectResponse(pending.next, status_code=303)
    signed_in_info(request, response, session, user, sso_noted(person, claims))
    response.delete_cookie(PENDING_COOKIE, path=PENDING_PATH)
    return response
