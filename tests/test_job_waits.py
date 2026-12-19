from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from minibrain.base_models import QWEN3_0_6B
from minibrain.models.gpus import usable
from minibrain.models.hardware import GIB
from minibrain.registry.models import Job, Worker, now
from tests.conftest import Harness, HeldEngines
from tests.test_compute import RACK
from tests.test_deploy_pools import deploy, join, on_coordinator
from tests.test_flow import SLUG, add_version, create_with_dataset
from tests.test_gpu_sharing import MAC, SMALL_GPU, claim_on


def train_jobs(harness: Harness) -> list[int]:
    with harness.sessions() as session:
        return list(session.scalars(select(Job.id).where(Job.kind == "train").order_by(Job.id)))


def wait_of(harness: Harness, job_id: int) -> dict[str, Any]:
    found = harness.client.get(f"/api/jobs/{job_id}")
    assert found.status_code == 200, found.text
    return found.json()["wait"]


def line_of(wait: dict[str, Any]) -> str:
    line = wait["line"]
    return f"{line['before']}{line['pool'] or ''}{line['after']}"


def reasons(wait: dict[str, Any]) -> dict[str, str]:
    return {row["pool"]: row["reason"] for row in wait["pools"]}


def go_offline(harness: Harness) -> None:
    with harness.sessions() as session:
        session.execute(update(Worker).values(seen_at=now() - timedelta(hours=1)))
        session.commit()


def test_a_job_with_no_worker_online_says_so_for_every_training_pool(harness: Harness) -> None:
    join(harness, "rack")
    create_with_dataset(harness)
    add_version(harness, "lora")
    go_offline(harness)
    wait = wait_of(harness, train_jobs(harness)[0])
    assert wait["automatic"] is True
    assert line_of(wait) == "No worker online in any pool used for training and scoring"
    assert reasons(wait) == {"local": "No worker online", "rack": "No worker online"}
    assert [(row["machines"], row["state"]) for row in wait["pools"]] == [(0, "offline"), (0, "offline")]


def test_a_live_model_holding_the_gpu_is_named_with_what_the_run_needs(harness: Harness) -> None:
    on_coordinator(harness, SMALL_GPU)
    create_with_dataset(harness)
    assert deploy(harness).status_code == 200
    add_version(harness, "lora")
    engine = HeldEngines(harness.app.state.gpus, SMALL_GPU)
    held = engine.grant(QWEN3_0_6B.key)
    assert held is not None
    assert claim_on(harness, SMALL_GPU) is None
    wait = wait_of(harness, train_jobs(harness)[0])
    local = wait["pools"][0]
    assert (local["pool"], local["machines"], local["free_bytes"], local["ahead"]) == ("local", 1, 0, 0)
    assert local["needs_bytes"] > 0 and local["state"] == "short"
    holds = f"(live model Support Triage holds {held.bytes / GIB:.1f} GB, Always on)"
    needs = f"{local['needs_bytes'] / GIB:.1f} GB"
    assert local["reason"] == f"Needs {needs}, 0.0 GB free {holds}"
    assert wait["line"] == {"before": "Pool ", "pool": "local", "after": f": needs {needs}, 0.0 GB free {holds}"}


def test_jobs_ahead_in_a_pool_are_counted_and_the_first_would_start_next(harness: Harness) -> None:
    join(harness, "local", MAC)
    create_with_dataset(harness)
    add_version(harness, "lora")
    add_version(harness, "lora")
    first, second = train_jobs(harness)
    ahead = wait_of(harness, first)
    assert line_of(ahead) == "Starts next in pool local"
    local = ahead["pools"][0]
    assert local["free_bytes"] == MAC.usable_bytes and 0 < local["needs_bytes"] < local["free_bytes"]
    assert {key: value for key, value in local.items() if key not in ("free_bytes", "needs_bytes")} == {
        "pool": "local",
        "machines": 1,
        "ahead": 0,
        "state": "next",
        "reason": "Would start here next",
    }
    behind = wait_of(harness, second)
    assert line_of(behind) == "Waiting for a GPU in pool local · 1 job ahead"
    assert (behind["pools"][0]["ahead"], behind["pools"][0]["state"]) == (1, "waits")
    assert reasons(behind) == {"local": "Waiting for a GPU · 1 job ahead"}


def test_a_pinned_job_speaks_only_for_its_pool(harness: Harness) -> None:
    join(harness, "local", MAC)
    join(harness, "rack", RACK)
    create_with_dataset(harness)
    pinned = {"kind": "lora", "max_rows": 100, "pool": "rack"}
    response = harness.client.post(f"/api/models/{SLUG}/versions", json=pinned)
    assert response.status_code == 201, response.text
    job_id = train_jobs(harness)[0]
    wait = wait_of(harness, job_id)
    assert wait["automatic"] is False and line_of(wait) == "Starts next in pool rack"
    rack = wait["pools"][0]
    assert [row["pool"] for row in wait["pools"]] == ["rack"]
    assert (rack["machines"], rack["free_bytes"], rack["state"]) == (1, usable(80 * GIB), "next")
    assert 0 < rack["needs_bytes"] <= usable(80 * GIB)
    go_offline(harness)
    assert line_of(wait_of(harness, job_id)) == "No worker online in pool rack"
    claim = claim_on(harness, RACK, "rack")
    assert claim is not None and claim["job_id"] == job_id and wait_of(harness, job_id) is None
