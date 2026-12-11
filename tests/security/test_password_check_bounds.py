import contextlib
import sqlite3
import threading
from datetime import timedelta

import pytest
from sqlalchemy import update

from minibrain.auth import accounts
from minibrain.auth.passwords import verify_password
from minibrain.auth.throttle import ACCOUNT_FREE, ACCOUNT_STEP, ADDRESS_LIMIT, CHECKS_AT_ONCE
from minibrain.registry.models import SignInAttempt, now
from minibrain.settings import DATABASE_FILE
from tests.test_accounts import ADMIN, PASSWORD, Install, install, set_up

__all__ = ["install"]

WRONG = {"email": ADMIN, "password": "not it, not it"}
RIGHT = {"email": ADMIN, "password": PASSWORD}


def failures_at(install: Install, count: int, seconds_ago: float = 0.0) -> None:
    moment = now() - timedelta(seconds=seconds_ago)
    with install.sessions() as session:
        for index in range(count):
            session.add(SignInAttempt(address=f"203.0.113.{index % 250}", email=ADMIN, failed=True, at=moment))
        session.commit()


def test_a_password_check_holds_no_lock_on_the_database(install: Install, monkeypatch: pytest.MonkeyPatch) -> None:
    set_up(install, install.browser())
    database = install.settings.home / DATABASE_FILE
    seen: list[str] = []

    def checking(password: str, stored: str | None) -> bool:
        with contextlib.closing(sqlite3.connect(database, timeout=0)) as other:
            try:
                other.execute("BEGIN IMMEDIATE")
                other.execute("ROLLBACK")
                seen.append("writable")
            except sqlite3.OperationalError as error:
                seen.append(str(error))
        return verify_password(password, stored)

    monkeypatch.setattr(accounts, "verify_password", checking)
    assert install.browser().post("/api/auth/login", json=WRONG).status_code == 401
    assert install.browser().post("/api/auth/login", json=RIGHT).status_code == 200
    assert seen == ["writable", "writable"]


def test_at_most_four_password_checks_run_at_once(install: Install, monkeypatch: pytest.MonkeyPatch) -> None:
    set_up(install, install.browser())
    inside = threading.Semaphore(0)
    release = threading.Event()

    def checking(password: str, stored: str | None) -> bool:
        inside.release()
        release.wait(30)
        return verify_password(password, stored)

    monkeypatch.setattr(accounts, "verify_password", checking)
    answers: list[int] = []

    def attempt(index: int) -> None:
        answers.append(install.browser(address=f"198.51.100.{index}").post("/api/auth/login", json=WRONG).status_code)

    threads = [threading.Thread(target=attempt, args=(index,)) for index in range(CHECKS_AT_ONCE)]
    for thread in threads:
        thread.start()
    for _ in range(CHECKS_AT_ONCE):
        assert inside.acquire(timeout=30)
    busy = install.browser(address="198.51.100.99").post("/api/auth/login", json=RIGHT)
    release.set()
    for thread in threads:
        thread.join()
    assert (busy.status_code, busy.headers.get("retry-after")) == (429, "1")
    assert answers == [401] * CHECKS_AT_ONCE
    assert install.browser(address="198.51.100.99").post("/api/auth/login", json=RIGHT).status_code == 200


def test_an_account_slows_down_after_wrong_passwords_from_many_places_and_is_never_locked(install: Install) -> None:
    set_up(install, install.browser())
    stranger = install.browser(address="198.51.100.7")
    failures_at(install, ACCOUNT_FREE - 1)
    assert stranger.post("/api/auth/login", json=WRONG).status_code == 401
    slowed = stranger.post("/api/auth/login", json=RIGHT)
    assert (slowed.status_code, slowed.headers.get("retry-after")) == (429, "1")
    failures_at(install, ACCOUNT_STEP)
    assert stranger.post("/api/auth/login", json=RIGHT).headers.get("retry-after") == "2"
    failures_at(install, 100)
    assert stranger.post("/api/auth/login", json=RIGHT).headers.get("retry-after") == "60"
    with install.sessions() as session:
        session.execute(update(SignInAttempt).values(at=now() - timedelta(seconds=61)))
        session.commit()
    assert stranger.post("/api/auth/login", json=RIGHT).status_code == 200


def test_the_limit_per_address_says_when_to_try_again(install: Install) -> None:
    set_up(install, install.browser())
    caller = install.browser(address="198.51.100.8")
    for index in range(ADDRESS_LIMIT):
        assert (
            caller.post("/api/auth/login", json={"email": f"x{index}@example.com", "password": "guess"}).status_code
            == 401
        )
    refused = caller.post("/api/auth/login", json=RIGHT)
    assert refused.status_code == 429 and 1 <= int(refused.headers["retry-after"]) <= 300
