import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest

from minibrain.connections.spec import ConnectionConfig
from minibrain.connections.store import Resolved
from minibrain.data.delta import delta_state
from minibrain.data.extensions import ExtensionMissingError, load, offline_connection
from minibrain.data.remote import s3_state
from minibrain.data.sources import SourceError, Table, run_query, sandbox

OUTSIDE = "DELTA-OUTSIDE-ROW-77"
S3_SECRET = "s3-secret-canary-never-shown-2b9e"
S3_PORT = 18320
SCHEMA = json.dumps(
    {
        "type": "struct",
        "fields": [
            {"name": "text", "type": "string", "nullable": True, "metadata": {}},
            {"name": "label", "type": "string", "nullable": True, "metadata": {}},
        ],
    }
)
REFUSED_SQL = (
    "SELECT * FROM pg_settings",
    "SELECT * FROM duckdb_secrets()",
    "SELECT * FROM which_secret('s3://data/x', 's3')",
)


def needs(extension: str) -> None:
    try:
        with offline_connection() as duck:
            load(duck, (extension,))
    except ExtensionMissingError:
        pytest.skip(f"the DuckDB {extension} extension is not installed (MINIBRAIN_DUCKDB_EXTENSIONS)")


def parquet(path: Path, text: str) -> int:
    with duckdb.connect() as connection:
        connection.execute(f"COPY (SELECT '{text}' AS text, 'x' AS label) TO '{path}' (FORMAT parquet)")
    return path.stat().st_size


def add(path: str, size: int) -> dict[str, Any]:
    return {"add": {"path": path, "partitionValues": {}, "size": size, "modificationTime": 0, "dataChange": True}}


def delta_table(root: Path, extra: list[dict[str, Any]]) -> Path:
    (root / "_delta_log").mkdir(parents=True)
    head = [
        {"protocol": {"minReaderVersion": 1, "minWriterVersion": 2}},
        {
            "metaData": {
                "id": "a1b2c3d4-0000-0000-0000-000000000000",
                "format": {"provider": "parquet", "options": {}},
                "schemaString": SCHEMA,
                "partitionColumns": [],
                "configuration": {},
                "createdTime": 0,
            }
        },
        add("part-0.parquet", parquet(root / "part-0.parquet", "inside")),
    ]
    actions = head + extra
    (root / "_delta_log" / "00000000000000000000.json").write_text("\n".join(json.dumps(item) for item in actions))
    return root


def test_a_delta_log_cannot_point_outside_its_table(tmp_path: Path) -> None:
    needs("delta")
    outside = tmp_path / "outside" / "secret.parquet"
    outside.parent.mkdir()
    size = parquet(outside, OUTSIDE)
    plain = delta_table(tmp_path / "plain", [])
    rows = run_query([Table(name="lake", remote=delta_state(plain).reader)], "SELECT text FROM lake", 5).rows
    assert rows == [["inside"]]
    targets = (str(outside), outside.as_uri(), "../outside/secret.parquet", "%2E%2E/outside/secret.parquet")
    for index, path in enumerate(targets):
        root = delta_table(tmp_path / f"table-{index}", [add(path, size)])
        with pytest.raises(SourceError) as raised:
            run_query([Table(name="lake", remote=delta_state(root).reader)], "SELECT * FROM lake", 5)
        assert OUTSIDE not in str(raised.value), path


@pytest.fixture
def s3() -> Iterator[str]:
    needs("httpfs")
    boto3 = pytest.importorskip("boto3")
    server_module = pytest.importorskip("moto.server")
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = server_module.ThreadedMotoServer(ip_address="127.0.0.1", port=S3_PORT, verbose=False)
    server.start()
    endpoint = f"http://127.0.0.1:{S3_PORT}"
    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id="AKIATEST",
        aws_secret_access_key=S3_SECRET,
        region_name="us-east-1",
    )
    client.create_bucket(Bucket="data")
    client.put_object(Bucket="data", Key="tickets.csv", Body=b"text,label\nhello,a\n")
    try:
        yield endpoint
    finally:
        server.stop()


def everything_readable(connection: duckdb.DuckDBPyConnection) -> str:
    seen: list[Any] = [connection.execute("SELECT * FROM duckdb_settings()").fetchall()]
    seen.append(connection.execute("SELECT * FROM duckdb_secrets()").fetchall())
    views = connection.execute(
        "SELECT schema_name, view_name FROM duckdb_views() WHERE internal AND schema_name <> 'information_schema'"
    ).fetchall()
    for schema, view in views:
        try:
            seen.append(connection.execute(f'SELECT * FROM "{schema}"."{view}"').fetchall())
        except duckdb.Error as error:
            seen.append(str(error))
    try:
        seen.append(connection.execute("SELECT * FROM duckdb_secrets(redact = false)").fetchall())
    except duckdb.Error as error:
        seen.append(str(error))
    return repr(seen)


def test_with_httpfs_loaded_no_setting_or_view_shows_the_s3_secret(s3: str) -> None:
    config = ConnectionConfig(
        kind="s3", endpoint=s3, region="us-east-1", bucket="data", access_key="AKIATEST", path_style=True
    )
    connection = Resolved(id=1, name="lake", config=config, secret=S3_SECRET)
    table = Table(name="tickets", remote=s3_state(connection, "s3://data/*.csv", None).reader)
    assert run_query([table], "SELECT * FROM tickets", 5).rows == [["hello", "a"]]
    with sandbox([table]) as duck:
        found = everything_readable(duck)
    assert "s3://data/" in found
    assert S3_SECRET not in found
    for sql in REFUSED_SQL:
        with pytest.raises(SourceError) as raised:
            run_query([table], sql, 5)
        assert S3_SECRET not in str(raised.value)
