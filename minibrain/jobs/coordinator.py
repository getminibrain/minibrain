import logging
import platform
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import Response
from sqlalchemy.orm import Session, sessionmaker

from minibrain.api.bases import base_weights, live
from minibrain.api.internal import CLAIM_POLL_SECONDS, EventsBody, claim_once, kept_for, require_artifacts
from minibrain.artifacts import ArtifactStore, Packing
from minibrain.console import quiet
from minibrain.jobs.queue import EventIn, LeaseError, SqlJobQueue, WorkerInfo
from minibrain.models.bucket import WEIGHTS, stored_files, writes_bucket
from minibrain.models.hardware import LOCAL_POOL
from minibrain.registry.files import register
from minibrain.registry.models import BaseModel
from minibrain.settings import Settings
from minibrain.worker import (
    COORDINATOR_KINDS,
    CoordinatorClient,
    LeaseLostError,
    Worker,
    WorkerConfig,
    WorkerStoppedError,
)

log = logging.getLogger("minibrain.jobs")


class NoHttp:
    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        raise RuntimeError(f"the coordinator's own jobs make no HTTP call ({method} {url})")

    def stream(self, method: str, url: str, **kwargs: Any) -> Any:
        raise RuntimeError(f"the coordinator's own jobs make no HTTP call ({method} {url})")


class LocalClient(CoordinatorClient):
    def __init__(
        self,
        config: WorkerConfig,
        sessions: sessionmaker[Session],
        settings: Settings,
        store: ArtifactStore,
        queue: SqlJobQueue,
    ) -> None:
        super().__init__(config, http=NoHttp())
        self.sessions = sessions
        self.settings = settings
        self.shared = store
        self.queue = queue
        self.info = WorkerInfo(id=config.id, host=config.host, kinds=list(config.kinds), gpus=0, pool=config.pool)

    def hold(self, lease: str | None) -> None:
        return None

    def register(self) -> str | None:
        return None

    def check_in(
        self, running: list[str], job: bool, wait: float, waiting: dict[str, str] | None = None
    ) -> dict[str, Any]:
        return {"engines": None, "job": self.claim(wait) if job else None}

    def claim(self, wait: float) -> dict[str, Any] | None:
        deadline = time.monotonic() + wait
        while True:
            with self.sessions() as session:
                found = claim_once(session, self.queue, self.settings, self.info)
            if found is not None:
                return found.model_dump(mode="json")
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            if self.stop.wait(min(CLAIM_POLL_SECONDS, left)):
                raise WorkerStoppedError("the coordinator is stopping")

    def heartbeat(self, job_id: int, token: str) -> dict[str, Any]:
        try:
            beat = self.queue.heartbeat(job_id, token)
        except LeaseError as error:
            raise LeaseLostError(str(error)) from error
        return {"cancel": beat.cancel, "lease_expires_at": beat.lease_expires_at.isoformat(), "pause": beat.pause}

    def events(self, job_id: int, token: str, events: list[dict[str, Any]], final: bool) -> None:
        body = EventsBody.model_validate({"token": token, "events": events})
        found = [EventIn(e.kind, e.message, e.data, e.level, e.name, e.at) for e in body.events]
        try:
            self.queue.record(job_id, token, found)
        except LeaseError as error:
            raise LeaseLostError(str(error)) from error

    def complete(
        self, job_id: int, token: str, result: dict[str, Any], outputs: dict[str, str], log: str | None
    ) -> None:
        with self.sessions() as session:
            require_artifacts(session, [*outputs.values(), log])
        try:
            self.queue.complete(job_id, token, result, outputs, log)
        except LeaseError as error:
            raise LeaseLostError(str(error)) from error

    def paused(self, job_id: int, token: str, log: str | None) -> None:
        try:
            self.queue.paused(job_id, token, log)
        except LeaseError as error:
            raise LeaseLostError(str(error)) from error

    def fail(
        self, job_id: int, token: str, error: str, retryable: bool, log: str | None, code: str | None = None
    ) -> None:
        try:
            self.queue.fail(job_id, token, error, retryable, log, code)
        except LeaseError as lost:
            raise LeaseLostError(str(lost)) from lost

    def interrupted(self, job_id: int, token: str) -> None:
        try:
            self.queue.interrupted(job_id, token)
        except LeaseError as lost:
            raise LeaseLostError(str(lost)) from lost

    def keep(self, artifact_id: str, kind: str, packing: str, name: str, source: Any, replace: bool = False) -> str:
        with source:
            stored = self.shared.put_stream(source, artifact_id, replace)
        with self.sessions() as session:
            register(session, stored.id, kind, packing, name, stored.size)
            session.commit()
        return stored.id

    def upload(self, store: ArtifactStore, artifact_id: str, kind: str, packing: str, name: str) -> str:
        return self.keep(artifact_id, kind, packing, name, store.open(artifact_id))

    def upload_file(self, path: Path, artifact_id: str, name: str, replace: bool) -> None:
        if not writes_bucket(self.shared):
            raise RuntimeError("Storage is no longer a bucket; start the transfer again")
        self.keep(artifact_id, WEIGHTS, Packing.FILE, name, path.open("rb"), replace)

    def stored(self, base_model_id: str) -> list[dict[str, Any]]:
        with self.sessions() as session:
            model = session.get(BaseModel, base_model_id)
            if model is None:
                raise RuntimeError(f"model {base_model_id} not found")
            return stored_files(session, self.shared, model)

    def bases(self, key: str) -> dict[str, Any]:
        with self.sessions() as session:
            return base_weights(session, self.settings, self.shared, key, Response()).model_dump(mode="json")

    def kept(self, jobs: list[int], artifacts: list[str]) -> tuple[set[int], set[str]]:
        with self.sessions() as session:
            found = kept_for(session, self.config.pool, jobs, artifacts)
        return set(found.jobs), set(found.artifacts)

    def live_bases(self) -> dict[str, str | None]:
        with self.sessions() as session:
            return dict(live(session).bases)

    def download(self, store: ArtifactStore, artifact_id: str) -> None:
        if store.has(artifact_id):
            return
        with self.shared.open(artifact_id) as source:
            store.put_stream(source, expected=artifact_id)


class CoordinatorJobs:
    def __init__(
        self, sessions: sessionmaker[Session], settings: Settings, store: ArtifactStore, queue: SqlJobQueue
    ) -> None:
        config = WorkerConfig(
            api_url="",
            token="",
            home=settings.home / "jobs",
            kinds=[str(kind) for kind in COORDINATOR_KINDS],
            gpus=0,
            id=f"coordinator-jobs-{uuid.uuid4().hex[:8]}",
            host=platform.node(),
            pool=LOCAL_POOL,
            prune=False,
        )
        self.client = LocalClient(config, sessions, settings, store, queue)
        self.worker = Worker(config, client=self.client, say=quiet)

    def run_once(self, wait: float = 0.0) -> bool:
        return self.worker.run_once(wait)

    def forever(self, stop: threading.Event) -> None:
        self.client.stop = stop
        try:
            self.worker.keep_trying(stop)
        except WorkerStoppedError:
            return
        except Exception:
            log.exception("the coordinator's job runner stopped")
        finally:
            if stop.is_set():
                self.worker.finish_job()
