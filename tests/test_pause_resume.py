import json
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from minibrain import worker as worker_module
from minibrain.auth.roles import Role
from minibrain.jobs.checkpoints import CHECKPOINT_WAIT
from minibrain.jobs.output import EVENT, STATE
from minibrain.jobs.queue import JobStateError, enqueue
from minibrain.ml import train
from minibrain.ml.checkpoints import SAVED, STATE_FILE, resume_point
from minibrain.registry.compute import REMOVED, node_id
from minibrain.registry.models import AuditEvent, Job, JobEvent, JobKind, Node, now
from minibrain.registry.models import Worker as WorkerRow
from minibrain.worker import Worker
from tests.conftest import Harness
from tests.test_accounts import csrf
from tests.test_devices import hooks
from tests.test_flow import SLUG
from tests.test_worker import FAKE, queued_training, train_job


@pytest.fixture(autouse=True)
def no_backoff(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(harness.queue, "delay", lambda _attempt: timedelta(0))


def version(harness: Harness) -> dict:
    return harness.client.get(f"/api/models/{SLUG}/versions").json()[0]


def audited(harness: Harness, action: str) -> list[str]:
    with harness.sessions() as session:
        return list(session.scalars(select(AuditEvent.target).where(AuditEvent.action == action)))


def work_folder(harness: Harness, job_id: int) -> Path:
    return harness.settings.home / "worker" / "work" / f"job-{job_id}"


def paused_run(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> tuple[int, Worker]:
    queued_training(harness)
    monkeypatch.setenv("FAKE_JOB_SECONDS", "60")
    monkeypatch.setenv("FAKE_JOB_CHECKPOINT", "4")
    monkeypatch.setattr(worker_module, "HEARTBEAT_SECONDS", 0.3)
    worker = harness.worker(kinds=["train"], modules=FAKE)
    runner = threading.Thread(target=worker.run_once)
    runner.start()
    while train_job(harness)["status"] != "running":
        time.sleep(0.1)
    job_id = train_job(harness)["id"]
    asked = harness.client.post(f"/api/jobs/{job_id}/pause")
    assert asked.status_code == 200 and asked.json()["pause_requested"]
    runner.join(timeout=30)
    assert not runner.is_alive()
    monkeypatch.delenv("FAKE_JOB_SECONDS")
    monkeypatch.delenv("FAKE_JOB_CHECKPOINT")
    return job_id, worker


def test_a_retry_after_a_crash_resumes_from_its_checkpoint(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    queued_training(harness)
    monkeypatch.setenv("FAKE_JOB_CHECKPOINT", "3")
    monkeypatch.setenv("FAKE_JOB_EXIT", "1")
    worker = harness.worker(kinds=["train"], modules=FAKE)
    assert worker.run_once()
    crashed = train_job(harness)
    assert (crashed["status"], crashed["resumed_from"]) == ("queued", None)
    monkeypatch.delenv("FAKE_JOB_CHECKPOINT")
    monkeypatch.delenv("FAKE_JOB_EXIT")
    assert worker.run_once()
    job = train_job(harness)
    assert (job["status"], job["attempt"], job["resumed_from"]) == ("succeeded", 2, 3)


def test_a_retry_waits_for_the_machine_with_its_checkpoint_then_runs_anywhere(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued_training(harness)
    monkeypatch.setenv("FAKE_JOB_CHECKPOINT", "3")
    monkeypatch.setenv("FAKE_JOB_EXIT", "1")
    worker = harness.worker(kinds=["train"], modules=FAKE)
    assert worker.run_once()
    crashed = train_job(harness)
    assert (crashed["status"], crashed["checkpoint_host"]) == ("queued", worker.config.host)
    assert crashed["wait"]["line"]["pool"] == "local"
    assert crashed["wait"]["line"]["after"].startswith(
        f": waiting for {worker.config.host}, where its checkpoint is; any machine in "
    )
    assert harness.claim(["train"], worker_id="elsewhere") is None
    later = now() + CHECKPOINT_WAIT + timedelta(seconds=1)
    monkeypatch.setattr(harness.queue, "clock", lambda: later)
    claim = harness.claim(["train"], worker_id="elsewhere")
    assert claim is not None and claim["job_id"] == crashed["id"]
    assert train_job(harness)["checkpoint_host"] is None


def lost_after_a_checkpoint(harness: Harness, seen_minutes_ago: int) -> int:
    queued_training(harness)
    body = {"worker": {"id": "gone", "host": "gpu-gone", "kinds": ["train"], "gpus": 1, "pool": "local"}, "job": True}
    claim = harness.internal("/check-in", body).json()["job"]
    with harness.sessions() as session:
        session.add(
            JobEvent(job_id=claim["job_id"], attempt=1, kind=EVENT, name=SAVED, message="saved", data={"step": 3})
        )
        gone = session.get(WorkerRow, "gone")
        stale = session.get(Job, claim["job_id"])
        assert gone is not None and stale is not None
        gone.seen_at = now() - timedelta(minutes=seen_minutes_ago)
        stale.lease_expires_at = now() - timedelta(minutes=1)
        session.commit()
    assert harness.queue.expire() == 1
    return claim["job_id"]


def test_a_retry_runs_anywhere_at_once_when_the_machine_with_its_checkpoint_is_offline(harness: Harness) -> None:
    job_id = lost_after_a_checkpoint(harness, seen_minutes_ago=5)
    lost = train_job(harness)
    assert (lost["status"], lost["checkpoint_host"], lost["error"]) == ("queued", None, "the worker stopped responding")
    claim = harness.claim(["train"], worker_id="elsewhere")
    assert claim is not None and claim["job_id"] == job_id


def test_a_lost_run_whose_machine_is_still_online_waits_for_it(harness: Harness) -> None:
    job_id = lost_after_a_checkpoint(harness, seen_minutes_ago=0)
    assert train_job(harness)["checkpoint_host"] == "gpu-gone"
    assert harness.claim(["train"], worker_id="elsewhere") is None
    with harness.sessions() as session:
        states = session.scalars(select(JobEvent.message).where(JobEvent.job_id == job_id, JobEvent.kind == STATE))
        assert any("on gpu-gone, where its checkpoint is (any machine after 5 minutes)" in item for item in states)
    back = {"worker": {"id": "gone", "host": "gpu-gone", "kinds": ["train"], "gpus": 1, "pool": "local"}, "job": True}
    assert harness.internal("/check-in", back).json()["job"]["job_id"] == job_id


def test_a_run_whose_worker_stopped_responding_resumes_on_that_machine(harness: Harness) -> None:
    queued_training(harness)
    worker = harness.worker(kinds=["train"], modules=FAKE)
    host = worker.config.host
    body = {"worker": {"id": "gone", "host": host, "kinds": ["train"], "gpus": 1, "pool": "local"}, "job": True}
    claim = harness.internal("/check-in", body).json()["job"]
    saved = work_folder(harness, claim["job_id"]) / "checkpoints" / "checkpoint-7"
    saved.mkdir(parents=True)
    (saved / STATE_FILE).write_text("{}")
    with harness.sessions() as session:
        stale = session.get(Job, claim["job_id"])
        assert stale is not None
        stale.lease_expires_at = now() - timedelta(minutes=1)
        session.commit()
    assert harness.queue.expire() == 1
    lost = train_job(harness)
    assert (lost["status"], lost["error"]) == ("queued", "the worker stopped responding")
    assert worker.run_once()
    job = train_job(harness)
    assert (job["status"], job["attempt"], job["resumed_from"]) == ("succeeded", 2, 7)


def test_pause_keeps_the_checkpoint_and_resume_continues_on_that_machine(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id, worker = paused_run(harness, monkeypatch)
    job = train_job(harness)
    assert (job["status"], job["pause_requested"], job["attempts"][0]["outcome"]) == ("paused", False, "paused")
    assert (job["checkpoint_pool"], job["checkpoint_host"]) == ("local", worker.config.host)
    assert (version(harness)["status"], version(harness)["job"]["status"]) == ("training", "paused")
    assert (work_folder(harness, job_id) / "checkpoints" / "checkpoint-4").is_dir()
    assert audited(harness, "job.pause") == [f"job:{job_id}"]
    resumed = harness.client.post(f"/api/jobs/{job_id}/resume")
    assert (resumed.status_code, resumed.json()["status"], resumed.json()["max_attempts"]) == (200, "queued", 4)
    assert audited(harness, "job.resume") == [f"job:{job_id}"]
    assert harness.claim(["train"], worker_id="elsewhere") is None
    assert worker.run_once()
    job = train_job(harness)
    assert (job["status"], job["attempt"], job["resumed_from"]) == ("succeeded", 2, 4)
    assert version(harness)["status"] == "evaluating"


def test_a_queued_run_pauses_at_once_and_resumes_anywhere(harness: Harness) -> None:
    queued_training(harness)
    job_id = train_job(harness)["id"]
    held = harness.client.post(f"/api/jobs/{job_id}/pause").json()
    assert (held["status"], held["checkpoint_host"]) == ("paused", None)
    assert harness.claim(["train"]) is None
    again = harness.client.post(f"/api/jobs/{job_id}/pause")
    assert again.status_code == 409 and "already paused" in again.json()["detail"]
    assert harness.client.post(f"/api/jobs/{job_id}/resume").json()["status"] == "queued"
    claim = harness.claim(["train"])
    assert claim is not None and claim["job_id"] == job_id


def test_resume_says_so_when_the_machine_with_the_checkpoint_is_gone(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id, worker = paused_run(harness, monkeypatch)
    host = worker.config.host
    with harness.sessions() as session:
        node = session.get(Node, node_id("local", host))
        assert node is not None
        node.state = REMOVED
        session.commit()
    refused = harness.client.post(f"/api/jobs/{job_id}/resume")
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        f"Can't resume: {host} is no longer in pool local, and the checkpoint is only on that machine. "
        "Cancel this run and train again."
    )
    assert train_job(harness)["status"] == "paused"
    assert harness.client.post(f"/api/jobs/{job_id}/cancel").json()["status"] == "cancelled"
    assert version(harness)["status"] == "cancelled"


def test_only_builders_pause_and_only_training_pauses(harness: Harness) -> None:
    queued_training(harness)
    job_id = train_job(harness)["id"]
    viewer = harness.person(Role.VIEWER)
    assert viewer.post(f"/api/jobs/{job_id}/pause", headers=csrf(viewer)).status_code == 403
    with harness.sessions() as session:
        other = enqueue(session, JobKind.VERIFY, {})
        session.commit()
        other_id = other.id
    refused = harness.client.post(f"/api/jobs/{other_id}/pause")
    assert refused.status_code == 409 and "only training can be paused" in refused.json()["detail"]
    finished = harness.client.post(f"/api/jobs/{job_id}/resume")
    assert finished.status_code == 409 and "only a paused run can be resumed" in finished.json()["detail"]


def test_deleting_a_version_cancels_its_paused_run(harness: Harness) -> None:
    queued_training(harness)
    job_id = train_job(harness)["id"]
    assert harness.client.post(f"/api/jobs/{job_id}/pause").json()["status"] == "paused"
    refused = harness.client.delete(f"/api/models/{SLUG}/versions/1")
    assert refused.status_code == 409 and refused.json()["jobs"][0]["status"] == "paused"
    accepted = harness.client.delete(f"/api/models/{SLUG}/versions/1", params={"cancel_jobs": True})
    assert accepted.status_code == 204
    assert 1 not in [item["number"] for item in harness.client.get(f"/api/models/{SLUG}/versions").json()]
    with harness.sessions() as session:
        job = session.get(Job, job_id)
        assert job is not None and job.status == "cancelled"


def test_the_newest_complete_checkpoint_is_the_resume_point(tmp_path: Path) -> None:
    for step, complete in ((50, True), (100, True), (150, False)):
        folder = tmp_path / f"checkpoint-{step}"
        folder.mkdir()
        if complete:
            (folder / STATE_FILE).write_text(json.dumps({"global_step": step}))
    assert resume_point(tmp_path) == tmp_path / "checkpoint-100"
    assert not (tmp_path / "checkpoint-150").exists()
    assert resume_point(tmp_path / "missing") is None


def test_a_slow_run_saves_a_checkpoint_at_least_every_ten_minutes(tmp_path: Path) -> None:
    moments = iter([0.0, 300.0, train.CHECKPOINT_SECONDS + 1])
    clock = train.CheckpointClock(clock=lambda: next(moments))
    args, state, control = hooks(tmp_path)
    clock.on_train_begin(args, state, control)
    clock.on_step_end(args, state, control)
    assert not control.should_save
    clock.on_step_end(args, state, control)
    assert control.should_save


def test_a_paused_run_cancelled_while_it_is_resumed_stays_cancelled(harness: Harness) -> None:
    queued_training(harness)
    job_id = train_job(harness)["id"]
    assert harness.client.post(f"/api/jobs/{job_id}/pause").json()["status"] == "paused"
    with harness.sessions() as resuming:
        stale = resuming.get(Job, job_id)
        assert stale is not None and stale.status == "paused"
        assert harness.client.post(f"/api/jobs/{job_id}/cancel").status_code == 200
        with pytest.raises(JobStateError, match="only a paused run can be resumed"):
            harness.queue.resume(resuming, stale)
        resuming.commit()
    assert train_job(harness)["status"] == "cancelled"
