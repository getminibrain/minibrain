import hmac
from collections.abc import Callable, Container
from enum import Enum
from functools import partial

import anyio
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from minibrain.auth import join_requests, join_tokens
from minibrain.auth.engine_tokens import behind, signed_claim
from minibrain.auth.join_requests import MACHINE_PREFIX
from minibrain.auth.join_tokens import INVALID_GATEWAY, INVALID_WORKER, LOCAL_KEY_FILE, find, is_join_token
from minibrain.auth.key_access import UNKNOWN_KEY, bearer_token
from minibrain.body_limit import (
    BODY_METHODS,
    MIB,
    OPENAI_PREFIX,
    STREAMED_PREFIXES,
    UPLOAD_PATHS,
    BodyTooLarge,
    declared_length,
    too_large_response,
)
from minibrain.gateway.errors import RELAY_ONLY, OpenAIError
from minibrain.mcp.http import MCP_PATH, NO_KEY
from minibrain.registry.models import ApiKey, JoinRequest, now
from minibrain.registry.service import KEY_PREFIX, token_digest
from minibrain.settings import Settings
from minibrain.upstream.forward import UPSTREAM_PREFIX

PUBLIC_LIMIT = 64 * 1024
LARGE_BODY = MIB
LARGE_AT_ONCE = 4
LARGE_WAIT_SECONDS = 5.0
GATED_PREFIXES = ("/v1/", "/internal/", "/mcp", "/api/")
INTERNAL_PREFIX = "/internal/"
RELAY_PREFIX = "/internal/relay/"
WORKER_PREFIX = "/internal/worker/"
GATEWAY_PREFIX = "/internal/gateway/"
JOIN_PREFIX = "/internal/join/"
PUBLIC_BODIES = frozenset({"/api/auth/login", "/api/auth/setup", "/api/auth/reset", "/internal/join/requests"})
UNKNOWN = "This request's credential is missing or unknown"
CHALLENGE = {"WWW-Authenticate": 'Bearer realm="minibrain"'}
BUSY = "This server is reading as many large requests as it takes at once; try again in 5 s."


class Credential(Enum):
    KNOWN = "known"
    LAPSED = "lapsed"
    UNKNOWN = "unknown"


Known = Callable[[Scope, str], Credential]


def gated(path: str) -> bool:
    return path.startswith(GATED_PREFIXES)


def carries_body(scope: Scope) -> bool:
    if scope.get("method") in BODY_METHODS:
        return True
    declared = declared_length(scope)
    if declared is not None:
        return declared > 0
    return "transfer-encoding" in Headers(scope=scope)


def large(scope: Scope) -> bool:
    path = scope["path"]
    if path in UPLOAD_PATHS or path.startswith(STREAMED_PREFIXES):
        return False
    found = declared_length(scope)
    return found is None or found > LARGE_BODY


def unknown_text(path: str, token: str) -> str:
    if path == MCP_PATH and not token:
        return NO_KEY
    if path == MCP_PATH or path.startswith((OPENAI_PREFIX, UPSTREAM_PREFIX)):
        return UNKNOWN_KEY
    if path.startswith(WORKER_PREFIX):
        return INVALID_WORKER
    if path.startswith(GATEWAY_PREFIX):
        return INVALID_GATEWAY
    if path.startswith(RELAY_PREFIX):
        return RELAY_ONLY
    return UNKNOWN


def unknown_response(path: str, token: str) -> JSONResponse:
    return JSONResponse(status_code=401, content={"detail": unknown_text(path, token)}, headers=CHALLENGE)


def busy_response(path: str) -> JSONResponse:
    headers = {"Retry-After": "5"}
    if path.startswith(OPENAI_PREFIX):
        body = OpenAIError(503, BUSY, None, "overloaded", "server_error").body()
        return JSONResponse(status_code=503, content=body, headers=headers)
    return JSONResponse(status_code=503, content={"detail": BUSY}, headers=headers)


def capped(receive: Receive, path: str, limit: int) -> Receive:
    received = 0

    async def counted() -> Message:
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise BodyTooLarge(path, limit)
        return message

    return counted


def verdict(found: bool, lapsed: bool) -> Credential:
    if not found:
        return Credential.UNKNOWN
    return Credential.LAPSED if lapsed else Credential.KNOWN


def machine_known(session: Session, token: str) -> Credential:
    if is_join_token(token):
        found = find(session, token)
        return verdict(found is not None, found is not None and join_tokens.lapse(found) is not None)
    if token.startswith(MACHINE_PREFIX):
        digest = token_digest(token)
        row = session.scalar(select(JoinRequest).where(JoinRequest.credential_digest == digest))
        return verdict(row is not None, row is not None and join_requests.lapse(row) is not None)
    return Credential.UNKNOWN


def coordinator_known(sessions: sessionmaker[Session], settings: Settings) -> Known:
    def known(scope: Scope, token: str) -> Credential:
        path = scope["path"]
        if path == MCP_PATH or path.startswith(UPSTREAM_PREFIX):
            return api_key_known(sessions, token)
        own = (settings.secret("gateway_token"), settings.secret(LOCAL_KEY_FILE))
        if any(hmac.compare_digest(token.encode(), secret.encode()) for secret in own):
            return Credential.KNOWN
        if not path.startswith((WORKER_PREFIX, GATEWAY_PREFIX)):
            return Credential.UNKNOWN
        claim = signed_claim(settings, token)
        with sessions() as session:
            if claim is not None:
                return verdict(path.startswith(GATEWAY_PREFIX), behind(session, *claim)[1] is not None)
            return machine_known(session, token)

    return known


def gateway_known(keys: Callable[[], Container[str]], gateway_token: str) -> Known:
    def known(scope: Scope, token: str) -> Credential:
        if scope["path"].startswith(RELAY_PREFIX):
            return verdict(hmac.compare_digest(token.encode(), gateway_token.encode()), False)
        return verdict(token.startswith(KEY_PREFIX) and token_digest(token) in keys(), False)

    return known


def api_key_known(sessions: sessionmaker[Session], token: str) -> Credential:
    if not token.startswith(KEY_PREFIX):
        return Credential.UNKNOWN
    with sessions() as session:
        key = session.scalar(select(ApiKey).where(ApiKey.digest == token_digest(token)))
        return verdict(key is not None, key is not None and key.expires_at is not None and key.expires_at <= now())


class BodyGate:
    def __init__(
        self, app: ASGIApp, known: Known, public: frozenset[str] = frozenset(), checked: tuple[str, ...] = ()
    ) -> None:
        self.app = app
        self.known = known
        self.public = public
        self.checked = checked
        self.large = anyio.Semaphore(LARGE_AT_ONCE)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not gated(scope["path"]) or not carries_body(scope):
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        if path in self.public or path.startswith(JOIN_PREFIX):
            await self.public_call(scope, receive, send)
            return
        if path.startswith(self.checked):
            token = bearer_token(Headers(scope=scope).get("authorization")) or ""
            found = await anyio.to_thread.run_sync(partial(self.known, scope, token)) if token else Credential.UNKNOWN
            if found == Credential.UNKNOWN:
                await unknown_response(path, token)(scope, receive, send)
                return
            if found == Credential.LAPSED:
                await self.public_call(scope, receive, send)
                return
        if not large(scope):
            await self.app(scope, receive, send)
            return
        await self.large_call(scope, receive, send)

    async def public_call(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope["path"]
        declared = declared_length(scope)
        if declared is not None and declared > PUBLIC_LIMIT:
            await too_large_response(BodyTooLarge(path, PUBLIC_LIMIT))(scope, receive, send)
            return
        await self.app(scope, capped(receive, path, PUBLIC_LIMIT), send)

    async def large_call(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            with anyio.fail_after(LARGE_WAIT_SECONDS):
                await self.large.acquire()
        except TimeoutError:
            await busy_response(scope["path"])(scope, receive, send)
            return
        held = [True]

        def release() -> None:
            if held[0]:
                held[0] = False
                self.large.release()

        async def sending(message: Message) -> None:
            if message["type"] == "http.response.start":
                release()
            await send(message)

        try:
            await self.app(scope, receive, sending)
        finally:
            release()
