from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from minibrain.api import system
from minibrain.auth.roles import Role
from minibrain.models.hardware import GIB
from minibrain.models.machine_metrics import MachineSample
from minibrain.registry.compute import coordinator_node_id
from minibrain.registry.models import Deployment, Job, JobKind, JobStatus, JoinRequest, Model, Node, now
from minibrain.storage import Space
from minibrain.telemetry.prometheus import load_metrics_access
from tests.conftest import Harness
from tests.test_compute import RACK, announce, by_name
from tests.test_observability import TOKEN, scraped
from tests.test_policies import set_policy

PROBLEMS = "/api/problems"


def roomy(free: int) -> Any:
    def space(_path: Path) -> Space:
        return Space(free=free, total=1000 * GIB, device=1, mount="/data")

    return space


@pytest.fixture(autouse=True)
def plenty_of_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system, "disk_space", roomy(500 * GIB))


def join(harness: Harness, host: str = RACK.host, **hardware: Any) -> None:
    body = {"id": f"w-{host}", "host": host, "kinds": ["train"], "pool": "rack", "hardware": RACK.as_dict() | hardware}
    assert harness.internal("/register", body).status_code == 200


def report_disk(harness: Harness, free: int) -> None:
    disk = {"path": "/srv/minibrain", "mount": "/srv", "total_bytes": 1000 * GIB, "free_bytes": free}
    body = {"id": "w-gpu-01", "host": RACK.host, "kinds": ["train"], "pool": "rack", "hardware": RACK.as_dict()}
    assert harness.internal("/register", body | {"metrics": {"disks": [disk]}}).status_code == 200


def last_seen(harness: Harness, host: str, ago: timedelta) -> None:
    with harness.sessions() as session:
        node = session.get(Node, f"rack/{host}")
        assert node is not None
        node.seen_at = now() - ago
        session.commit()


def deploy(harness: Harness, slug: str = "triage", pool: str = "rack") -> None:
    with harness.sessions() as session:
        model = Model(slug=slug, name="Ticket Triage", preset="classify", base_model="qwen3-0.6b")
        model.deployment = Deployment(pool=pool)
        session.add(model)
        session.commit()


def failed_training(harness: Harness, ago: timedelta, slug: str = "triage") -> int:
    with harness.sessions() as session:
        job = Job(
            kind=JobKind.TRAIN,
            status=JobStatus.FAILED,
            model_slug=slug,
            model_name="Ticket Triage",
            version_number=2,
            finished_at=now() - ago,
        )
        session.add(job)
        session.commit()
        return job.id


def problems(client: Any, **params: str) -> list[dict[str, Any]]:
    response = client.get(PROBLEMS, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def kinds(found: list[dict[str, Any]]) -> list[str]:
    return [problem["kind"] for problem in found]


def test_a_fresh_install_has_nothing_to_look_at(harness: Harness) -> None:
    assert problems(harness.client) == []


def test_an_offline_machine_is_a_warning_and_after_a_day_can_be_removed(harness: Harness) -> None:
    join(harness)
    last_seen(harness, RACK.host, timedelta(minutes=10))
    [found] = problems(harness.client)
    assert (found["id"], found["kind"], found["severity"], found["scope"]) == (
        "machine_offline:rack/gpu-01",
        "machine_offline",
        "warning",
        "machine",
    )
    assert found["text"] == "gpu-01 is offline" and found["pool"] == "rack" and found["actions"] == []
    assert found["href"] == "/infrastructure/machines?machine=rack%2Fgpu-01" and found["since"]
    last_seen(harness, RACK.host, timedelta(days=2))
    [stale] = problems(harness.client)
    assert stale["actions"] == [{"kind": "remove_machine", "label": "Remove", "pool": "rack", "host": "gpu-01"}]
    assert harness.client.post("/api/compute/pools/rack/machines/gpu-01/drain").status_code == 204
    assert problems(harness.client) == []


def test_viewers_see_problems_but_never_admin_actions(harness: Harness) -> None:
    join(harness)
    last_seen(harness, RACK.host, timedelta(days=2))
    [found] = problems(harness.person(Role.VIEWER))
    assert found["kind"] == "machine_offline" and found["actions"] == []
    assert harness.person(None).get(PROBLEMS).status_code == 403


def test_library_versions_that_differ_from_coordinator_are_flagged(harness: Harness) -> None:
    coordinator = by_name(harness)["local"]["nodes"][0]["versions"]["torch"]
    join(harness, versions={"torch": f"{coordinator}+cu132"})
    assert problems(harness.client) == []
    join(harness, versions={"torch": "2.0.0"})
    [found] = problems(harness.client)
    assert found["kind"] == "version_mismatch" and found["machine"] == "rack/gpu-01"
    assert f"torch 2.0.0 (the coordinator has {coordinator})" in found["text"]


OUT_OF_MEMORY = "Ran out of memory loading qwen3-0.6b in pool rack (gpu-01): CUDA out of memory."


def test_a_model_whose_engine_failed_is_one_critical_problem_that_says_why(harness: Harness) -> None:
    join(harness)
    deploy(harness)
    tail = ["Traceback (most recent call last):", "torch.OutOfMemoryError: CUDA out of memory."]
    announce(harness, state="failed", code="no_memory", error=OUT_OF_MEMORY, tail=tail)
    [found] = problems(harness.client)
    assert (found["kind"], found["severity"], found["machine"], found["models"]) == (
        "model_down",
        "critical",
        "rack/gpu-01",
        ["triage"],
    )
    assert found["text"] == "Ticket Triage is down: out of memory" and found["href"] == "/models/triage/monitoring"
    failure = found["failure"]
    assert (failure["engine_id"], failure["reason"], failure["label"]) == ("e-1", "no_memory", "Out of memory")
    assert failure["text"] == OUT_OF_MEMORY and failure["restartable"]
    [line] = failure["tail"]
    assert (line["level"], line["message"], line["detail"]) == ("error", tail[1], "\n".join(tail))
    assert "smaller base" in failure["advice"]


def test_a_failed_engine_beside_a_running_one_names_the_models_it_serves(harness: Harness) -> None:
    join(harness)
    deploy(harness)
    announce(harness, id="e-2", url="http://gpu-01:9001")
    announce(harness, state="failed")
    [engine] = problems(harness.client)
    assert engine["kind"] == "engine_failed" and engine["severity"] == "critical" and engine["models"] == ["triage"]
    assert engine["text"] == "The engine for qwen3-0.6b on gpu-01 failed: can't run here"
    assert engine["href"] == "/models/triage" and engine["failure"]["engine_id"] == "e-1"


def test_a_live_model_without_a_running_replica_is_critical(harness: Harness) -> None:
    join(harness)
    deploy(harness)
    [found] = problems(harness.client)
    assert (found["kind"], found["severity"], found["models"], found["pool"]) == (
        "model_down",
        "critical",
        ["triage"],
        "rack",
    )
    assert found["text"] == "Ticket Triage is down: no machine is running it"
    assert found["failure"] is None
    announce(harness, state="loading")
    assert problems(harness.client) == []


def test_low_disk_on_coordinator_counts_each_disk_once(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system, "disk_space", roomy(4 * GIB))
    [found] = problems(harness.client)
    assert (found["kind"], found["scope"], found["href"]) == ("disk_low", "storage", "/infrastructure/storage")
    assert found["text"] == "The coordinator's disk (/data) has only 4.0 GB free"


def test_a_disk_is_low_only_below_the_free_disk_setting_whatever_its_size(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(system, "disk_space", roomy(74 * GIB))
    report_disk(harness, 74 * GIB)
    assert problems(harness.client) == []
    assert set_policy(harness, "coordinator_disk_free_gb", 100) == 200
    found = problems(harness.client)
    assert [item["kind"] for item in found] == ["disk_low", "disk_low"]
    assert "rack/gpu-01" in {item["machine"] for item in found}
    assert set_policy(harness, "coordinator_disk_free_gb", 0) == 200
    report_disk(harness, 1 * GIB)
    assert problems(harness.client) == []


def test_low_disk_on_a_machine_points_at_the_machine(harness: Harness) -> None:
    report_disk(harness, 500 * GIB)
    assert problems(harness.client) == []
    report_disk(harness, 2 * GIB)
    [found] = problems(harness.client)
    assert found["kind"] == "disk_low" and found["machine"] == "rack/gpu-01"
    assert found["text"] == "gpu-01's disk (/srv) has only 2.0 GB free"


def test_training_that_failed_today_and_was_not_retried_is_a_warning(harness: Harness) -> None:
    failed_training(harness, timedelta(days=2))
    assert problems(harness.client) == []
    job_id = failed_training(harness, timedelta(hours=1))
    [found] = problems(harness.client)
    assert (found["kind"], found["scope"], found["href"]) == ("training_failed", "job", f"/training/{job_id}")
    assert found["text"] == "Training Ticket Triage v2 failed" and found["models"] == ["triage"]
    with harness.sessions() as session:
        session.add(Job(kind=JobKind.TRAIN, status=JobStatus.QUEUED, model_slug="triage"))
        session.commit()
    assert problems(harness.client) == []


def test_live_models_come_first_then_disk_versions_and_offline_machines(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    join(harness, host="gpu-02")
    last_seen(harness, "gpu-02", timedelta(minutes=10))
    join(harness, versions={"torch": "2.0.0"})
    deploy(harness)
    failed_training(harness, timedelta(hours=1))
    monkeypatch.setattr(system, "disk_space", roomy(GIB))
    assert kinds(problems(harness.client)) == [
        "model_down",
        "disk_low",
        "version_mismatch",
        "training_failed",
        "machine_offline",
    ]


def scrape(harness: Harness) -> str:
    reply = harness.client.get("/metrics", headers={"Authorization": f"Bearer {TOKEN}"})
    assert reply.status_code == 200, reply.text
    return reply.text


def test_prometheus_counts_the_problems_health_shows_by_kind(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_METRICS_TOKEN", TOKEN)
    scraped(harness, load_metrics_access())
    text = scrape(harness)
    assert "# TYPE minibrain_problems gauge" in text
    for kind in ("audit_chain_broken", "model_down", "disk_low", "machine_offline"):
        assert f'minibrain_problems{{minibrain_problem_kind="{kind}"}} 0' in text
    join(harness, host="gpu-02")
    last_seen(harness, "gpu-02", timedelta(minutes=10))
    join(harness)
    deploy(harness)
    monkeypatch.setattr(system, "disk_space", roomy(GIB))
    text = scrape(harness)
    for kind in ("model_down", "disk_low", "machine_offline"):
        assert f'minibrain_problems{{minibrain_problem_kind="{kind}"}} 1' in text
    announce(harness, state="loading")
    assert 'minibrain_problems{minibrain_problem_kind="model_down"} 0' in scrape(harness)


def test_scopes_narrow_to_infrastructure_or_one_model(harness: Harness) -> None:
    join(harness, host="gpu-02")
    last_seen(harness, "gpu-02", timedelta(minutes=10))
    deploy(harness)
    failed_training(harness, timedelta(hours=1))
    assert kinds(problems(harness.client, scope="infrastructure")) == ["model_down", "machine_offline"]
    assert kinds(problems(harness.client, scope="model")) == ["model_down", "training_failed"]
    assert kinds(problems(harness.client, model="triage")) == ["model_down", "training_failed"]
    assert problems(harness.client, model="other") == []


def test_machines_say_how_they_joined(harness: Harness) -> None:
    join(harness)
    rack = by_name(harness)
    assert rack["local"]["nodes"][0]["joined"] == "coordinator" and rack["rack"]["nodes"][0]["joined"] == "token"
    with harness.sessions() as session:
        session.add(
            JoinRequest(
                code="ABC234",
                digest="d",
                host=RACK.host,
                state="approved",
                pool="rack",
                expires_at=now() + timedelta(hours=1),
            )
        )
        session.commit()
    assert by_name(harness)["rack"]["nodes"][0]["joined"] == "approval"


def checks(client: Any) -> dict[str, Any]:
    response = client.get(f"{PROBLEMS}/checks")
    assert response.status_code == 200, response.text
    return response.json()


def test_health_says_what_each_check_found_even_when_nothing_is_wrong(harness: Harness) -> None:
    found = checks(harness.client)
    lines = {area["area"]: area["text"] for area in found["areas"]}
    areas = ["serving", "machines", "memory", "storage", "training", "audit"]
    assert [area["area"] for area in found["areas"]] == areas
    assert lines["serving"] == "No live models"
    assert lines["machines"].startswith("1 machine online, minibrain ")
    assert lines["memory"] == "Not measured on this machine yet"
    assert lines["storage"] == "50% used · 500 GB free · minibrain 0.0 GB"
    assert all(area["others"] is None for area in found["areas"])
    assert lines["training"] == "No runs in the last 24 h"
    assert lines["audit"] == "Chain intact"
    assert found["problems"] == [] and found["checked_at"]
    join(harness)
    deploy(harness)
    announce(harness, state="loading")
    again = {area["area"]: area["text"] for area in checks(harness.client)["areas"]}
    assert again["serving"] == "1 live model, 1 replica starting"
    assert again["machines"].startswith("2 machines online, ")
    announce(harness, state="ready")
    assert checks(harness.client)["areas"][0]["text"] == "1 live model, 1 replica running"


def test_viewers_see_every_check_but_the_audit_log(harness: Harness) -> None:
    found = checks(harness.person(Role.VIEWER))
    assert [area["area"] for area in found["areas"]] == ["serving", "machines", "memory", "storage", "training"]
    assert harness.person(None).get(f"{PROBLEMS}/checks").status_code == 403


def test_memory_and_disks_name_this_machine_then_the_fullest_other(harness: Harness) -> None:
    coordinator = harness.app.state.machine_metrics
    coordinator.record(coordinator_node_id(), MachineSample(ram_used_bytes=24 * GIB, ram_total_bytes=32 * GIB))
    gpu = {"index": 0, "memory_used_bytes": 72 * GIB, "memory_total_bytes": 80 * GIB}
    body = {"id": "w-gpu-01", "host": RACK.host, "kinds": ["train"], "pool": "rack", "hardware": RACK.as_dict()}
    assert harness.internal("/register", body | {"metrics": {"gpus": [gpu]}}).status_code == 200
    report_disk(harness, 100 * GIB)
    found = {area["area"]: area for area in checks(harness.client)["areas"]}
    assert found["memory"]["text"] == "75% used · no models loaded"
    assert found["memory"]["tone"] == "success"
    assert found["memory"]["href"] == f"/infrastructure/machines?machine={quote(coordinator_node_id(), safe='')}"
    assert found["memory"]["others"] == "1 other machine, fullest gpu-01 at 90%"
    assert found["storage"]["others"] == "1 other machine, fullest gpu-01 at 90%"
    assert found["storage"]["text"].startswith("50% used · 500 GB free · minibrain ")
    full_sample = MachineSample(ram_used_bytes=31 * GIB, ram_total_bytes=32 * GIB)
    assert coordinator.record(coordinator_node_id(), full_sample, now() + timedelta(minutes=1))
    full = {area["area"]: area for area in checks(harness.client)["areas"]}["memory"]
    assert full["tone"] == "destructive" and full["text"].startswith("97% used")
    viewer = {area["area"]: area for area in checks(harness.person(Role.VIEWER))["areas"]}
    assert viewer["memory"]["href"] is None and viewer["storage"]["href"] is None
