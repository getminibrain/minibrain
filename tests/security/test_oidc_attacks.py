import base64
import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import urlparse

import pytest
from cryptography.hazmat.primitives import serialization
from joserfc import jwt

from minibrain.settings import Settings
from tests.fake_oidc import CLIENT_ID, ISSUER, Grant
from tests.test_oidc import OIDC, Sso, error_of, sign_in, sso, sso_install

__all__ = ["sso"]

HOSTILE_NEXT = (
    "//evil.example/",
    "/\\evil.example/",
    "\\\\evil.example/",
    "https://evil.example/",
    "http:evil.example",
    "javascript:alert(1)",
    " //evil.example/",
    "/\t/evil.example/",
    "/\n/evil.example/",
    "/\r\n//evil.example/",
    "/%2F%2Fevil.example/",
    "/%5Cevil.example/",
    "/　/evil.example/",
    "/.//evil.example/",
)


def part(data: dict[str, Any] | bytes) -> str:
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def claims_for(grant: Grant) -> dict[str, Any]:
    moment = int(time.time())
    return {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "mallory",
        "iat": moment,
        "exp": moment + 300,
        "nonce": grant.nonce,
        "groups": ["minibrain-admins"],
    }


def unsigned(_sso: Sso, grant: Grant) -> str:
    return f"{part({'alg': 'none', 'typ': 'JWT'})}.{part(claims_for(grant))}."


def keyed_with_the_public_key(sso: Sso, grant: Grant) -> str:
    pem = sso.provider.key.public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    head = part({"alg": "HS256", "typ": "JWT", "kid": "signing"})
    body = part(claims_for(grant))
    signature = hmac.new(pem, f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{part(signature)}"


def signed_without(sso: Sso, grant: Grant, dropped: str) -> str:
    claims = {name: value for name, value in claims_for(grant).items() if name != dropped}
    return jwt.encode({"alg": "RS256", "kid": "signing"}, claims, sso.provider.key)


@pytest.mark.parametrize("wanted", HOSTILE_NEXT)
def test_the_return_path_after_single_sign_on_never_leaves_the_site(sso: Sso, wanted: str) -> None:
    location = sign_in(sso, sso.browser(), wanted)
    parsed = urlparse(location)
    assert location.startswith("/") and not location.startswith(("//", "/\\"))
    assert (parsed.scheme, parsed.netloc) == ("", "")
    assert all(0x21 <= ord(character) <= 0x7E for character in location)


@pytest.mark.parametrize("forge", [unsigned, keyed_with_the_public_key])
def test_an_id_token_without_the_providers_signature_signs_nobody_in(
    sso: Sso, monkeypatch: pytest.MonkeyPatch, forge: Any
) -> None:
    monkeypatch.setattr(sso.provider, "id_token", lambda grant: forge(sso, grant))
    assert error_of(sign_in(sso, sso.browser())) == "unverified"
    assert sso.users() == []


@pytest.mark.parametrize("dropped", ["nonce", "exp", "aud", "iss", "sub"])
def test_a_signed_id_token_missing_a_checked_claim_signs_nobody_in(
    sso: Sso, monkeypatch: pytest.MonkeyPatch, dropped: str
) -> None:
    monkeypatch.setattr(sso.provider, "id_token", lambda grant: signed_without(sso, grant, dropped))
    assert error_of(sign_in(sso, sso.browser())) == "unverified"
    assert sso.users() == []


def test_a_signed_id_token_for_other_audiences_signs_nobody_in(sso: Sso) -> None:
    sso.provider.token_claims = {"aud": ["another-app", "a-third-app"]}
    assert error_of(sign_in(sso, sso.browser())) == "unverified"
    assert sso.users() == []


def test_auth_admins_count_an_email_only_while_the_provider_verifies_it(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    for found in sso_install(settings, monkeypatch, {"oidc": OIDC, "admins": ["boss@example.com"]}):
        found.provider.claims = {"sub": "boss-1", "email": "boss@example.com", "email_verified": True}
        verified = found.browser()
        sign_in(found, verified)
        assert verified.get("/api/auth/session").json()["person"]["role"] == "admin"
        found.provider.claims = {"sub": "boss-1", "email": "boss@example.com", "email_verified": False}
        unverified = found.browser()
        sign_in(found, unverified)
        person = unverified.get("/api/auth/session").json()["person"]
        assert (person["email"], person["role"]) == (None, None)
        assert verified.get("/api/policies").status_code == 403
        [change] = found.events("account.provider_role")
        assert (change.detail["from"], change.detail["to"]) == ("admin", None)
