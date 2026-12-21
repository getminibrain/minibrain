from typing import Any

from sqlalchemy import select

from minibrain.registry.files import store_for
from minibrain.registry.models import AuditEvent, DatasetVersion
from tests.conftest import Harness, tickets_csv


def saved(harness: Harness, rows: int = 200, **extra: Any) -> dict[str, Any]:
    source = harness.client.post("/api/sources", files={"file": ("tickets.csv", tickets_csv(rows), "text/csv")})
    assert source.status_code == 201, source.text
    created = harness.client.post("/api/datasets", json={"name": "Tickets", "source_id": source.json()["id"]} | extra)
    assert created.status_code == 201, created.text
    return harness.client.get("/api/datasets/tickets/versions").json()[0]


def damaged(harness: Harness, version: dict[str, Any]) -> None:
    with store_for(harness.settings).path(version["hash"]).open("ab") as handle:
        handle.write(b"x")


def rows_of(harness: Harness, version: dict[str, Any]) -> Any:
    return harness.client.get(f"/api/dataset-versions/{version['id']}/rows", params={"rows": 500})


def test_a_tampered_dataset_version_answers_409_naming_the_file_and_its_repair(harness: Harness) -> None:
    version = saved(harness)
    assert rows_of(harness, version).status_code == 200
    damaged(harness, version)
    for path in ("rows", "transcripts", "stats"):
        refused = harness.client.get(f"/api/dataset-versions/{version['id']}/{path}")
        assert refused.status_code == 409, (path, refused.text)
        body = refused.json()
        assert body["artifact"] == version["hash"]
        assert body["repair"] == f"/api/dataset-versions/{version['id']}/repair"
        assert body["detail"].startswith("The rows of Tickets v1 failed its integrity check")
        assert version["hash"][:12] in body["detail"] and "Repair it under Integrity" in body["detail"]


def test_repair_saves_a_damaged_version_again_from_its_sources_and_steps(harness: Harness) -> None:
    version = saved(harness, sample={"rows": 120, "seed": 3}, steps=[{"step": "strip_html"}])
    before = rows_of(harness, version).json()["rows"]
    verify = f"/api/dataset-versions/{version['id']}/verify"
    assert harness.client.post(verify).json() == {
        "artifact": version["hash"],
        "intact": True,
        "detail": "The file matches its SHA-256.",
        "repaired": False,
        "repairable": False,
    }
    damaged(harness, version)
    found = harness.client.post(verify).json()
    assert (found["intact"], found["repairable"]) == (False, True)
    assert found["detail"] == (
        "Tickets v1: its file no longer matches its SHA-256: it was changed, cut or replaced in storage. Repair saves "
        "it again from its sources."
    )
    repaired = harness.client.post(f"/api/dataset-versions/{version['id']}/repair")
    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["repaired"] is True and repaired.json()["intact"] is True
    assert rows_of(harness, version).json()["rows"] == before
    assert harness.client.post(verify).json()["intact"] is True
    with harness.sessions() as session:
        event = session.scalars(select(AuditEvent).where(AuditEvent.action == "dataset.repair")).one()
        assert event.detail is not None and event.target == "dataset:tickets"
        assert (event.detail["version"], event.detail["artifact"], event.detail["name"]) == (
            1,
            version["hash"],
            "Tickets",
        )


def test_a_missing_file_is_repaired_and_an_intact_one_is_left_alone(harness: Harness) -> None:
    version = saved(harness)
    store = store_for(harness.settings)
    original = store.path(version["hash"]).stat().st_mtime_ns
    kept = harness.client.post(f"/api/dataset-versions/{version['id']}/repair").json()
    assert (kept["intact"], kept["repaired"]) == (True, False)
    assert store.path(version["hash"]).stat().st_mtime_ns == original
    store.delete(version["hash"])
    assert rows_of(harness, version).status_code == 409
    assert harness.client.post(f"/api/dataset-versions/{version['id']}/repair").json()["repaired"] is True
    assert rows_of(harness, version).json()["total"] == 200


def test_a_version_whose_sources_changed_or_went_cannot_be_repaired_and_says_why(harness: Harness) -> None:
    version = saved(harness)
    damaged(harness, version)
    with harness.sessions() as session:
        found = session.get(DatasetVersion, version["id"])
        assert found is not None
        found.fingerprints = {"tickets": "an older upload"}
        session.commit()
    refused = harness.client.post(f"/api/dataset-versions/{version['id']}/repair")
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "Tickets v1 cannot be repaired: its source tickets changed since it was saved, so its rows cannot be read as "
        "they were."
    )
    assert (
        "It cannot be repaired: its source tickets changed"
        in harness.client.post(f"/api/dataset-versions/{version['id']}/verify").json()["detail"]
    )
    with harness.sessions() as session:
        found = session.get(DatasetVersion, version["id"])
        assert found is not None
        found.fingerprints = {"old_tickets": "an older upload"}
        session.commit()
    gone = harness.client.post(f"/api/dataset-versions/{version['id']}/repair").json()["detail"]
    assert gone == "Tickets v1 cannot be repaired: the source old_tickets it was read from is gone."
    assert rows_of(harness, version).status_code == 409


def test_saving_the_same_rows_again_replaces_a_damaged_file(harness: Harness) -> None:
    version = saved(harness)
    damaged(harness, version)
    again = harness.client.post("/api/datasets/tickets/versions")
    assert again.status_code == 201, again.text
    assert again.json()["hash"] == version["hash"]
    assert rows_of(harness, version).json()["total"] == 200
