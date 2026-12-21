import math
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
from minibrain.ml.planner import HEADROOM, Shape
from minibrain.models import on_demand
from minibrain.models.gpu_book import GpuBook
from minibrain.models.gpus import (
    ALWAYS_ON,
    BUDGET_ENV,
    FIXED,
    FRACTION_ENV,
    ON_DEMAND,
    SHARE_ENV,
    STATIC_ENV,
    WHOLE,
    EngineSize,
    Grant,
    Hold,
    NoGpuError,
    Share,
    Yielding,
    adapter_slots_bytes,
    choose,
    choose_engine,
    copy_slot,
    engine_fit,
    job_fit,
    usable,
)
from minibrain.models.hardware import ENGINE_BUFFERS, GIB, VISIBLE_DEVICES, Gpu, NodeReport, engine_overhead
from minibrain.models.serving_memory import ModelMemory
from minibrain.registry.models import Deployment, DeploymentLoad, Job
from minibrain.serve import gpu_memory, sglang_backend, vllm_backend
from minibrain.worker import CoordinatorClient, job_env
from tests.conftest import Harness, HeldEngines
from tests.test_compute import RACK
from tests.test_deploy_pools import deploy, host, join, reconcile
from tests.test_flow import SLUG, add_version, create_with_dataset, finish
from tests.test_policies import set_policy
from tests.test_switch_base import GGUF, add_gguf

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
    first = choose_engine(TWO_GPUS, [], 10 * GIB)
    assert first is not None and (first.device, first.bytes, first.beside_bytes) == (0, usable(80 * GIB), 0)
    second = choose_engine(TWO_GPUS, first.holds("a"), 10 * GIB)
    assert second is not None and (second.device, second.bytes) == (1, usable(80 * GIB))
    both = [*first.holds("a"), *second.holds("b")]
    assert choose_engine(TWO_GPUS, both, 10 * GIB) is None
    job = choose(TWO_GPUS, [Hold("a", 0, 10 * GIB)], 30 * GIB, sharing=False)
    assert job is not None and (job.device, job.bytes, job.beside_bytes) == (1, 80 * GIB, 0)
    assert choose(TWO_GPUS, [Hold("a", 0, 10 * GIB), Hold("b", 1, 10 * GIB)], 10 * GIB, sharing=False) is None


def test_fixed_and_on_demand_engines_pack_onto_a_shared_gpu_and_always_on_takes_a_whole_one() -> None:
    fixed = EngineSize(FIXED, False, 20 * GIB, 8192)
    first = choose_engine(TWO_GPUS, [], 10 * GIB, fixed)
    assert first is not None and (first.device, first.bytes, first.beside_bytes) == (0, 20 * GIB, 0)
    assert (first.fraction, first.static, first.context, first.gpu_class) == (0.25, 0.25, 8192, FIXED)
    held = first.holds("a", "a")
    second = choose_engine(TWO_GPUS, held, 10 * GIB, EngineSize(ON_DEMAND, False, 12 * GIB, 4096))
    assert second is not None and (second.device, second.bytes, second.beside_bytes) == (0, 12 * GIB, 20 * GIB)
    assert second.fraction == 0.15 and second.static == 0.2
    always = choose_engine(TWO_GPUS, [*held, *second.holds("b", "b")], 10 * GIB, WHOLE)
    assert always is not None and (always.device, always.bytes, always.gpu_class) == (1, usable(80 * GIB), ALWAYS_ON)
    assert always.context is None
    crowded = [*held, *always.holds("c", "c")]
    assert choose_engine(TWO_GPUS, crowded, 10 * GIB, EngineSize(FIXED, False, 60 * GIB, 8192)) is None


def test_jobs_never_take_memory_on_a_gpu_held_by_an_always_on_or_fixed_engine() -> None:
    always = Hold("always", 0, usable(80 * GIB), ALWAYS_ON, "always")
    fixed = Hold("fixed", 1, 10 * GIB, FIXED, "fixed")
    assert choose(TWO_GPUS, [always, fixed], 30 * GIB, sharing=False) is None
    beside = choose(TWO_GPUS, [always, fixed], 30 * GIB, sharing=True, reserve=True)
    assert beside is not None and (beside.device, beside.bytes, beside.beside_bytes) == (1, 30 * GIB, 10 * GIB)
    assert choose(TWO_GPUS, [always, fixed], 70 * GIB, sharing=True) is None


def test_on_demand_engines_unload_least_recently_used_first_and_never_for_older_ones() -> None:
    old = Hold("old", 0, 30 * GIB, ON_DEMAND, "old")
    recent = Hold("recent", 0, 30 * GIB, ON_DEMAND, "recent")
    fixed = Hold("fixed", 1, 60 * GIB, FIXED, "fixed")
    holds = [old, recent, fixed]
    used = {"old": 1.0, "recent": 5.0, "fixed": 9.0}
    size = EngineSize(ON_DEMAND, False, 20 * GIB, 4096)
    assert engine_fit(TWO_GPUS, holds, 10 * GIB, size) is None
    newer = engine_fit(TWO_GPUS, holds, 10 * GIB, size, yielding=Yielding(used, 3.0))
    assert newer is not None and newer.slots == ["old"] and newer.grant.device == 0
    assert engine_fit(TWO_GPUS, holds, 10 * GIB, size, yielding=Yielding(used, 0.5)) is None
    whole = engine_fit(TWO_GPUS, holds, 10 * GIB, WHOLE, yielding=Yielding(used))
    assert whole is not None and whole.slots == ["old", "recent"] and whole.grant.bytes == usable(80 * GIB)
    job = job_fit(TWO_GPUS, holds, 40 * GIB, True, True, Yielding(used))
    assert job is not None and job.slots == ["old"] and job.grant.bytes == 40 * GIB


def test_copies_of_one_model_never_share_a_gpu(harness: Harness) -> None:
    assert set_policy(harness, "gpu_sharing", True) == 200
    held, book = held_on(harness, TWO_GPUS)
    machine = f"local/{TWO_GPUS.host}"
    with harness.sessions() as session:
        book.reported(session, machine, "w-other", {OTHER.key: Grant(0, 60 * GIB, 80 * GIB, gpu_class=ON_DEMAND)})
    first = held.grant(QWEN3_0_6B.key)
    second = held.grant(copy_slot(QWEN3_0_6B.key, 2))
    assert isinstance(first, Grant) and isinstance(second, Grant)
    assert (first.devices, second.devices) == ((0,), (1,))
    assert second.bytes == first.bytes < usable(80 * GIB) and first.beside_bytes == 60 * GIB
    with pytest.raises(NoGpuError, match="Waiting for a GPU"):
        held.grant(copy_slot(QWEN3_0_6B.key, 3))


def test_two_engines_on_a_two_gpu_machine_get_different_devices(harness: Harness) -> None:
    held, book = held_on(harness, TWO_GPUS)
    grants = [held.grant(QWEN3_0_6B.key), held.grant(OTHER.key)]
    assert all(isinstance(grant, Grant) for grant in grants)
    envs = [grant.engine_env({}) for grant in grants if isinstance(grant, Grant)]
    assert [env[VISIBLE_DEVICES] for env in envs] == ["0", "1"]
    for env in envs:
        assert float(env[FRACTION_ENV]) > 0 and env[STATIC_ENV] == env[FRACTION_ENV]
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


def test_engine_commands_carry_the_memory_share_and_the_longest_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "config.json").write_text("{}")
    spec = replace(QWEN3_0_6B, path=str(tmp_path))
    plain = sglang_backend.launch_command(spec, 9000)
    assert "--mem-fraction-static" not in plain and "--context-length" not in plain
    assert "--max-model-len" not in vllm_backend.launch_command(spec, tmp_path / "vllm.sock")
    shared = Grant(0, 12 * GIB, 80 * GIB, 20 * GIB, gpu_class=FIXED, context=32768)
    for name, value in shared.engine_env({}).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(gpu_memory, "run_tool", lambda _command: None)
    sglang = sglang_backend.launch_command(spec, 9000)
    assert sglang[sglang.index("--mem-fraction-static") + 1] == "0.1416"
    assert sglang[sglang.index("--context-length") + 1] == "32768"
    assert "--max-running-requests" not in sglang
    vllm = vllm_backend.launch_command(spec, tmp_path / "vllm.sock")
    assert vllm[vllm.index("--gpu-memory-utilization") + 1] == "0.1500"
    assert vllm[vllm.index("--max-model-len") + 1] == "32768"
    assert "--max-num-seqs" not in vllm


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


def test_training_waits_while_an_always_on_engine_holds_the_only_gpu(harness: Harness) -> None:
    create_with_dataset(harness)
    assert deploy(harness, gpu_class="always_on").status_code == 200
    add_version(harness, "lora")
    job_id = train_job(harness).id
    engine = HeldEngines(harness.app.state.gpus, SMALL_GPU)
    assert isinstance(engine.grant(QWEN3_0_6B.key), Grant)
    assert claim_on(harness, SMALL_GPU) is None
    local = harness.client.get(f"/api/jobs/{job_id}").json()["wait"]["pools"][0]
    assert local["pool"] == "local" and local["reason"].startswith("Needs ")
    assert "0.0 GB free (live model Support Triage holds 2.7 GB, Always on)" in local["reason"]
    engine.release(QWEN3_0_6B.key)
    claim = claim_on(harness, SMALL_GPU)
    assert claim is not None and claim["job_id"] == job_id
    assert claim["gpu"] == {"device": 0, "bytes": 3 * GIB, "total_bytes": 3 * GIB, "beside_bytes": 0}
    shown = harness.client.get(f"/api/jobs/{job_id}").json()
    assert shown["wait"] is None and shown["status"] == "running"
    with pytest.raises(NoGpuError, match=f"training job {job_id} holds 3.0 GB"):
        engine.grant(QWEN3_0_6B.key)


def test_a_gpu_job_unloads_an_on_demand_engine_and_starts_once_it_is_gone(harness: Harness) -> None:
    create_with_dataset(harness)
    add_gguf(harness)
    assert deploy(harness, name=GGUF, gpu_class="on_demand").status_code == 200
    add_version(harness, "lora")
    job_id = train_job(harness).id
    engine = HeldEngines(harness.app.state.gpus, SMALL_GPU)
    assert isinstance(engine.grant(GGUF), Grant)
    assert claim_on(harness, SMALL_GPU) is None
    rows = {row["key"]: row for row in harness.client.get("/api/models").json()}
    deployment = rows[GGUF]["deployment"]
    assert deployment["unloaded_at"] is not None
    reason = f"the least recently used on-demand model, to run training job {job_id}"
    assert deployment["unload_reason"] == reason
    assert claim_on(harness, SMALL_GPU) is None
    engine.release(GGUF)
    claim = claim_on(harness, SMALL_GPU)
    assert claim is not None and claim["job_id"] == job_id and claim["gpu"]["device"] == 0
    with pytest.raises(NoGpuError, match=f"training job {job_id} holds 3.0 GB"):
        engine.grant(GGUF)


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
    planned = dict(job.params) | {"recipe": dict(job.params["recipe"]) | {"plan": {"peak_bytes": 12 * GIB}}}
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
    assert 0 < claim["gpu"]["bytes"] <= usable(24 * GIB) - grant.bytes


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


def serve_live_version(harness: Harness, pool: str, node: NodeReport, gpu_class: str = "always_on") -> Any:
    body = join(harness, pool, node)
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.8)
    asked = {"pool": pool, "gpu_class": gpu_class}
    promoted = harness.client.post(f"/api/models/{SLUG}/versions/1/promote", json=asked)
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
    serve_live_version(harness, "rack", L4, "fixed")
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


def test_training_unloads_an_on_demand_model_for_its_planned_peak_before_squeezing_beside_reservations(
    harness: Harness,
) -> None:
    create_with_dataset(harness)
    add_gguf(harness)
    assert deploy(harness, name=GGUF, gpu_class="on_demand").status_code == 200
    add_version(harness, "lora")
    job = train_job(harness)
    planned = dict(job.params) | {"recipe": dict(job.params["recipe"]) | {"plan": {"peak_bytes": 18 * GIB}}}
    with harness.sessions() as session:
        session.execute(update(Job).where(Job.id == job.id).values(params=planned))
        session.commit()
    assert set_policy(harness, "gpu_sharing", True) == 200
    book = harness.app.state.gpus
    node = f"local/{TWO_GPUS.host}"
    room = usable(80 * GIB)
    fixed = Grant(0, room - 10 * GIB, 80 * GIB, gpu_class="fixed", context=8192)
    loose = Grant(1, room - 12 * GIB, 80 * GIB, gpu_class="on_demand", context=8192)
    with harness.sessions() as session:
        book.reported(session, node, "w-engines", {QWEN3_0_6B.key: fixed, GGUF: loose})
    assert claim_on(harness, TWO_GPUS) is None
    rows = {row["key"]: row for row in harness.client.get("/api/models").json()}
    reason = f"the least recently used on-demand model, to run training job {job.id}"
    assert rows[GGUF]["deployment"]["unload_reason"] == reason
    with harness.sessions() as session:
        book.reported(session, node, "w-engines", {QWEN3_0_6B.key: fixed})
    claim = claim_on(harness, TWO_GPUS)
    assert claim is not None and claim["job_id"] == job.id
    assert (claim["gpu"]["device"], claim["gpu"]["bytes"]) == (1, int(18 * GIB / HEADROOM))


def test_a_reservation_is_all_a_shared_engine_uses_and_sglang_keeps_its_overhead_inside_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "model.safetensors").write_bytes(b"\0" * 4096)
    spec = replace(QWEN3_0_6B, path=str(tmp_path))
    grant = Grant(1, 12 * GIB, 80 * GIB, 20 * GIB, gpu_class=FIXED)
    for name, value in grant.engine_env({}).items():
        monkeypatch.setenv(name, value)
    asked: list[list[str]] = []
    monkeypatch.setattr(gpu_memory, "run_tool", lambda command: asked.append(command) or "40960\n")
    kept = 12 * GIB - engine_overhead(4096)
    sglang = sglang_backend.launch_command(spec, 9000)
    assert sglang[sglang.index("--mem-fraction-static") + 1] == f"{math.floor(kept * 10000 / (40 * GIB)) / 10000:.4f}"
    assert asked == [[*gpu_memory.FREE_QUERY, "-i", "1"]]
    vllm = vllm_backend.launch_command(spec, tmp_path / "vllm.sock")
    assert vllm[vllm.index("--gpu-memory-utilization") + 1] == "0.1500"
    whole = Grant(0, usable(80 * GIB), 80 * GIB, gpu_class=ALWAYS_ON).engine_env({})
    assert SHARE_ENV not in whole and whole[STATIC_ENV] == whole[FRACTION_ENV] == "0.9000"
    memory = ModelMemory(16 * GIB, 147_456, 40_960, 2 * GIB)
    share = Share(memory.share_for(8192), 80 * GIB)
    assert share.kept(memory.weights) == memory.weights + memory.adapters + ENGINE_BUFFERS + 147_456 * 8192


QWEN3_0_6B_SHAPE = Shape(1024, 28, 151_936, 16, 8, 128, 3072, tied=True)
QWEN3_0_6B_WEIGHTS = 1_503_300_328
A100 = int(79.25 * GIB)
VLLM_OUTSIDE_POOL = int((1.92 - 1.73 + 0.52 + 0.99) * GIB)
SGLANG_OUTSIDE_POOL = int(1.65 * GIB)


def test_a_fixed_reservation_the_api_accepts_leaves_both_engines_room_for_one_longest_request() -> None:
    memory = ModelMemory(QWEN3_0_6B_WEIGHTS, 28 * 2 * 8 * 128 * 2, 40_960, adapter_slots_bytes(QWEN3_0_6B_SHAPE))
    longest = memory.kv_per_token * 8192
    least = memory.share_for(8192)
    assert least <= 8 * GIB
    beside = 12 * GIB
    for reserved in (least, 8 * GIB):
        share = Share(reserved, A100, beside)
        used_by_vllm = share.utilization() * A100
        assert reserved - 0.0001 * A100 < used_by_vllm <= reserved
        assert used_by_vllm - QWEN3_0_6B_WEIGHTS - memory.adapters - VLLM_OUTSIDE_POOL >= longest
        static = share.static(QWEN3_0_6B_WEIGHTS, A100 - beside) * (A100 - beside)
        assert static - QWEN3_0_6B_WEIGHTS - memory.adapters - ENGINE_BUFFERS >= longest - 0.0001 * A100
        assert static + SGLANG_OUTSIDE_POOL <= reserved


def demand(harness: Harness, base: str) -> dict[str, Any]:
    response = harness.client.post("/internal/gateway/demand", json={"base": base}, headers=harness.gateway_headers)
    assert response.status_code == 200, response.text
    return response.json()


def gguf_state(harness: Harness) -> tuple[bool, bool, list[str]]:
    with harness.sessions() as session:
        found = session.scalar(select(Deployment).where(Deployment.base_model_id == GGUF))
        assert found is not None
        outcomes = [row.outcome for row in session.scalars(select(DeploymentLoad).order_by(DeploymentLoad.id))]
        return found.unloaded_at is not None, found.load_asked_at is not None, outcomes


def test_a_job_waits_for_a_model_loading_on_request_and_the_model_waits_for_the_job_it_was_unloaded_for(
    harness: Harness,
) -> None:
    create_with_dataset(harness)
    add_gguf(harness)
    assert deploy(harness, name=GGUF, gpu_class="on_demand").status_code == 200
    add_version(harness, "lora")
    job_id = train_job(harness).id
    with harness.sessions() as session:
        on_demand.unload(session, (GGUF, "local"), "placement needed its GPU")
        session.commit()
    assert demand(harness, GGUF)["starts"] and gguf_state(harness) == (False, True, [])
    engine = HeldEngines(harness.app.state.gpus, SMALL_GPU)
    assert isinstance(engine.grant(GGUF), Grant)
    for _ in range(3):
        assert claim_on(harness, SMALL_GPU) is None
    assert gguf_state(harness) == (False, True, [])
    with harness.sessions() as session:
        on_demand.became_ready(session, GGUF, "local")
        session.commit()
    assert claim_on(harness, SMALL_GPU) is None
    assert gguf_state(harness) == (True, False, ["ready"])
    for _ in range(3):
        assert demand(harness, GGUF)["waiting_for"] == "gpu"
        assert claim_on(harness, SMALL_GPU) is None
    waiting = demand(harness, GGUF)
    assert (waiting["starts"], waiting["waiting_for"], waiting["held_by"]) == (True, "gpu", "a training or scoring job")
    assert waiting["reason"] == f"{GGUF} loads once training job {job_id} has the GPU it unloaded {GGUF} for"
    assert gguf_state(harness) == (True, False, ["ready"])
    engine.release(GGUF)
    claim = claim_on(harness, SMALL_GPU)
    assert claim is not None and claim["job_id"] == job_id
    assert demand(harness, GGUF)["starts"] and gguf_state(harness) == (False, True, ["ready"])
    with pytest.raises(NoGpuError, match=f"training job {job_id} holds"):
        engine.grant(GGUF)
