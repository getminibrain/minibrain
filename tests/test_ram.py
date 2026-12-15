from dataclasses import replace

from sqlalchemy import select

from minibrain.base_models import QWEN3_0_6B
from minibrain.models.hardware import GIB, NodeReport, needed_bytes
from minibrain.models.placement import weights_of
from minibrain.models.ram import RUNTIME_BYTES, engine_ram, job_ram, ram_budget, too_large_text
from minibrain.registry.models import Job
from tests.conftest import Harness
from tests.test_flow import create_on_data

SMALL_VM = NodeReport("small-vm", "linux", "x86_64", 4, int(3.8 * GIB), "cpu", "x86_64, 4 cores", int(3.8 * GIB))
SMALL_BF16_VM = replace(SMALL_VM, host="small-bf16", cpu_bf16=True)
VM_8 = replace(SMALL_VM, host="vm-8", ram_bytes=8 * GIB, usable_bytes=8 * GIB)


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
