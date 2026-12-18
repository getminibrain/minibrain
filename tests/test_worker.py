import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from sqlalchemy import select

from minibrain import cli
from minibrain import worker as worker_module
from minibrain.jobs import queue as queue_module
from minibrain.jobs.effects import DomainEffects
from minibrain.jobs.policy import policy
from minibrain.jobs.queue import STOPPED_WITH_WORKER
from minibrain.ml.context import ORPHANED_EXIT
from minibrain.registry.files import MissingArtifactError
from minibrain.registry.models import Job, JobKind
from minibrain.worker import CoordinatorClient, Worker
from tests.conftest import Harness
from tests.test_flow import SLUG, add_version, create_with_dataset
from tests.test_models import add_tiny

pytestmark = pytest.mark.both_stores

FAKE = {"train": "tests.fake_job", "eval": "tests.fake_job", "general": "tests.fake_job"}


def queued_training(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")


def train_job(harness: Harness) -> dict:
    job_id = harness.client.get(f"/api/jobs?model={SLUG}&kind=train").json()["items"][0]["id"]
    return harness.client.get(f"/api/jobs/{job_id}").json()


def test_worker_runs_training_and_hands_over_to_eval(harness: Harness) -> None:
    queued_training(harness)
    assert harness.worker(kinds=["train"], modules=FAKE).run_once()
    job = train_job(harness)
    assert job["status"] == "succeeded"
    assert job["outputs"]["adapter"]
    assert job["attempts"][0]["log"]
    log = harness.client.get(f"/api/artifacts/{job['attempts'][0]['log']}").text
    assert "half way" in log
    versions = harness.client.get(f"/api/models/{SLUG}/versions").json()
    assert versions[0]["status"] == "evaluating"
    assert harness.worker(kinds=["eval"], modules=FAKE).run_once()
    assert harness.client.get(f"/api/models/{SLUG}/versions").json()[0]["status"] == "ready"


def test_final_exit_code_fails_without_retry(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    queued_training(harness)
    monkeypatch.setenv("FAKE_JOB_EXIT", "2")
    monkeypatch.setenv("FAKE_JOB_ERROR", "recipe is invalid")
    harness.worker(kinds=["train"], modules=FAKE).run_once()
    job = train_job(harness)
    assert (job["status"], job["error"]) == ("failed", "recipe is invalid")
    assert job["attempts"][0]["retryable"] is False


def test_crash_is_retried(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    queued_training(harness)
    monkeypatch.setenv("FAKE_JOB_EXIT", "1")
    harness.worker(kinds=["train"], modules=FAKE).run_once()
    job = train_job(harness)
    assert (job["status"], job["attempts"][0]["retryable"]) == ("queued", True)


def test_cancel_stops_the_child_process(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    queued_training(harness)
    monkeypatch.setenv("FAKE_JOB_SECONDS", "60")
    monkeypatch.setattr(worker_module, "HEARTBEAT_SECONDS", 0.5)
    runner = threading.Thread(target=harness.worker(kinds=["train"], modules=FAKE).run_once)
    started = time.monotonic()
    runner.start()
    while train_job(harness)["status"] != "running":
        time.sleep(0.1)
    harness.client.post(f"/api/jobs/{train_job(harness)['id']}/cancel")
    runner.join(timeout=30)
    assert time.monotonic() - started < 25
    assert train_job(harness)["status"] == "cancelled"
    assert harness.client.get(f"/api/models/{SLUG}/versions").json()[0]["status"] == "cancelled"


def test_a_result_that_cannot_be_saved_fails_the_job_instead_of_leaving_it_running(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued_training(harness)

    def missing(_effects: DomainEffects, _session: Any, _job: Any) -> None:
        raise MissingArtifactError("dataset version 1234 has no artifact")

    monkeypatch.setattr(DomainEffects, "trained", missing)
    assert harness.worker(kinds=["train"], modules=FAKE).run_once()
    job = train_job(harness)
    assert (job["status"], job["attempts"][0]["outcome"]) == ("failed", "failed")
    assert "1234 has no artifact" in job["error"]
    assert harness.client.get(f"/api/models/{SLUG}/versions").json()[0]["status"] == "failed"


def test_lease_is_kept_while_the_worker_uploads_the_adapter(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    queued_training(harness)
    monkeypatch.setattr(queue_module, "LEASE", timedelta(seconds=1))
    monkeypatch.setattr(worker_module, "HEARTBEAT_SECONDS", 0.2)
    worker = harness.worker(kinds=["train"], modules=FAKE)
    upload = worker.outputs

    def slow_outputs(claim: dict[str, Any], attempt_dir: Any) -> dict[str, str]:
        for _ in range(15):
            time.sleep(0.2)
            harness.queue.expire()
        return upload(claim, attempt_dir)

    monkeypatch.setattr(worker, "outputs", slow_outputs)
    assert worker.run_once()
    job = train_job(harness)
    assert (job["status"], [attempt["outcome"] for attempt in job["attempts"]]) == ("succeeded", ["succeeded"])


def stopped_mid_run(worker: Worker, running: Callable[[], bool]) -> None:
    def run() -> None:
        with contextlib.suppress(worker_module.WorkerStoppedError):
            worker.run_once()

    runner = threading.Thread(target=run)
    runner.start()
    while not running():
        time.sleep(0.1)
    worker.client.stop.set()
    runner.join(timeout=60)


def test_a_job_stopped_with_its_worker_queues_again_without_spending_an_attempt(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued_training(harness)
    monkeypatch.setenv("FAKE_JOB_SECONDS", "60")
    for _ in range(3):
        worker = harness.worker(kinds=["train"], modules=FAKE)
        stopped_mid_run(worker, lambda: train_job(harness)["status"] == "running")
        assert train_job(harness)["status"] == "queued"
    attempts = train_job(harness)["attempts"]
    assert [(attempt["outcome"], attempt["error"]) for attempt in attempts] == [("lost", STOPPED_WITH_WORKER)] * 3
    monkeypatch.setenv("FAKE_JOB_SECONDS", "0")
    assert harness.worker(kinds=["train"], modules=FAKE).run_once()
    assert train_job(harness)["status"] == "succeeded"


def test_a_download_stopped_with_the_coordinator_queues_again(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_tiny(harness)
    body = {"variant": "tiny:bf16", "accept_license": True}
    assert harness.client.post("/api/catalog/tiny/download", json=body).status_code == 202
    monkeypatch.setenv("FAKE_JOB_SECONDS", "60")
    runner = harness.worker(kinds=["download"], modules={"download": "tests.fake_job"})

    def download() -> dict[str, Any]:
        with harness.sessions() as session:
            job = session.scalars(select(Job).where(Job.kind == "download")).one()
            return {"status": job.status, "attempt": job.attempt, "max_attempts": job.max_attempts}

    stopped_mid_run(runner, lambda: download()["status"] == "running")
    found = download()
    left = found["max_attempts"] - found["attempt"]
    assert found["status"] == "queued" and left == policy(JobKind.DOWNLOAD).max_attempts


class Unreachable:
    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        raise worker_module.httpx.ConnectError("the coordinator is gone")

    def stream(self, method: str, url: str, **kwargs: Any) -> Any:
        raise worker_module.httpx.ConnectError("the coordinator is gone")


def test_orphaned_worker_stops_without_waiting_out_retries(harness: Harness) -> None:
    config = harness.worker_config()
    worker = worker_module.Worker(config, client=worker_module.CoordinatorClient(config, http=Unreachable()))
    stop = threading.Event()
    thread = threading.Thread(target=worker.run_forever, args=(stop,))
    started = time.monotonic()
    thread.start()
    time.sleep(0.2)
    stop.set()
    thread.join(timeout=5)
    assert not thread.is_alive() and time.monotonic() - started < 3


class Outage:
    def __init__(self, inner: Any, after_claim: bool = True, lasting: float | None = None) -> None:
        self.inner = inner
        self.after_claim = after_claim
        self.lasting = lasting
        self.down = threading.Event()
        self.refused = 0

    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        if self.down.is_set():
            self.refused += 1
            raise httpx.ConnectError("the coordinator is restarting")
        response = self.inner.request(method, url, **kwargs)
        if self.after_claim and url.endswith("/check-in") and response.json().get("job"):
            self.after_claim = False
            self.down.set()
            if self.lasting is not None:
                self.come_back_after(self.lasting)
        return response

    def stream(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.stream(*args, **kwargs)

    def come_back_after(self, seconds: float) -> None:
        threading.Timer(seconds, self.down.clear).start()


def outage_worker(harness: Harness, outage: Outage) -> Worker:
    config = harness.worker_config(["train"])
    return Worker(config, client=CoordinatorClient(config, http=outage), modules=FAKE)


def test_a_job_keeps_running_while_coordinator_is_unreachable(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued_training(harness)
    monkeypatch.setattr(worker_module, "RETRIES", 2)
    monkeypatch.setattr(worker_module, "MAX_BACKOFF_SECONDS", 1.0)
    monkeypatch.setenv("FAKE_JOB_SECONDS", "3")
    outage = Outage(harness.client, lasting=4.5)
    assert outage_worker(harness, outage).run_once()
    job = train_job(harness)
    assert outage.refused > 2
    assert (job["status"], [attempt["outcome"] for attempt in job["attempts"]]) == ("succeeded", ["succeeded"])
    assert "half way" in harness.client.get(f"/api/jobs/{job['id']}/events").text


def test_the_worker_waits_for_coordinator_instead_of_exiting(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    queued_training(harness)
    monkeypatch.setattr(worker_module, "RETRIES", 2)
    monkeypatch.setattr(worker_module, "MAX_BACKOFF_SECONDS", 1.0)
    monkeypatch.setattr(worker_module, "CHECK_IN_SECONDS", 0.2)
    monkeypatch.setattr(worker_module, "configure_logging", lambda: None)
    outage = Outage(harness.client, after_claim=False)
    outage.down.set()
    outage.come_back_after(4.0)
    stop = threading.Event()
    running = threading.Thread(target=outage_worker(harness, outage).run_forever, args=(stop,))
    running.start()
    deadline = time.monotonic() + 30
    while train_job(harness)["status"] != "succeeded" and time.monotonic() < deadline:
        assert running.is_alive()
        time.sleep(0.2)
    stop.set()
    running.join(timeout=10)
    assert train_job(harness)["status"] == "succeeded"


def worker_files(harness: Harness) -> list[str]:
    root = harness.settings.home / "worker"
    kept = ("artifacts", "cache", "work")
    return sorted(
        str(path.relative_to(root))
        for path in root.rglob("*")
        if path.is_file() and path.parts[-1] != ".complete" and path.relative_to(root).parts[0] in kept
    )


def test_a_worker_keeps_only_what_queued_or_running_jobs_still_need(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued_training(harness)
    assert harness.worker(kinds=["train"], modules=FAKE).run_once()
    with harness.sessions() as session:
        evaluation = session.scalars(select(Job).where(Job.kind == "eval")).one()
        dataset, adapter = evaluation.params["dataset_version"]["id"], evaluation.params["adapter"]["id"]
    leftovers = worker_files(harness)
    assert leftovers and all(dataset in name or adapter in name for name in leftovers)
    assert any(name.startswith("cache/") for name in leftovers)
    assert harness.worker(kinds=["eval"], modules=FAKE).run_once()
    assert worker_files(harness) and all(adapter in name for name in worker_files(harness))
    while harness.worker(kinds=["general"], modules=FAKE).run_once():
        pass
    assert worker_files(harness) == []
    monkeypatch.setenv("FAKE_JOB_EXIT", "2")
    add_version(harness, "lora")
    harness.worker(kinds=["train"], modules=FAKE).run_once()
    assert worker_files(harness) == []


def test_a_job_whose_worker_is_gone_stops_itself() -> None:
    code = f"from minibrain.ml.context import leave_when_orphaned; leave_when_orphaned({os.getpid() + 999_999}, 0.05)"
    started = time.monotonic()
    gone = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, check=False)
    assert gone.returncode == ORPHANED_EXIT and time.monotonic() - started < 20
    assert "the worker that started this job is gone" in gone.stderr


def test_a_lost_lease_ends_the_jobs_bucket_publisher(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    queued_training(harness)
    made: list[worker_module.Publisher] = []

    def publisher(self: Worker, _claim: dict[str, Any]) -> worker_module.Publisher:
        made.append(worker_module.Publisher(self.client, tmp_path, False))
        return made[-1]

    def lost(*_args: Any, **_kwargs: Any) -> None:
        raise worker_module.LeaseLostError("the lease moved on")

    monkeypatch.setattr(Worker, "publisher", publisher)
    monkeypatch.setattr(Worker, "supervise", lost)
    harness.worker(kinds=["train"], modules=FAKE).run_once()
    made[0].thread.join(5)
    assert not made[0].thread.is_alive()


def test_a_child_that_exits_before_reading_its_secrets_is_reaped(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    runner = harness.worker(kinds=["train"], modules=FAKE)
    monkeypatch.setattr(Worker, "flush", lambda *_args, **_kwargs: True)
    flags = SimpleNamespace(lost=threading.Event(), cancel=threading.Event(), pause=threading.Event())
    lease = cast(worker_module.Lease, flags)
    ended = runner.supervise(
        1, "token", lease, ["tests.no_such_module"], tmp_path / "log.txt", secrets=b"x" * 4_000_000
    )
    assert ended.exit_code != 0 and not ended.cancelled


def test_a_second_signal_cannot_cut_the_worker_cleanup_short() -> None:
    handlers = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGINT)}
    try:
        with pytest.raises(SystemExit):
            cli.exit_quietly(signal.SIGTERM, None)
        assert all(signal.getsignal(number) == signal.SIG_IGN for number in handlers)
    finally:
        for number, handler in handlers.items():
            signal.signal(number, handler)
