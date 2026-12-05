import logging
import socket
import threading
import time
import uuid
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from minibrain.artifacts import ArtifactStore
from minibrain.jobs.output import EVENT
from minibrain.jobs.queue import Claim, EventIn, LeaseError, SqlJobQueue, WorkerInfo
from minibrain.registry.models import JobKind
from minibrain.retrieval.embedders import Embedders, shared
from minibrain.retrieval.index import IndexProblem, Sync, SyncCancelled
from minibrain.settings import Settings

log = logging.getLogger("minibrain.retrieval")

POLL_SECONDS = 2.0
BEAT_SECONDS = 10.0
CANCELLED = "cancelled"


class Lease:
    def __init__(self, queue: SqlJobQueue, claim: Claim, clock: Callable[[], float] = time.monotonic) -> None:
        self.queue = queue
        self.claim = claim
        self.clock = clock
        self.beaten = clock()
        self.stop = False

    def beat(self) -> None:
        if self.clock() - self.beaten < BEAT_SECONDS:
            return
        self.beaten = self.clock()
        self.stop = self.queue.heartbeat(self.claim.job_id, self.claim.token).cancel

    def report(self, message: str, progress: float | None) -> None:
        data = {"progress": progress} if progress is not None else None
        event = EventIn(kind=EVENT, message=message, data=data, name="index.progress")
        self.queue.record(self.claim.job_id, self.claim.token, [event])
        self.beat()

    def cancelled(self) -> bool:
        self.beat()
        return self.stop


class IndexRunner:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        settings: Settings,
        store: ArtifactStore,
        queue: SqlJobQueue,
        embedders: Embedders | None = None,
    ) -> None:
        self.sessions = sessions
        self.settings = settings
        self.store = store
        self.queue = queue
        self.embedders = embedders or shared()
        self.worker = WorkerInfo(
            id=f"coordinator-index-{uuid.uuid4().hex[:8]}",
            host=socket.gethostname(),
            kinds=[JobKind.INDEX_SYNC],
            gpus=0,
        )

    def run_once(self) -> bool:
        claim = self.queue.claim(self.worker)
        if claim is None:
            return False
        self.run(claim)
        return True

    def run(self, claim: Claim) -> None:
        lease = Lease(self.queue, claim)
        model_id = int(claim.params["model_id"])
        try:
            result = Sync(
                self.sessions, self.settings, self.store, self.embedders, model_id, lease.report, lease.cancelled
            ).run()
        except LeaseError:
            return
        except SyncCancelled:
            self.queue.fail(claim.job_id, claim.token, CANCELLED, False, None)
        except IndexProblem as error:
            self.queue.fail(claim.job_id, claim.token, str(error), False, None)
        except Exception as error:
            log.exception("index sync %s failed", claim.job_id)
            self.queue.fail(claim.job_id, claim.token, f"{type(error).__name__}: {error}", True, None)
        else:
            self.queue.complete(claim.job_id, claim.token, result, {}, None)

    def forever(self, stop: threading.Event) -> None:
        while not stop.wait(POLL_SECONDS):
            try:
                while self.run_once() and not stop.is_set():
                    pass
            except Exception:
                log.exception("the index runner stopped a round")
