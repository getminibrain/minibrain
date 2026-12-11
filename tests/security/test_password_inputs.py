import pytest

from minibrain.auth import accounts
from minibrain.auth.passwords import MAX_LENGTH, hash_password, verify_password
from tests.test_accounts import ADMIN, PASSWORD, Install, install, set_up

__all__ = ["install"]

HUGE = "x" * (1024 * 1024)
LONG = "y" * (MAX_LENGTH + 1)


def counted(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def checking(password: str, stored: str | None) -> bool:
        calls.append("verify")
        return verify_password(password, stored)

    def hashing(password: str) -> str:
        calls.append("hash")
        return hash_password(password)

    monkeypatch.setattr(accounts, "verify_password", checking)
    monkeypatch.setattr(accounts, "hash_password", hashing)
    return calls


def test_an_oversized_password_is_refused_before_any_password_hashing(
    install: Install, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = set_up(install)
    calls = counted(monkeypatch)
    stranger = install.browser()
    assert stranger.post("/api/auth/login", json={"email": ADMIN, "password": HUGE}).status_code == 413
    assert stranger.post("/api/auth/login", json={"email": ADMIN, "password": LONG}).status_code == 422
    assert stranger.post("/api/auth/reset", json={"token": "t" * 43, "password": HUGE}).status_code == 413
    assert stranger.post("/api/auth/setup", json={"token": "t", "email": ADMIN, "password": HUGE}).status_code == 413
    body = {"current_password": PASSWORD, "password": LONG}
    token = admin.get("/api/auth/session").json()["csrf_token"]
    assert admin.post("/api/me/password", json=body, headers={"X-CSRF-Token": token}).status_code == 422
    assert calls.count("hash") == 0
    assert calls.count("verify") <= 1


def test_a_password_is_never_cut_short() -> None:
    stored = hash_password("z" * (MAX_LENGTH - 1) + "a")
    assert not verify_password("z" * (MAX_LENGTH - 1) + "b", stored)
    assert not verify_password("z" * 72, hash_password("z" * 72 + "tail"))
