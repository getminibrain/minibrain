import threading
from collections.abc import Callable
from urllib.parse import urlsplit

from httpx2 import Response
from sqlalchemy import select

from minibrain.auth.first_run import setup_link
from minibrain.registry.models import LoginSession, User
from tests.test_accounts import PASSWORD, Install, install, invite, set_up

__all__ = ["install"]

OTHER_PASSWORD = "another long passphrase"


def at_once(calls: list[Callable[[], Response]]) -> list[int]:
    gate = threading.Barrier(len(calls))
    found: list[int] = [0] * len(calls)

    def run(index: int) -> None:
        gate.wait()
        found[index] = calls[index]().status_code

    threads = [threading.Thread(target=run, args=(index,)) for index in range(len(calls))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return sorted(found)


def test_the_setup_link_keeps_its_token_where_no_server_or_log_sees_it() -> None:
    for base in ("https://minibrain.example.com/", "http://127.0.0.1:8000"):
        parts = urlsplit(setup_link(base, "a-one-time-token"))
        assert (parts.path, parts.query, parts.fragment) == ("/setup", "", "token=a-one-time-token")


def test_one_setup_link_makes_one_admin_however_many_use_it_at_once(install: Install) -> None:
    token = install.setup_token()

    def claim(email: str) -> Callable[[], Response]:
        body = {"token": token, "email": email, "password": PASSWORD}
        return lambda: install.browser().post("/api/auth/setup", json=body)

    answers = at_once([claim(email) for email in ("ada@example.com", "mallory@example.com", "eve@example.com")])
    assert answers.count(200) == 1 and {status for status in answers if status != 200} <= {403, 409}
    with install.sessions() as session:
        assert len(session.scalars(select(User)).all()) == 1


def test_one_password_link_sets_one_password_however_many_use_it_at_once(install: Install) -> None:
    admin = set_up(install)
    link = invite(admin, "bea@example.com")
    token = link["path"].split("#token=", 1)[1]

    def redeem(password: str) -> Callable[[], Response]:
        return lambda: install.browser().post("/api/auth/reset", json={"token": token, "password": password})

    answers = at_once([redeem(PASSWORD), redeem(OTHER_PASSWORD)])
    assert answers == [200, 422]
    with install.sessions() as session:
        bea = session.scalar(select(User).where(User.email == "bea@example.com"))
        assert bea is not None and bea.reset_hash is None
        assert len(session.scalars(select(LoginSession).where(LoginSession.user_id == bea.id)).all()) == 1
