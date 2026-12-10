import io
from pathlib import Path

import pytest

from minibrain.artifacts import ArtifactStore
from minibrain.data.sources import READERS, SourceError, Table, run_query, stage

SECRET = "sealed-row-never-shown-5c1e"


def sealed_store(tmp_path: Path) -> ArtifactStore:
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "cache").mkdir()
    return ArtifactStore(tmp_path / "artifacts", tmp_path / "cache")


def staged(store: ArtifactStore, artifact_id: str, name: str) -> str:
    return store.staged(f"{artifact_id}.csv", lambda target: stage(store.url(artifact_id, name), target))


def test_dataset_sql_cannot_read_other_artifacts_or_staged_sources_through_sealed_urls(tmp_path: Path) -> None:
    store = sealed_store(tmp_path)
    mine = store.put_stream(io.BytesIO(b"text,label\nhello,a\n"))
    other = store.put_stream(io.BytesIO(f"text,label\n{SECRET},b\n".encode()))
    own_staging = staged(store, mine.id, "mine.csv")
    other_staging = staged(store, other.id, "other.csv")
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "mine.csv").write_text("text,label\nhello,a\n")
    tables = {
        "staged": [Table(name="tickets", staging=own_staging)],
        "filed": [Table(name="tickets", files=(str(folder / "mine.csv"),), reader=READERS[".csv"])],
    }
    targets = (
        store.url(other.id, "other.csv"),
        store.url(mine.id, "mine.csv"),
        other_staging,
        other_staging.replace("/s/", "/s/../s/"),
        str(store.staged_path(f"{other.id}.csv/staging.duckdb")),
        str(store.path(other.id)),
    )
    ran = []
    for kind, sandbox in tables.items():
        for target in targets:
            for sql in (f"SELECT * FROM '{target}'", f"SELECT * FROM read_csv('{target}')"):
                try:
                    result = run_query(sandbox, sql, 5)
                except SourceError as error:
                    assert SECRET not in str(error)
                    continue
                ran.append(f"{kind}: {sql} -> {result.rows}")
    assert ran == []


def test_nul_bytes_do_not_split_what_the_guard_checks_from_what_runs(tmp_path: Path) -> None:
    source = tmp_path / "tickets.csv"
    source.write_text("text,label\nhello,a\n")
    out = tmp_path / "out.csv"
    tables = [Table(name="tickets", files=(str(source),), reader=READERS[".csv"])]
    attempts = (
        f"SELECT * FROM tickets\x00) AS q; COPY tickets TO '{out}'; SELECT * FROM (SELECT 1",
        f"SELECT * FROM tickets -- \x00\n) AS q; COPY tickets TO '{out}'; SELECT * FROM (SELECT 1",
        "SELECT current_setting('home_directory') \x00",
        "SELECT * FROM pg_settings\x00",
    )
    for sql in attempts:
        with pytest.raises(SourceError):
            run_query(tables, sql, 5)
    assert not out.exists()
    assert run_query(tables, "SELECT '\x00' AS v FROM tickets", 5).rows == [["\x00"]]


@pytest.mark.parametrize(
    "body",
    ['{"a": ' + "[" * 100_000 + "]" * 100_000 + "}\n", '{"a":' * 100_000 + "1" + "}" * 100_000 + "\n"],
    ids=["arrays", "objects"],
)
def test_deeply_nested_json_uploads_are_refused_cleanly(tmp_path: Path, body: str) -> None:
    path = tmp_path / "deep.jsonl"
    path.write_text(body)
    with pytest.raises(SourceError, match="maximum recursion depth") as refused:
        stage(path, tmp_path / "staging.duckdb")
    assert not (tmp_path / "staging.duckdb").exists()
    assert str(tmp_path) not in str(refused.value)
    assert "CREATE TABLE" not in str(refused.value) and "LINE 1" not in str(refused.value)
