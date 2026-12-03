from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.app import create_app
from minibrain.data.demo_data import DEMO_DATA_ENV, SEEDING_KEY
from minibrain.registry import settings_store
from minibrain.registry.models import AuditEvent, Setting
from minibrain.settings import Settings
from tests.conftest import FakeBackend, seed_database, sign_in, tickets_csv

SEEDED = [
    "Demo Banking77",
    "Demo CLINC150",
    "Demo invoice fields",
    "Demo reply drafts",
    "Demo shop questions",
    "Demo travel intents",
]
TRAVEL = "demo-travel-intents"
DOCUMENTS = "demo_hr_policies.jsonl"


@contextmanager
def started(settings: Settings) -> Iterator[tuple[FastAPI, TestClient]]:
    app = create_app(settings=settings, backend=FakeBackend(), background=False, config_max_age=0)
    with TestClient(app) as client:
        yield app, sign_in(app, client)


@pytest.fixture
def fresh(settings: Settings, migrated_database: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv(DEMO_DATA_ENV, "1")
    settings.home.mkdir(parents=True)
    seed_database(settings, migrated_database)
    return settings


def names(client: TestClient, path: str) -> list[str]:
    return sorted(item["name"] for item in client.get(path).json())


def actions(app: FastAPI, action: str) -> list[dict[str, Any]]:
    with app.state.sessions() as session:
        return [event.detail for event in session.scalars(select(AuditEvent).where(AuditEvent.action == action))]


def seeding_state(app: FastAPI) -> str:
    with app.state.sessions() as session:
        return settings_store.read(session, SEEDING_KEY)["state"]


def settle(app: FastAPI) -> None:
    for _ in range(10):
        if not app.state.teardowns.run_once():
            return


def test_a_fresh_install_adds_the_demo_data_once_in_a_demo_folder(
    fresh: Settings, monkeypatch: pytest.MonkeyPatch, no_network: None
) -> None:
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    with started(fresh) as (app, client):
        folders = client.get("/api/dataset-folders").json()
        datasets = client.get("/api/datasets").json()
        sources = client.get("/api/sources").json()
        assert seeding_state(app) == "seeded"
        [seeded] = actions(app, "demo_data.seed")
        assert (sorted(seeded["datasets"]), seeded["documents"]) == (SEEDED, [DOCUMENTS])
    assert [(folder["name"], folder["demo"]) for folder in folders] == [("Demo", True)]
    assert sorted(dataset["name"] for dataset in datasets) == SEEDED
    for dataset in datasets:
        assert (dataset["demo"], dataset["folder_id"]) == (True, folders[0]["id"])
        assert dataset["tags"] == ["minibrain:demo"]
        assert dataset["dataset_version"]["number"] == 1
    assert len(sources) == len(SEEDED) + 1
    assert all(source["demo"] and source["kind"] == "upload" for source in sources)
    documents = next(source for source in sources if source["name"] == DOCUMENTS)
    assert (documents["rows"], documents["datasets"]) == (5, [])
    with started(fresh) as (app, client):
        assert names(client, "/api/datasets") == SEEDED
        assert len(client.get("/api/sources").json()) == len(SEEDED) + 1
        assert len(actions(app, "demo_data.seed")) == 1


def test_removed_demo_data_never_comes_back(fresh: Settings) -> None:
    with started(fresh) as (app, client):
        removed = client.delete("/api/demo-data")
        assert removed.status_code == 200, removed.text
        body = removed.json()
        assert body["kept"] == []
        assert sorted(item["name"] for item in body["removed"] if item["kind"] == "dataset") == SEEDED
        assert len([item for item in body["removed"] if item["kind"] == "source"]) == len(SEEDED) + 1
        assert client.get("/api/datasets").json() == []
        assert client.get("/api/sources").json() == []
        assert client.get("/api/dataset-folders").json() == []
        assert len(actions(app, "demo_data.remove")) == 1
    with started(fresh) as (app, client):
        assert client.get("/api/datasets").json() == []
        assert client.get("/api/sources").json() == []
        assert seeding_state(app) == "seeded"


def test_removal_keeps_what_a_model_uses_and_names_the_model(fresh: Settings) -> None:
    with started(fresh) as (app, client):
        model = {"name": "Travel desk", "preset": "classify", "dataset": TRAVEL}
        assert client.post("/api/models", json=model).status_code == 201
        banking = next(item for item in client.get("/api/sources").json() if item["name"] == "demo_banking77.csv")
        own = client.post("/api/datasets", json={"name": "My banking", "source_id": banking["id"]})
        assert own.status_code == 201, own.text
        preview = client.get("/api/demo-data/removal").json()
        assert [(item["kind"], item["name"], item["models"]) for item in preview["kept"]] == [
            ("dataset", "Demo travel intents", ["Travel desk"]),
            ("source", "demo_banking77.csv", []),
            ("source", "demo_travel_intents.jsonl", ["Travel desk"]),
        ]
        assert preview["kept"][0]["reason"] == "Travel desk uses it; it stays until that model is deleted"
        assert preview["kept"][1]["reason"] == "demo_banking77.csv is used by My banking"
        done = client.delete("/api/demo-data").json()
        assert done["kept"] == preview["kept"]
        assert done["removed"] == preview["removed"]
        assert names(client, "/api/datasets") == ["Demo travel intents", "My banking"]
        assert names(client, "/api/sources") == ["demo_banking77.csv", "demo_travel_intents.jsonl"]
        assert [folder["name"] for folder in client.get("/api/dataset-folders").json()] == ["Demo"]
        kept = actions(app, "demo_data.remove")[0]["kept"]
        assert "dataset Demo travel intents: Travel desk uses it; it stays until that model is deleted" in kept
        assert client.delete("/api/models/travel-desk", params={"cancel_jobs": True}).status_code in (200, 202, 204)
        settle(app)
        again = client.delete("/api/demo-data").json()
        assert [item["name"] for item in again["removed"]] == ["Demo travel intents", "demo_travel_intents.jsonl"]
        assert [item["name"] for item in again["kept"]] == ["demo_banking77.csv"]
        assert names(client, "/api/datasets") == ["My banking"]
        assert client.get("/api/dataset-folders").json() == []


def test_the_demo_badge_follows_the_dataset_to_its_model(fresh: Settings) -> None:
    with started(fresh) as (_app, client):
        created = client.post("/api/models", json={"name": "Travel desk", "preset": "classify", "dataset": TRAVEL})
        assert created.status_code == 201, created.text
        assert (created.json()["dataset_name"], created.json()["dataset_demo"]) == ("Demo travel intents", True)
        row = next(item for item in client.get("/api/models").json() if item["key"] == "travel-desk")
        assert (row["dataset"]["name"], row["dataset"]["demo"]) == ("Demo travel intents", True)
        source = client.post("/api/sources", files={"file": ("tickets.csv", tickets_csv(), "text/csv")}).json()
        own = client.post("/api/datasets", json={"name": "Tickets", "source_id": source["id"]}).json()
        assert (source["demo"], own["demo"]) == (False, False)


def test_demo_data_env_var_turns_seeding_off_for_good(fresh: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(DEMO_DATA_ENV, "0")
    with started(fresh) as (app, client):
        assert client.get("/api/datasets").json() == []
        assert client.get("/api/sources").json() == []
        assert client.get("/api/dataset-folders").json() == []
        assert seeding_state(app) == "off"
    monkeypatch.setenv(DEMO_DATA_ENV, "1")
    with started(fresh) as (_app, client):
        assert client.get("/api/datasets").json() == []


def test_an_install_that_already_has_data_is_not_seeded(fresh: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(DEMO_DATA_ENV, "0")
    with started(fresh) as (app, client):
        client.post("/api/sources", files={"file": ("tickets.csv", tickets_csv(), "text/csv")}).raise_for_status()
        with app.state.sessions() as session:
            session.delete(session.get_one(Setting, SEEDING_KEY))
            session.commit()
    monkeypatch.setenv(DEMO_DATA_ENV, "1")
    with started(fresh) as (app, client):
        assert names(client, "/api/sources") == ["tickets.csv"]
        assert seeding_state(app) == "existing data"


def test_seeding_follows_the_row_limit_in_minibrain_yaml(
    fresh: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = tmp_path / "minibrain.yaml"
    config.write_text(yaml.safe_dump({"data": {"row_limit": 20_000}}))
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(config))
    with started(fresh) as (app, client):
        assert names(client, "/api/datasets") == [name for name in SEEDED if name != "Demo CLINC150"]
        assert seeding_state(app) == "seeded"
