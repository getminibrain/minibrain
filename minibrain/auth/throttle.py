import math
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from minibrain.registry.models import SignInAttempt

ADDRESS_LIMIT = 30
ADDRESS_WINDOW = timedelta(minutes=5)
LOCK_AFTER = 10
LOCK_LIFETIME = timedelta(minutes=15)
KEPT_FOR = max(ADDRESS_WINDOW, LOCK_LIFETIME)
ACCOUNT_FREE = 3 * LOCK_AFTER
ACCOUNT_STEP = 5
LONGEST_WAIT = timedelta(seconds=60)
CHECKS_AT_ONCE = 4
BUSY_SECONDS = 1
BUSY = "The server is checking other passwords right now. Try again in a moment."
CHECKS = threading.BoundedSemaphore(CHECKS_AT_ONCE)


class TooManyAttempts(Exception):
    def __init__(self, message: str, seconds: int | None = None) -> None:
        super().__init__(message)
        self.seconds = seconds


class ChecksBusy(Exception):
    def __init__(self, message: str = BUSY, seconds: int = BUSY_SECONDS) -> None:
        super().__init__(message)
        self.seconds = seconds


def minutes_until(moment: datetime, until: datetime) -> int:
    return max(1, math.ceil((until - moment).total_seconds() / 60))


def seconds_until(moment: datetime, until: datetime) -> int:
    return max(1, math.ceil((until - moment).total_seconds()))


@contextmanager
def one_check() -> Iterator[None]:
    if not CHECKS.acquire(blocking=False):
        raise ChecksBusy()
    try:
        yield
    finally:
        CHECKS.release()


def forget_old(session: Session, moment: datetime) -> None:
    session.execute(delete(SignInAttempt).where(SignInAttempt.at < moment - KEPT_FOR))


def check_address(session: Session, address: str, moment: datetime) -> None:
    query = select(SignInAttempt.at).where(
        SignInAttempt.address == address, SignInAttempt.at >= moment - ADDRESS_WINDOW
    )
    times = sorted(session.scalars(query))
    if len(times) >= ADDRESS_LIMIT:
        until = times[-ADDRESS_LIMIT] + ADDRESS_WINDOW
        raise TooManyAttempts(
            f"Too many sign-in attempts from this address. Try again in {minutes_until(moment, until)} minutes.",
            seconds_until(moment, until),
        )


def account_wait_ends(session: Session, email: str, moment: datetime) -> datetime | None:
    query = select(SignInAttempt.at).where(
        SignInAttempt.email == email, SignInAttempt.failed.is_(True), SignInAttempt.at >= moment - LOCK_LIFETIME
    )
    failures = sorted(session.scalars(query))
    if len(failures) < ACCOUNT_FREE:
        return None
    wait = min(LONGEST_WAIT, timedelta(seconds=2 ** ((len(failures) - ACCOUNT_FREE) // ACCOUNT_STEP)))
    ends = failures[-1] + wait
    return ends if ends > moment else None


def check_account(session: Session, email: str, moment: datetime) -> None:
    ends = account_wait_ends(session, email, moment)
    if ends is not None:
        seconds = seconds_until(moment, ends)
        raise TooManyAttempts(
            f"Many wrong passwords were tried for this account. Try again in {seconds} seconds.", seconds
        )


def lock_ends(session: Session, address: str, email: str, moment: datetime) -> datetime | None:
    query = select(SignInAttempt.at).where(
        SignInAttempt.address == address,
        SignInAttempt.email == email,
        SignInAttempt.failed.is_(True),
        SignInAttempt.at >= moment - LOCK_LIFETIME,
    )
    failures = sorted(session.scalars(query))
    return failures[-LOCK_AFTER] + LOCK_LIFETIME if len(failures) >= LOCK_AFTER else None


def record(session: Session, address: str, email: str, moment: datetime, failed: bool = False) -> SignInAttempt:
    attempt = SignInAttempt(address=address, email=email, failed=failed, at=moment)
    session.add(attempt)
    return attempt


def begin(session: Session, address: str, email: str, moment: datetime) -> tuple[SignInAttempt, datetime | None]:
    forget_old(session, moment)
    check_address(session, address, moment)
    locked = lock_ends(session, address, email, moment)
    if locked is None:
        check_account(session, email, moment)
    attempt = record(session, address, email, moment, failed=locked is None)
    session.commit()
    return attempt, locked


def succeeded(session: Session, attempt: SignInAttempt) -> None:
    session.execute(update(SignInAttempt).where(SignInAttempt.id == attempt.id).values(failed=False))


def forget_failures(session: Session, email: str, address: str | None = None) -> None:
    query = delete(SignInAttempt).where(SignInAttempt.email == email, SignInAttempt.failed.is_(True))
    if address is not None:
        query = query.where(SignInAttempt.address == address)
    session.execute(query)
