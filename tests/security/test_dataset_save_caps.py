import os
import shutil
import threading
from pathlib import Path

import duckdb
import psutil
import pytest

from minibrain.api import data as data_api
from minibrain.data import runs
from minibrain.data.runs import GIB, PreviewCaps, SavesBusy, save_caps_for, saving, spill_root
from minibrain.data.sources import READERS, SourceError, Table, connect, run_query, stage
from tests.conftest import Harness, tickets_csv
from tests.test_datasets import upload

SETTINGS = (
    "SELECT current_setting('memory_limit'), current_setting('threads'), current_setting('max_temp_directory_size')"
)
HEAVY = (
    "SELECT count(*) AS n FROM (SELECT i % 1000000 AS k, string_agg(i::VARCHAR, ',') AS s FROM range(6000000) t(i) "
    "GROUP BY k)"
)


def test_save_caps_follow_the_rule() -> None:
    assert save_caps_for(8 * GIB, 4, 400 * GIB) == PreviewCaps(memory_mib=2048, threads=2, spill_mib=20 * 1024)
    assert save_caps_for(2 * GIB, 1, 8 * GIB) == PreviewCaps(memory_mib=1024, threads=2, spill_mib=2048)
    assert save_caps_for(256 * GIB, 64, 40 * GIB) == PreviewCaps(memory_mib=64 * 1024, threads=32, spill_mib=10240)


def test_sql_outside_previews_runs_under_the_save_caps(tmp_path: Path) -> None:
    source = tmp_path / "tickets.csv"
    source.write_bytes(tickets_csv(10))
    spill_root(preview=False).mkdir(parents=True, exist_ok=True)
    expected = save_caps_for(
        psutil.virtual_memory().total, os.cpu_count() or 1, shutil.disk_usage(spill_root(preview=False)).free
    )
    spill = tmp_path / "spill"
    spill.mkdir()
    with saving():
        connection = connect([Table(name="tickets", files=(str(source),), reader=READERS[".csv"])], spill=spill)
        try:
            memory, threads, temp = connection.execute(SETTINGS).fetchone() or ("", 0, "")
        finally:
            connection.close()
    with duckdb.connect() as check:
        check.execute(f"SET memory_limit = '{expected.memory}'")
        wanted_memory = (check.execute("SELECT current_setting('memory_limit')").fetchone() or ("",))[0]
    assert memory == wanted_memory
    assert int(threads) == expected.threads
    assert "90%" not in str(temp) and str(temp).endswith("iB")


def test_a_save_that_outgrows_its_caps_says_which_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runs, "save_caps", lambda: PreviewCaps(memory_mib=64, threads=1, spill_mib=1))
    with pytest.raises(SourceError) as raised, saving():
        run_query([], HEAVY, None)
    message = str(raised.value)
    assert "a dataset save may use" in message and ("64.0MiB" in message or "1MiB" in message), message


def test_at_most_two_saves_run_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runs, "SAVE_WAIT_SECONDS", 0.2)
    release = threading.Event()
    started = threading.Barrier(3)

    def hold() -> None:
        with saving():
            started.wait()
            release.wait(10)

    holders = [threading.Thread(target=hold) for _ in range(2)]
    for holder in holders:
        holder.start()
    started.wait()
    try:
        with pytest.raises(SavesBusy), saving():
            pass
    finally:
        release.set()
        for holder in holders:
            holder.join()
    with saving():
        pass


def test_a_save_while_both_slots_are_taken_answers_503(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    source = upload(harness, "tickets.csv", tickets_csv())
    created = harness.client.post(
        "/api/datasets",
        json={"name": "Tickets", "source_id": source["id"], "input_column": "text", "label_column": "category"},
    )
    assert created.status_code == 201, created.text
    slug = created.json()["slug"]
    monkeypatch.setattr(runs, "SAVE_WAIT_SECONDS", 0.1)
    runs.SAVE_SEATS.acquire()
    runs.SAVE_SEATS.acquire()
    try:
        busy = harness.client.post(f"/api/datasets/{slug}/versions", json={})
        assert busy.status_code == 503 and "being saved" in busy.json()["detail"]
    finally:
        runs.SAVE_SEATS.release()
        runs.SAVE_SEATS.release()


def test_checking_a_new_datasets_sql_runs_under_the_preview_caps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "tickets.csv"
    source.write_bytes(tickets_csv(10))
    staging = tmp_path / "staging.duckdb"
    stage(source, staging)
    seen: list[bool] = []
    original = runs.cap

    def recorded(connection: duckdb.DuckDBPyConnection, spill: Path | None) -> None:
        seen.append(runs.PREVIEWING.get())
        original(connection, spill)

    monkeypatch.setattr("minibrain.data.sources.cap", recorded)
    data_api.check_mapping(
        [Table(name="tickets", staging=str(staging))], {}, "SELECT text AS input, category AS label FROM tickets"
    )
    data_api.cached_shape.cache_clear()
    data_api.cached_shape((Table(name="tickets", staging=str(staging)),), (), "SELECT text AS input FROM tickets")
    assert seen and all(seen)
    assert not runs.SLOTS
