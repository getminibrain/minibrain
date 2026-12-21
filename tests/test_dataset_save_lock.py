import sqlite3
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select

from minibrain.artifacts import ArtifactStore
from minibrain.data import dataset_versions
from minibrain.registry.models import DatasetVersion
from tests.conftest import Harness, blank_dataset, tickets_csv
from tests.test_flow import SLUG

HEAVY = ("copy_rows", "run_checks", "merge_rows", "apply_steps")
HEARTBEAT_WAIT = 0.2
SLOW_CHECKS = 1.0


def sqlite_only(harness: Harness) -> None:
    if not harness.settings.database_url.startswith("sqlite"):
        pytest.skip("the write lock is SQLite's")


def lock_is_free(harness: Harness, wait: float = 0.0) -> bool:
    probe = sqlite3.connect(harness.settings.database_url.removeprefix("sqlite:///"), timeout=wait)
    probe.isolation_level = None
    try:
        probe.execute("BEGIN IMMEDIATE")
        probe.execute("ROLLBACK")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        probe.close()


@pytest.fixture
def probes(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, bool]]:
    sqlite_only(harness)
    seen: list[tuple[str, bool]] = []

    def watched(name: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            seen.append((name, lock_is_free(harness)))
            return function(*args, **kwargs)

        return call

    for name in HEAVY:
        monkeypatch.setattr(dataset_versions, name, watched(name, getattr(dataset_versions, name)))
    monkeypatch.setattr(ArtifactStore, "put_file", watched("put_file", ArtifactStore.put_file))
    return seen


def upload(harness: Harness, rows: int = 200) -> int:
    response = harness.client.post("/api/sources", files={"file": ("tickets.csv", tickets_csv(rows), "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def held(seen: list[tuple[str, bool]]) -> list[str]:
    return [name for name, free in seen if not free]


def test_saving_a_dataset_version_never_holds_the_write_lock_while_it_reads_checks_or_stores_rows(
    harness: Harness, probes: list[tuple[str, bool]]
) -> None:
    source = upload(harness)
    probes.clear()
    created = harness.client.post(
        "/api/datasets",
        json={"name": "Tickets", "source_id": source, "steps": [{"step": "strip_html"}]},
    )
    assert created.status_code == 201, created.text
    assert {"copy_rows", "run_checks", "put_file", "apply_steps"} <= {name for name, _ in probes}
    assert held(probes) == []
    probes.clear()
    sql = "SELECT text AS input, category AS label FROM tickets WHERE category <> 'bug'"
    assert harness.client.put("/api/datasets/tickets/mapping", json={"sql": sql}).status_code == 200
    assert harness.client.post("/api/datasets/tickets/versions", json={"sample": {"rows": 50}}).status_code == 201
    assert {"copy_rows", "run_checks", "put_file"} <= {name for name, _ in probes}
    assert held(probes) == []


def test_a_model_created_on_a_dataset_without_a_version_saves_it_before_writing_anything(
    harness: Harness, probes: list[tuple[str, bool]]
) -> None:
    source = upload(harness)
    assert harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": source}).status_code == 201
    with harness.sessions() as session:
        for version in session.scalars(select(DatasetVersion)):
            version.dataset = None
        session.commit()
    probes.clear()
    body = {"name": "Support Triage", "preset": "classify", "labels": ["billing", "bug"], "dataset": "tickets"}
    made = harness.client.post("/api/models", json=body)
    assert made.status_code == 201, made.text
    assert "run_checks" in {name for name, _ in probes}
    assert held(probes) == []


def test_a_training_copy_with_feedback_is_built_without_the_write_lock(
    harness: Harness, probes: list[tuple[str, bool]]
) -> None:
    source = upload(harness)
    harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": source})
    harness.client.post(
        "/api/models",
        json={
            "dataset": blank_dataset(harness.client),
            "preset": "classify",
            "labels": ["billing", "bug"],
            "name": "Support Triage",
        },
    )
    harness.client.put(f"/api/models/{SLUG}/dataset", json={"dataset": "tickets"})
    played = harness.client.post(
        f"/api/models/{SLUG}/feedback",
        json={"rating": "down", "input": "ticket 0 about billing", "output": "billing", "correction": "bug"},
    ).json()
    assert harness.client.post(f"/api/feedback/{played['id']}/review", json={"decision": "accept"}).status_code == 200
    probes.clear()
    version = harness.client.post(
        f"/api/models/{SLUG}/versions", json={"kind": "prompt", "instructions": "Pick one label."}
    )
    assert version.status_code == 201, version.text
    assert {"merge_rows", "run_checks", "put_file"} <= {name for name, _ in probes}
    assert held(probes) == []


def test_check_ins_keep_writing_while_a_slow_save_runs(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    sqlite_only(harness)
    checks = dataset_versions.run_checks

    def slow(*args: Any, **kwargs: Any) -> Any:
        time.sleep(SLOW_CHECKS)
        return checks(*args, **kwargs)

    monkeypatch.setattr(dataset_versions, "run_checks", slow)
    source = upload(harness, 2_000)
    beats: list[bool] = []
    saving = threading.Event()

    def heartbeat() -> None:
        while saving.is_set():
            beats.append(lock_is_free(harness, HEARTBEAT_WAIT))
            time.sleep(0.02)

    saving.set()
    beating = threading.Thread(target=heartbeat)
    beating.start()
    started = time.monotonic()
    try:
        created = harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": source})
    finally:
        saving.clear()
        beating.join()
    assert created.status_code == 201, created.text
    assert time.monotonic() - started >= SLOW_CHECKS
    assert len(beats) >= 10 and all(beats)
