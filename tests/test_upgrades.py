import hashlib
import shutil
import stat
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from minibrain import cli
from minibrain.app import create_app
from minibrain.auth.passwords import hash_password
from minibrain.backup import upgrade
from minibrain.backup.databases import head_revision, sqlite_path
from minibrain.backup.upgrade import (
    KEEP,
    POSTGRES_NOTE,
    PREFIX,
    SKIP_ENV,
    UpgradeBackupError,
    backup_before_upgrade,
    backups_folder,
    current_revision,
    kept_backups,
    migrate_safely,
    pending,
)
from minibrain.base_models import QWEN3_0_6B
from minibrain.models.health import content_hash
from minibrain.registry.db import MIGRATIONS, make_engine, migrate
from minibrain.registry.service import token_digest
from minibrain.settings import DATABASE_SIDE_FILES, Settings
from minibrain.tasks.contracts import label_set
from minibrain.tasks.examples import USER, Turn, encode_turns
from minibrain.versions import running
from minibrain.worker import CoordinatorClient, Worker, WorkerConfig
from tests.conftest import POSTGRES, FakeBackend, fake_adapter, gateway_of, needs_postgres, sign_in
from tests.test_worker import FAKE


@dataclass(frozen=True)
class Release:
    version: str
    revision: str


PREVIOUS = Release("0.2.0", "0071")
MOMENT = datetime(2026, 11, 20, 12, 0)
ADMIN = "admin@example.com"
PASSWORD = "an upgrade keeps this"
KEY = "mb_" + "upgrade" * 6
BASE = "qwen3-0.6b"
SLUG = "support-triage"
LABELS = ["billing", "bug"]
GRADERS = [{"name": "label_accuracy"}]
WEIGHTS = {"config.json": b'{"architectures": ["Qwen3ForCausalLM"]}', "model.safetensors": b"weights" * 300}
FILES = [
    {"path": path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()} for path, data in WEIGHTS.items()
]
MAPPING_SQL = 'SELECT CAST("text" AS VARCHAR) AS input, CAST("label" AS VARCHAR) AS label FROM tickets'
CHAT = {"model": SLUG, "messages": [{"role": "user", "content": "I was charged twice"}]}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def at_revision(url: str, revision: str) -> None:
    engine = make_engine(url, foreign_keys=False)
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["engine"] = engine
    command.upgrade(config, revision)
    engine.dispose()


def placeholder(column: sa.Column) -> Any:
    kind = column.type
    if isinstance(kind, sa.JSON):
        return {}
    if isinstance(kind, sa.DateTime):
        return MOMENT
    if isinstance(kind, sa.Boolean):
        return False
    if isinstance(kind, sa.Integer):
        return 0
    if isinstance(kind, sa.Float | sa.Numeric):
        return 0.0
    return ""


def required(column: sa.Column) -> bool:
    generated = column.primary_key and isinstance(column.type, sa.Integer)
    return not column.nullable and column.server_default is None and not generated


class OldRows:
    def __init__(self, connection: sa.Connection, revision: str) -> None:
        self.connection = connection
        self.revision = revision
        self.tables = sa.MetaData()
        self.tables.reflect(bind=connection)

    def add(self, name: str, values: dict[str, Any]) -> None:
        table = self.tables.tables[name]
        unknown = sorted(set(values) - set(table.columns.keys()))
        if unknown:
            raise KeyError(f"{name} has no column {', '.join(unknown)} at revision {self.revision}")
        row = {column.name: placeholder(column) for column in table.columns if required(column)} | values
        self.connection.execute(table.insert().values(row))


def metrics(accuracy: float) -> dict[str, Any]:
    scores = [{"grader": "label_accuracy", "version": 1, "metric": "label_accuracy", "value": accuracy}]
    split = {"examples": 10, "invalid_rate": 0.0, "scores": scores, "reports": {}, "mistakes": []}
    timing = {"latency": {"p50_ms": 40.0, "p95_ms": 60.0}, "prompt_tokens": 42, "device": "cpu"}
    return timing | {"decoding": "constrained", "eval": split}


def account_rows(rows: OldRows) -> None:
    admin = {"id": 1, "email": ADMIN, "name": "Admin", "source": "local", "subject": ADMIN, "role": "admin"}
    rows.add("users", admin | {"groups": [], "password_hash": hash_password(PASSWORD)})
    rows.add("api_keys", {"id": 1, "name": "Support app", "prefix": KEY[:10], "digest": token_digest(KEY)})
    rows.add("api_key_scopes", {"key_id": 1, "model_id": 1})


def base_rows(rows: OldRows) -> None:
    source = {"repo": "Qwen/Qwen3-0.6B", "revision": "c1899de289a04d12100db370d81485cdf75e47ca"}
    licence = {"license": "apache-2.0", "license_ack_by": ADMIN, "license_ack_at": MOMENT}
    stored = {"files": FILES, "size_bytes": sum(len(data) for data in WEIGHTS.values()), "store": "folder"}
    tokens = {"template_kwargs": {"enable_thinking": False}, "stop_tokens": ["<|im_end|>", "<|endoftext|>"]}
    base = {"id": BASE, "source": "download", "name": "Qwen3 0.6B", "tags": [], "status": "available"}
    rows.add("base_models", base | source | licence | stored | tokens | {"verified": True})


def tickets() -> list[tuple[str, str]]:
    return [(f"I was charged twice for order {index}", "billing") for index in range(25)] + [
        (f"The app crashes on screen {index}", "bug") for index in range(25)
    ]


def tickets_csv() -> bytes:
    return ("text,label\n" + "".join(f"{text},{label}\n" for text, label in tickets())).encode()


def tickets_parquet(folder: Path) -> bytes:
    target = folder / "rows.parquet"
    rows = [
        (encode_turns([Turn(USER, text)]), text, label, "eval" if index % 5 == 0 else "train")
        for index, (text, label) in enumerate(tickets())
    ]
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE rows (messages VARCHAR, input VARCHAR, expected VARCHAR, split VARCHAR)")
        connection.executemany("INSERT INTO rows VALUES (?, ?, ?, ?)", rows)
        connection.execute(f"COPY rows TO '{target}' (FORMAT parquet)")
    return target.read_bytes()


def stored(home: Path, data: bytes) -> str:
    artifact = sha(data)
    target = home / "artifacts" / artifact[:2] / artifact
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return artifact


@dataclass(frozen=True)
class Artifacts:
    upload: str
    rows: str
    adapter: str


def artifact_files(home: Path) -> Artifacts:
    return Artifacts(stored(home, tickets_csv()), stored(home, tickets_parquet(home)), stored(home, fake_adapter()))


def data_rows(rows: OldRows, artifacts: Artifacts) -> None:
    files = ((artifacts.upload, "upload", "file", tickets_csv()), (artifacts.rows, "dataset_version", "file", b""))
    for artifact, kind, packing, _ in files:
        rows.add("artifacts", {"id": artifact, "kind": kind, "packing": packing, "name": f"{kind}.bin", "size": 1})
    rows.add("artifacts", {"id": artifacts.adapter, "kind": "adapter", "packing": "tar", "name": "adapter", "size": 1})
    upload = {"id": 1, "name": "tickets.csv", "filename": "tickets.csv", "table_name": "tickets", "kind": "upload"}
    rows.add("sources", upload | {"format": "csv", "artifact_id": artifacts.upload, "size": len(tickets_csv())})
    mapping = {"template": {"input_column": "text", "label_column": "label"}, "sql": MAPPING_SQL}
    rows.add("datasets", {"id": 1, "slug": "tickets", "name": "Tickets", "source_id": 1} | mapping)
    rows.add("dataset_sources", {"dataset_id": 1, "source_id": 1})
    counted = {"counts": {"train": 40, "eval": 10}, "labels": LABELS, "rows": 50, "size": 4096, "saved": True}
    version = {"id": 1, "dataset_id": 1, "number": 1, "hash": "d" * 64, "artifact_id": artifacts.rows}
    rows.add("dataset_versions", version | counted)


def model_rows(rows: OldRows, adapter: str) -> None:
    contract = label_set(LABELS).as_dict()
    task = {"preset": "classify", "base_model": BASE, "contract": contract, "instructions": "Sort the ticket."}
    scoring = {"graders": GRADERS, "promotion": {"thresholds": [], "beats_live": True}, "dataset_id": 1}
    live = {"current_version": 2, "first_live_at": MOMENT}
    rows.add(
        "models",
        {"id": 1, "slug": SLUG, "name": "Support Triage", "last_version": 2, "tags": []} | task | scoring | live,
    )
    rows.add("deployments", {"id": 1, "model_id": 1, "base": BASE, "pool": "local", "replicas": 1})
    shared = {"model_id": 1, "contract": contract, "contract_number": 1, "shots": [], "graders": GRADERS}
    shared |= {"instructions": "Sort the ticket.", "base_model": BASE, "status": "ready", "dataset_version_id": 1}
    prompt = {"id": 1, "number": 1, "kind": "prompt", "recipe": {}, "metrics": metrics(0.5), "score": 0.5}
    rows.add("versions", shared | prompt)
    recipe = {"rank": 8, "alpha": 16, "learning_rate": 0.0002, "epochs": 1, "max_rows": 3000}
    trained = {"adapter_artifact_id": adapter, "base_hash": content_hash(FILES), "live_at": MOMENT, "recipe": recipe}
    rows.add(
        "versions", shared | trained | {"id": 2, "number": 2, "kind": "lora", "metrics": metrics(0.9), "score": 0.9}
    )


def job_rows(rows: OldRows, adapter: str) -> None:
    job = {"id": 1, "kind": "train", "model_id": 1, "version_id": 2, "params": {"slug": SLUG, "number": 2}}
    names = {"model_slug": SLUG, "model_name": "Support Triage", "version_number": 2}
    times = {"run_after": MOMENT, "started_at": MOMENT, "finished_at": MOMENT + timedelta(minutes=5)}
    done = {"status": "succeeded", "attempt": 1, "max_attempts": 3, "progress": 1.0, "outputs": {"adapter": adapter}}
    rows.add("jobs", job | names | times | done)


def traffic_rows(rows: OldRows) -> None:
    for index, status in enumerate((200, 200, 422), start=1):
        answered = {"status": status, "latency_ms": 40.0, "prompt_tokens": 20, "completion_tokens": 2}
        served = {"key_id": 1, "model_id": 1, "model": SLUG, "version": 2, "model_slug": SLUG}
        rows.add("request_logs", {"id": index, "at": MOMENT + timedelta(minutes=index)} | served | answered)
    said = {"input": "I was charged twice", "input_key": sha(b"I was charged twice"), "output": "bug"}
    review = {"rating": "down", "correction": "billing", "status": "pending", "origin": "api", "key_id": 1}
    rows.add("feedback", {"id": 1, "model_id": 1, "version": 2, "response_id": "chatcmpl-1"} | said | review)
    for index, action in enumerate(("model.create", "model.promote"), start=1):
        event = {"id": index, "at": MOMENT, "actor": ADMIN, "action": action, "target": SLUG, "detail": {}}
        rows.add("audit_events", event | {"actor_id": 1})


def fill(url: str, revision: str, artifacts: Artifacts) -> None:
    engine = make_engine(url, foreign_keys=False)
    with engine.begin() as connection:
        rows = OldRows(connection, revision)
        account_rows(rows)
        base_rows(rows)
        data_rows(rows, artifacts)
        model_rows(rows, artifacts.adapter)
        job_rows(rows, artifacts.adapter)
        traffic_rows(rows)
    engine.dispose()


def previous_install(settings: Settings) -> None:
    folder = settings.home / "models" / BASE
    folder.mkdir(parents=True)
    for path, data in WEIGHTS.items():
        (folder / path).write_bytes(data)
    at_revision(settings.database_url, PREVIOUS.revision)
    fill(settings.database_url, PREVIOUS.revision, artifact_files(settings.home))


@pytest.fixture
def previous(settings: Settings) -> Settings:
    previous_install(settings)
    return settings


@contextmanager
def started(settings: Settings) -> Iterator[tuple[FastAPI, TestClient]]:
    app = create_app(settings=settings, backend=FakeBackend(), background=False, config_max_age=0)
    with TestClient(app) as client:
        yield app, client


def count(settings: Settings, table: str) -> int:
    engine = sa.create_engine(settings.database_url)
    with engine.connect() as connection:
        found = connection.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
    engine.dispose()
    return int(found)


def rolled_back(settings: Settings, backup: Path) -> None:
    database = sqlite_path(settings.database_url)
    database.replace(database.with_name("minibrain-upgraded.db"))
    for side in DATABASE_SIDE_FILES:
        database.with_name(database.name + side).unlink(missing_ok=True)
    shutil.copy2(backup, database)


def schema_of(url: str) -> dict[str, list[str]]:
    engine = sa.create_engine(url)
    with engine.connect() as connection:
        inspector = sa.inspect(connection)
        tables = inspector.get_table_names()
        found = {name: sorted(column["name"] for column in inspector.get_columns(name)) for name in tables}
    engine.dispose()
    return found


def fresh_schema(folder: Path, revision: str) -> dict[str, list[str]]:
    url = f"sqlite:///{folder / 'fresh.db'}"
    at_revision(url, revision)
    return schema_of(url)


def only_backup(settings: Settings) -> Path:
    [archive] = kept_backups(backups_folder(settings))
    return archive


def test_an_install_of_the_previous_release_upgrades_keeps_its_data_serves_and_trains(
    previous: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert pending(previous.database_url) == PREVIOUS.revision
    with started(previous) as (app, client):
        archive = only_backup(previous)
        said = f"minibrain: backed up the database before migrating it to v{running()}: {archive}"
        assert said in capsys.readouterr().err
        assert current_revision(previous.database_url) == head_revision()
        assert client.post("/api/auth/login", json={"email": ADMIN, "password": PASSWORD}).status_code == 200
        sign_in(app, client, ADMIN)
        engine = {
            "id": "e-1",
            "host": "box",
            "url": "http://127.0.0.1:9001",
            "engine": "transformers",
            "state": "ready",
        }
        engine |= {"base_model": QWEN3_0_6B.key, "pool": "local"}
        gateway = {"Authorization": f"Bearer {previous.secret('gateway_token')}"}
        assert client.post("/internal/gateway/engines", json=engine, headers=gateway).status_code == 200
        [model] = [item for item in client.get("/api/models").json() if item["key"] == SLUG]
        assert (model["deployment"]["state"], model["deployment"]["versions"]) == ("running", [2])
        versions = client.get(f"/api/models/{SLUG}/versions").json()
        assert [(item["number"], item["status"], item["kind"]) for item in versions] == [
            (2, "ready", "lora"),
            (1, "ready", "prompt"),
        ]
        assert versions[0]["held_out"]["scores"][0]["value"] == 0.9
        assert client.get("/api/requests").json()["items"][0]["key_name"] == "Support app"
        assert client.get("/api/feedback").json()["total"] == 1
        assert "model.promote" in {event["action"] for event in client.get("/api/audit").json()["events"]}
        assert client.get("/api/jobs").json()["items"][0]["status"] == "succeeded"
        answer = gateway_of(client, previous).post(
            "/v1/chat/completions", json=CHAT, headers={"Authorization": f"Bearer {KEY}"}
        )
        assert answer.status_code == 200, answer.text
        trained = client.post(f"/api/models/{SLUG}/versions", json={"kind": "lora", "max_rows": 100, "rank": 8})
        assert trained.status_code == 201, trained.text
        config = WorkerConfig(api_url="http://testserver", token=previous.secret("worker_token"), home=previous.home)
        assert Worker(config, client=CoordinatorClient(config, http=client), modules=FAKE).run_once()
        job = client.get("/api/jobs", params={"kind": "train"}).json()["items"][0]
        assert (job["version"], job["status"]) == (3, "succeeded")
    copy = Settings(home=previous.home, web_dist=previous.web_dist, database=f"sqlite:///{archive}")
    assert current_revision(copy.database_url) == PREVIOUS.revision
    assert (archive.suffix, count(copy, "versions"), stat.S_IMODE(archive.stat().st_mode)) == (".db", 2, 0o600)


def test_rolling_back_puts_the_database_back_at_the_previous_releases_schema(
    previous: Settings, tmp_path: Path
) -> None:
    with started(previous):
        backup = only_backup(previous)
    assert count(previous, "deployments") == 1
    artifacts = sorted(path.name for path in (previous.home / "artifacts").rglob("*") if path.is_file())
    rolled_back(previous, backup)
    assert current_revision(previous.database_url) == PREVIOUS.revision
    assert schema_of(previous.database_url) == fresh_schema(tmp_path, PREVIOUS.revision)
    at_revision(previous.database_url, PREVIOUS.revision)
    assert current_revision(previous.database_url) == PREVIOUS.revision
    tables = ("versions", "request_logs", "feedback", "audit_events")
    assert [count(previous, table) for table in tables] == [2, 3, 1, 2]
    engine = sa.create_engine(previous.database_url)
    with engine.connect() as connection:
        live = connection.execute(
            sa.text("SELECT d.pool, m.current_version FROM models m JOIN deployments d ON d.model_id = m.id")
        ).one()
    engine.dispose()
    assert tuple(live) == ("local", 2)
    assert sorted(path.name for path in (previous.home / "artifacts").rglob("*") if path.is_file()) == artifacts


def test_nothing_to_migrate_takes_no_backup(settings: Settings) -> None:
    settings.home.mkdir(parents=True)
    said: list[str] = []
    assert migrate_safely(settings, said.append) is None
    assert migrate_safely(settings, said.append) is None
    assert said == [] and not backups_folder(settings).exists()


def test_a_failed_backup_refuses_to_migrate_and_says_how_to_go_on(
    previous: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    backups_folder(previous).write_text("not a folder")
    with pytest.raises(UpgradeBackupError) as refused:
        migrate_safely(previous)
    told = str(refused.value)
    assert f"from revision {PREVIOUS.revision} to v{running()} failed, so nothing was migrated" in told
    assert told.endswith(f"start once with {SKIP_ENV}=0")
    assert current_revision(previous.database_url) == PREVIOUS.revision
    monkeypatch.setenv("MINIBRAIN_HOME", str(previous.home))
    monkeypatch.setattr(sys, "argv", ["minibrain", "audit", "verify"])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == told
    monkeypatch.setenv(SKIP_ENV, "0")
    said: list[str] = []
    assert migrate_safely(previous, said.append) is None
    assert said == [f"minibrain: migrating the database to v{running()} without a backup first ({SKIP_ENV}=0)"]
    assert current_revision(previous.database_url) == head_revision()


def test_only_the_last_backups_before_upgrades_are_kept(settings: Settings) -> None:
    settings.home.mkdir(parents=True)
    migrate(settings.database_url)
    folder = backups_folder(settings)
    folder.mkdir()
    (folder / "mine.db").write_bytes(b"kept")
    taken = [backup_before_upgrade(settings, MOMENT + timedelta(days=day)) for day in range(KEEP + 2)]
    assert kept_backups(folder) == taken[-KEEP:]
    assert (folder / "mine.db").read_bytes() == b"kept"
    assert all(path.name.startswith(PREFIX) for path in taken)


def test_postgres_is_migrated_without_a_backup_and_says_to_use_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(home=tmp_path / "home", web_dist=tmp_path / "web", database="postgresql+psycopg://u:p@db/x")
    migrated: list[str] = []
    monkeypatch.setattr(upgrade, "pending", lambda url: PREVIOUS.revision)
    monkeypatch.setattr(upgrade, "migrate", migrated.append)
    said: list[str] = []
    assert migrate_safely(settings, said.append) is None
    assert said == [POSTGRES_NOTE] and migrated == [settings.database_url]
    assert not backups_folder(settings).exists()


@pytest.fixture
def empty_postgres() -> Iterator[str]:
    assert POSTGRES is not None
    name = f"minibrain_{uuid.uuid4().hex[:8]}"
    admin = sa.create_engine(POSTGRES, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(sa.text(f'create database "{name}"'))
    yield POSTGRES.rsplit("/", 1)[0] + f"/{name}"
    with admin.connect() as connection:
        connection.execute(sa.text(f'drop database "{name}" with (force)'))
    admin.dispose()


@needs_postgres
def test_a_postgres_database_of_the_previous_release_migrates_with_the_note(
    empty_postgres: str, tmp_path: Path
) -> None:
    settings = Settings(home=tmp_path / "home", web_dist=tmp_path / "web", database=empty_postgres)
    at_revision(empty_postgres, PREVIOUS.revision)
    said: list[str] = []
    assert migrate_safely(settings, said.append) is None
    assert said == [POSTGRES_NOTE] and current_revision(empty_postgres) == head_revision()


def test_two_backups_in_the_same_second_keep_both(settings: Settings) -> None:
    settings.home.mkdir(parents=True)
    migrate(settings.database_url)
    first, second = (backup_before_upgrade(settings, MOMENT) for _ in range(2))
    assert first != second and first.is_file() and second.is_file()
    assert not [path for path in backups_folder(settings).iterdir() if path.name.endswith(".partial")]
