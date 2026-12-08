import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from minibrain import worker as worker_module
from minibrain.models.hardware import LOCAL_POOL
from minibrain.models.placement import NO_LOCAL_WORKER, engine_hosts
from minibrain.settings import LOCAL_SERVING_ENV, load_settings
from minibrain.worker import CoordinatorClient, Worker, WorkerConfig
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import BASE, deploy, join
from tests.test_flow import SLUG, create_model


def test_a_worker_that_runs_jobs_only_is_never_given_engines(harness: Harness) -> None:
    serving = join(harness, "rack", replace(RACK, host="gpu-02"))
    jobs_only = join(harness, "rack") | {"serves": False}
    assert harness.internal("/register", jobs_only).status_code == 200
    create_model(harness)
    assert deploy(harness, "rack").status_code == 200
    assert harness.internal("/check-in", {"worker": jobs_only}).json()["engines"] is None
    hosted = harness.internal("/check-in", {"worker": serving}).json()
    assert [item["model"] for item in hosted["engines"]] == [BASE] and hosted["job"] is None
    with harness.sessions() as session:
        assert set(engine_hosts(session, "rack")) == {"gpu-02"}


class Recorded(CoordinatorClient):
    def __init__(self, config: WorkerConfig, claim: dict[str, Any]) -> None:
        super().__init__(config, http=None)
        self.claim: dict[str, Any] | None = claim
        self.asked: list[bool] = []

    def register(self) -> str | None:
        return None

    def check_in(
        self, running: list[str], job: bool, wait: float, waiting: dict[str, str] | None = None
    ) -> dict[str, Any]:
        self.asked.append(job)
        found = self.claim if job else None
        if job:
            self.claim = None
        return {"engines": [], "engine_token": "t", "job": found}


class Applied:
    def __init__(self) -> None:
        self.replies: list[dict[str, Any]] = []

    def running_keys(self) -> list[str]:
        return []

    def waiting(self) -> dict[str, str]:
        return {}

    def apply(self, found: dict[str, Any]) -> None:
        self.replies.append(found)


def test_a_worker_keeps_checking_in_while_its_job_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker_module, "CHECK_IN_SECONDS", 0.05)
    config = WorkerConfig(api_url="http://coordinator", token="t", home=tmp_path)
    client = Recorded(config, {"job_id": 7, "kind": "train"})
    engines = Applied()
    found = Worker(config, client=client, engines=engines)
    running, release = threading.Event(), threading.Event()

    def run(claim: dict[str, Any]) -> None:
        running.set()
        release.wait(10)

    monkeypatch.setattr(found, "run", run)
    monkeypatch.setattr(found, "prune_copies", lambda: None)
    monkeypatch.setattr(found, "prune_leftovers", lambda: None)
    stop = threading.Event()
    loop = threading.Thread(target=found.keep_trying, args=(stop,), daemon=True)
    loop.start()
    assert running.wait(5)
    deadline = time.monotonic() + 5
    while client.asked.count(False) < 3 and time.monotonic() < deadline:
        time.sleep(0.02)
    release.set()
    while client.asked[-1] is False and time.monotonic() < deadline:
        time.sleep(0.02)
    stop.set()
    loop.join(timeout=5)
    assert client.asked[0] is True and client.asked.count(False) >= 3 and client.asked[-1] is True
    assert len(engines.replies) == len(client.asked)


def test_a_coordinator_without_a_worker_beside_it_places_nothing_on_its_own_machine(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    join(harness, "rack")
    create_model(harness)
    monkeypatch.setattr(harness.app.state, "settings", replace(harness.settings, local_serving=False))
    placement = harness.client.get(f"/api/models/{SLUG}/placement").json()
    local = next(option for option in placement["pools"] if option["name"] == LOCAL_POOL)
    assert local["refused"] == NO_LOCAL_WORKER and placement["automatic"] == "rack"
    refused = deploy(harness, LOCAL_POOL)
    assert refused.status_code == 422 and "No worker runs on the coordinator's machine" in refused.text
    assert deploy(harness).status_code == 200
    assert harness.client.get(f"/api/models/{SLUG}/placement").json()["pool"] == "rack"


def test_only_a_standalone_coordinator_turns_local_serving_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(LOCAL_SERVING_ENV, raising=False)
    assert load_settings().local_serving is True
    monkeypatch.setenv(LOCAL_SERVING_ENV, "0")
    assert load_settings().local_serving is False
