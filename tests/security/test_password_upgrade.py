import secrets

from sqlalchemy import select

from minibrain.auth.passwords import ITERATIONS, SCHEME, encoded, kdf, needs_rehash, normalized, verify_password
from minibrain.registry.models import User
from tests.test_accounts import ADMIN, PASSWORD, Install, install, set_up

__all__ = ["install"]

OLD_ITERATIONS = 1_000


def weaker_hash(password: str, iterations: int = OLD_ITERATIONS, salt_bytes: int = 8) -> str:
    salt = secrets.token_bytes(salt_bytes)
    key = kdf(salt, iterations).derive(normalized(password))
    return f"{SCHEME}${iterations}${encoded(salt)}${encoded(key)}"


def stored(install: Install) -> str:
    with install.sessions() as session:
        found = session.scalar(select(User.password_hash).where(User.email == ADMIN))
    assert found is not None
    return found


def test_a_sign_in_brings_a_weaker_stored_hash_up_to_todays_parameters(install: Install) -> None:
    set_up(install, install.browser())
    with install.sessions() as session:
        user = session.scalar(select(User).where(User.email == ADMIN))
        assert user is not None
        user.password_hash = weaker_hash(PASSWORD)
        session.commit()
    old = stored(install)
    assert needs_rehash(old) and verify_password(PASSWORD, old)
    wrong = install.browser().post("/api/auth/login", json={"email": ADMIN, "password": "not it, not it"})
    assert wrong.status_code == 401 and stored(install) == old
    right = install.browser().post("/api/auth/login", json={"email": ADMIN, "password": PASSWORD})
    assert right.status_code == 200
    new = stored(install)
    assert new != old and not needs_rehash(new) and verify_password(PASSWORD, new)
    assert new.split("$")[1] == str(ITERATIONS)
    assert install.browser().post("/api/auth/login", json={"email": ADMIN, "password": PASSWORD}).status_code == 200
    assert stored(install) == new


def test_only_hashes_weaker_than_todays_need_a_new_hash() -> None:
    assert needs_rehash(None) and needs_rehash("") and needs_rehash("md5$x") and needs_rehash("pbkdf2-sha256$x$y$z")
    assert needs_rehash(weaker_hash("a long passphrase", ITERATIONS, salt_bytes=8))
    assert needs_rehash(weaker_hash("a long passphrase", ITERATIONS - 1, salt_bytes=16))
    assert not needs_rehash(weaker_hash("a long passphrase", ITERATIONS, salt_bytes=16))
