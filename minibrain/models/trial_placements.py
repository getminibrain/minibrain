import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from minibrain.models.placement import deployments
from minibrain.registry.models import Setting, now
from minibrain.serve.engines import IDLE_SECONDS

PREFIX = "trial."
LASTS = timedelta(seconds=IDLE_SECONDS)

log = logging.getLogger("minibrain.models")


def setting_key(key: str) -> str:
    return f"{PREFIX}{key}"


def fresh(moment: datetime | None = None) -> datetime:
    return (moment or now()) - LASTS


def trials(session: Session) -> dict[str, str]:
    query = select(Setting).where(Setting.key.startswith(PREFIX), Setting.updated_at >= fresh())
    found: dict[str, str] = {}
    for row in session.scalars(query):
        pool = row.value.get("pool") if isinstance(row.value, dict) else None
        if isinstance(pool, str):
            found[row.key.removeprefix(PREFIX)] = pool
    return found


def trial_pool(session: Session, key: str) -> str | None:
    return trials(session).get(key)


def place(session: Session, key: str, pool: str) -> None:
    moment = now()
    session.execute(delete(Setting).where(Setting.key.startswith(PREFIX), Setting.updated_at < fresh(moment)))
    found = session.get(Setting, setting_key(key))
    if found is None:
        session.add(Setting(key=setting_key(key), value={"pool": pool}, updated_at=moment))
        return
    found.value = {"pool": pool}
    found.updated_at = moment


def forget(session: Session, key: str) -> bool:
    found = session.get(Setting, setting_key(key))
    if found is None:
        return False
    session.delete(found)
    return True


def keep(sessions: sessionmaker[Session], key: str) -> None:
    try:
        with sessions() as session:
            found = session.get(Setting, setting_key(key))
            if found is not None and found.updated_at >= fresh():
                found.updated_at = now()
                session.commit()
    except SQLAlchemyError:
        log.warning("could not keep the trial placement of %s", key, exc_info=True)


def placed_in(session: Session, pool: str) -> set[str]:
    deployed = {key for _, key, where in deployments(session) if where == pool}
    return deployed | {key for key, where in trials(session).items() if where == pool}
