from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from minibrain.api import internal
from minibrain.api.problems import shared as shared_problems
from minibrain.auth.roles import Role
from minibrain.models import hardware
from minibrain.models.hardware import GIB, Gpu, NodeReport
from minibrain.registry.compute import Pool, PoolNode
from minibrain.registry.models import Node, Worker, now
from tests.conftest import Harness
from tests.test_compute import RACK, by_name
from tests.test_notifications import inbox, sync
from tests.test_problems import problems
from tests.test_worker_start import MAC

ON_THE_MAC = "Pool local-2 shares studio with pool local, which can overcommit it; run one worker per machine"
SPLIT = ", or give each worker its own GPUs with --gpus device=<ids>"


def register(harness: Harness, pool: str, report: NodeReport, worker: str | None = None) -> Any:
    body = {"id": worker or f"w-{pool}", "host": report.host, "kinds": ["train"], "pool": pool}
    response = harness.internal("/register", body | {"hardware": report.as_dict()})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def mac_coordinator(harness: Harness) -> NodeReport:
    harness.app.state.node = MAC
    return MAC


def shared(harness: Harness) -> list[dict[str, Any]]:
    return [problem for problem in problems(harness.client) if problem["kind"] == "shared_machine"]


def test_a_second_pool_on_coordinators_mac_is_a_warning_that_says_how_to_fix_it(
    harness: Harness, mac_coordinator: NodeReport
) -> None:
    assert register(harness, "local", MAC) == {"warning": None}
    assert register(harness, "local-2", MAC) == {"warning": ON_THE_MAC}
    found = {problem["pool"]: problem for problem in shared(harness)}
    assert set(found) == {"local", "local-2"}
    second = found["local-2"]
    assert (second["id"], second["severity"], second["scope"], second["machine"]) == (
        "shared_machine:local-2/studio",
        "warning",
        "machine",
        "local-2/studio",
    )
    assert second["text"] == ON_THE_MAC and second["subject"] == "studio in pool local-2"
    assert found["local"]["text"].startswith("Pool local shares studio with pool local-2, ")
    assert second["href"] == "/infrastructure/machines?machine=local-2%2Fstudio"


def test_one_pool_per_machine_shares_nothing(harness: Harness, mac_coordinator: NodeReport) -> None:
    assert register(harness, "rack", RACK) == {"warning": None}
    assert register(harness, "rack-2", replace(RACK, host="gpu-02")) == {"warning": None}
    assert shared(harness) == []


def test_workers_on_their_own_gpus_share_nothing_but_overlapping_ones_do(harness: Harness) -> None:
    register(harness, "train", replace(RACK, gpus=RACK.gpus[:2], visible_devices=["0", "1"]))
    assert register(harness, "serve", replace(RACK, gpus=RACK.gpus[2:], visible_devices=["2", "3"]))["warning"] is None
    assert shared(harness) == []
    warning = register(harness, "serve", replace(RACK, gpus=RACK.gpus[1:], visible_devices=["1", "2", "3"]))["warning"]
    assert warning == (
        f"Pool serve shares gpu-01 with pool train, which can overcommit it; run one worker per machine{SPLIT}"
    )
    assert {problem["pool"] for problem in shared(harness)} == {"train", "serve"}


def test_three_pools_on_one_cpu_machine_name_each_other() -> None:
    cpu = replace(MAC, accelerator="cpu", gpus=[])
    nodes = {name: PoolNode(f"{name}/studio", "studio", ["worker"], cpu, now(), True) for name in "abc"}
    found = [Pool(name, name, [node], []) for name, node in nodes.items()]
    [first, *_] = shared_problems(found)
    assert first.text == "Pool a shares studio with pools b and c, which can overcommit it; run one worker per machine"


def stale(harness: Harness, pool: str) -> None:
    with harness.sessions() as session:
        session.execute(update(Node).where(Node.pool == pool).values(seen_at=now() - timedelta(minutes=10)))
        session.commit()


def test_a_coordinator_whose_own_worker_went_offline_shares_its_machine_with_nobody(
    harness: Harness, mac_coordinator: NodeReport
) -> None:
    register(harness, "local", MAC)
    stale(harness, "local")
    assert register(harness, "f", MAC) == {"warning": None}
    assert shared(harness) == []


def test_two_live_workers_on_one_machine_still_warn_even_beside_an_offline_one(harness: Harness) -> None:
    register(harness, "old", RACK)
    stale(harness, "old")
    register(harness, "train", RACK)
    assert register(harness, "serve", RACK)["warning"] == (
        f"Pool serve shares gpu-01 with pool train, which can overcommit it; run one worker per machine{SPLIT}"
    )
    assert {problem["pool"] for problem in shared(harness)} == {"train", "serve"}


def test_a_shared_machine_reaches_admins_as_a_notification(harness: Harness, mac_coordinator: NodeReport) -> None:
    register(harness, "local", MAC)
    register(harness, "local-2", MAC)
    sync(harness)
    found = {item["text"]: item for item in inbox(harness.client)["items"] if item["kind"] == "shared_machine"}
    assert found[ON_THE_MAC]["action"] == "Open machine" and found[ON_THE_MAC]["needs_action"]
    assert found[ON_THE_MAC]["href"] == "/infrastructure/machines?machine=local-2%2Fstudio"
    viewer = harness.person(Role.VIEWER, "vic@example.com")
    assert [item for item in inbox(viewer)["items"] if item["kind"] == "shared_machine"] == []


def test_the_machine_list_shows_the_gpus_a_worker_may_use(harness: Harness) -> None:
    register(harness, "rack", replace(RACK, gpus=RACK.gpus[2:], visible_devices=["2", "3"]))
    [node] = by_name(harness)["rack"]["nodes"]
    assert node["visible_devices"] == ["2", "3"] and len(node["gpus"]) == 2


def detected(monkeypatch: pytest.MonkeyPatch, kind: str) -> NodeReport:
    gpus = [Gpu("NVIDIA H100 80GB HBM3", 80 * GIB)] * 2
    monkeypatch.setattr(hardware, "gpu_report", lambda: (kind, "2 x NVIDIA H100", gpus, 160 * GIB))
    monkeypatch.setattr(hardware, "runtime_versions", lambda kind: {})
    return hardware.report()


def test_the_hardware_report_names_the_visible_cuda_devices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(hardware.VISIBLE_DEVICES, raising=False)
    assert detected(monkeypatch, "cuda").visible_devices == []
    monkeypatch.setenv(hardware.VISIBLE_DEVICES, "2, 3")
    assert detected(monkeypatch, "cuda").visible_devices == ["2", "3"]
    assert detected(monkeypatch, "cuda").as_dict()["visible_devices"] == ["2", "3"]
    assert detected(monkeypatch, "mps").visible_devices == []


def test_two_workers_with_one_name_joining_one_pool_at_once_refuse_the_second(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = internal.record_node

    def racing(session: Session, pool: str, host: str, *args: Any) -> Node:
        node = original(session, pool, host, *args)
        with harness.sessions() as other:
            other.add(Node(id=node.id, pool=pool, host=host, roles=["worker"], hardware={}, state="active"))
            other.commit()
        return node

    monkeypatch.setattr(internal, "record_node", racing)
    body = {"id": "w-second", "host": "studio", "kinds": ["train"], "pool": "local", "hardware": MAC.as_dict()}
    response = harness.internal("/register", body)
    assert response.status_code == 403
    assert response.json()["detail"] == (
        "another worker named studio joined pool local at the same moment; run one worker per machine, "
        "and give machines in one pool different names"
    )
    with harness.sessions() as session:
        assert session.scalar(select(func.count()).select_from(Node).where(Node.id == "local/studio")) == 1
        assert session.get(Worker, "w-second") is None
