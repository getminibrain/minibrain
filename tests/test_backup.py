import argparse
import errno
import io
import json
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from minibrain import cli, shared_secrets
from minibrain.app import create_app
from minibrain.backup import create as backup_create
from minibrain.backup import databases as backup_databases
from minibrain.backup import restore as backup_restore
from minibrain.backup.archive import CHECKSUMS, MANIFEST, BackupError, Watch, checksums_text, manifest_from
from minibrain.backup.create import compressed, create_backup, opened_output
from minibrain.backup.databases import head_revision
from minibrain.backup.restore import check_restored, restore_backup
from minibrain.connections.store import get_connection, secret_of
from minibrain.encryption import commands as key_commands
from minibrain.encryption.envelope import new_key
from minibrain.encryption.providers import ring_text
from minibrain.registry.audit_chain import seal_all, verify
from minibrain.registry.models import AuditEvent
from minibrain.settings import Settings
from tests.conftest import BUCKET, POSTGRES, FakeBackend, Harness, gateway_of, needs_postgres, sign_in
from tests.test_flow import SLUG, add_key, add_version, create_with_dataset, deploy, finish

HOLD_OPEN = (
    "import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute('SELECT 1'); print('open', flush=True); "
    "sys.stdin.read()"
)
WAREHOUSE = {
    "name": "Warehouse",
    "kind": "postgres",
    "host": "db.internal",
    "port": 5432,
    "database": "analytics",
    "user": "reader",
    "ssl_mode": "require",
    "secret": "warehouse-password-1",
}
CHAT = {"model": SLUG, "messages": [{"role": "user", "content": "I was charged twice"}]}


@dataclass(frozen=True)
class Original:
    key: str
    connection: int
    adapter: dict[str, Any]
    tokens: dict[str, str]
    events: int


def populate(client: TestClient, harness: Harness) -> Original:
    create_with_dataset(harness)
    add_version(harness, "prompt")
    finish(harness, "eval", accuracy=0.5)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    deploy(harness, 2)
    key = add_key(harness)["secret"]
    connection = client.post("/api/connections", json=WAREHOUSE)
    assert connection.status_code == 201, connection.text
    with harness.sessions() as session:
        seal_all(session)
        session.commit()
        events = session.scalar(select(func.count()).select_from(AuditEvent)) or 0
    adapter = client.get(f"/api/models/{SLUG}/versions/2/files").json()
    tokens = {name: harness.settings.secret(name) for name in shared_secrets.TOKENS}
    return Original(key=key, connection=connection.json()["id"], adapter=adapter, tokens=tokens, events=events)


def members(archive: Path) -> dict[str, bytes]:
    with tarfile.open(archive) as opened:
        return {info.name: (opened.extractfile(info) or io.BytesIO()).read() for info in opened.getmembers()}


def write_tar(path: Path, files: dict[str, bytes]) -> None:
    with tarfile.open(path, "w") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


def backed_up(settings: Settings, path: Path, keys: bool = True) -> Path:
    with path.open("wb") as sink:
        create_backup(settings, sink, keys=keys)
    return path


def restored(settings: Settings, archive: Path, replace: bool = False) -> None:
    with archive.open("rb") as source:
        restore_backup(settings, source, replace=replace)


@pytest.fixture
def fresh(tmp_path: Path) -> Settings:
    return Settings(home=tmp_path / "restored", web_dist=tmp_path / "web")


@contextmanager
def open_restored(settings: Settings) -> Iterator[tuple[FastAPI, TestClient]]:
    app = create_app(settings=settings, backend=FakeBackend(), background=False, config_max_age=0)
    with TestClient(app) as client:
        sign_in(app, client)
        yield app, client


@pytest.mark.both_stores
def test_a_live_backup_restores_into_a_new_home_with_everything(
    harness: Harness,
    fresh: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    original = populate(harness.client, harness)
    archive = tmp_path / "minibrain-backup.tar"
    monkeypatch.setenv("MINIBRAIN_HOME", str(harness.settings.home))
    cli.backup(argparse.Namespace(output=str(archive), with_master_key=True, with_base_models=False))
    assert f"to {archive}" in capsys.readouterr().out
    held = members(archive)
    manifest = manifest_from(held[MANIFEST])
    assert (manifest.database, manifest.schema_revision) == ("sqlite", head_revision())
    names = list(held)
    assert (names[0], names[-1]) == (MANIFEST, CHECKSUMS)
    assert "home/keys/master.key" in held and manifest.master_key["in_archive"] is True
    assert not any(name.startswith("home/secrets/") for name in held)
    assert not any(name.startswith("home/models/") for name in held)
    assert all(token.encode() not in data for token in original.tokens.values() for data in held.values())
    if harness.store_kind == BUCKET:
        assert manifest.storage["kind"] == "s3" and manifest.storage["bucket"].startswith("minibrain-")
        assert not any(name.startswith("home/artifacts/") for name in held)
        assert any("bucket" in note for note in manifest.not_copied)
    else:
        assert f"home/artifacts/{original.adapter['artifact_id'][:2]}/{original.adapter['artifact_id']}" in held
    monkeypatch.setenv("MINIBRAIN_HOME", str(fresh.home))
    cli.restore(argparse.Namespace(archive=str(archive), force=False))
    out = capsys.readouterr().out
    assert f"Audit chain verified: {original.events} events" in out
    sealed = len(shared_secrets.TOKENS) + 1 + (harness.store_kind == BUCKET)
    assert f"Secrets: {sealed} stored, {sealed} open with the master key" in out
    cli.audit(argparse.Namespace(file=None, json=False))
    assert capsys.readouterr().out.startswith(f"Audit chain verified: {original.events} events")
    key_commands.run(argparse.Namespace(action="status", json=True))
    status = json.loads(capsys.readouterr().out)
    assert (status["damaged"], status["problems"], status["secrets_older"]) == (0, [], 0)
    with open_restored(fresh) as (app, client):
        assert {name: fresh.secret(name) for name in shared_secrets.TOKENS} == original.tokens
        assert client.get(f"/api/models/{SLUG}").json()["current_version"] == 2
        assert client.get(f"/api/models/{SLUG}/versions/2/files").json() == original.adapter
        assert len(client.get(f"/api/models/{SLUG}/golden").json()) == 20
        reply = gateway_of(client, fresh).post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {original.key}"}, json=CHAT
        )
        assert reply.status_code == 200, reply.text
        assert client.get("/internal/gateway/config", headers=gateway(original)).status_code == 200
        with app.state.sessions() as session:
            found = get_connection(session, original.connection)
            assert secret_of(fresh, found) == WAREHOUSE["secret"]
            assert verify(session).verified


def gateway(original: Original) -> dict[str, str]:
    return {"Authorization": f"Bearer {original.tokens['gateway_token']}"}


def test_files_deleted_after_the_database_copy_stay_in_the_backup(
    harness: Harness, fresh: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = populate(harness.client, harness)
    artifact = original.adapter["artifact_id"]
    stored = harness.app.state.store.path(artifact)
    taken = backup_create.snapshot

    def deleting(url: str, target: Path, read: Any) -> Any:
        found = taken(url, target, read)
        stored.unlink()
        return found

    monkeypatch.setattr(backup_create, "snapshot", deleting)
    archive = backed_up(harness.settings, tmp_path / "live.tar")
    assert f"home/artifacts/{artifact[:2]}/{artifact}" in members(archive)
    restored(fresh, archive)
    assert (fresh.home / "artifacts" / artifact[:2] / artifact).is_file()


def test_keys_and_settings_are_copied_at_the_snapshot(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = harness.settings.home / "keys" / "master.key"
    before = key.read_bytes()
    taken = backup_create.take_small

    def rewriting(*args: Any, **kwargs: Any) -> None:
        taken(*args, **kwargs)
        with key.open("r+b") as handle:
            handle.write(b"x" * len(before))

    monkeypatch.setattr(backup_create, "take_small", rewriting)
    archive = backed_up(harness.settings, tmp_path / "live.tar")
    assert members(archive)["home/keys/master.key"] == before


def test_rebuildable_folders_stay_out(harness: Harness, tmp_path: Path) -> None:
    for folder in ("cache", "work", "staging", "gateway", "engines", "worker", "duckdb"):
        (harness.settings.home / folder).mkdir(exist_ok=True)
        (harness.settings.home / folder / "copy.bin").write_bytes(b"rebuilt on use")
    (harness.settings.secrets_dir() / "left_over").write_text("not a secret minibrain keeps")
    fake_key = harness.settings.secret("pii_fake_key")
    held = members(backed_up(harness.settings, tmp_path / "small.tar"))
    tops = {name.split("/")[1] for name in held if name.startswith("home/")}
    assert tops <= {"keys", "secrets", "artifacts", "models"}
    assert "home/secrets/left_over" not in held
    assert held["home/secrets/pii_fake_key"] == fake_key.encode()


def test_a_backup_without_the_key_restores_once_the_key_is_back(
    harness: Harness, fresh: Settings, tmp_path: Path
) -> None:
    populate(harness.client, harness)
    archive = tmp_path / "no-keys.tar"
    with archive.open("wb") as sink:
        create_backup(harness.settings, sink)
    held = members(archive)
    manifest = manifest_from(held[MANIFEST])
    assert not any(name.startswith("home/keys/") for name in held) and manifest.master_key["in_archive"] is False
    assert not any("master key" in note for note in manifest.not_copied)
    with pytest.raises(BackupError, match=r"^checking the master key failed: this backup was made without the master"):
        restored(fresh, archive)
    assert not fresh.home.exists()
    shutil.copytree(harness.settings.home / "keys", fresh.home / "keys")
    restored(fresh, archive)
    checked = check_restored(fresh)
    assert checked.chain.verified and checked.secrets.problems == []


def test_a_restore_without_the_key_says_once_where_the_key_goes(
    harness: Harness,
    fresh: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    populate(harness.client, harness)
    archive = backed_up(harness.settings, tmp_path / "no-keys.tar", keys=False)
    monkeypatch.setenv("MINIBRAIN_HOME", str(fresh.home))
    with pytest.raises(SystemExit) as stopped:
        cli.restore(argparse.Namespace(archive=str(archive), force=False))
    made, wanted = harness.settings.home / "keys" / "master.key", fresh.home / "keys" / "master.key"
    assert stopped.value.code == (
        "minibrain restore: checking the master key failed: this backup was made without the master key and "
        f"{wanted} does not exist: copy {made} from the install that made it to {wanted}, or set "
        "MINIBRAIN_MASTER_KEY_FILE to it, then restore again; nothing was changed"
    )
    captured = capsys.readouterr()
    assert captured.err.startswith("minibrain v") and f"restore · home {fresh.home}" in captured.err
    assert captured.out == "" and [path.name for path in fresh.home.iterdir()] == ["minibrain.db"]
    assert (fresh.home / "minibrain.db").stat().st_size == 0
    shutil.copytree(harness.settings.home / "keys", fresh.home / "keys")
    cli.restore(argparse.Namespace(archive=str(archive), force=False))
    out = capsys.readouterr().out
    sealed = len(shared_secrets.TOKENS) + 1 + (harness.store_kind == BUCKET)
    assert f"Secrets: {sealed} stored, {sealed} open with the master key" in out


def test_a_restore_with_the_wrong_key_stops_before_writing_and_names_the_step(
    harness: Harness, fresh: Settings, tmp_path: Path
) -> None:
    populate(harness.client, harness)
    archive = backed_up(harness.settings, tmp_path / "no-keys.tar", keys=False)
    wrong = fresh.home / "keys" / "master.key"
    wrong.parent.mkdir(parents=True)
    wrong.write_text(ring_text([new_key()]))
    with pytest.raises(
        BackupError,
        match=r"^checking the master key failed: \d+ of \d+ stored secrets do not open with the master key at ",
    ):
        restored(fresh, archive)
    assert sorted(path.name for path in fresh.home.iterdir()) == ["keys"]


def test_a_failure_while_putting_files_in_place_puts_everything_back(
    harness: Harness, fresh: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    populate(harness.client, harness)
    archive = backed_up(harness.settings, tmp_path / "twice.tar")
    restored(fresh, archive)
    before = {path.name: path.stat().st_ino for path in fresh.home.iterdir()}
    database = (fresh.home / "minibrain.db").read_bytes()

    def broken(*_args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(backup_restore, "place_home", broken)
    with pytest.raises(BackupError, match=r"^putting the files in place failed: disk full; everything was put back"):
        restored(fresh, archive, replace=True)
    assert {path.name: path.stat().st_ino for path in fresh.home.iterdir()} == before
    assert (fresh.home / "minibrain.db").read_bytes() == database
    monkeypatch.undo()
    with archive.open("rb") as source:
        done = restore_backup(fresh, source, replace=True)
    assert done.checked is not None and done.checked.chain.verified


def test_backup_and_restore_report_their_progress(harness: Harness, fresh: Settings, tmp_path: Path) -> None:
    populate(harness.client, harness)
    stages: list[str] = []
    marks: list[tuple[int, int | None]] = []
    watch = Watch(stage=stages.append, moved=lambda done, total: marks.append((done, total)))
    archive = tmp_path / "watched.tar"
    with archive.open("wb") as sink:
        written = create_backup(harness.settings, sink, keys=True, watch=watch)
    assert stages == ["Copying the database", "Writing the archive"]
    assert marks[-1] == (written.size, written.size) and marks == sorted(marks, key=lambda mark: mark[0])
    stages.clear()
    marks.clear()
    size = archive.stat().st_size
    with archive.open("rb") as source:
        restore_backup(fresh, source, watch=watch, size=size)
    assert stages == ["Reading and checking the archive", "Checking the master key", "Putting the files in place"]
    assert marks[-1] == (size, size)
    assert check_restored(fresh).secrets.problems == []


def test_restore_needs_an_empty_home_unless_forced(harness: Harness, fresh: Settings, tmp_path: Path) -> None:
    populate(harness.client, harness)
    archive = backed_up(harness.settings, tmp_path / "twice.tar")
    restored(fresh, archive)
    with pytest.raises(BackupError, match="already holds data"):
        restored(fresh, archive)
    (fresh.home / "minibrain.db").rename(fresh.home / "elsewhere.db")
    with pytest.raises(BackupError, match="already hold data"):
        restored(fresh, archive)
    with archive.open("rb") as source:
        done = restore_backup(fresh, source, replace=True)
    assert {path.name for path in done.aside} >= {"keys", "artifacts"}
    assert all(path.parent.name.startswith(".before-restore-") for path in done.aside)
    assert check_restored(fresh).chain.verified


def test_a_changed_byte_is_refused(harness: Harness, fresh: Settings, tmp_path: Path) -> None:
    populate(harness.client, harness)
    archive = backed_up(harness.settings, tmp_path / "changed.tar")
    with tarfile.open(archive) as opened:
        target = next(info for info in opened.getmembers() if info.name.startswith("home/artifacts/"))
    raw = bytearray(archive.read_bytes())
    raw[target.offset_data + 10] ^= 0xFF
    archive.write_bytes(bytes(raw))
    with pytest.raises(BackupError, match="is damaged"):
        restored(fresh, archive)
    assert not (fresh.home / "artifacts").exists() and not any(fresh.home.glob(".restore-*"))


def test_a_cut_archive_is_refused(harness: Harness, fresh: Settings, tmp_path: Path) -> None:
    populate(harness.client, harness)
    archive = backed_up(harness.settings, tmp_path / "cut.tar")
    archive.write_bytes(archive.read_bytes()[: archive.stat().st_size // 2])
    with pytest.raises(BackupError, match=r"cut short|cannot be read"):
        restored(fresh, archive)


def test_a_newer_schema_or_another_database_is_refused(harness: Harness, fresh: Settings, tmp_path: Path) -> None:
    archive = backed_up(harness.settings, tmp_path / "source.tar")
    manifest = json.loads(members(archive)[MANIFEST])
    for change, refusal in (
        ({"schema_revision": "9999"}, "newer than this release"),
        ({"database": "postgresql"}, "holds a Postgres database"),
        ({"format": 99}, "format 99"),
    ):
        data = json.dumps(manifest | change).encode()
        forged = tmp_path / f"{refusal.split()[0]}.tar"
        write_tar(forged, {MANIFEST: data, CHECKSUMS: checksums_text({})})
        with pytest.raises(BackupError, match=refusal):
            restored(fresh, forged)
    write_tar(tmp_path / "other.tar", {"notes.txt": b"hello"})
    with pytest.raises(BackupError, match="not a file a minibrain backup holds"):
        restored(fresh, tmp_path / "other.tar")


def test_postgres_without_pg_dump_names_what_to_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    settings = Settings(
        home=tmp_path / "home", web_dist=tmp_path / "web", database="postgresql+psycopg://u:p@127.0.0.1:9/x"
    )
    settings.home.mkdir()
    with pytest.raises(BackupError, match=r"pg_dump is not on the PATH\. Install the PostgreSQL client tools"):
        create_backup(settings, io.BytesIO())
    with pytest.raises(BackupError, match="pg_restore is not on the PATH"):
        restore_backup(settings, io.BytesIO())
    assert [path.name for path in settings.home.iterdir()] == []


def test_a_forced_postgres_restore_that_fails_puts_the_database_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "postgresql+psycopg://u:p@127.0.0.1:9/x"
    database = {"tables": "current"}
    copies: dict[str, str] = {}

    def dumped(_url: str, target: Path, _read: object) -> None:
        copies[target.name] = database["tables"]

    def restored(command: list[str], _environment: dict[str, str]) -> None:
        name = Path(command[-1]).name
        if name == "new.dump":
            raise BackupError("pg_restore: error: could not execute query")
        database["tables"] = copies[name]

    monkeypatch.setattr(backup_databases, "tool", lambda name: name)
    monkeypatch.setattr(backup_databases, "postgres_snapshot", dumped)
    monkeypatch.setattr(backup_databases, "drop_tables", lambda _url: database.update(tables="none"))
    monkeypatch.setattr(backup_databases, "run_tool", restored)
    with pytest.raises(BackupError, match="could not execute query"):
        backup_databases.restore_postgres(url, tmp_path / "new.dump", replace=True)
    assert database["tables"] == "current"


def test_backup_to_standard_output(
    harness: Harness, fresh: Settings, monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]
) -> None:
    monkeypatch.setenv("MINIBRAIN_HOME", str(harness.settings.home))
    cli.backup(argparse.Namespace(output="-", with_master_key=True, with_base_models=False))
    captured = capsysbinary.readouterr()
    assert captured.out[:512].find(MANIFEST.encode()) == 0 and b"store it as carefully" in captured.err
    restore_backup(fresh, io.BytesIO(captured.out))
    assert check_restored(fresh).chain.verified


def test_a_compressed_backup_round_trips_and_the_database_is_never_migrated(
    harness: Harness, fresh: Settings, tmp_path: Path
) -> None:
    populate(harness.client, harness)
    archive = tmp_path / "minibrain.tar.gz"
    with opened_output(archive) as sink:
        create_backup(harness.settings, sink, keys=True, compress=compressed(archive))
    assert archive.read_bytes()[:2] == b"\x1f\x8b"
    with pytest.raises(BackupError, match="already exists"), opened_output(archive):
        pass
    restored(fresh, archive)
    assert check_restored(fresh).chain.verified
    with harness.sessions() as session:
        session.execute(text("UPDATE alembic_version SET version_num = '0038'"))
        session.commit()
    older = create_backup(harness.settings, io.BytesIO())
    with harness.sessions() as session:
        assert session.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0038"
        session.execute(text(f"UPDATE alembic_version SET version_num = '{head_revision()}'"))
        session.commit()
    assert older.manifest.schema_revision == "0038"


@pytest.fixture
def databases() -> Iterator[list[str]]:
    assert POSTGRES is not None
    names = [f"minibrain_{uuid.uuid4().hex[:8]}" for _ in range(2)]
    admin = create_engine(POSTGRES, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        for name in names:
            connection.execute(text(f'create database "{name}"'))
    yield [POSTGRES.rsplit("/", 1)[0] + f"/{name}" for name in names]
    with admin.connect() as connection:
        for name in names:
            connection.execute(text(f'drop database "{name}" with (force)'))
    admin.dispose()


def client_major(pg_dump: str) -> int:
    version = subprocess.run([pg_dump, "--version"], capture_output=True, text=True, check=True).stdout
    return int(version.split()[-1].split(".")[0])


def server_major(url: str) -> int:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return int(connection.execute(text("SHOW server_version_num")).scalar_one()) // 10000
    finally:
        engine.dispose()


@needs_postgres
def test_a_postgres_install_restores_into_another_database(databases: list[str], tmp_path: Path) -> None:
    found = shutil.which("pg_dump")
    if found is None or shutil.which("pg_restore") is None:
        pytest.skip("pg_dump and pg_restore are not on the PATH")
    if client_major(found) < server_major(databases[0]):
        pytest.skip("pg_dump is older than the Postgres server")
    source = Settings(home=tmp_path / "a", web_dist=tmp_path / "web", database=databases[0])
    target = Settings(home=tmp_path / "b", web_dist=tmp_path / "web", database=databases[1])
    source.home.mkdir()
    app = create_app(settings=source, backend=FakeBackend(), background=False, config_max_age=0)
    with TestClient(app) as client:
        sign_in(app, client)
        harness = Harness(
            app=app, client=client, settings=source, backend=FakeBackend(), sessions=app.state.sessions, gateway=app
        )
        original = populate(client, harness)
        archive = backed_up(source, tmp_path / "postgres.tar")
    assert manifest_from(members(archive)[MANIFEST]).database == "postgresql"
    restored(target, archive)
    checked = check_restored(target)
    assert checked.chain.verified and checked.chain.events == original.events and checked.secrets.problems == []
    with open_restored(target) as (_restored_app, client):
        assert {name: target.secret(name) for name in shared_secrets.TOKENS} == original.tokens
        assert client.get(f"/api/models/{SLUG}/versions/2/files").json() == original.adapter
        reply = gateway_of(client, target).post(
            "/v1/chat/completions", headers={"Authorization": f"Bearer {original.key}"}, json=CHAT
        )
        assert reply.status_code == 200, reply.text
    with pytest.raises(BackupError, match="already holds data"):
        restored(target, archive)


def test_backup_ends_saying_where_the_master_key_is_when_it_is_left_out(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MINIBRAIN_HOME", str(harness.settings.home))
    archive = tmp_path / "plain.tar"
    cli.backup(argparse.Namespace(output=str(archive), with_master_key=False, with_base_models=False))
    key = harness.settings.home / "keys" / "master.key"
    last = capsys.readouterr().out.splitlines()[-1]
    assert last == f"The master key is not in the archive: it is {key}, and a restore needs it."


def test_a_database_on_another_disk_is_moved_into_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    staged, target = tmp_path / "staged.db", tmp_path / "elsewhere" / "minibrain.db"
    staged.write_bytes(b"restored")
    target.parent.mkdir()

    def across(*_args: object) -> None:
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(backup_restore.os, "replace", across)
    backup_restore.Placement(tmp_path / "aside").put(staged, target)
    assert target.read_bytes() == b"restored" and not staged.exists()


def test_a_sqlite_restore_waits_for_minibrain_to_stop(fresh: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    fresh.home.mkdir(parents=True, exist_ok=True)
    database = backup_databases.sqlite_path(fresh.database_url)
    sqlite3.connect(database).execute("CREATE TABLE t (x)").connection.close()
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLD_OPEN, str(database)], stdout=subprocess.PIPE, stdin=subprocess.PIPE
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline() == b"open\n"
        monkeypatch.setattr(backup_databases, "running_processes", lambda: [holder.pid])
        with pytest.raises(BackupError, match="has this SQLite database open"):
            backup_restore.preflight(fresh, "sqlite", True)
    finally:
        holder.kill()
        holder.wait()
    backup_restore.preflight(fresh, "sqlite", True)


def test_backup_and_restore_errors_from_sqlite_or_the_final_check_end_in_one_line(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIBRAIN_HOME", str(harness.settings.home))

    def locked(*_args: object, **_kwargs: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(backup_create, "create_backup", locked)
    with pytest.raises(SystemExit, match=r"^minibrain backup: database is locked$"):
        cli.backup(argparse.Namespace(output=str(tmp_path / "b.tar"), with_master_key=True, with_base_models=False))
    archive = tmp_path / "a.tar"
    archive.write_bytes(b"")
    manifest = SimpleNamespace(minibrain="1", created_at="now", schema_revision="x", database="sqlite", not_copied=[])
    done = backup_restore.Restored(manifest=manifest, files=1, aside=[], checked=None, trusted=[])  # type: ignore[arg-type]
    monkeypatch.setattr(backup_restore, "restore_backup", lambda *_args, **_kwargs: done)
    monkeypatch.setattr(backup_restore, "check_restored", locked)
    with pytest.raises(SystemExit, match=r"^minibrain restore: the backup is in place, but checking it failed"):
        cli.restore(argparse.Namespace(archive=str(archive), force=True))
