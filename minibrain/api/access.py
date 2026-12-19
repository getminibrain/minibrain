import hmac
from dataclasses import dataclass, replace
from functools import partial
from typing import Annotated, Any

import anyio
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.requests import cookie_parser
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from minibrain.auth.accounts import CSRF_HEADER, SESSION_COOKIE, csrf_matches
from minibrain.auth.addresses import ip_of
from minibrain.auth.clients import CLIENT_HEADER
from minibrain.auth.config import AuthConfig
from minibrain.auth.gate import Identity, RequestFacts, identify
from minibrain.auth.hosts import KnownHosts
from minibrain.auth.identity import CURRENT, Person, current_role
from minibrain.auth.key_access import CURRENT_KEY, KEY_SIGN_IN, bearer_token, current_key
from minibrain.auth.roles import LABELS, Role, allows
from minibrain.body_gate import INTERNAL_PREFIX
from minibrain.gateway.front_door import FRONT_DOOR_HEADER
from minibrain.registry.models import KEY_IN_USE, SIGNED_IN

API_PREFIX = "/api/"
VIA_PROXY = "minibrain.via_proxy"
FORWARDED_SCHEMES = {"http": ("http", "https"), "websocket": ("ws", "wss")}
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
PUBLIC_PATHS = frozenset(
    {
        "/api/auth/session",
        "/api/auth/login",
        "/api/auth/setup",
        "/api/auth/reset",
        "/api/auth/oidc/start",
        "/api/auth/oidc/callback",
    }
)
SIGN_IN_NEEDED = "Sign in to use minibrain"
SIGNED_OUT_HEADER = "X-Signed-Out"
SIGNED_OUT_IN_HEADER = "X-Signed-Out-In"
BACKGROUND_HEADER = "x-minibrain-background"
CSRF_MISSING = "This request has no valid CSRF token. Reload the page and try again."
NO_ROLE = "You do not have access yet. Ask an admin to give you a role."
CONTENT_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
SECURITY_HEADERS = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"content-security-policy", CONTENT_POLICY.encode()),
    (b"referrer-policy", b"same-origin"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), hid=()"),
)
TRANSPORT_SECURITY = (b"strict-transport-security", b"max-age=31536000")
NOT_STORED = (b"cache-control", b"no-store")
PRIVATE_PREFIXES = (API_PREFIX, "/v1/", "/mcp")
MISDIRECTED = 421
POLICY_VIOLATION = 1008
UNKNOWN_HOST = "minibrain does not answer to this host name. An admin lists the names it answers to in server.hosts."


def forwarded_client(value: str | None, auth: AuthConfig) -> str | None:
    hops = [hop.strip() for hop in (value or "").split(",") if hop.strip()]
    for hop in reversed(hops):
        if not auth.forwards(hop):
            return hop if ip_of(hop) is not None else None
    return hops[0] if hops else None


def through_front_door(scope: Scope, key: str) -> Scope:
    headers = Headers(scope=scope)
    given = headers.get(FRONT_DOOR_HEADER)
    if given is None or not hmac.compare_digest(given.encode(), key.encode()):
        return scope
    hops = [hop.strip() for hop in ",".join(headers.getlist("x-forwarded-for")).split(",") if hop.strip()]
    peer = hops.pop() if hops else None
    dropped = {b"x-forwarded-for", FRONT_DOOR_HEADER.encode()}
    raw = [(name, value) for name, value in scope["headers"] if name.lower() not in dropped]
    if hops:
        raw.append((b"x-forwarded-for", ", ".join(hops).encode("latin-1")))
    found = dict(scope)
    found["headers"] = raw
    if peer:
        found["client"] = (peer, 0)
    return found


class KnownHost:
    def __init__(self, app: ASGIApp, hosts: KnownHosts) -> None:
        self.app = app
        self.hosts = hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] not in ("http", "websocket")
            or scope["path"].startswith(INTERNAL_PREFIX)
            or self.hosts.allows(Headers(scope=scope).get("host"))
        ):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": POLICY_VIOLATION})
            return
        await JSONResponse({"detail": UNKNOWN_HOST}, status_code=MISDIRECTED)(scope, receive, send)


class TrustedProxy:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        key = getattr(scope["app"].state, "front_door_key", None) if scope["type"] in ("http", "websocket") else None
        if key:
            scope = through_front_door(scope, key)
        auth: AuthConfig | None = scope["app"].state.auth if scope["type"] in ("http", "websocket") else None
        client = scope.get("client")
        if auth is not None and client and auth.forwards(client[0]):
            headers = Headers(scope=scope)
            scope = dict(scope)
            scope[VIA_PROXY] = auth.proxy is not None and auth.proxy.trusts(client[0])
            forwarded = forwarded_client(", ".join(headers.getlist("x-forwarded-for")), auth)
            if forwarded:
                scope["client"] = (forwarded, 0)
            scheme = ",".join(headers.getlist("x-forwarded-proto")).split(",")[-1].strip().lower()
            if scheme in FORWARDED_SCHEMES[scope["type"]]:
                scope["scheme"] = scheme
        await self.app(scope, receive, send)


def facts_of(scope: Scope) -> RequestFacts:
    headers = Headers(scope=scope)
    cookies = cookie_parser(headers.get("cookie", ""))
    return RequestFacts(
        path=scope["path"],
        method=scope["method"],
        token=cookies.get(SESSION_COOKIE) or None,
        csrf=headers.get(CSRF_HEADER),
        via_proxy=bool(scope.get(VIA_PROXY)),
        headers={name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope["headers"]},
        bearer=bearer_token(headers.get("authorization")),
        client=headers.get(CLIENT_HEADER),
        background=headers.get(BACKGROUND_HEADER, "").strip() == "1",
    )


def resolve(state: Any, facts: RequestFacts) -> Identity:
    with state.sessions() as session:
        found = identify(session, facts, state.auth)
        session.commit()
    return found


def still_allowed(state: Any, facts: RequestFacts, level: Role) -> bool:
    with state.sessions() as session:
        person = identify(session, replace(facts, background=True), state.auth).person
    return person is not None and person.role is not None and allows(person.role, level)


def refusal(found: Identity, facts: RequestFacts, key: bytes) -> tuple[int, str] | None:
    if found.unknown is not None:
        return 401, found.unknown
    if found.refused is not None:
        return 403, found.refused
    if found.key is not None:
        return None
    if facts.path in PUBLIC_PATHS:
        return None
    if found.person is None:
        return 401, SIGN_IN_NEEDED
    unsafe = facts.method not in SAFE_METHODS
    if unsafe and (found.csrf_subject is None or not csrf_matches(key, found.csrf_subject, facts.csrf)):
        return 403, CSRF_MISSING
    return None


def with_header(send: Send, name: str, value: str) -> Send:
    async def sending(message: Message) -> None:
        if message["type"] == "http.response.start":
            headers = list(message.get("headers", []))
            headers.append((name.lower().encode("latin-1"), value.encode("latin-1")))
            message = {**message, "headers": headers}
        await send(message)

    return sending


class SecurityHeaders:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        wanted = (
            *SECURITY_HEADERS,
            *((TRANSPORT_SECURITY,) if scope.get("scheme") == "https" else ()),
            *((NOT_STORED,) if scope["path"].startswith(PRIVATE_PREFIXES) else ()),
        )

        async def sending(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                headers += [pair for pair in wanted if pair[0] not in present]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, sending)


class Identify:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(API_PREFIX):
            await self.app(scope, receive, send)
            return
        state = scope["app"].state
        facts = facts_of(scope)
        found = await anyio.to_thread.run_sync(partial(resolve, state, facts))
        refused = refusal(found, facts, state.csrf_key)
        ended = {SIGNED_OUT_HEADER: found.ended} if found.ended else None
        if refused is not None:
            response = JSONResponse(status_code=refused[0], content={"detail": refused[1]}, headers=ended)
            await response(scope, receive, send)
            return
        if ended is not None:
            send = with_header(send, SIGNED_OUT_HEADER, found.ended or "")
        if found.idle_left is not None:
            send = with_header(send, SIGNED_OUT_IN_HEADER, str(found.idle_left))
        scope.setdefault("state", {})["identity"] = found
        person = found.person
        source = KEY_SIGN_IN if found.key is not None else person.source if person is not None else ""
        signed_in = (person.actor, source, person.id) if person is not None else None
        person_token = CURRENT.set(person)
        signed_token = SIGNED_IN.set(signed_in)
        key_token = KEY_IN_USE.set(found.key.audit_detail() if found.key is not None else None)
        current_token = CURRENT_KEY.set(found.key)
        try:
            await self.app(scope, receive, send)
        finally:
            CURRENT_KEY.reset(current_token)
            KEY_IN_USE.reset(key_token)
            SIGNED_IN.reset(signed_token)
            CURRENT.reset(person_token)


def identity_of(request: Request) -> Identity:
    found = getattr(request.state, "identity", None)
    if found is None:
        raise HTTPException(status_code=401, detail=SIGN_IN_NEEDED)
    return found


@dataclass(frozen=True)
class Guard:
    level: Role | None
    public: bool = False

    @property
    def name(self) -> str:
        if self.public:
            return "public"
        return self.level.value if self.level is not None else "signed_in"

    def __call__(self, request: Request) -> Person | None:
        found = identity_of(request)
        if self.public:
            return found.person
        person = found.person
        if person is None:
            raise HTTPException(status_code=401, detail=SIGN_IN_NEEDED)
        if self.level is None:
            return person
        if person.role is None:
            raise HTTPException(status_code=403, detail=NO_ROLE)
        if not allows(person.role, self.level):
            raise HTTPException(status_code=403, detail=f"This needs the {LABELS[self.level]} role")
        return person


def sees_rows() -> bool:
    key = current_key()
    return allows(current_role(), Role.BUILDER) and (key is None or key.reads_rows)


public = Guard(level=None, public=True)
signed_in = Guard(level=None)
viewer = Guard(level=Role.VIEWER)
builder = Guard(level=Role.BUILDER)
admin = Guard(level=Role.ADMIN)

IdentityDep = Annotated[Identity, Depends(identity_of)]
