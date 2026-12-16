import tempfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Harness
from tests.security.test_dataset_sql_attacks import ATTACKS, LEAKS
from tests.test_flow import SLUG, create_on_data

ESCAPE = Path(tempfile.gettempdir()) / "minibrain-sql-escape.csv"
EXPORT = Path(tempfile.gettempdir()) / "minibrain-sql-export"
MORE = (
    "SELECT * FROM read_text('/etc/passwd')",
    "SELECT * FROM read_parquet('s3://bucket/x.parquet')",
    "SELECT * FROM glob('/*')",
    "SELECT getenv('HOME')",
    "SELECT * FROM tickets UNION ALL SELECT * FROM duckdb_secrets()",
    "ATTACH '/tmp/x.db' AS x",
    f"COPY (SELECT 1) TO '{ESCAPE}'",
    "INSTALL httpfs",
    "LOAD httpfs",
    "SET enable_external_access = true",
    "CREATE MACRO f() AS 1",
    "SELECT * FROM tickets WHERE text = $$x$$; DROP TABLE tickets",
    f"EXPORT DATABASE '{EXPORT}'",
    "CALL pragma_version()",
)
QUERIES = (*ATTACKS, *MORE)
WRITTEN = (ESCAPE, EXPORT)


def refused(route: str, answer: Any) -> bool:
    if 400 <= answer.status_code < 500:
        return True
    if answer.status_code != 200:
        return False
    if route == "dataset schema":
        return answer.json() is None
    if route == "mapping parse":
        return answer.json()["mapping"] is None and bool(answer.json()["reason"])
    return False


def entry_points(slug: str) -> dict[str, tuple[str, str, dict[str, Any]]]:
    return {
        "query": ("POST", "/api/query", {}),
        "query shape": ("POST", "/api/query/shape", {}),
        "query transcripts": ("POST", "/api/query/transcripts", {}),
        "dataset create": ("POST", "/api/datasets", {"name": "Probe"}),
        "dataset query": ("POST", f"/api/datasets/{slug}/query", {}),
        "dataset shape": ("POST", f"/api/datasets/{slug}/query/shape", {}),
        "dataset transcripts": ("POST", f"/api/datasets/{slug}/query/transcripts", {}),
        "dataset schema": ("POST", f"/api/datasets/{slug}/schema", {}),
        "dataset mapping": ("PUT", f"/api/datasets/{slug}/mapping", {}),
        "mapping parse": ("POST", "/api/data/mappings/parse", {}),
        "model query": ("POST", f"/api/models/{SLUG}/query", {}),
        "model mapping": ("PUT", f"/api/models/{SLUG}/mapping", {}),
    }


@pytest.fixture
def builder(harness: Harness, people: dict[str, TestClient]) -> TestClient:
    create_on_data(harness)
    return people["builder"]


@pytest.mark.parametrize("sql", QUERIES)
def test_every_route_that_takes_sql_refuses_what_the_sandbox_forbids(
    harness: Harness, builder: TestClient, sql: str
) -> None:
    for route, (method, path, extra) in entry_points("support-triage").items():
        answer = builder.request(method, path, json=extra | {"sql": sql})
        assert refused(route, answer), f"{route}: {answer.status_code} {answer.text}"
        assert not [leak for leak in LEAKS if leak in answer.text], f"{route}: {answer.text}"
    assert harness.client.get("/api/datasets/probe").status_code == 404
    assert not [path for path in WRITTEN if path.exists()]


@pytest.mark.parametrize("sql", ["", "   ", "\n", "--", "/* */"])
def test_blank_sql_is_never_a_server_error(builder: TestClient, sql: str) -> None:
    for route, (method, path, extra) in entry_points("support-triage").items():
        answer = builder.request(method, path, json=extra | {"sql": sql})
        assert answer.status_code < 500, f"{route}: {answer.status_code} {answer.text}"
