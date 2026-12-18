from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import torch
from sqlalchemy import Select, event, select, update
from sqlalchemy.orm import ORMExecuteState, Session

from minibrain.base_models import QWEN3_0_6B
from minibrain.ml import strategies
from minibrain.ml.devices import cap_to_grant
from minibrain.models.gpu_book import GpuBook
from minibrain.models.gpus import (
    BUDGET_ENV,
    CEILING_ENV,
    FRACTION_ENV,
    Grant,
    Hold,
    NoGpuError,
    choose,
    choose_engine,
    copy_slot,
    usable,
)
from minibrain.models.hardware import GIB, VISIBLE_DEVICES, Gpu, NodeReport
from minibrain.registry.models import Job
from minibrain.serve import sglang_backend, vllm_backend
from minibrain.worker import CoordinatorClient, job_env
from tests.conftest import Harness, HeldEngines
from tests.test_compute import RACK
from tests.test_deploy_pools import deploy, host, join, reconcile
from tests.test_flow import SLUG, add_version, create_with_dataset, finish
from tests.test_policies import set_policy

TWO_GPUS = replace(RACK, gpus=[Gpu("NVIDIA H100 80GB HBM3", 80 * GIB)] * 2, usable_bytes=160 * GIB)
L4 = replace(RACK, host="gpu-l4", gpus=[Gpu("NVIDIA L4", 24 * GIB)], usable_bytes=24 * GIB)
SMALL_GPU = replace(RACK, host="gpu-small", gpus=[Gpu("NVIDIA T4", 3 * GIB)], usable_bytes=3 * GIB)
MAC = replace(RACK, host="mac", system="darwin", arch="arm64", accelerator="mps", gpus=[Gpu("Apple GPU", 12 * GIB)])
OTHER = replace(QWEN3_0_6B, key="qwen3-other")


def grants_of(book: GpuBook, node: str) -> dict[str, Grant]:
    with book.sessions() as session:
        return book.engine_grants(session, node)


def held_on(harness: Harness, node: NodeReport) -> tuple[HeldEngines, GpuBook]:
    book = GpuBook(harness.sessions, harness.settings)
    return HeldEngines(book, node), book


def test_engines_and_jobs_take_whole_idle_gpus_by_default() -> None:
    first = choose_engine(TWO_GPUS, [], 10 * GIB, 20 * GIB, sharing=False)
    assert first is not None and (first.device, first.bytes, first.beside_bytes) == (0, usable(80 * GIB), 0)
    second = choose_engine(TWO_GPUS, first.holds("a"), 10 * GIB, 20 * GIB, sharing=False)
    assert second is not None and (second.device, second.bytes) == (1, usable(80 * GIB))
    both = [*first.holds("a"), *second.holds("b")]
    assert choose_engine(TWO_GPUS, both, 10 * GIB, 20 * GIB, sharing=False) is None
    job = choose(TWO_GPUS, [Hold("a", 0, 10 * GIB)], 30 * GIB, sharing=False)
    assert job is not None and (job.device, job.bytes, job.beside_bytes) == (1, 80 * GIB, 0)
    assert choose(TWO_GPUS, [Hold("a", 0, 10 * GIB), Hold("b", 1, 10 * GIB)], 10 * GIB, sharing=False) is None


def test_with_sharing_on_an_engine_takes_its_share_so_more_work_fits_beside_it() -> None:
    first = choose_engine(TWO_GPUS, [], 10 * GIB, 20 * GIB, sharing=True)
    assert first is not None and (first.device, first.bytes, first.beside_bytes) == (0, 20 * GIB, 0)
    assert first.fraction == first.ceiling == 0.25
    second = choose_engine(TWO_GPUS, first.holds("a"), 10 * GIB, 20 * GIB, sharing=True)
    assert second is not None and (second.device, second.bytes) == (1, 20 * GIB)
    third = choose_engine(TWO_GPUS, [*first.holds("a"), *second.holds("b")], 10 * GIB, 20 * GIB, sharing=True)
    assert third is not None and (third.device, third.bytes, third.beside_bytes) == (0, 20 * GIB, 20 * GIB)
    assert third.fraction == 0.25 and third.ceiling == 0.5
    crowded = [Hold("x", 0, 60 * GIB), Hold("y", 1, 70 * GIB)]
    cramped = choose_engine(TWO_GPUS, crowded, 10 * GIB, 20 * GIB, sharing=True)
    assert cramped is not None and (cramped.device, cramped.bytes) == (0, usable(80 * GIB) - 60 * GIB)
    job = choose(TWO_GPUS, first.holds("a"), 30 * GIB, sharing=True)
    assert job is not None and (job.device, job.bytes) == (1, 80 * GIB)
    assert choose(TWO_GPUS, [Hold("a", 0, 70 * GIB), Hold("b", 1, 70 * GIB)], 10 * GIB, sharing=True) is None


def test_copies_of_one_model_never_share_a_gpu(harness: Harness) -> None:
    assert set_policy(harness, "gpu_sharing", True) == 200
    held, book = held_on(harness, TWO_GPUS)
    machine = f"local/{TWO_GPUS.host}"
    with harness.sessions() as session:
        book.reported(session, machine, "w-other", {OTHER.key: Grant(0, 60 * GIB, 80 * GIB)})
    first = held.grant(QWEN3_0_6B.key)
    second = held.grant(copy_slot(QWEN3_0_6B.key, 2))
    assert isinstance(first, Grant) and isinstance(second, Grant)
    assert (first.devices, second.devices) == ((1,), (0,))
    assert second.bytes == first.bytes < usable(80 * GIB) and second.beside_bytes == 60 * GIB
    with pytest.raises(NoGpuError, match="Waiting for a GPU"):
        held.grant(copy_slot(QWEN3_0_6B.key, 3))


def test_two_engines_on_a_two_gpu_machine_get_different_devices(harness: Harness) -> None:
    held, book = held_on(harness, TWO_GPUS)
    grants = [held.grant(QWEN3_0_6B.key), held.grant(OTHER.key)]
    assert all(isinstance(grant, Grant) for grant in grants)
    envs = [grant.engine_env({}) for grant in grants if isinstance(grant, Grant)]
    assert [env[VISIBLE_DEVICES] for env in envs] == ["0", "1"]
    for env in envs:
        assert float(env[FRACTION_ENV]) > 0 and env[CEILING_ENV] == env[FRACTION_ENV]
    machine = f"local/{TWO_GPUS.host}"
    assert sorted(grants_of(book, machine)) == sorted([QWEN3_0_6B.key, OTHER.key])
    held.release(QWEN3_0_6B.key)
    assert list(grants_of(book, machine)) == [OTHER.key]


def test_an_engine_with_no_gpu_left_waits_and_says_why(harness: Harness) -> None:
    held, _ = held_on(harness, SMALL_GPU)
    assert isinstance(held.grant(QWEN3_0_6B.key), Grant)
    with pytest.raises(NoGpuError, match=f"Waiting for an idle GPU on gpu-small for the engine for {OTHER.key}"):
        held.grant(OTHER.key)
    assert set_policy(harness, "gpu_sharing", True) == 200
    with pytest.raises(NoGpuError, match=f"Waiting for a GPU on gpu-small .* for the engine for {OTHER.key}"):
        held.grant(OTHER.key)


def test_a_second_engine_shares_a_gpu_only_when_sharing_is_on(harness: Harness) -> None:
    held, book = held_on(harness, L4)
    first = held.grant(QWEN3_0_6B.key)
    assert isinstance(first, Grant) and first.bytes == usable(24 * GIB)
    with pytest.raises(NoGpuError, match="GPU sharing is off"):
        held.grant(OTHER.key)
    assert set_policy(harness, "gpu_sharing", True) == 200
    held.release(QWEN3_0_6B.key)
    shared_first = held.grant(QWEN3_0_6B.key)
    second = held.grant(OTHER.key)
    assert isinstance(shared_first, Grant) and isinstance(second, Grant) and second.device == shared_first.device
    assert sorted(grants_of(book, f"local/{L4.host}")) == sorted([QWEN3_0_6B.key, OTHER.key])


def test_apple_and_cpu_machines_start_engines_as_before(harness: Harness) -> None:
    held, book = held_on(harness, MAC)
    assert held.grant(QWEN3_0_6B.key) is None and held.grant(OTHER.key) is None
    assert grants_of(book, f"local/{MAC.host}") == {}


def test_engine_commands_carry_the_memory_fraction(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "config.json").write_text("{}")
    spec = replace(QWEN3_0_6B, path=str(tmp_path))
    assert "--mem-fraction-static" not in sglang_backend.launch_command(spec, 9000)
    monkeypatch.setenv(FRACTION_ENV, "0.25")
    monkeypatch.setenv(CEILING_ENV, "0.60")
    sglang = sglang_backend.launch_command(spec, 9000)
    assert sglang[sglang.index("--mem-fraction-static") + 1] == "0.60"
    vllm = vllm_backend.launch_command(spec, tmp_path / "vllm.sock")
    assert vllm[vllm.index("--gpu-memory-utilization") + 1] == "0.25"


def test_granted_devices_follow_the_devices_the_machine_was_given(monkeypatch: pytest.MonkeyPatch) -> None:
    grant = Grant(1, 40 * GIB, 80 * GIB)
    assert grant.job_env({}) == {VISIBLE_DEVICES: "1", BUDGET_ENV: str(40 * GIB)}
    assert grant.engine_env({VISIBLE_DEVICES: "2,3"})[VISIBLE_DEVICES] == "3"
    claim = {"env": {"AWS_REGION": "x"}, "gpu": grant.as_dict()}
    monkeypatch.delenv(VISIBLE_DEVICES, raising=False)
    assert job_env(claim) == {"AWS_REGION": "x", VISIBLE_DEVICES: "1", BUDGET_ENV: str(40 * GIB)}
    assert job_env({"env": {}}) == {}


def test_training_plans_within_the_memory_it_was_given(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(strategies, "whole_device_memory", lambda _device: 80 * GIB)
    monkeypatch.delenv(BUDGET_ENV, raising=False)
    assert strategies.device_memory("cuda") == 80 * GIB
    monkeypatch.setenv(BUDGET_ENV, str(30 * GIB))
    assert strategies.device_memory("cuda") == 30 * GIB


class Stub:
    def shutdown(self) -> None:
        return None


def train_job(harness: Harness) -> Job:
    with harness.sessions() as session:
        found = session.scalar(select(Job).where(Job.kind == "train"))
        assert found is not None
        return found


def claim_on(harness: Harness, node: NodeReport, pool: str = "local") -> dict[str, Any] | None:
    worker = {"id": f"w-{node.host}", "host": node.host, "kinds": ["train"], "gpus": 1, "pool": pool, "serves": False}
    body = {"worker": worker | {"hardware": node.as_dict()}, "job": True}
    return harness.internal("/check-in", body).json()["job"]


def test_training_waits_while_a_live_engine_holds_the_only_gpu(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    job_id = train_job(harness).id
    engine = HeldEngines(harness.app.state.gpus, SMALL_GPU)
    assert isinstance(engine.grant(QWEN3_0_6B.key), Grant)
    assert claim_on(harness, SMALL_GPU) is None
    local = harness.client.get(f"/api/jobs/{job_id}").json()["wait"]["pools"][0]
    assert local["pool"] == "local" and local["reason"].startswith("Needs ")
    assert f"0.0 GB free (the engine for {QWEN3_0_6B.key} holds" in local["reason"]
    engine.release(QWEN3_0_6B.key)
    claim = claim_on(harness, SMALL_GPU)
    assert claim is not None and claim["job_id"] == job_id
    assert claim["gpu"] == {"device": 0, "bytes": 3 * GIB, "total_bytes": 3 * GIB, "beside_bytes": 0}
    shown = harness.client.get(f"/api/jobs/{job_id}").json()
    assert shown["wait"] is None and shown["status"] == "running"
    with pytest.raises(NoGpuError, match=f"training job {job_id} holds 3.0 GB"):
        engine.grant(QWEN3_0_6B.key)


def test_jobs_on_apple_or_cpu_machines_get_no_gpu(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    claim = claim_on(harness, MAC)
    assert claim is not None and claim["gpu"] is None and VISIBLE_DEVICES not in job_env(claim)


def test_a_joined_machine_reports_its_engine_gpus_and_jobs_wait_for_them(harness: Harness) -> None:
    body = join(harness, "rack", SMALL_GPU)
    create_with_dataset(harness)
    engine_host, started = host(harness, body)
    launched: list[dict[str, str]] = []

    def launch(key: str, _token: str, env: dict[str, str]) -> Stub:
        launched.append(env)
        started.append(key)
        return Stub()

    engine_host.launch = launch
    assert deploy(harness, "rack").status_code == 200
    reconcile(engine_host)
    assert started == [QWEN3_0_6B.key] and launched[0][VISIBLE_DEVICES] == "0" and FRACTION_ENV in launched[0]
    assert engine_host.config.engine_gpus[QWEN3_0_6B.key]["device"] == 0
    response = harness.client.post(
        f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100, "pool": "rack"}
    )
    assert response.status_code == 201, response.text
    assert CoordinatorClient(engine_host.config, http=harness.client).check_in([], job=True, wait=0)["job"] is None
    wait = harness.client.get(f"/api/jobs/{train_job(harness).id}").json()["wait"]
    assert [row["pool"] for row in wait["pools"]] == ["rack"]
    assert "(live model Support Triage" in wait["pools"][0]["reason"]
    engine_host.stop_all()
    engine_host.config.serves = False
    claim = CoordinatorClient(engine_host.config, http=harness.client).check_in([], job=True, wait=0)["job"]
    assert claim is not None and claim["gpu"]["device"] == 0


def test_training_runs_beside_a_live_model_in_the_room_its_engine_leaves(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    job = train_job(harness)
    planned = dict(job.params) | {"recipe": dict(job.params["recipe"]) | {"plan": {"peak_bytes": 20 * GIB}}}
    with harness.sessions() as session:
        session.execute(update(Job).where(Job.id == job.id).values(params=planned))
        session.commit()
    assert set_policy(harness, "gpu_sharing", True) == 200
    engine = HeldEngines(harness.app.state.gpus, L4)
    grant = engine.grant(QWEN3_0_6B.key)
    assert isinstance(grant, Grant) and 0 < grant.bytes < usable(24 * GIB)
    claim = claim_on(harness, L4)
    assert claim is not None and claim["job_id"] == job.id
    assert claim["gpu"]["beside_bytes"] == grant.bytes
    assert claim["gpu"]["bytes"] == usable(24 * GIB) - grant.bytes


def test_a_gpu_job_is_held_to_the_memory_it_was_given(monkeypatch: pytest.MonkeyPatch) -> None:
    capped: list[tuple[float, int]] = []
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "get_device_properties", lambda _device: SimpleNamespace(total_memory=80 * GIB))
    monkeypatch.setattr(
        torch.cuda, "set_per_process_memory_fraction", lambda share, device: capped.append((share, device))
    )
    assert cap_to_grant({}) is None and capped == []
    assert cap_to_grant({BUDGET_ENV: str(20 * GIB)}) == 0.25
    assert capped == [(0.25, 0)]


def serve_live_version(harness: Harness, pool: str, node: NodeReport) -> Any:
    body = join(harness, pool, node)
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    promoted = harness.client.post(f"/api/models/{SLUG}/versions/1/promote", json={"pool": pool})
    assert promoted.status_code == 200, promoted.text
    engine_host, started = host(harness, body)

    def launch(key: str, _token: str, _env: dict[str, str]) -> Stub:
        started.append(key)
        return Stub()

    engine_host.launch = launch
    reconcile(engine_host)
    assert started == [QWEN3_0_6B.key]
    return engine_host


def planned_on(harness: Harness, pool: str) -> dict[str, Any]:
    response = harness.client.get(f"/api/models/{SLUG}/training-plan", params={"pool": pool})
    assert response.status_code == 200, response.text
    found = response.json()
    assert found["level"] == "fits", found["basis"]
    return next(item for item in found["machines"] if item["picked"])


def test_the_training_plan_names_the_live_model_a_run_would_wait_for(harness: Harness) -> None:
    engine_host = serve_live_version(harness, "rack", SMALL_GPU)
    held = engine_host.config.engine_gpus[QWEN3_0_6B.key]["bytes"]
    live = planned_on(harness, "rack")["live_models"]
    assert live is not None and (live["beside"], live["held_bytes"]) == ("waits", held)
    assert live["room_bytes"] == max(0, usable(3 * GIB) - held)
    [engine] = live["engines"]
    assert (engine["engine"], engine["held_bytes"]) == (QWEN3_0_6B.key, held)
    assert [(item["model"], item["name"], item["version"]) for item in engine["serves"]] == [
        (SLUG, "Support Triage", 1)
    ]
    assert harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False}).status_code in (200, 202)
    harness.settle()
    reconcile(engine_host)
    assert reconcile(engine_host) == set()
    assert planned_on(harness, "rack")["live_models"] is None


def test_the_training_plan_says_when_a_run_fits_beside_a_live_model_or_plans_again(harness: Harness) -> None:
    assert set_policy(harness, "gpu_sharing", True) == 200
    serve_live_version(harness, "rack", L4)
    live = planned_on(harness, "rack")["live_models"]
    assert live is not None and live["beside"] == "fits"
    assert live["room_bytes"] == usable(24 * GIB) - live["held_bytes"] > 0
    large = {QWEN3_0_6B.key: Grant(0, 18 * GIB, 24 * GIB)}
    with harness.sessions() as session:
        harness.app.state.gpus.reported(session, f"rack/{L4.host}", f"w-{L4.host}", large)
    tight = planned_on(harness, "rack")["live_models"]
    assert tight is not None and (tight["beside"], tight["held_bytes"]) == ("replans", 18 * GIB)
    assert tight["room_bytes"] == usable(24 * GIB) - 18 * GIB


def test_the_training_plan_shows_no_live_models_on_a_mac(harness: Harness) -> None:
    join(harness, "studio", MAC)
    create_with_dataset(harness)
    held = {QWEN3_0_6B.key: Grant(0, GIB, 12 * GIB)}
    with harness.sessions() as session:
        harness.app.state.gpus.reported(session, f"studio/{MAC.host}", f"w-{MAC.host}", held)
    assert planned_on(harness, "studio")["live_models"] is None


def test_a_gpu_claim_locks_its_machine_row_so_coordinators_take_turns(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    locked: list[str] = []

    def seen(state: ORMExecuteState) -> None:
        statement = state.statement
        if isinstance(statement, Select) and statement._for_update_arg is not None:
            locked.extend(table.description for table in statement.get_final_froms())

    event.listen(Session, "do_orm_execute", seen)
    try:
        claim = claim_on(harness, SMALL_GPU)
    finally:
        event.remove(Session, "do_orm_execute", seen)
    assert claim is not None and claim["gpu"] is not None and "nodes" in locked
