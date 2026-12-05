from pathlib import Path
from typing import Any

import pytest

from minibrain import cli
from minibrain.jobs.queue import enqueue
from minibrain.registry.models import JobKind
from minibrain.worker import COORDINATOR_KINDS, GPU_KINDS, WorkerConfig
from tests.conftest import Harness


def queued(harness: Harness, kind: str) -> int:
    with harness.sessions() as session:
        job = enqueue(session, kind, {})
        session.commit()
        return job.id


def test_only_the_coordinator_claims_the_jobs_that_need_the_internet_or_credentials(harness: Harness) -> None:
    job_id = queued(harness, JobKind.CATALOG_SYNC)
    worker = {"id": "gpu-box", "host": "gpu-box", "kinds": [JobKind.CATALOG_SYNC, JobKind.TRAIN], "gpus": 1}
    assert harness.internal("/check-in", {"worker": worker, "job": True}).json()["job"] is None
    claim = harness.app.state.jobs.client.claim(0)
    assert claim is not None
    assert (claim["job_id"], claim["kind"]) == (job_id, JobKind.CATALOG_SYNC)


def test_workers_take_gpu_jobs_and_the_coordinator_takes_the_rest(tmp_path: Path) -> None:
    config = WorkerConfig(api_url="http://coordinator", token="t", home=tmp_path)
    assert config.kinds == [str(kind) for kind in GPU_KINDS]
    assert not set(GPU_KINDS) & set(COORDINATOR_KINDS)
    assert set(GPU_KINDS) | set(COORDINATOR_KINDS) | {JobKind.INDEX_SYNC} == set(JobKind)


def test_the_coordinator_command_runs_the_coordinator_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[Any, ...]] = []
    monkeypatch.setattr(cli, "serve", lambda *args: calls.append(("serve", *args)))
    monkeypatch.setattr(cli, "coordinator", lambda *args: calls.append(("coordinator", *args)))
    monkeypatch.setattr("sys.argv", ["minibrain", "coordinator", "--port", "9000"])
    cli.main()
    monkeypatch.setattr("sys.argv", ["minibrain", "serve"])
    cli.main()
    assert calls == [("coordinator", "127.0.0.1", 9000, None), ("serve", "127.0.0.1", 8000, True)]
