import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import pytest
from sqlalchemy import select

from minibrain.model_file.client import MET, Run
from minibrain.model_file.spec import DatabaseSpec, parse
from minibrain.registry.models import JobKind, Model
from minibrain.sql import databases
from minibrain.sql.databases import open_demo
from minibrain.sql.job import run_all
from tests.conftest import Harness
from tests.test_extract import dataset_of
from tests.test_model_file import builder_client, complete, write
from tests.test_sql import PASSWORD, FileScanner, shop_dataset

SLUG = "shop-questions"
WAREHOUSE_ROWS = [
    {"question": f"Who has id {index}?", "sql": f"SELECT name FROM customers WHERE id = {index % 2 + 1}"}
    for index in range(40)
]


def sql_file(dataset: str, database: dict[str, str], **changes: Any) -> str:
    data: dict[str, Any] = {"name": "Shop questions", "task": "sql", "database": database}
    data |= {"source": {"dataset": dataset}} | changes
    return json.dumps(data)


def scored_on_the_demo(harness: Harness) -> Callable[[float], None]:
    def work(_seconds: float) -> None:
        claim = harness.claim([JobKind.EVAL])
        if claim is not None:
            complete(harness, claim, "eval", 1.0)
        claim = harness.claim([JobKind.SQL])
        if claim is None:
            return
        database = open_demo("shop")
        try:
            runs = run_all(database, claim["params"]["queries"])
        finally:
            database.close()
        body = {"token": claim["token"], "result": {"runs": runs}}
        assert harness.internal(f"/jobs/{claim['job_id']}/complete", body).status_code == 204

    return work


def applied(harness: Harness, text: str) -> Any:
    body = parse(text).model_dump(mode="json", by_alias=True)
    return harness.client.put(f"/api/models/{SLUG}/file", json=body)


def stored_database(harness: Harness) -> dict[str, Any]:
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None and model.database is not None
        return dict(model.database)


@pytest.fixture
def warehouse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "warehouse.duckdb"
    with duckdb.connect(str(path)) as connection:
        connection.execute("CREATE TABLE customers (id INTEGER, name VARCHAR, town VARCHAR)")
        connection.execute("INSERT INTO customers VALUES (1, 'Ada', 'Marrowby'), (2, 'Bram', 'Saltmere')")
    monkeypatch.setattr(databases, "ScannerDatabase", FileScanner)
    return path


def test_a_text_to_sql_model_on_the_demo_shop_runs_exports_and_runs_back(harness: Harness, tmp_path: Path) -> None:
    dataset = shop_dataset(harness)
    path = write(tmp_path, sql_file(dataset, {"demo": "shop"}))
    said: list[str] = []
    assert Run(builder_client(harness), said.append, wait=scored_on_the_demo(harness), poll=0).file(path) == MET
    assert said[0].endswith(f"with the dataset {dataset}, querying Demo shop")
    assert (stored_database(harness)["demo"], stored_database(harness)["name"]) == ("shop", "Demo shop")
    download = harness.client.get(f"/api/models/{SLUG}/minibrain.yaml")
    assert download.status_code == 200, download.text
    assert "database:\n  demo: shop\n" in download.text
    exported = parse(download.text)
    assert (exported.task, exported.database) == ("sql", DatabaseSpec(demo="shop"))
    again: list[str] = []
    path = write(tmp_path, download.text)
    assert Run(builder_client(harness), again.append, wait=scored_on_the_demo(harness), poll=0).file(path) == MET
    assert again[0] == f"{SLUG}: no changes"
    assert parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text) == exported


def test_a_connection_is_named_in_the_file_and_a_new_database_reaches_the_model(
    harness: Harness, warehouse: Path
) -> None:
    body = {"name": "Warehouse", "kind": "postgres", "host": "127.0.0.1", "database": str(warehouse), "user": "ro"}
    connection = harness.client.post("/api/connections", json=body | {"secret": PASSWORD}).json()
    rows = "".join(json.dumps(row) + "\n" for row in WAREHOUSE_ROWS).encode()
    dataset = dataset_of(harness, "warehouse.jsonl", rows)
    made = applied(harness, sql_file(dataset, {"connection": "Warehouse"}))
    assert made.status_code == 200, made.text
    assert stored_database(harness)["connection"] == connection["id"]
    exported = parse(harness.client.get(f"/api/models/{SLUG}/minibrain.yaml").text)
    assert exported.database == DatabaseSpec(connection="Warehouse")
    same = applied(harness, sql_file(dataset, {"connection": "Warehouse"}))
    assert same.json()["changes"] == []
    moved = applied(harness, sql_file(dataset, {"demo": "shop"}))
    assert moved.status_code == 200, moved.text
    assert moved.json()["changes"] == ["database: Demo shop"]
    assert stored_database(harness)["demo"] == "shop"


def test_a_database_the_file_cannot_reach_is_refused_with_the_reason(harness: Harness) -> None:
    dataset = shop_dataset(harness)
    bucket = {"name": "Model bucket", "kind": "s3", "endpoint": "https://minio.internal:9000", "bucket": "models"}
    made = harness.client.post("/api/connections", json=bucket | {"access_key": "AKIAEXAMPLE", "secret": "s3cret"})
    assert made.status_code == 201, made.text
    missing = applied(harness, sql_file(dataset, {"connection": "Nowhere"}))
    assert missing.status_code == 409
    assert missing.json()["detail"] == "database: no connection called Nowhere; this install has no database connection"
    not_a_database = applied(harness, sql_file(dataset, {"connection": "Model bucket"}))
    assert not_a_database.status_code == 409
    assert not_a_database.json()["detail"] == "Model bucket is not a PostgreSQL or MySQL connection"
    no_demo = applied(harness, sql_file(dataset, {"demo": "moon"}))
    assert no_demo.status_code == 422 and no_demo.json()["detail"] == "no demo database called moon; pick one of shop"
    with harness.sessions() as session:
        assert session.scalar(select(Model).where(Model.slug == SLUG)) is None


def test_a_model_with_no_data_is_not_exported_without_its_source(harness: Harness) -> None:
    body = {"name": "Shop questions", "preset": "sql", "database": {"demo": "shop"}}
    assert harness.client.post("/api/models", json=body).status_code == 201
    refused = harness.client.get(f"/api/models/{SLUG}/minibrain.yaml")
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "the model has no data yet, and a model file needs its source: pick a dataset first"
    )
