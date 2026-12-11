from pathlib import Path

import psutil

from minibrain.artifacts import ArtifactStore
from minibrain.data.runs import preview_capped, preview_caps
from minibrain.data.sources import Table, sandbox, stage


def staged_table(tmp_path: Path) -> Table:
    store = ArtifactStore(tmp_path / "artifacts", tmp_path / "cache")
    csv = tmp_path / "tickets.csv"
    csv.write_text("text,label\n" + "".join(f"ticket {index},label{index % 3}\n" for index in range(200)))
    return Table(name="tickets", staging=store.staged("tickets/tickets.csv", lambda target: stage(csv, target)))


def test_a_preview_over_staged_data_starts_no_duckdb_threads(tmp_path: Path) -> None:
    table = staged_table(tmp_path)
    process = psutil.Process()
    before = process.num_threads()
    with preview_capped(), sandbox([table]) as connection:
        found = connection.execute(
            "SELECT current_setting('threads'), current_setting('async_threads'), count(*) "
            "FROM tickets WHERE trim(label) <> ''"
        ).fetchone()
        during = process.num_threads()
    assert found == (preview_caps().threads, 0, 200)
    assert during - before <= preview_caps().threads
