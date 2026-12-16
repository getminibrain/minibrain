import pytest

from tests.conftest import Harness, tickets_csv
from tests.test_datasets import upload

ATTACKS = {
    "SELECT * FROM duckdb_settings()": "duckdb_settings() cannot be used in dataset SQL",
    "WITH x AS (SELECT * FROM duckdb_settings()) SELECT * FROM x": "duckdb_settings() cannot be used in dataset SQL",
    "SELECT * FROM read_csv_auto('/etc/hosts')": "read_csv_auto() cannot be used in dataset SQL",
    "SELECT * FROM information_schema.tables": "not information_schema.tables",
    "SELECT * FROM tickets;\nPRAGMA version": "only a single SELECT query can run here",
    "SELECT * FROM tickets, range((SELECT count(*) FROM duckdb_settings()))": "duckdb_settings() cannot be used",
    "SELECT * FROM unnest([current_setting('home_directory')])": "current_setting() cannot be used",
    "SELECT * FROM generate_series(1, 2, (SELECT sleep_ms(1) IS NULL)::INT)": "sleep_ms() cannot be used",
    "SELECT * FROM tickets, 'tickets.csv'": "tickets.csv is not a table name",
}
LEAKS = ("127.0.0.1", "temp_directory", "home_directory", "extension_directory", "table_catalog", "staged_")


@pytest.mark.parametrize(("sql", "refusal"), ATTACKS.items())
def test_each_query_from_the_pen_test_is_refused_by_every_dataset_route(
    harness: Harness, sql: str, refusal: str
) -> None:
    upload(harness, "tickets.csv", tickets_csv())
    answers = {
        "query": harness.client.post("/api/query", json={"sql": sql}),
        "shape": harness.client.post("/api/query/shape", json={"sql": sql}),
        "create": harness.client.post("/api/datasets", json={"name": "Probe", "sql": sql}),
    }
    for route, answer in answers.items():
        assert answer.status_code == 422 and refusal in answer.json()["detail"], f"{route}: {answer.text}"
        assert not [leak for leak in LEAKS if leak in answer.text], f"{route}: {answer.text}"
    assert harness.client.get("/api/datasets/probe").status_code == 404
