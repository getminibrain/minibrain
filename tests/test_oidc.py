from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from joserfc.jwk import RSAKey
from sqlalchemy import select

from minibrain.app import create_app
from minibrain.auth.accounts import MAX_GROUPS, NAME_LENGTH, create_local
from minibrain.auth.config import (
    OIDC_CREDENTIAL_ENV,
    AuthConfig,
    AuthConfigError,
    OidcConfig,
    ProxyConfig,
    load_auth,
)
from minibrain.auth.first_run import FirstRun, prepare, sso_way_in
from minibrain.auth.oidc import groups_from
from minibrain.auth.roles import Role
from minibrain.auth.throttle import ADDRESS_LIMIT
from minibrain.registry.models import AuditEvent, User
from minibrain.settings import Settings
from tests.conftest import FakeBackend, blank_dataset
from tests.fake_oidc import CLIENT_CREDENTIAL, CLIENT_ID, ISSUER, FakeProvider
from tests.test_accounts import PASSWORD, announced, csrf, run_cli
from tests.test_proxy import write_config

OIDC = {
    "issuer": ISSUER,
    "client_id": CLIENT_ID,
    "label": "Keycloak",
}
AUTH = {"oidc": OIDC, "roles": {"minibrain-admins": "admin", "ml-team": "builder"}}
ADMIN_WAY = "sign in with Keycloak as someone in minibrain-admins (auth.roles), and you are an admin."
ADA = {
    "sub": "ada-1",
    "email": "Ada@Example.com",
    "email_verified": True,
    "name": "Ada Lovelace",
    "groups": ["ml-team"],
}


@dataclass
class Sso:
    app: FastAPI
    provider: FakeProvider

    def browser(self) -> TestClient:
        return TestClient(self.app, base_url="https://testserver", follow_redirects=False)

    def users(self) -> list[User]:
        with self.app.state.sessions() as session:
            return list(session.scalars(select(User).order_by(User.id)))

    def events(self, action: str) -> list[AuditEvent]:
        with self.app.state.sessions() as session:
            return list(session.scalars(select(AuditEvent).where(AuditEvent.action == action).order_by(AuditEvent.id)))


def sso_install(settings: Settings, monkeypatch: pytest.MonkeyPatch, auth: dict) -> Iterator[Sso]:
    settings.home.mkdir(parents=True, exist_ok=True)
    write_config(settings.home, monkeypatch, auth)
    monkeypatch.setenv(OIDC_CREDENTIAL_ENV, CLIENT_CREDENTIAL)
    app = create_app(settings=settings, backend=FakeBackend(), background=False)
    provider = FakeProvider(claims=dict(ADA))
    app.state.oidc.transport = httpx2.MockTransport(provider.handle)
    with TestClient(app):
        yield Sso(app=app, provider=provider)


@pytest.fixture
def sso(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Sso]:
    yield from sso_install(settings, monkeypatch, AUTH)


def sign_in(sso: Sso, browser: TestClient, next_path: str = "/models") -> str:
    started = browser.get("/api/auth/oidc/start", params={"next": next_path})
    assert started.status_code == 303, started.text
    callback = urlparse(sso.provider.authorize(started.headers["location"]))
    done = browser.get(f"{callback.path}?{callback.query}")
    assert done.status_code == 303
    return done.headers["location"]


def error_of(location: str) -> str:
    assert location.startswith("/?sign_in_error=")
    return parse_qs(urlparse(location).query)["sign_in_error"][0]


def test_single_sign_on_signs_people_in_with_pkce(sso: Sso) -> None:
    browser = sso.browser()
    info = browser.get("/api/auth/session").json()
    assert (info["methods"]["oidc"], info["setup"], info["person"]) == ("Keycloak", False, None)
    started = browser.get("/api/auth/oidc/start", params={"next": "/models"})
    query = parse_qs(urlparse(started.headers["location"]).query)
    assert query["redirect_uri"] == ["https://testserver/api/auth/oidc/callback"]
    assert query["code_challenge_method"] == ["S256"] and query["scope"] == ["openid email profile"]
    callback = urlparse(sso.provider.authorize(started.headers["location"]))
    done = browser.get(f"{callback.path}?{callback.query}")
    assert (done.status_code, done.headers["location"]) == (303, "/models")
    person = browser.get("/api/auth/session").json()["person"]
    assert (person["email"], person["name"], person["source"]) == ("ada@example.com", "Ada Lovelace", "oidc")
    assert (person["role"], person["role_locked"]) == ("builder", True)
    assert browser.get("/api/sources").status_code == 200
    assert (
        browser.post(
            "/api/models",
            json={
                "preset": "classify",
                "labels": ["billing", "bug"],
                "name": "Triage",
                "dataset": blank_dataset(browser, csrf(browser)),
            },
            headers=csrf(browser),
        ).status_code
        == 201
    )
    [user] = sso.users()
    assert (user.source, user.subject, user.groups) == ("oidc", "ada-1", ["ml-team"])
    [signed] = sso.events("auth.sign_in")
    assert (signed.actor, signed.detail["sign_in"]) == ("ada@example.com", "oidc")
    assert all(not url.startswith("http://") for url in sso.provider.calls)


def test_signing_in_again_updates_groups_and_keeps_one_account(sso: Sso) -> None:
    assert sign_in(sso, sso.browser()) == "/models"
    sso.provider.claims["groups"] = ["minibrain-admins"]
    browser = sso.browser()
    assert sign_in(sso, browser, "//evil.example/") == "/"
    assert browser.get("/api/auth/session").json()["person"]["role"] == "admin"
    assert len(sso.users()) == 1 and len(sso.events("account.create")) == 1


def test_group_claims_are_capped_like_proxy_groups(sso: Sso) -> None:
    long = "g" * 500
    sso.provider.claims["groups"] = [long, *(f"team-{index}" for index in range(300)), "team-1"]
    assert sign_in(sso, sso.browser()) == "/models"
    [user] = sso.users()
    assert len(user.groups) == MAX_GROUPS
    assert user.groups[0] == long[:NAME_LENGTH] and user.groups[1] == "team-0"
    assert groups_from("a, b ,a,,c") == ["a", "b", "c"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"aud": "someone-else"}, "unverified"),
        ({"iss": "https://other.example.test"}, "unverified"),
        ({"nonce": "replayed"}, "unverified"),
        ({"exp": 1_000_000}, "unverified"),
        ({"aud": [CLIENT_ID, "someone-else"]}, "unverified"),
        ({"aud": [CLIENT_ID, "someone-else"], "azp": "someone-else"}, "unverified"),
        ({"azp": "someone-else"}, "unverified"),
    ],
)
def test_id_tokens_that_do_not_verify_are_refused(sso: Sso, change: dict, message: str) -> None:
    sso.provider.token_claims = change
    assert error_of(sign_in(sso, sso.browser())) == message
    assert sso.users() == []


def test_a_token_for_several_audiences_names_this_client_as_its_party(sso: Sso) -> None:
    sso.provider.token_claims = {"aud": [CLIENT_ID, "someone-else"], "azp": CLIENT_ID}
    assert sign_in(sso, sso.browser()) == "/models"


def test_a_token_signed_by_another_key_is_refused(sso: Sso) -> None:
    sso.provider.signing_key = RSAKey.generate_key(2048, parameters={"kid": "signing"})
    assert error_of(sign_in(sso, sso.browser())) == "unverified"


def test_the_callback_needs_the_browser_that_started_it(sso: Sso) -> None:
    started = sso.browser().get("/api/auth/oidc/start")
    callback = urlparse(sso.provider.authorize(started.headers["location"]))
    stranger = sso.browser()
    assert error_of(stranger.get(f"{callback.path}?{callback.query}").headers["location"]) == "expired"
    browser = sso.browser()
    started = browser.get("/api/auth/oidc/start")
    callback = urlparse(sso.provider.authorize(started.headers["location"]))
    forged = callback.query.replace("state=", "state=x")
    assert error_of(browser.get(f"{callback.path}?{forged}").headers["location"]) == "mismatch"
    refused = browser.get("/api/auth/oidc/callback", params={"error": "access_denied"})
    assert error_of(refused.headers["location"]) == "denied"
    assert sso.users() == []


@pytest.mark.parametrize(
    ("error", "code"),
    [("login_required", "sign_in_there"), ("temporarily_unavailable", "unavailable"), ("Call 555-0100", "refused")],
)
def test_provider_errors_come_back_as_fixed_codes_only(sso: Sso, error: str, code: str) -> None:
    told = {"error": error, "error_description": "Your account is locked. Call 555-0100 to unlock it."}
    location = sso.browser().get("/api/auth/oidc/callback", params=told).headers["location"]
    assert location == f"/?sign_in_error={code}"


def test_a_wrong_pkce_verifier_is_refused_by_the_provider(sso: Sso) -> None:
    browser = sso.browser()
    started = browser.get("/api/auth/oidc/start")
    location = started.headers["location"]
    tampered = location.replace("code_challenge=", "code_challenge=x")
    callback = urlparse(sso.provider.authorize(tampered))
    assert error_of(browser.get(f"{callback.path}?{callback.query}").headers["location"]) == "refused"


def test_turned_off_people_cannot_sign_in_with_sso(sso: Sso) -> None:
    sign_in(sso, sso.browser())
    with sso.app.state.sessions() as session:
        session.scalars(select(User)).one().disabled = True
        session.commit()
    assert error_of(sign_in(sso, sso.browser())) == "turned_off"


def test_unmapped_people_wait_for_an_admin(sso: Sso) -> None:
    sso.provider.claims["groups"] = ["sales"]
    browser = sso.browser()
    sign_in(sso, browser)
    assert browser.get("/api/models").status_code == 403


def test_a_provider_that_names_another_issuer_is_refused(sso: Sso, caplog: pytest.LogCaptureFixture) -> None:
    sso.provider.issuer = "https://impostor.example.test"
    assert error_of(sso.browser().get("/api/auth/oidc/start").headers["location"]) == "misconfigured"
    assert "'https://impostor.example.test', not auth.oidc.issuer" in caplog.text
    assert repr(ISSUER) in caplog.text


@pytest.mark.parametrize("refusal", ["invalid_client", "unauthorized_client"])
def test_a_wrong_client_secret_is_a_setup_error(sso: Sso, refusal: str, caplog: pytest.LogCaptureFixture) -> None:
    sso.provider.client_error = refusal
    sso.app.state.oidc.config = replace(sso.app.state.oidc.config, client_secret="wrong")
    assert error_of(sign_in(sso, sso.browser())) == "misconfigured"
    assert "refused auth.oidc.client_id or the client secret" in caplog.text
    assert sso.users() == []


def test_without_oidc_the_start_route_says_so(settings: Settings) -> None:
    settings.home.mkdir(parents=True)
    app = create_app(settings=settings, backend=FakeBackend(), background=False)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        assert error_of(client.get("/api/auth/oidc/start").headers["location"]) == "not_set_up"


def test_oidc_config_is_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for oidc, message in (
        ({"issuer": "idp.example.test", "client_id": "x"}, "issuer URL"),
        ({"issuer": ISSUER}, "client_id"),
        ({"issuer": ISSUER, "client_id": "x", "scopes": ["email"]}, "openid"),
        ({"issuer": ISSUER, "client_id": "x", "trust_email": "yes"}, "trust_email is true or false"),
    ):
        write_config(tmp_path, monkeypatch, {"oidc": oidc})
        with pytest.raises(AuthConfigError, match=message):
            load_auth()
    write_config(tmp_path, monkeypatch, {"oidc": {"issuer": ISSUER, "client_id": "x", "client_secret": "inline"}})
    with pytest.raises(AuthConfigError, match="MINIBRAIN_OIDC_CLIENT_SECRET"):
        load_auth()
    write_config(tmp_path, monkeypatch, {"oidc": {"issuer": ISSUER, "client_id": "x"}})
    monkeypatch.setenv(OIDC_CREDENTIAL_ENV, "from-env")
    loaded = load_auth().oidc
    assert loaded is not None and loaded.client_secret == "from-env" and loaded.label == "single sign-on"


def test_an_sso_group_mapped_to_admin_needs_no_setup_link(sso: Sso) -> None:
    with sso.app.state.sessions() as session:
        assert prepare(session, load_auth(), {}) == FirstRun(single_sign_on=ADMIN_WAY)
    assert sso.browser().get("/api/auth/session").json()["setup"] is False


def test_an_sso_only_first_start_says_how_the_first_admin_gets_in(
    sso: Sso, settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with sso.app.state.sessions() as session:
        found = prepare(session, load_auth(), {})
    printed = announced(found, "https://minibrain.corp.example", capsys)
    assert f"needs no setup link: {ADMIN_WAY}" in " ".join(printed.split())
    assert "\n    https://minibrain.corp.example\n" in printed
    assert "minibrain admin create adds a local admin" in printed and "token=" not in printed
    monkeypatch.setenv("MINIBRAIN_HOME", str(settings.home))
    monkeypatch.delenv("MINIBRAIN_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match=r"needs no setup link: sign in with Keycloak as someone in minibrain-admins"):
        run_cli(monkeypatch, "admin", "setup-link")
    sign_in(sso, sso.browser())
    with sso.app.state.sessions() as session:
        assert prepare(session, load_auth(), {}) == FirstRun(single_sign_on=sso_way_in(load_auth()))
    okta = OidcConfig(issuer=ISSUER, client_id=CLIENT_ID, label="Okta")
    both = AuthConfig(oidc=okta, proxy=ProxyConfig(networks=()), admins=frozenset({"ada@example.com"}))
    assert sso_way_in(both) == (
        "sign in with Okta or through your proxy as someone listed in auth.admins, and you are an admin."
    )


def test_sso_without_an_admin_group_gets_a_setup_link(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    for sso in sso_install(settings, monkeypatch, {"oidc": OIDC, "roles": {"ml-team": "builder"}}):
        with sso.app.state.sessions() as session:
            found = prepare(session, load_auth(), {})
        assert found.token is not None
        assert sso.browser().get("/api/auth/session").json()["setup"] is True


def test_a_no_role_sign_in_before_setup_keeps_the_setup_link_working(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    for sso in sso_install(settings, monkeypatch, {"oidc": OIDC, "roles": {"ml-team": "builder"}}):
        with sso.app.state.sessions() as session:
            token = prepare(session, load_auth(), {}).token
        assert token is not None
        sign_in(sso, sso.browser())
        assert sso.browser().get("/api/auth/session").json()["setup"] is True
        with sso.app.state.sessions() as session:
            assert prepare(session, load_auth(), {}).waiting
        body = {"email": "first-admin@example.com", "password": "a-long-admin-password-1", "token": token}
        assert sso.browser().post("/api/auth/setup", json=body).status_code == 200
        assert sso.browser().get("/api/auth/session").json()["setup"] is False
        with sso.app.state.sessions() as session:
            assert prepare(session, load_auth(), {}).token is None


def test_sso_with_admin_as_the_default_role_needs_no_setup_link(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    for sso in sso_install(settings, monkeypatch, {"oidc": OIDC, "default_role": "admin"}):
        with sso.app.state.sessions() as session:
            everyone = "sign in with Keycloak: auth.default_role is admin, so everyone who signs in is an admin."
            assert prepare(session, load_auth(), {}) == FirstRun(single_sign_on=everyone)


@pytest.mark.parametrize("verified", [False, "false", None, "yes", 1])
def test_an_unverified_email_does_not_match_auth_admins(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, verified: object
) -> None:
    for sso in sso_install(settings, monkeypatch, {"oidc": OIDC, "admins": ["boss@example.com"]}):
        unverified = {"sub": "mallory-1", "email": "boss@example.com"}
        sso.provider.claims = unverified if verified is None else unverified | {"email_verified": verified}
        browser = sso.browser()
        sign_in(sso, browser)
        person = browser.get("/api/auth/session").json()["person"]
        assert person["email"] is None and person["role"] is None
        sso.provider.claims = {"sub": "boss-1", "email": "Boss@Example.com", "email_verified": True}
        boss = sso.browser()
        sign_in(sso, boss)
        assert boss.get("/api/auth/session").json()["person"]["role"] == "admin"


def test_trust_email_takes_the_providers_email_without_email_verified(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    auth = {"oidc": OIDC | {"trust_email": True}, "admins": ["boss@example.com"]}
    for sso in sso_install(settings, monkeypatch, auth):
        sso.provider.claims = {"sub": "boss-1", "email": "Boss@Example.com", "email_verified": False}
        browser = sso.browser()
        sign_in(sso, browser)
        person = browser.get("/api/auth/session").json()["person"]
        assert (person["email"], person["role"]) == ("boss@example.com", "admin")


def test_changing_trust_email_is_audited_at_the_start_that_reads_it(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings.home.mkdir(parents=True, exist_ok=True)
    seen: list[tuple[str, str, dict]] = []
    for trusted in (False, True, True, False):
        write_config(settings.home, monkeypatch, {"oidc": OIDC | {"trust_email": trusted}})
        app = create_app(settings=settings, backend=FakeBackend(), background=False)
        with TestClient(app), app.state.sessions() as session:
            query = select(AuditEvent).where(AuditEvent.action == "auth.trust_email").order_by(AuditEvent.id)
            seen = [(event.actor, event.target, event.detail) for event in session.scalars(query)]
    assert seen == [
        ("system", "auth.oidc.trust_email", {"from": False, "to": True, "source": "config file"}),
        ("system", "auth.oidc.trust_email", {"from": True, "to": False, "source": "config file"}),
    ]


def test_entra_app_roles_map_from_the_roles_claim(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    oidc = OIDC | {"groups_claim": "roles", "trust_email": True}
    auth = {"oidc": oidc, "roles": {"Minibrain.Admin": "admin", "Minibrain.Builder": "builder"}}
    for sso in sso_install(settings, monkeypatch, auth):
        sso.provider.claims = {
            "sub": "pairwise-1",
            "email": "grace@corp.example",
            "name": "Grace Hopper",
            "groups": ["5f0c3a52-1d2e-4c1b-9a51-0d7f6c1b2e3a"],
            "roles": ["Minibrain.Builder"],
        }
        browser = sso.browser()
        sign_in(sso, browser)
        assert browser.get("/api/auth/session").json()["person"]["role"] == "builder"
        sso.provider.claims["roles"] = ["minibrain.admin", "Minibrain.Builder"]
        again = sso.browser()
        sign_in(sso, again)
        assert again.get("/api/auth/session").json()["person"]["role"] == "admin"
        [user] = sso.users()
        assert user.groups == ["minibrain.admin", "Minibrain.Builder"]
        accounts = again.get("/api/accounts").json()
        assert (accounts["oidc_groups_claim"], accounts["oidc_trust_email"]) == ("roles", True)


def test_a_role_change_from_the_provider_is_audited_at_sign_in(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    roles = {"minibrain-admins": "admin", "ml-team": "builder", "readers": "viewer"}
    for sso in sso_install(settings, monkeypatch, {"oidc": OIDC, "roles": roles}):
        sign_in(sso, sso.browser())
        sign_in(sso, sso.browser())
        assert sso.events("account.provider_role") == []
        sso.provider.claims["groups"] = ["readers"]
        sign_in(sso, sso.browser())
        sso.provider.claims["groups"] = ["sales"]
        sign_in(sso, sso.browser())
        changes = [(event.actor, event.target, event.detail) for event in sso.events("account.provider_role")]
        assert changes == [
            (
                "ada@example.com",
                "ada@example.com",
                {"name": "Ada Lovelace", "from": "builder", "to": "viewer", "sign_in": "oidc", "groups": ["readers"]},
            ),
            (
                "ada@example.com",
                "ada@example.com",
                {"name": "Ada Lovelace", "from": "viewer", "to": None, "sign_in": "oidc", "groups": ["sales"]},
            ),
        ]
        [created] = sso.events("account.create")
        assert created.detail["role"] == "builder"


def test_failed_single_sign_ons_are_audited_with_their_reason_and_no_token(
    sso: Sso, caplog: pytest.LogCaptureFixture
) -> None:
    refused = sso.browser().get("/api/auth/oidc/callback", params={"error": "access_denied"})
    assert error_of(refused.headers["location"]) == "denied"
    sso.provider.token_claims = {"aud": "someone-else"}
    browser = sso.browser()
    started = browser.get("/api/auth/oidc/start")
    callback = urlparse(sso.provider.authorize(started.headers["location"]))
    code = parse_qs(callback.query)["code"][0]
    assert error_of(browser.get(f"{callback.path}?{callback.query}").headers["location"]) == "unverified"
    sso.provider.token_claims = {}
    sign_in(sso, sso.browser())
    with sso.app.state.sessions() as session:
        session.scalars(select(User)).one().disabled = True
        session.commit()
    assert error_of(sign_in(sso, sso.browser())) == "turned_off"
    failed = [(event.actor, event.actor_id is None, event.detail) for event in sso.events("auth.sign_in_failed")]
    assert failed == [
        ("unknown", True, {"sign_in": "oidc", "reason": "The identity provider denied the sign-in", "code": "denied"}),
        (
            "unknown",
            True,
            {"sign_in": "oidc", "reason": "The identity provider's ID token did not verify", "code": "unverified"},
        ),
        (
            "ada@example.com",
            False,
            {
                "sign_in": "oidc",
                "reason": "This account is turned off. Ask an admin to turn it back on.",
                "code": "turned_off",
            },
        ),
    ]
    recorded = caplog.text + "".join(repr(event.detail) for event in sso.events("auth.sign_in_failed"))
    assert code not in recorded and "eyJ" not in recorded


def test_failed_single_sign_ons_share_the_password_limit_per_address(sso: Sso) -> None:
    browser = sso.browser()
    for _ in range(ADDRESS_LIMIT + 5):
        browser.get("/api/auth/oidc/callback", params={"error": "access_denied"})
    assert len(sso.events("auth.sign_in_failed")) == ADDRESS_LIMIT
    refused = browser.post("/api/auth/login", json={"email": "ada@example.com", "password": "x" * 12})
    assert refused.status_code == 429


def test_a_sign_in_with_no_role_or_an_unverified_email_says_so(sso: Sso) -> None:
    sso.provider.claims = {"sub": "nobody-1", "email": "nobody@example.com", "email_verified": False, "groups": []}
    sign_in(sso, sso.browser())
    sso.provider.claims = dict(ADA)
    sign_in(sso, sso.browser())
    nobody, ada = sso.events("auth.sign_in")
    assert nobody.actor == "oidc:nobody-1"
    assert {key: nobody.detail[key] for key in ("role", "no_role", "email_unverified")} == {
        "role": None,
        "no_role": "No group maps to a role",
        "email_unverified": "Not marked verified by the identity provider, so left out",
    }
    assert ada.detail["role"] == "builder" and "no_role" not in ada.detail and "email_unverified" not in ada.detail


def test_sign_in_offers_only_single_sign_on_until_an_account_has_a_password(
    sso: Sso, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser = sso.browser()
    assert browser.get("/api/auth/session").json()["methods"] == {"local": False, "oidc": "Keycloak", "proxy": False}
    sign_in(sso, browser)
    assert sso.browser().get("/api/auth/session").json()["methods"]["local"] is False
    with sso.app.state.sessions() as session:
        create_local(session, "invited@example.com", "", Role.VIEWER)
        session.commit()
    assert sso.browser().get("/api/auth/session").json()["methods"]["local"] is False
    monkeypatch.setenv("MINIBRAIN_HOME", str(settings.home))
    monkeypatch.delenv("MINIBRAIN_DATABASE_URL", raising=False)
    run_cli(monkeypatch, "admin", "create", "--email", "ops@example.com", "--password-stdin", stdin=f"{PASSWORD}\n")
    assert sso.browser().get("/api/auth/session").json()["methods"]["local"] is True
    signed = sso.browser().post("/api/auth/login", json={"email": "ops@example.com", "password": PASSWORD})
    assert signed.status_code == 200 and signed.json()["person"]["role"] == "admin"
