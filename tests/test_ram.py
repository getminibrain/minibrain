from dataclasses import replace
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.base_models import QWEN3_0_6B
from minibrain.models.gpus import NoGpuError
from minibrain.models.hardware import GIB, Gpu, NodeReport, needed_bytes
from minibrain.models.placement import weights_of
from minibrain.models.ram import RUNTIME_BYTES, engine_ram, job_ram, ram_budget, too_large_text
from minibrain.registry.models import Job
from tests.conftest import Harness, HeldEngines
from tests.test_flow import create_on_data

SMALL_VM = NodeReport("small-vm", "linux", "x86_64", 4, int(3.8 * GIB), "cpu", "x86_64, 4 cores", int(3.8 * GIB))
SMALL_BF16_VM = replace(SMALL_VM, host="small-bf16", cpu_bf16=True)
VM_8 = replace(SMALL_VM, host="vm-8", ram_bytes=8 * GIB, usable_bytes=8 * GIB)
APPLE_GPU = "Apple GPU (arm64)"


def mac(host: str, ram: float, usable: float | None) -> NodeReport:
    gpus = [Gpu(APPLE_GPU, int(usable * GIB))] if usable else []
    memory = int(usable * GIB) if usable else None
    return NodeReport(host, "darwin", "arm64", 10, int(ram * GIB), "mps", APPLE_GPU, memory, gpus)


SMALL_MAC = mac("small-mac", 4, 3)
MAC_16 = mac("mac-16", 16, 10.7)


def scoring_job(harness: Harness) -> Job:
    with harness.sessions() as session:
        found = session.scalar(select(Job).where(Job.kind == "eval"))
        assert found is not None
        return found


def test_scoring_and_engines_count_weights_at_the_load_precision(harness: Harness) -> None:
    create_on_data(harness)
    job = scoring_job(harness)
    with harness.sessions() as session:
        weights = weights_of(session, QWEN3_0_6B.key)[0]
        assert job_ram(session, job, SMALL_VM) == needed_bytes(weights * 2) + RUNTIME_BYTES
        assert job_ram(session, job, SMALL_BF16_VM) == needed_bytes(weights) + RUNTIME_BYTES
        assert engine_ram(session, QWEN3_0_6B.key, SMALL_BF16_VM) == job_ram(session, job, SMALL_BF16_VM)
    assert ram_budget(SMALL_VM) == int(3.8 * GIB * 0.85)


def test_the_refusal_says_what_it_needs_what_the_machine_has_and_what_to_do() -> None:
    text = too_large_text("Scoring v0 of Support Triage", 4 * GIB, SMALL_VM)
    assert text == (
        "Scoring v0 of Support Triage does not fit on small-vm: it needs about 4.0 GB of RAM, and small-vm has 3.8 GB "
        "of RAM (3.2 GB after 15% headroom). Use a smaller base, or a machine with more RAM or a GPU."
    )


def claim_on(harness: Harness, node: NodeReport, kinds: tuple[str, ...] = ("eval",)) -> dict[str, Any] | None:
    worker = {"id": f"w-{node.host}", "host": node.host, "kinds": list(kinds), "gpus": 1, "pool": "local"}
    body = {"worker": worker | {"hardware": node.as_dict(), "serves": False}, "job": True}
    return harness.internal("/check-in", body).json()["job"]


def shown(harness: Harness, job_id: int) -> dict[str, Any]:
    return harness.client.get(f"/api/jobs/{job_id}").json()


def test_scoring_too_large_for_every_machine_is_refused_with_what_it_needs(harness: Harness) -> None:
    create_on_data(harness)
    job_id = scoring_job(harness).id
    assert claim_on(harness, SMALL_VM) is None
    found = shown(harness, job_id)
    assert found["status"] == "failed"
    assert found["error"].startswith(f"Scoring job {job_id} does not fit on small-vm: it needs about ")
    assert "small-vm has 3.8 GB of RAM (3.2 GB after 15% headroom)" in found["error"]


def test_scoring_in_bf16_fits_the_same_small_machine(harness: Harness) -> None:
    create_on_data(harness)
    claim = claim_on(harness, SMALL_BF16_VM)
    assert claim is not None and claim["job_id"] == scoring_job(harness).id


def test_a_job_too_large_here_waits_for_a_larger_machine_in_the_pool(harness: Harness) -> None:
    create_on_data(harness)
    job_id = scoring_job(harness).id
    claim_on(harness, VM_8, ("download",))
    assert claim_on(harness, SMALL_VM) is None
    assert shown(harness, job_id)["status"] == "queued"
    claim = claim_on(harness, VM_8)
    assert claim is not None and claim["job_id"] == job_id


def test_a_job_waits_while_a_live_engine_holds_the_ram_and_starts_when_it_is_freed(harness: Harness) -> None:
    create_on_data(harness)
    job_id = scoring_job(harness).id
    engine = HeldEngines(harness.app.state.gpus, VM_8)
    assert engine.grant(QWEN3_0_6B.key) is None
    assert claim_on(harness, VM_8) is None
    reason = shown(harness, job_id)["wait"]["pools"][0]["reason"]
    assert reason.startswith("Needs ") and f"(the engine for {QWEN3_0_6B.key} holds" in reason
    engine.release(QWEN3_0_6B.key)
    claim = claim_on(harness, VM_8)
    assert claim is not None and claim["job_id"] == job_id
    with pytest.raises(NoGpuError, match=f"Waiting for .* of RAM on vm-8 .*scoring job {job_id} holds"):
        engine.grant(QWEN3_0_6B.key)


def test_an_engine_too_large_for_the_machine_is_refused(harness: Harness) -> None:
    engine = HeldEngines(harness.app.state.gpus, SMALL_VM)
    with pytest.raises(NoGpuError, match=f"The engine for {QWEN3_0_6B.key} does not fit on small-vm"):
        engine.grant(QWEN3_0_6B.key)


def test_a_mac_counts_the_unified_memory_macos_lets_its_gpu_use() -> None:
    assert ram_budget(MAC_16) == int(10.7 * GIB)
    assert ram_budget(mac("old-torch", 12, None)) == int(12 * GIB * 2 / 3)
    assert too_large_text("Scoring job 7", 4 * GIB, SMALL_MAC) == (
        "Scoring job 7 does not fit on small-mac: it needs about 4.0 GB of unified memory, and macOS lets the GPU on "
        "small-mac use 3.0 GB of its 4.0 GB. Use a smaller base, or a machine with more memory."
    )


def test_scoring_too_large_for_a_mac_is_refused_with_what_it_needs(harness: Harness) -> None:
    create_on_data(harness)
    job_id = scoring_job(harness).id
    with harness.sessions() as session:
        assert job_ram(session, scoring_job(harness), SMALL_MAC) == job_ram(session, scoring_job(harness), SMALL_VM)
    assert claim_on(harness, SMALL_MAC) is None
    found = shown(harness, job_id)
    assert found["status"] == "failed"
    assert "macOS lets the GPU on small-mac use 3.0 GB of its 4.0 GB" in found["error"]


def test_on_a_mac_a_job_waits_for_the_unified_memory_an_engine_holds(harness: Harness) -> None:
    create_on_data(harness)
    job_id = scoring_job(harness).id
    roomy = replace(MAC_16, usable_bytes=6 * GIB, gpus=[Gpu(APPLE_GPU, 6 * GIB)])
    engine = HeldEngines(harness.app.state.gpus, roomy)
    assert engine.grant(QWEN3_0_6B.key) is None
    assert claim_on(harness, roomy) is None
    reason = shown(harness, job_id)["wait"]["pools"][0]["reason"]
    assert reason.startswith("Needs ") and f"(the engine for {QWEN3_0_6B.key} holds" in reason
    engine.release(QWEN3_0_6B.key)
    claim = claim_on(harness, roomy)
    assert claim is not None and claim["job_id"] == job_id
    waiting = f"Waiting for .* of unified memory on mac-16 .* free of the 6.0 GB macOS lets the GPU use .*job {job_id}"
    with pytest.raises(NoGpuError, match=waiting):
        engine.grant(QWEN3_0_6B.key)
