import subprocess
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import torch
from sqlalchemy import select

from minibrain.base_models import QWEN3_0_6B
from minibrain.ml.devices import cap_to_grant, spread_map
from minibrain.models.gpu_book import GpuBook
from minibrain.models.gpus import COUNT_ENV, FRACTION_ENV, Grant, copy_slot, usable
from minibrain.models.hardware import GIB, VISIBLE_DEVICES, Gpu, NodeReport, needed_bytes, split_need
from minibrain.models.placement import weights_of
from minibrain.registry.models import Job, now
from minibrain.runners import Processes
from minibrain.serve import sglang_backend, vllm_backend
from minibrain.worker import job_env
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import deploy, host, join, reconcile
from tests.test_flow import add_version, create_model, create_with_dataset
from tests.test_gpu_sharing import OTHER, TWO_GPUS, Stub, claim_on

BASE = QWEN3_0_6B.key


def base_need(harness: Harness) -> int:
    with harness.sessions() as session:
        return needed_bytes(weights_of(session, BASE)[0])


def gpus_holding(need: int, parts: int) -> int:
    return int(split_need(need, parts) / 0.85)


def rack_of(harness: Harness, gpus: int, parts: int, engines: tuple[str, ...] = ("sglang",)) -> NodeReport:
    size = gpus_holding(base_need(harness), parts)
    assert usable(size) < base_need(harness) or parts == 1
    return replace(RACK, host="gpu-tp", gpus=[Gpu("NVIDIA L4", size)] * gpus, engines=[*engines, "transformers"])


def started_on(harness: Harness, node: NodeReport, pool: str = "rack") -> tuple[list[dict[str, str]], Any]:
    body = join(harness, pool, node)
    engine_host, started = host(harness, body)
    launched: list[dict[str, str]] = []

    def launch(slot: str, _token: str, env: dict[str, str]) -> Stub:
        launched.append(env | {"slot": slot})
        started.append(slot)
        return Stub()

    engine_host.launch = launch
    return launched, engine_host


def test_a_model_larger_than_one_gpu_gets_the_gpus_it_needs_on_one_machine(harness: Harness) -> None:
    node = rack_of(harness, gpus=4, parts=2)
    launched, engine_host = started_on(harness, node)
    create_model(harness)
    assert deploy(harness, "rack").status_code == 200
    reconcile(engine_host)
    [env] = launched
    assert (env["slot"], env[VISIBLE_DEVICES], env[COUNT_ENV]) == (BASE, "0,1", "2")
    assert float(env[FRACTION_ENV]) == 0.9
    assert engine_host.config.engine_gpus[BASE]["devices"] == [0, 1]
    reconcile(engine_host)
    rack = next(pool for pool in harness.client.get("/api/compute/pools").json() if pool["name"] == "rack")
    assert rack["nodes"][0]["engine_gpus"] == {BASE: [[0, 1]]}
    placement = harness.client.get("/api/models/support-triage/placement").json()
    assert {pool["name"]: pool["room"] for pool in placement["pools"]}["rack"] == 2


def test_replicas_are_placed_one_per_gpu_on_one_machine(harness: Harness) -> None:
    node = replace(rack_of(harness, gpus=4, parts=1), host="gpu-4")
    launched, engine_host = started_on(harness, node)
    create_model(harness)
    assert deploy(harness, "rack", replicas=4).status_code == 200
    assert reconcile(engine_host) == {copy_slot(BASE, copy) for copy in (1, 2, 3, 4)}
    assert sorted(env[VISIBLE_DEVICES] for env in launched) == ["0", "1", "2", "3"]
    assert all(COUNT_ENV not in env for env in launched)
    reconcile(engine_host)
    rack = next(pool for pool in harness.client.get("/api/compute/pools").json() if pool["name"] == "rack")
    assert rack["nodes"][0]["engine_gpus"] == {BASE: [[0], [1], [2], [3]]}
    assert deploy(harness, "rack", replicas=2).status_code == 200
    assert reconcile(engine_host) == {BASE, copy_slot(BASE, 2)}
    refused = deploy(harness, "rack", replicas=5)
    assert refused.status_code == 422 and "room for 4 replicas" in refused.json()["detail"]


def test_replicas_spread_across_machines_before_doubling_up(harness: Harness) -> None:
    first = replace(rack_of(harness, gpus=2, parts=1), host="gpu-a")
    second = replace(first, host="gpu-b")
    _, on_first = started_on(harness, first)
    _, on_second = started_on(harness, second)
    create_model(harness)
    assert deploy(harness, "rack", replicas=3).status_code == 200
    counts = sorted([len(reconcile(on_first)), len(reconcile(on_second))])
    assert counts == [1, 2]


def test_an_engine_waits_for_enough_idle_gpus_and_says_how_many(harness: Harness) -> None:
    node = rack_of(harness, gpus=2, parts=2)
    launched, engine_host = started_on(harness, node)
    book = harness.app.state.gpus
    with harness.sessions() as session:
        book.reported(session, f"rack/{node.host}", "w-other", {"other": Grant(1, GIB, node.gpus[1].memory_bytes)})
    create_model(harness)
    assert deploy(harness, "rack").status_code == 200
    reconcile(engine_host)
    assert launched == []
    assert engine_host.waits[BASE].startswith(f"Waiting for 2 idle GPUs on {node.host} for the engine for {BASE}")


def test_without_sglang_or_vllm_a_model_larger_than_one_gpu_does_not_fit(harness: Harness) -> None:
    node = rack_of(harness, gpus=4, parts=2, engines=())
    join(harness, "rack", node)
    create_model(harness)
    refused = deploy(harness, "rack")
    assert refused.status_code == 422
    assert "Without SGLang or vLLM minibrain runs each model on one GPU" in refused.json()["detail"]


def test_a_training_job_needing_two_gpus_waits_for_two_idle_ones(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    with harness.sessions() as session:
        job = session.scalar(select(Job).where(Job.kind == "train"))
        assert job is not None
        job.params = dict(job.params) | {
            "recipe": dict(job.params["recipe"]) | {"devices": 2, "plan": {"peak_bytes": GIB}}
        }
        job.params.pop("plan_base", None)
        session.commit()
    held = {"engine": Grant(0, GIB, 80 * GIB)}
    four = replace(TWO_GPUS, gpus=TWO_GPUS.gpus * 2, host="gpu-four")
    with harness.sessions() as session:
        harness.app.state.gpus.reported(session, f"local/{four.host}", "w-x", held)
        harness.app.state.gpus.reported(session, f"local/{TWO_GPUS.host}", "w-y", held)
    assert claim_on(harness, TWO_GPUS) is None
    reason = harness.client.get(f"/api/jobs/{job.id}").json()["wait"]["pools"][0]["reason"]
    assert reason.startswith("Needs 2 idle GPUs with")
    claim = claim_on(harness, four)
    assert claim is not None and claim["gpu"]["devices"] == [1, 2]
    env = job_env(claim)
    assert (env[VISIBLE_DEVICES], env[COUNT_ENV]) == ("1,2", "2")


def test_grants_agree_across_two_coordinators_on_one_database(harness: Harness) -> None:
    first = harness.app.state.gpus
    second = GpuBook(harness.sessions, harness.settings)
    node = f"rack/{TWO_GPUS.host}"
    join(harness, "rack", TWO_GPUS)
    with harness.sessions() as session:
        mine = first.hosted(session, TWO_GPUS, node, [BASE], "w-gpu")[BASE]
    with harness.sessions() as session:
        both = second.hosted(session, TWO_GPUS, node, [BASE, OTHER.key], "w-gpu")
    assert isinstance(mine, Grant) and both[BASE] == mine
    other = both[OTHER.key]
    assert isinstance(other, Grant) and other.device != mine.device
    with harness.sessions() as session:
        assert sorted(first.engine_grants(session, node)) == sorted([BASE, OTHER.key])
        third = second.hosted(session, TWO_GPUS, node, [BASE, OTHER.key, "qwen3-third"], "w-gpu")["qwen3-third"]
    assert isinstance(third, str) and "Waiting for an idle GPU" in third
    with harness.sessions() as session:
        second.reported(session, node, "w-gpu", {BASE: mine})
    with harness.sessions() as session:
        assert first.engine_grants(session, node) == {BASE: mine, OTHER.key: other}
        first.hosted(session, TWO_GPUS, node, [BASE], "w-gpu")
    with harness.sessions() as session:
        assert second.engine_grants(session, node) == {BASE: mine}
    later = GpuBook(harness.sessions, harness.settings, wall=lambda: now() + timedelta(minutes=2))
    with harness.sessions() as session:
        assert later.engine_grants(session, node) == {}


def test_a_job_claimed_through_another_coordinator_sees_its_engine_grants(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    other = GpuBook(harness.sessions, harness.settings)
    node = f"local/{TWO_GPUS.host}"
    with harness.sessions() as session:
        other.hosted(session, TWO_GPUS, node, [BASE, OTHER.key], f"w-{TWO_GPUS.host}")
    assert claim_on(harness, TWO_GPUS) is None


def test_each_grant_reaches_the_child_as_its_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    grant = Grant(2, 70 * GIB, 80 * GIB, devices=(2, 3))
    assert Grant.from_dict(grant.as_dict()) == grant
    assert grant.engine_env({VISIBLE_DEVICES: "4,5,6,7"})[VISIBLE_DEVICES] == "6,7"
    assert grant.job_env({}) == {VISIBLE_DEVICES: "2,3", COUNT_ENV: "2", "MINIBRAIN_GPU_BYTES": str(70 * GIB)}
    single = Grant(1, 40 * GIB, 80 * GIB)
    assert "devices" not in single.as_dict() and COUNT_ENV not in single.job_env({})
    seen: dict[str, Any] = {}

    def popen(command: list[str], **options: Any) -> str:
        seen.update(options | {"command": command})
        return "process"

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setenv("MINIBRAIN_WORKER_TOKEN", "secret")
    Processes().job(["python", "-m", "job"], {"PATH": "/bin"} | grant.job_env({}), grant, stdin=False)
    assert seen["env"][VISIBLE_DEVICES] == "2,3" and "MINIBRAIN_WORKER_TOKEN" not in seen["env"]
    assert seen["stdin"] == subprocess.DEVNULL and seen["start_new_session"] is True


def test_a_split_engine_starts_sglang_or_vllm_with_tensor_parallelism(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "config.json").write_text("{}")
    spec = replace(QWEN3_0_6B, path=str(tmp_path))
    monkeypatch.delenv(COUNT_ENV, raising=False)
    assert "--tp-size" not in sglang_backend.launch_command(spec, 9000)
    assert "--tensor-parallel-size" not in vllm_backend.launch_command(spec, tmp_path / "vllm.sock")
    monkeypatch.setenv(COUNT_ENV, "4")
    sglang = sglang_backend.launch_command(spec, 9000)
    assert sglang[sglang.index("--tp-size") + 1] == "4"
    vllm = vllm_backend.launch_command(spec, tmp_path / "vllm.sock")
    assert vllm[vllm.index("--tensor-parallel-size") + 1] == "4"


def test_a_job_given_several_gpus_spreads_its_model_over_them(monkeypatch: pytest.MonkeyPatch) -> None:
    assert spread_map("cuda", {}) == "cuda"
    assert spread_map("cuda", {COUNT_ENV: "2"}) == "auto"
    assert spread_map("cuda:1", {COUNT_ENV: "2", "LOCAL_RANK": "1"}) == "cuda:1"
    assert spread_map("mps", {COUNT_ENV: "2"}) == "mps"
    capped: list[tuple[float, int]] = []
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "get_device_properties", lambda _device: SimpleNamespace(total_memory=80 * GIB))
    monkeypatch.setattr(
        torch.cuda, "set_per_process_memory_fraction", lambda share, device: capped.append((share, device))
    )
    assert cap_to_grant({"MINIBRAIN_GPU_BYTES": str(40 * GIB), COUNT_ENV: "2"}) == 0.5
    assert capped == [(0.5, 0), (0.5, 1)]
    capped.clear()
    cap_to_grant({"MINIBRAIN_GPU_BYTES": str(40 * GIB), COUNT_ENV: "2", "LOCAL_RANK": "1"})
    assert capped == [(0.5, 1)]
