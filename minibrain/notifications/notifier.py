import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from minibrain.api.problems import Problem, collect
from minibrain.api.system import coordinator_stores
from minibrain.artifacts import ArtifactStore
from minibrain.leader import Leader
from minibrain.models.engine_waits import EngineWaits
from minibrain.models.hardware import NodeReport
from minibrain.models.machine_metrics import MetricsHistory
from minibrain.notifications.needs import COORDINATOR_SHORT, LEADER_KINDS, platform_raises, shortage_raise
from minibrain.notifications.outcomes import outcomes
from minibrain.notifications.pressure import CoordinatorPressure, Shortage, limits_of
from minibrain.notifications.release import release_raise
from minibrain.notifications.store import Raise, prune, raise_one, resolve_key, resolve_missing, resolve_stale
from minibrain.policy import load as load_policy
from minibrain.registry.models import now
from minibrain.settings import Settings
from minibrain.versions import library_version

SYNC_SECONDS = 15.0
STALE_COORDINATOR = timedelta(minutes=5)

log = logging.getLogger("minibrain.notifications")


class Notifier:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        settings: Settings,
        store: ArtifactStore,
        pressure: CoordinatorPressure,
        metrics: MetricsHistory,
        local: Callable[[], NodeReport],
        leader: Leader,
        waits: EngineWaits | None = None,
    ) -> None:
        self.sessions = sessions
        self.settings = settings
        self.store = store
        self.pressure = pressure
        self.metrics = metrics
        self.local = local
        self.leader = leader
        self.waits = waits
        self.version = library_version("minibrain")

    def own_machine(self, session: Session, shortage: Shortage | None, at: datetime) -> None:
        if shortage is None:
            resolve_key(session, f"{COORDINATOR_SHORT}:{self.pressure.node}", at)
        else:
            raise_one(session, shortage_raise(session, shortage), at)

    def raise_all(self, session: Session, items: list[Raise], at: datetime) -> None:
        for item in items:
            raise_one(session, item, at)

    def problems(self, session: Session) -> list[Problem]:
        stores = coordinator_stores(session, self.settings, self.store)
        return collect(session, self.local(), self.metrics, stores, True, waits=self.waits)

    def platform(self, session: Session, problems: list[Problem], shortage: Shortage | None, at: datetime) -> None:
        self.release(session, at)
        needed = platform_raises(session, self.settings, problems, shortage, at)
        self.raise_all(session, needed, at)
        resolve_missing(session, LEADER_KINDS, {item.key for item in needed}, at)
        resolve_stale(session, COORDINATOR_SHORT, at - STALE_COORDINATOR, at)
        self.raise_all(session, outcomes(session, at), at)
        prune(session, at)

    def release(self, session: Session, at: datetime) -> None:
        found = release_raise(session, self.version)
        if found is not None:
            raise_one(session, found, at)

    def run_once(self, at: datetime | None = None) -> None:
        moment = at or now()
        with self.sessions() as session:
            shortage = self.pressure.check(limits_of(load_policy(session).values), moment)
            problems = self.problems(session) if self.leader.held() else None
            self.own_machine(session, shortage, moment)
            if problems is not None:
                self.platform(session, problems, shortage, moment)
            session.commit()

    def forever(self, stop: threading.Event) -> None:
        while not stop.wait(SYNC_SECONDS):
            try:
                self.run_once()
            except Exception:
                log.exception("notifications could not be brought up to date")
