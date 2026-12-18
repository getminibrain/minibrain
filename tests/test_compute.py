from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from minibrain.models import hardware
from minibrain.models.hardware import (
    FIXED_OVERHEAD,
    GIB,
    INFERENCE_OVERHEAD,
    Gpu,
    NodeReport,
    fit,
    gpus_needed,
    half_precision,
    needed_bytes,
    split_need,
)
from minibrain.registry.models import (
    Artifact,
    Deployment,
    EngineReplica,
    Job,
    JobAttempt,
    JobEvent,
    JobKind,
    JobStatus,
    Model,
    Version,
    now,
)
from tests.conftest import Harness

RACK = NodeReport(
    host="gpu-01",
    system="linux",
    arch="x86_64",
    cpu_count=64,
    ram_bytes=512 * GIB,
    accelerator="cuda",
    accelerator_name="4 x NVIDIA H100 80GB HBM3 (compute 9.0)",
    usable_bytes=320 * GIB,
    gpus=[Gpu("NVIDIA H100 80GB HBM3", 80 * GIB)] * 4,
    engines=["sglang", "transformers"],
)


def join_rack(harness: Harness) -> None:
    worker = {"id": "w-rack", "host": RACK.host, "kinds": ["train"], "pool": "rack", "hardware": RACK.as_dict()}
    assert harness.internal("/register", worker).status_code == 200


def announce(harness: Harness, **overrides: Any) -> None:
    body = {
        "id": "e-1",
        "host": RACK.host,
        "url": "http://gpu-01:9000",
        "base_model": "qwen3-0.6b",
        "engine": "sglang",
        "state": "ready",
        "pool": "rack",
        "hardware": RACK.as_dict(),
    } | overrides
    response = harness.client.post("/internal/gateway/engines", json=body, headers=harness.gateway_headers)
    assert response.status_code == 200


def by_name(harness: Harness) -> dict[str, dict[str, Any]]:
    return {pool["name"]: pool for pool in harness.client.get("/api/compute/pools").json()}


def test_local_install_is_one_pool_with_this_machine(harness: Harness) -> None:
    pools = harness.client.get("/api/compute/pools").json()
    assert [(pool["name"], pool["label"]) for pool in pools] == [("local", "This machine")]
    coordinator = pools[0]["nodes"][0]
    assert (
        coordinator["roles"] == ["coordinator"] and coordinator["online"] and "transformers" in coordinator["engines"]
    )


def test_workers_and_engines_report_hardware_into_their_pool(harness: Harness) -> None:
    join_rack(harness)
    announce(harness)
    rack = by_name(harness)["rack"]
    node = rack["nodes"][0]
    assert (node["host"], node["accelerator"], len(node["gpus"]), node["roles"]) == (
        "gpu-01",
        "cuda",
        4,
        ["worker", "engine"],
    )
    assert node["usable_bytes"] == 320 * GIB and node["engines"] == ["sglang", "transformers"]
    assert [(e["base_model"], e["engine"], e["state"]) for e in rack["engines"]] == [("qwen3-0.6b", "sglang", "ready")]
    with harness.sessions() as session:
        session.query(EngineReplica).update({"seen_at": now() - timedelta(minutes=5)})
        session.commit()
    assert by_name(harness)["rack"]["engines"] == []


def test_every_machine_says_what_runs_on_it(harness: Harness) -> None:
    join_rack(harness)
    cpu = replace(RACK, host="cpu-01").as_dict()
    worker = {"id": "w-cpu", "host": "cpu-01", "kinds": ["train"], "pool": "rack", "serves": False, "hardware": cpu}
    assert harness.internal("/register", worker).status_code == 200
    gateway = {"id": "gateway-rack", "host": RACK.host, "version": "v1", "routes": [], "bases": []}
    response = harness.client.post("/internal/gateway/gateways", json=gateway, headers=harness.gateway_headers)
    assert response.status_code == 204
    found = {node["host"]: (node["roles"], node["serves"]) for node in by_name(harness)["rack"]["nodes"]}
    assert found == {"gpu-01": (["worker", "gateway"], True), "cpu-01": (["worker"], False)}
    coordinator = by_name(harness)["local"]["nodes"][0]
    assert (coordinator["roles"], coordinator["serves"]) == (["coordinator"], True)


def test_discover_judges_fit_against_the_selected_pool(harness: Harness) -> None:
    join_rack(harness)
    local = harness.client.get("/api/catalog").json()
    assert local["pool"] == "local" and [p["name"] for p in local["pools"]] == ["local", "rack"]
    rack = harness.client.get("/api/catalog", params={"pool": "rack"}).json()
    assert rack["pool"] == "rack" and rack["hardware"]["machine"] == "gpu-01" and rack["hardware"]["gpus"] == 4
    xl = sorted((e for e in rack["entries"] if e["tier"] == "XL"), key=lambda e: e["variants"][0]["weights_bytes"])
    smallest, largest = xl[0]["variants"][0]["fit"], xl[-1]["variants"][0]["fit"]
    assert smallest["level"] in {"fits", "limited"} and smallest["per_gpu"] is True
    assert smallest["available_bytes"] == 80 * GIB
    split = next(variant["fit"] for entry in xl for variant in entry["variants"] if variant["fit"]["gpus"] > 1)
    assert split["level"] in {"fits", "limited"} and "each GPU in pool rack (gpu-01) has 80.0 GB" in split["basis"]
    assert largest["level"] == "insufficient"
    local_xl = next(entry for entry in local["entries"] if entry["id"] == xl[0]["id"])
    assert local_xl["variants"][0]["fit"]["level"] == "insufficient"


def test_a_model_larger_than_one_gpu_splits_across_the_fewest_gpus_that_hold_it() -> None:
    four = RACK.hardware()
    assert (four.memory_bytes, four.model_bytes, four.per_gpu, four.splits) == (320 * GIB, 80 * GIB, True, True)
    one_gpu = fit(50 * GIB, {}, four)
    assert (one_gpu["level"], one_gpu["gpus"]) == ("fits", 1)
    assert one_gpu["basis"].endswith("The largest GPU in gpu-01 has 80.0 GB.")
    two = fit(100 * GIB, {}, four)
    assert (two["level"], two["gpus"], two["available_bytes"]) == ("fits", 2, 80 * GIB)
    assert "splits across 2 GPUs with tensor parallelism, about 60.5 GB on each" in two["basis"]
    assert fit(200 * GIB, {}, four)["gpus"] == 4
    too_large = fit(300 * GIB, {}, four)
    assert (too_large["level"], too_large["gpus"]) == ("insufficient", 1)
    assert too_large["basis"].endswith("The largest GPU in gpu-01 has 80.0 GB, and 4 GPUs together do not hold it.")
    plain = replace(RACK, engines=["transformers"]).hardware()
    assert fit(100 * GIB, {}, plain)["level"] == "insufficient"
    assert "Without SGLang or vLLM minibrain runs each model on one GPU" in fit(100 * GIB, {}, plain)["basis"]
    one = replace(four, gpus=1)
    assert fit(60 * GIB, {}, one)["basis"].endswith("gpu-01 has 80.0 GB GPU memory on its one GPU.")
    assert fit(100 * GIB, {}, one)["level"] == "insufficient"
    assert NodeReport.from_dict(RACK.as_dict()) == RACK


def test_a_model_past_the_usable_share_of_one_gpu_splits_as_deploys_place_it() -> None:
    two = replace(RACK, gpus=RACK.gpus[:2]).hardware()
    weights = int((75 * GIB - FIXED_OVERHEAD) / INFERENCE_OVERHEAD)
    found = fit(weights, {}, two)
    assert (found["level"], found["gpus"]) == ("fits", 2)
    assert found["each_bytes"] == split_need(needed_bytes(weights), 2)
    assert gpus_needed(needed_bytes(weights), 80 * GIB, 2, True) == 2
    alone = fit(weights, {}, replace(RACK, gpus=RACK.gpus[:1]).hardware())
    assert (alone["level"], alone["gpus"]) == ("limited", 1)


def test_a_mac_counts_16_bit_weights_twice_because_it_scores_in_32_bit() -> None:
    mac = replace(
        RACK,
        host="mac",
        system="darwin",
        accelerator="mps",
        gpus=[Gpu("Apple GPU", int(11.8 * GIB))],
        usable_bytes=int(11.8 * GIB),
    ).hardware()
    weights = int(9.3 * GIB)
    assert fit(weights, {}, mac)["level"] == "limited"
    doubled = fit(weights, {}, mac, half=True)
    assert doubled["level"] == "insufficient" and "load in 32-bit on this machine" in doubled["basis"]
    assert fit(weights, {}, RACK.hardware(), half=True)["level"] == "fits"
    assert half_precision("safetensors", "bf16") and not half_precision("gguf", "q4_k_m")


def test_infrastructure_reports_the_setup_and_where_data_lives(harness: Harness) -> None:
    info = harness.client.get("/api/system/infrastructure").json()
    assert info["setup"] == "one_machine"
    stores = {store["name"]: store for store in info["stores"]}
    assert set(stores) == {"Database", "Model files", "Dataset versions", "Uploads, adapters and results"}
    assert info["free_up"] == [] and info["job_log_days"] == 30
    assert stores["Database"]["kind"] == "sqlite" and stores["Database"]["location"].endswith("minibrain.db")
    assert stores["Model files"]["free_bytes"] > 0 and stores["Model files"]["used_bytes"] == 0
    join_rack(harness)
    assert harness.client.get("/api/system/infrastructure").json()["setup"] == "remote_gpus"


def test_machines_report_versions(harness: Harness) -> None:
    local = by_name(harness)["local"]["nodes"][0]
    assert local["versions"]["minibrain"]
    current = {
        "id": "w-new",
        "host": "gpu-09",
        "kinds": ["train"],
        "pool": "rack",
        "hardware": RACK.as_dict() | {"versions": {"torch": "2.0.0"}},
    }
    assert harness.internal("/register", current).status_code == 200
    rack = by_name(harness)["rack"]["nodes"]
    assert [node["versions"] for node in rack] == [{"torch": "2.0.0"}]


def serve_on_rack(harness: Harness) -> None:
    with harness.sessions() as session:
        session.add(Artifact(id="adapter-1", kind="adapter", packing="raw", name="adapter", size=64 * 1024**2))
        model = Model(
            slug="triage",
            name="Ticket Triage",
            preset="classify",
            base_model="qwen3-0.6b",
            current_version=4,
            deployment=Deployment(pool="rack"),
        )
        session.add(model)
        session.flush()
        session.add(
            Version(
                model_id=model.id,
                number=4,
                kind="sft",
                status="ready",
                base_model="qwen3-0.6b",
                adapter_artifact_id="adapter-1",
            )
        )
        session.commit()


def train_on_rack(harness: Harness) -> int:
    with harness.sessions() as session:
        job = Job(
            kind=JobKind.TRAIN,
            status=JobStatus.RUNNING,
            lease_owner="w-rack",
            progress=0.37,
            model_slug="support",
            model_name="Support triage",
            version_number=7,
        )
        session.add(job)
        session.flush()
        plan = {"plan": {"peak_bytes": 9 * GIB}}
        session.add(JobEvent(job_id=job.id, attempt=1, kind="data", name="train.start", data={"recipe": plan}))
        session.commit()
        return job.id


def test_pools_say_what_each_machine_is_doing(harness: Harness) -> None:
    join_rack(harness)
    announce(harness)
    serve_on_rack(harness)
    job_id = train_on_rack(harness)
    rack = by_name(harness)["rack"]
    engine = rack["engines"][0]
    assert engine["serves"] == [
        {"model": "triage", "name": "Ticket Triage", "version": 4, "adapter_bytes": 64 * 1024**2}
    ]
    assert rack["nodes"][0]["jobs"] == [
        {
            "id": job_id,
            "kind": "train",
            "model": "support",
            "model_name": "Support triage",
            "version": 7,
            "progress": 0.37,
            "memory_bytes": 9 * GIB,
        }
    ]
    assert by_name(harness)["local"]["nodes"][0]["jobs"] == []


def test_pools_list_deployed_models_without_an_engine(harness: Harness) -> None:
    join_rack(harness)
    serve_on_rack(harness)
    rack = by_name(harness)["rack"]
    assert rack["engines"] == []
    assert rack["deployed"] == [
        {
            "model": "triage",
            "name": "Ticket Triage",
            "version": 4,
            "adapter_bytes": 64 * 1024**2,
            "base_model": "qwen3-0.6b",
        }
    ]
    assert by_name(harness)["local"]["deployed"] == []


def test_storage_groups_stores_by_disk(harness: Harness) -> None:
    info = harness.client.get("/api/system/infrastructure").json()
    disks = {store["disk"] for store in info["stores"] if store["kind"] in ("folder", "sqlite")}
    assert len(disks) == 1 and None not in disks
    assert all(store["mount"] for store in info["stores"] if store["kind"] in ("folder", "sqlite"))


def finish_on_rack(harness: Harness, count: int) -> list[int]:
    ids: list[int] = []
    with harness.sessions() as session:
        for index in range(count):
            job = Job(kind=JobKind.EVAL, status=JobStatus.SUCCEEDED, model_slug="support", model_name="Support triage")
            session.add(job)
            session.flush()
            finished = now() - timedelta(minutes=count - index)
            session.add(JobAttempt(job_id=job.id, number=1, worker="w-rack", outcome="failed", finished_at=finished))
            ids.append(job.id)
        session.commit()
    return ids


def test_machines_list_the_jobs_they_finished_last(harness: Harness) -> None:
    join_rack(harness)
    ids = finish_on_rack(harness, 7)
    recent = by_name(harness)["rack"]["nodes"][0]["recent"]
    assert [job["id"] for job in recent] == list(reversed(ids))[:5]
    assert {job["outcome"] for job in recent} == {"failed"}
    assert by_name(harness)["local"]["nodes"][0]["recent"] == []


NVIDIA_PROC = (
    "NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  560.35.03  Release Build  (dvs-builder@U16)\n"
    "GCC version:  gcc version 12.2.0\n"
)


def test_cuda_machines_report_cuda_and_the_nvidia_driver(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import torch

    proc = tmp_path / "version"
    proc.write_text(NVIDIA_PROC)
    monkeypatch.setattr(hardware, "NVIDIA_DRIVER", proc)
    monkeypatch.setattr(torch.version, "cuda", "12.4")
    assert hardware.runtime_versions("cuda") == {"cuda": "12.4", "nvidia-driver": "560.35.03"}
    assert hardware.runtime_versions("mps") == {}
    assert hardware.nvidia_driver(tmp_path / "missing") is None


def test_jobs_stay_with_the_machine_they_ran_on_when_its_worker_joins_another_pool(harness: Harness) -> None:
    join_rack(harness)
    ran_on = f"rack/{RACK.host}"
    with harness.sessions() as session:
        done = Job(kind=JobKind.EVAL, status=JobStatus.SUCCEEDED, model_slug="support", model_name="Support triage")
        running = Job(
            kind=JobKind.TRAIN, status=JobStatus.RUNNING, lease_owner="w-rack", attempt=1, model_slug="support"
        )
        session.add_all([done, running])
        session.flush()
        finished = JobAttempt(
            job_id=done.id, number=1, worker="w-rack", node_id=ran_on, outcome="succeeded", finished_at=now()
        )
        session.add_all([finished, JobAttempt(job_id=running.id, number=1, worker="w-rack", node_id=ran_on)])
        session.commit()
        done_id, running_id = done.id, running.id
    moved = {"id": "w-rack", "host": RACK.host, "kinds": ["train"], "pool": "edge", "hardware": RACK.as_dict()}
    assert harness.internal("/register", moved).status_code == 200
    pools = by_name(harness)
    rack = pools["rack"]["nodes"][0]
    assert [job["id"] for job in rack["recent"]] == [done_id]
    assert [job["id"] for job in rack["jobs"]] == [running_id]
    assert pools["edge"]["nodes"][0]["jobs"] == [] and pools["edge"]["nodes"][0]["recent"] == []
