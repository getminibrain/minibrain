import re
from collections.abc import Iterator

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from httpx2 import Response

from minibrain.api.access import CSRF_MISSING, PUBLIC_PATHS, SAFE_METHODS
from minibrain.api.sections import routes_of
from minibrain.auth.accounts import SESSION_COOKIE
from minibrain.auth.roles import Role
from tests.conftest import Harness, sign_in

SIGN_IN_ROUTES = ("/api/auth/login", "/api/auth/setup", "/api/auth/reset")
NOT_JSON = (
    {"content-type": "text/plain"},
    {"content-type": "application/x-www-form-urlencoded"},
    {"content-type": "multipart/form-data; boundary=x"},
    {},
)
ELSEWHERE = "https://elsewhere.example"


def unsafe_api_routes(harness: Harness) -> Iterator[tuple[str, str]]:
    for route in routes_of(harness.app.routes):
        if not isinstance(route, APIRoute) or not route.path.startswith("/api/") or route.path in PUBLIC_PATHS:
            continue
        for method in sorted(route.methods or ()):
            if method not in SAFE_METHODS:
                yield method, route.path


def sample(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path.replace("{path:path}", "x"))


def without_token(harness: Harness, email: str) -> TestClient:
    signed = sign_in(harness.app, TestClient(harness.app), email, Role.ADMIN)
    return TestClient(harness.app, cookies={SESSION_COOKIE: signed.cookies[SESSION_COOKIE]})


def refused_for_csrf(reply: Response) -> bool:
    return reply.status_code == 403 and reply.json().get("detail") == CSRF_MISSING


def test_every_state_changing_api_route_needs_the_sessions_own_csrf_token(harness: Harness) -> None:
    routes = list(unsafe_api_routes(harness))
    victim = without_token(harness, "victim@example.com")
    other = sign_in(harness.app, TestClient(harness.app), "other@example.com", Role.ADMIN)
    borrowed = {"X-CSRF-Token": other.headers["X-CSRF-Token"]}
    let_through = []
    for method, path in routes:
        url = sample(path)
        tries = (
            victim.request(method, url, json={}),
            victim.request(method, url, content=b'{"value": true}', headers={"content-type": "text/plain"}),
            victim.request(method, url, data={"value": "x"}),
            victim.request(method, url, files={"file": ("a.csv", b"a,b\n1,2\n")}),
            victim.request(method, url, json={}, headers=borrowed),
            victim.request(method, url, json={}, headers={"X-CSRF-Token": ""}),
        )
        if not all(refused_for_csrf(reply) for reply in tries):
            let_through.append((method, path, [reply.status_code for reply in tries]))
    assert let_through == []
    assert len(routes) > 150


@pytest.mark.parametrize("path", SIGN_IN_ROUTES)
@pytest.mark.parametrize("headers", NOT_JSON)
def test_a_cross_site_form_cannot_sign_a_browser_in(harness: Harness, path: str, headers: dict[str, str]) -> None:
    stranger = TestClient(harness.app)
    body = b'{"email": "mallory@example.com", "password": "correct horse battery", "token": "t"}'
    reply = stranger.post(path, content=body, headers=headers | {"origin": ELSEWHERE})
    assert reply.status_code == 422
    assert "set-cookie" not in reply.headers


def test_no_route_opens_itself_to_another_origin(harness: Harness) -> None:
    asked = {
        "origin": ELSEWHERE,
        "access-control-request-method": "POST",
        "access-control-request-headers": "x-csrf-token, content-type",
    }
    for path in ("/api/auth/login", "/api/keys", "/api/auth/session", "/v1/chat/completions", "/mcp"):
        preflight = harness.client.options(path, headers=asked)
        assert not [name for name in preflight.headers if name.lower().startswith("access-control-")], path
        plain = harness.client.get(path, headers={"origin": ELSEWHERE})
        assert "access-control-allow-origin" not in plain.headers, path
