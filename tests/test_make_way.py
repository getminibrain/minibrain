import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from minibrain import worker as worker_module
from minibrain.base_models import QWEN3_0_6B
from minibrain.jobs.make_way import BACKGROUND_PRIORITY, WAITED
from minibrain.jobs.output import STATE
from minibrain.registry.compute import node_id
from minibrain.registry.models import Job, JobEvent, JobKind, JobStatus, now
from tests.conftest import Harness
from tests.test_flow import add_version
from tests.test_general_ability import trained
from tests.test_gpu_sharing import SMALL_GPU
from tests.test_worker import FAKE

KINDS: list[str] = [JobKind.GENERAL, JobKind.TRAIN]


def states(harness: Harness, job_id: int) -> list[str]:
    with harness.sessions() as session:
        found = select(JobEvent.message).where(JobEvent.job_id == job_id, JobEvent.kind == STATE)
        return list(session.scalars(found))


def queued_a_while_ago(harness: Harness, job_id: int) -> None:
    with harness.sessions() as session:
        moved = update(Job).where(Job.id == job_id).values(run_after=now() - WAITED - timedelta(seconds=1))
        session.execute(moved)
        session.commit()


def queued_training_job(harness: Harness) -> int:
    add_version(harness, "lora")
    with harness.sessions() as session:
        waiting = select(Job.id).where(Job.kind == JobKind.TRAIN, Job.status == JobStatus.QUEUED)
        return int(session.scalars(waiting).one())


def running_general(harness: Harness) -> int | None:
    with harness.sessions() as session:
        running = select(Job.id).where(Job.kind == JobKind.GENERAL, Job.status == JobStatus.RUNNING)
        return session.scalars(running).first()


def beat(harness: Harness, claim: dict) -> bool:
    return harness.internal(f"/jobs/{claim['job_id']}/heartbeat", {"token": claim["token"]}).json()["pause"]


def test_a_general_run_makes_way_once_for_a_job_left_waiting_behind_it(harness: Harness) -> None:
    trained(harness)
    claim = harness.claim(KINDS)
    assert claim is not None and claim["kind"] == JobKind.GENERAL
    with harness.sessions() as session:
        general = session.get(Job, claim["job_id"])
        assert general is not None and general.priority == BACKGROUND_PRIORITY
    waiting = queued_training_job(harness)
    assert not beat(harness, claim)
    queued_a_while_ago(harness, waiting)
    assert beat(harness, claim)
    assert f"making way for train job {waiting}; it carries on after" in states(harness, claim["job_id"])
    with harness.sessions() as session:
        session.execute(update(Job).where(Job.id == claim["job_id"]).values(pause_requested=False))
        session.commit()
    assert not beat(harness, claim)
    paused = harness.internal(f"/jobs/{claim['job_id']}/paused", {"token": claim["token"], "log": None})
    assert paused.status_code == 204
    job = harness.client.get(f"/api/jobs/{claim['job_id']}").json()
    assert (job["status"], job["attempts"][0]["outcome"]) == ("queued", "paused")
    following = harness.claim(KINDS)
    assert following is not None and following["job_id"] == waiting


def test_the_worker_stops_a_general_run_for_waiting_training_and_runs_it_again_after(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    trained(harness)
    monkeypatch.setenv("FAKE_JOB_SECONDS", "60")
    monkeypatch.setattr(worker_module, "HEARTBEAT_SECONDS", 0.3)
    worker = harness.worker(kinds=KINDS, modules=FAKE)
    runner = threading.Thread(target=worker.run_once)
    runner.start()
    while (general := running_general(harness)) is None:
        time.sleep(0.1)
    waiting = queued_training_job(harness)
    queued_a_while_ago(harness, waiting)
    runner.join(timeout=30)
    assert not runner.is_alive()
    assert harness.client.get(f"/api/jobs/{general}").json()["status"] == "queued"
    monkeypatch.delenv("FAKE_JOB_SECONDS")
    assert worker.run_once()
    assert harness.client.get(f"/api/jobs/{waiting}").json()["status"] == "succeeded"
    while worker.run_once():
        continue
    assert harness.client.get(f"/api/jobs/{general}").json()["status"] == "succeeded"


def test_a_general_run_makes_way_once_for_an_engine_waiting_for_its_gpu(harness: Harness) -> None:
    trained(harness)
    worker = {"id": "w-small", "host": SMALL_GPU.host, "kinds": KINDS, "gpus": 1, "pool": "local", "serves": False}
    body = {"worker": worker | {"hardware": SMALL_GPU.as_dict()}, "job": True}
    claim = harness.internal("/check-in", body).json()["job"]
    assert claim is not None and claim["kind"] == JobKind.GENERAL and claim["gpu"]["device"] == 0
    assert not beat(harness, claim)
    book = harness.app.state.gpus
    machine = node_id("local", SMALL_GPU.host)
    with harness.sessions() as session:
        placed = book.hosted(session, SMALL_GPU, machine, [QWEN3_0_6B.key])
    assert f"general ability job {claim['job_id']} holds" in str(placed[QWEN3_0_6B.key])
    assert beat(harness, claim)
    making_way = f"making way for the engine for {QWEN3_0_6B.key}; it carries on after"
    assert making_way in states(harness, claim["job_id"])
    with harness.sessions() as session:
        session.execute(update(Job).where(Job.id == claim["job_id"]).values(pause_requested=False))
        session.commit()
    assert not beat(harness, claim)
    assert claim["job_id"] in harness.queue.made_way_for_engines
    body = {"token": claim["token"], "error": "stopped", "retryable": False}
    assert harness.internal(f"/jobs/{claim['job_id']}/fail", body).status_code == 204
    assert claim["job_id"] not in harness.queue.made_way_for_engines
