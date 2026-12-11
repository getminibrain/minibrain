import hashlib
from http.cookies import SimpleCookie

from sqlalchemy import select

from minibrain.auth.accounts import SESSION_COOKIE, TOKEN_BYTES
from minibrain.registry.models import LoginSession, User
from tests.test_accounts import ADMIN, PASSWORD, Install, csrf, install, invite, redeem, set_up

__all__ = ["install"]

ADMIN_ONLY = "/api/policies"


def signed_in(install: Install) -> tuple[str, str]:
    browser = install.browser()
    reply = browser.post("/api/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert reply.status_code == 200, reply.text
    return reply.headers["set-cookie"], reply.text


def test_a_session_token_is_random_kept_only_as_its_sha256_and_never_shown(install: Install) -> None:
    set_up(install, install.browser())
    header, body = signed_in(install)
    token = SimpleCookie(header)[SESSION_COOKIE].value
    assert len(token) >= TOKEN_BYTES * 4 // 3
    assert token not in body
    with install.sessions() as session:
        rows = list(session.scalars(select(LoginSession)))
        stored = {value for row in rows for value in (row.token_hash, row.ip, row.user_agent)}
    assert token not in stored
    assert hashlib.sha256(token.encode()).hexdigest() in stored
    browser = install.browser()
    browser.cookies.set(SESSION_COOKIE, token)
    for path in ("/api/me", "/api/me/sessions", "/api/auth/session", "/api/accounts"):
        assert token not in browser.get(path).text, path


def test_a_token_the_server_never_issued_is_never_adopted(install: Install) -> None:
    set_up(install, install.browser())
    chosen = "a" * 43
    browser = install.browser()
    browser.cookies.set(SESSION_COOKIE, chosen)
    assert browser.get("/api/models").status_code == 401
    reply = browser.post("/api/auth/login", json={"email": ADMIN, "password": PASSWORD})
    issued = SimpleCookie(reply.headers["set-cookie"])[SESSION_COOKIE].value
    assert issued != chosen
    planted = install.browser()
    planted.cookies.set(SESSION_COOKIE, chosen)
    assert planted.get("/api/models").status_code == 401


def test_every_sign_in_issues_a_new_token_in_a_host_only_http_only_lax_cookie(install: Install) -> None:
    set_up(install, install.browser())
    first, _ = signed_in(install)
    second, _ = signed_in(install)
    one, two = SimpleCookie(first)[SESSION_COOKIE], SimpleCookie(second)[SESSION_COOKIE]
    assert one.value != two.value
    assert one["httponly"] and one["samesite"].lower() == "lax" and one["path"] == "/"
    assert one["domain"] == ""


def test_a_role_change_reaches_an_open_session_at_its_next_request(install: Install) -> None:
    admin = set_up(install)
    link = invite(admin, "bea@example.com", "admin")
    bea = redeem(install, link)
    assert bea.get(ADMIN_ONLY).status_code == 200
    with install.sessions() as session:
        bea_id = session.scalar(select(User.id).where(User.email == "bea@example.com"))
    for role, status in (("viewer", 403), ("none", 403)):
        changed = admin.patch(f"/api/accounts/{bea_id}", json={"role": role}, headers=csrf(admin))
        assert changed.status_code == 200, changed.text
        assert bea.get(ADMIN_ONLY).status_code == status
    assert bea.get("/api/models").status_code == 403
    assert admin.patch(f"/api/accounts/{bea_id}", json={"disabled": True}, headers=csrf(admin)).status_code == 200
    assert bea.get("/api/auth/session").json()["person"] is None
