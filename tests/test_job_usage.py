from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from minibrain.base_models import QWEN3_0_6B
from minibrain.models.hardware import GIB
from minibrain.models.machine_metrics import GpuSample, MachineSample
from minibrain.registry.models import Job, JobAttempt, JobKind, now
from tests.conftest import Harness, HeldEngines, fake_adapter
from tests.test_flow import SLUG, add_version, create_with_dataset
from tests.test_gpu_sharing import L4, TWO_GPUS, claim_on
from tests.test_job_facts import training_job
from tests.test_job_rows import listed
from tests.test_multi_gpu_training import LLAMA_70B
from tests.test_policies import set_policy

TWO = replace(TWO_GPUS, host="gpu-two")

PLANNED_PEAK = 20 * GIB


def usage(harness: Harness, job_id: int) -> dict[str, Any]:
    found = harness.client.get(f"/api/jobs/{job_id}/usage")
    assert found.status_code == 200, found.text
    return found.json()


def post_events(harness: Harness, claim: dict[str, Any], *events: dict[str, Any]) -> None:
    body = {"token": claim["token"], "events": [{"kind": "event", "level": "info", **event} for event in events]}
    assert harness.internal(f"/jobs/{claim['job_id']}/events", body).status_code == 204


def started(devices: int) -> dict[str, Any]:
    return {"name": "train.start", "message": "Training", "data": {"device": "cuda", "devices": devices}}


def step(eta: float, at: datetime) -> dict[str, Any]:
    data = {"step": 100, "steps": 400, "loss": 1.2, "eta_seconds": eta}
    return {"name": "train.step", "message": "Step 100 of 400", "data": data, "at": at.isoformat()}


def attempt_ran(harness: Harness, job_id: int, number: int, began: datetime, ended: datetime | None) -> None:
    with harness.sessions() as session:
        query = update(JobAttempt).where(JobAttempt.job_id == job_id, JobAttempt.number == number)
        session.execute(query.values(started_at=began, finished_at=ended))
        session.commit()


def plan_peak(harness: Harness, job_id: int, peak: int) -> None:
    with harness.sessions() as session:
        job = session.get(Job, job_id)
        assert job is not None
        recipe = dict(job.params["recipe"]) | {"plan": {"peak_bytes": peak}}
        session.execute(update(Job).where(Job.id == job_id).values(params=dict(job.params) | {"recipe": recipe}))
        session.commit()


def measure(harness: Harness, node: str, used: int, at: datetime) -> None:
    gpu = GpuSample(index=0, memory_used_bytes=used, memory_total_bytes=24 * GIB, utilization=90.0)
    harness.app.state.machine_metrics.record(node, MachineSample(gpus=[gpu]), at)


def test_memory_is_measured_on_the_held_gpu_less_a_live_model_and_compared_with_the_plan(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    with harness.sessions() as session:
        job_id = session.scalars(select(Job.id).where(Job.kind == JobKind.TRAIN)).one()
    plan_peak(harness, job_id, PLANNED_PEAK)
    assert set_policy(harness, "gpu_sharing", True) == 200
    engine = HeldEngines(harness.app.state.gpus, L4).grant(QWEN3_0_6B.key)
    assert engine is not None
    claim = claim_on(harness, L4)
    assert claim is not None and claim["gpu"]["device"] == 0
    moment = now()
    attempt_ran(harness, job_id, 1, moment - timedelta(minutes=10), None)
    measure(harness, "local/gpu-l4", engine.bytes + 15 * GIB, moment - timedelta(minutes=5))
    measure(harness, "local/gpu-l4", engine.bytes + 18 * GIB, moment)
    found = usage(harness, job_id)
    assert (found["pool"], found["host"], found["gpus"], found["running"]) == ("local", "gpu-l4", [0], True)
    assert found["planned_bytes"] == PLANNED_PEAK
    memory = found["memory"]
    assert memory["others_bytes"] == engine.bytes
    assert [point["used_bytes"] for point in memory["history"]] == [15 * GIB, 18 * GIB]
    assert (memory["used_bytes"], memory["peak_bytes"], memory["over"]) == (18 * GIB, 18 * GIB, False)
    measure(harness, "local/gpu-l4", engine.bytes + 22 * GIB, moment + timedelta(seconds=15))
    over = usage(harness, job_id)["memory"]
    assert (over["used_bytes"], over["peak_bytes"], over["over"]) == (22 * GIB, 22 * GIB, True)


def test_a_run_on_several_gpus_is_measured_on_its_fullest_gpu_against_the_plan_for_each(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    with harness.sessions() as session:
        job = session.scalars(select(Job).where(Job.kind == JobKind.TRAIN)).one()
        job.params = dict(job.params) | {"plan_base": LLAMA_70B.as_dict()}
        session.commit()
        job_id = job.id
    claim = claim_on(harness, TWO)
    assert claim is not None and claim["gpu"]["devices"] == [0, 1]
    plan_peak(harness, job_id, 50 * GIB)
    moment = now()
    attempt_ran(harness, job_id, 1, moment - timedelta(minutes=10), None)
    gpus = [
        GpuSample(index=index, memory_used_bytes=used, memory_total_bytes=80 * GIB, utilization=90.0)
        for index, used in ((0, 41 * GIB), (1, 45 * GIB))
    ]
    harness.app.state.machine_metrics.record(f"local/{TWO.host}", MachineSample(gpus=gpus), moment)
    found = usage(harness, job_id)
    assert (found["gpus"], found["planned_bytes"]) == ([0, 1], 50 * GIB)
    assert (found["memory"]["used_bytes"], found["memory"]["over"]) == (45 * GIB, False)


def test_time_left_and_the_finish_come_from_the_step_rate(harness: Harness) -> None:
    claim = training_job(harness)
    moment = now()
    attempt_ran(harness, claim["job_id"], 1, moment - timedelta(minutes=30), None)
    logged = moment - timedelta(minutes=1)
    post_events(harness, claim, started(2), step(1200.0, logged))
    found = usage(harness, claim["job_id"])
    finishes = datetime.fromisoformat(found["finishes_at"])
    assert finishes == logged + timedelta(seconds=1200)
    assert found["eta_seconds"] == pytest.approx(1140.0, abs=5)
    assert found["elapsed_seconds"] == pytest.approx(1800.0, abs=5)
    assert found["devices"] == 2 and found["device_hours"] == pytest.approx(1.0, abs=0.01)
    assert found["estimated_device_hours"] == pytest.approx((1800 + 1140) * 2 / 3600, abs=0.01)
    assert found["gpus"] == [0, 1] and (found["memory"]["used_bytes"], found["memory"]["history"]) == (None, [])


def test_cost_is_gpu_hours_at_the_pool_price_or_just_gpu_hours_without_one(harness: Harness) -> None:
    claim = training_job(harness)
    moment = now()
    attempt_ran(harness, claim["job_id"], 1, moment - timedelta(hours=1), None)
    post_events(harness, claim, started(1), step(1800.0, moment))
    unpriced = usage(harness, claim["job_id"])
    assert unpriced["device_hours"] == pytest.approx(1.0, abs=0.01)
    assert unpriced["estimated_device_hours"] == pytest.approx(1.5, abs=0.01)
    assert [unpriced[key] for key in ("hourly_price", "currency", "cost", "estimated_cost")] == [None] * 4
    saved = harness.client.put("/api/compute/prices", json={"currency": "EUR", "hourly": {"local": 4.0}})
    assert saved.status_code == 200, saved.text
    priced = usage(harness, claim["job_id"])
    assert (priced["hourly_price"], priced["currency"]) == (4.0, "EUR")
    assert priced["cost"] == pytest.approx(4.0, abs=0.05)
    assert priced["estimated_cost"] == pytest.approx(6.0, abs=0.05)


def test_a_finished_run_totals_every_attempt_in_time_gpu_hours_and_cost(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harness.queue, "delay", lambda _attempt: timedelta(0))
    first = training_job(harness)
    failed = {"token": first["token"], "error": "CUDA out of memory", "retryable": True}
    assert harness.internal(f"/jobs/{first['job_id']}/fail", failed).status_code == 204
    second = harness.claim([JobKind.TRAIN])
    assert second is not None and second["job_id"] == first["job_id"] and second["attempt"] == 2
    moment = now()
    attempt_ran(harness, first["job_id"], 1, moment - timedelta(hours=3), moment - timedelta(hours=2, minutes=30))
    attempt_ran(harness, first["job_id"], 2, moment - timedelta(hours=1, minutes=30), None)
    harness.client.put("/api/compute/prices", json={"hourly": {"local": 3.0}})
    outputs = {"adapter": harness.upload(fake_adapter(), "adapter", "tar", "adapter")}
    measured = {"kind": "gpu", "devices": 1, "seconds": 5400.0, "hours": 1.5}
    result = {"summary": {"device": "cuda", "devices": 1}, "device_time": measured}
    body = {"token": second["token"], "result": result, "outputs": outputs}
    assert harness.internal(f"/jobs/{first['job_id']}/complete", body).status_code == 204
    found = usage(harness, first["job_id"])
    assert (found["running"], found["eta_seconds"], found["finishes_at"], found["memory"]) == (False, None, None, None)
    assert (found["elapsed_seconds"], found["device_hours"]) == (7200.0, 2.0)
    assert (found["estimated_device_hours"], found["estimated_cost"]) == (None, None)
    assert (found["cost"], found["currency"]) == (6.0, "USD")
    assert listed(harness, first["job_id"])["device_time"]["hours"] == 2.0
    assert harness.client.get(f"/api/models/{SLUG}/versions").json()[0]["device_time"]["seconds"] == 7200.0


def test_only_training_runs_have_usage(harness: Harness) -> None:
    claim = training_job(harness)
    with harness.sessions() as session:
        other = Job(kind=JobKind.EVAL, params={})
        session.add(other)
        session.commit()
        other_id = other.id
    assert harness.client.get(f"/api/jobs/{other_id}/usage").status_code == 404
    assert usage(harness, claim["job_id"])["running"] is True
