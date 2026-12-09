import faulthandler
import io
import os
import secrets
import shutil
import signal
import socket
import tarfile
import tempfile
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

os.environ["MINIBRAIN_HOME"] = tempfile.mkdtemp(prefix="minibrain-tests-")
os.environ["MINIBRAIN_PII_MODEL"] = "none"
os.environ["HF_HUB_CACHE"] = tempfile.mkdtemp(prefix="minibrain-tests-hf-")

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from minibrain.app import create_app
from minibrain.artifacts import ArtifactStore
from minibrain.auth import join_tokens
from minibrain.auth.accounts import CSRF_HEADER, SESSION_COOKIE, create_local, csrf_for, find_local, start_session
from minibrain.auth.engine_calls import call_headers, call_token
from minibrain.auth.roles import Role
from minibrain.data.golden import golden_location
from minibrain.data.golden_rows import scoring_splits
from minibrain.data.names_models import MODEL_ENV, ready
from minibrain.gateway.standalone import create_gateway_app
from minibrain.jobs.queue import SqlJobQueue
from minibrain.ml.completion import Completion
from minibrain.models.gpu_book import GpuBook
from minibrain.models.gpus import Grant, NoGpuError
from minibrain.models.hardware import GIB, LOCAL_POOL, NodeReport
from minibrain.notifications.pressure import CoordinatorPressure
from minibrain.policy import PREFIX as POLICY_PREFIX
from minibrain.registry import models as registry_models
from minibrain.registry.compute import node_id
from minibrain.registry.db import migrate
from minibrain.registry.files import dataset_version_location
from minibrain.registry.models import GoldenSet, Job
from minibrain.registry.settings_store import write
from minibrain.serve.backend import CompletionRequest, Event
from minibrain.serve.engines import drain_engine
from minibrain.settings import DATABASE_FILE, Settings
from minibrain.tasks.examples import Example
from minibrain.tasks.rescore import GOLDEN_SET
from minibrain.tasks.service import version_contract
from minibrain.telemetry.prometheus import load_metrics_access
from minibrain.telemetry.setup import gateway_telemetry
from minibrain.worker import COORDINATOR_KINDS, MODULES, CoordinatorClient, Worker, WorkerConfig
from tests.fake_embedder import FakeEmbedder, fake_embedder
from tests.fake_hub import serve_hub
from tests.fake_provider import FakeProvider, fake_provider
from tests.fake_s3 import ACCESS_KEY, SECRET_KEY, FakeS3, fake_s3

POSTGRES = os.environ.get("MINIBRAIN_TEST_POSTGRES_URL")
TEST_NAMES_MODEL_ENV = "MINIBRAIN_TEST_PII_MODEL"
NO_POSTGRES = "set MINIBRAIN_TEST_POSTGRES_URL to run against Postgres"
needs_postgres = pytest.mark.skipif(not POSTGRES, reason=NO_POSTGRES)
LABELS = ("billing", "bug", "account", "feature")
ADMIN_EMAIL = "admin@example.com"
FOLDER = "folder"
BUCKET = "s3"
BOTH_STORES = "both_stores"
GATEWAY_TOKEN = secrets.token_urlsafe(32)
ENGINE_CALL_TOKEN = call_token(GATEWAY_TOKEN, LOCAL_POOL)
ENGINE_CALLS = call_headers(GATEWAY_TOKEN, LOCAL_POOL)
QUIET_DISK = 500 * GIB


def pytest_configure(config: pytest.Config) -> None:
    faulthandler.register(signal.SIGTERM, all_threads=True, chain=True)
    config.addinivalue_line("markers", f"{BOTH_STORES}: run the test against the folder store and an S3 bucket")


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if metafunc.definition.get_closest_marker(BOTH_STORES) and "store_kind" in metafunc.fixturenames:
        metafunc.parametrize("store_kind", [FOLDER, BUCKET])


@dataclass
class FakeBackend:
    output: str = "billing"
    requests: list[CompletionRequest] = field(default_factory=list)
    stopped: bool = True

    def complete(self, request: CompletionRequest) -> Completion:
        self.requests.append(request)
        return Completion(text=self.output, prompt_tokens=12, completion_tokens=2, stopped=self.stopped, seconds=0.01)

    def status(self) -> list[dict[str, Any]]:
        return []


def drained(events: Iterator[Event]) -> Completion:
    found = [event for event in events if isinstance(event, Completion)]
    return found[-1]


def sign_in(app: FastAPI, client: TestClient, email: str = ADMIN_EMAIL, role: Role | None = Role.ADMIN) -> TestClient:
    with app.state.sessions() as session:
        user = find_local(session, email) or create_local(session, email, email.split("@")[0].title(), Role.VIEWER)
        user.role = role.value if role is not None else None
        row, token = start_session(session, user, None, "pytest")
        session.commit()
        subject = f"session:{row.token_hash}"
    client.cookies.set(SESSION_COOKIE, token)
    client.headers[CSRF_HEADER] = csrf_for(app.state.csrf_key, subject)
    return client


@dataclass
class FrozenClock:
    moment: datetime
    ticks: float = 0.0

    def __call__(self) -> datetime:
        return self.moment

    def monotonic(self) -> float:
        return self.ticks

    def advance(self, **delta: float) -> None:
        step = timedelta(**delta)
        self.moment += step
        self.ticks += step.total_seconds()


class RoutedClient(TestClient):
    gateway: tuple[FastAPI, TestClient] | None = None

    def send(self, request: httpx2.Request, **kwargs: Any) -> httpx2.Response:
        if self.gateway is not None and request.url.path.startswith("/v1"):
            app, client = self.gateway
            app.state.gateway_config.poll(0)
            return client.send(request, **kwargs)
        return super().send(request, **kwargs)


@dataclass
class Harness:
    app: FastAPI
    client: TestClient
    settings: Settings
    backend: FakeBackend
    sessions: sessionmaker[Session]
    gateway: FastAPI
    store_kind: str = FOLDER
    joins: dict[str, str] = field(default_factory=dict)

    @property
    def queue(self) -> SqlJobQueue:
        return self.app.state.queue

    @property
    def token(self) -> str:
        return self.settings.secret("worker_token")

    @property
    def gateway_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.secret('gateway_token')}"}

    def person(self, role: Role | None, email: str | None = None) -> TestClient:
        name = email or f"{role.value if role is not None else 'nobody'}@example.com"
        return sign_in(self.app, TestClient(self.app), name, role)

    def watch_gateway(self) -> TestClient:
        state = self.gateway.state
        state.metrics_access = load_metrics_access()
        state.telemetry = gateway_telemetry(state.metrics_access, lambda: state.gateway_config.current().telemetry)
        state.gateway_config.poll(0)
        state.telemetry.refresh()
        return TestClient(self.gateway)

    def engine_ready(self, base: str, pool: str = "local") -> None:
        body = {"id": f"engine-{base}", "host": "coordinator-box", "url": f"http://127.0.0.1:9{len(base):03d}"}
        body |= {"engine": "transformers", "state": "ready", "base_model": base, "pool": pool}
        self.client.post("/internal/gateway/engines", json=body, headers=self.gateway_headers).raise_for_status()

    def use_backend(self, backend: Any) -> None:
        self.app.state.backend = backend
        self.gateway.state.backend = backend

    def flush_logs(self) -> int:
        return self.gateway.state.request_logs.flush() + self.app.state.request_logs.flush()

    def settle(self, rounds: int = 10) -> None:
        for _ in range(rounds):
            if not self.app.state.teardowns.run_once():
                return

    def worker_config(self, kinds: list[str] | None = None) -> WorkerConfig:
        config = WorkerConfig(api_url="http://testserver", token=self.token, home=self.settings.home / "worker")
        if kinds is not None:
            config.kinds = kinds
        return config

    def worker(self, kinds: list[str] | None = None, modules: dict[str, str] | None = None) -> Worker:
        if kinds and all(kind in COORDINATOR_KINDS for kind in kinds):
            runner = self.app.state.jobs.worker
            runner.modules = modules or MODULES
            return runner
        config = self.worker_config(kinds)
        return Worker(config, client=CoordinatorClient(config, http=self.client), modules=modules)

    def join_token(self, pool: str) -> str:
        if pool == "local":
            return self.token
        if pool not in self.joins:
            with self.sessions() as session:
                _, raw, _ = join_tokens.issue(session, pool, "pytest")
                session.commit()
            self.joins[pool] = raw
        return self.joins[pool]

    def internal(self, path: str, body: dict[str, Any]) -> Any:
        worker = body.get("worker", body)
        headers = {"Authorization": f"Bearer {self.join_token(str(worker.get('pool', 'local')))}"}
        return self.client.post(f"/internal/worker{path}", json=body, headers=headers)

    def claim(self, kinds: list[str], worker_id: str = "test-worker", pool: str = "local") -> dict[str, Any] | None:
        gpu_kinds = [kind for kind in kinds if kind not in COORDINATOR_KINDS]
        if gpu_kinds:
            worker = {"id": worker_id, "host": "test", "kinds": gpu_kinds, "gpus": 1, "pool": pool}
            found = self.internal("/check-in", {"worker": worker, "job": True}).json()["job"]
            if found is not None:
                return found
        if len(gpu_kinds) == len(kinds):
            return None
        return self.app.state.jobs.client.claim(0)

    def upload(self, data: bytes, kind: str, packing: str, name: str) -> str:
        client = CoordinatorClient(self.worker_config(), http=self.client)
        worker = Worker(self.worker_config(), client=client)
        stored = worker.store.put_stream(io.BytesIO(data))
        return client.upload(worker.store, stored.id, kind, packing, name)


class HeldEngines:
    def __init__(self, book: GpuBook, report: NodeReport) -> None:
        self.book = book
        self.report = report
        self.node = node_id(LOCAL_POOL, report.host)
        self.held: list[str] = []

    def grant(self, key: str) -> Grant | None:
        self.held.append(key)
        with self.book.sessions() as session:
            found = self.book.hosted(session, self.report, self.node, list(self.held))[key]
        if isinstance(found, str):
            self.held.remove(key)
            raise NoGpuError(found)
        return found

    def release(self, key: str) -> None:
        self.held.remove(key)
        with self.book.sessions() as session:
            self.book.hosted(session, self.report, self.node, list(self.held))


def engine_drain(http: Any, settings: Settings) -> Callable[[str, str, list[str], list[str]], dict[str, Any]]:
    def drain(url: str, pool: str, routes: list[str], adapters: list[str]) -> dict[str, Any]:
        headers = call_headers(settings.secret("gateway_token"), pool)
        return drain_engine(http, url, headers, routes, adapters)

    return drain


def gateway_of(client: TestClient, settings: Settings) -> TestClient:
    gateway = create_gateway_app(
        "http://testserver",
        settings.secret("gateway_token"),
        settings.home / "gateway",
        http=client,
        backend=FakeBackend(),
        background=False,
    )
    gateway.state.gateway_config.poll(0)
    return TestClient(gateway)


def wrong_label(expected: str, labels: tuple[str, ...]) -> str:
    return next(label for label in labels if label != expected)


def scored_splits(session: Session, store: ArtifactStore, job: Job) -> dict[str, list[Example]]:
    version = job.version
    if version is None:
        return {}
    chosen = job.params.get(GOLDEN_SET, version.golden_set_id)
    golden = session.get(GoldenSet, chosen) if chosen is not None else None
    data = version.dataset_version
    location = dataset_version_location(session, store, data) if data is not None and data.counts else None
    return scoring_splits(location, golden_location(session, store, golden) if golden is not None else None)


def scored_answers(harness: Harness, job_id: int, accuracy: float) -> dict[str, list[str]]:
    with harness.sessions() as session:
        job = session.get(Job, job_id)
        version = job.version if job is not None else None
        if job is None or version is None:
            raise RuntimeError(f"job {job_id} scores no version")
        labels = version_contract(version).labels or LABELS
        splits = scored_splits(session, harness.app.state.store, job)
    answers: dict[str, list[str]] = {}
    for name, rows in splits.items():
        right = round(len(rows) * accuracy)
        answers[name] = [
            row.expected if index < right else wrong_label(row.expected, labels) for index, row in enumerate(rows)
        ]
    return answers


def stored_bytes(store: ArtifactStore, artifact_id: str) -> bytes:
    with store.raw(artifact_id) as stream:
        return stream.read()


def tickets_csv(rows: int = 200) -> bytes:
    lines = ["text,category"]
    lines += [f"ticket {index} about {LABELS[index % 4]},{LABELS[index % 4]}" for index in range(rows)]
    return ("\n".join(lines) + "\n").encode()


def give_data(harness: "Harness", slug: str, data: bytes | None = None, name: str = "tickets.csv") -> dict[str, Any]:
    files = {"file": (name, data if data is not None else tickets_csv(), "text/csv")}
    source = harness.client.post("/api/sources", files=files).json()
    dataset = harness.client.post("/api/datasets", json={"name": slug, "source_id": source["id"]}).json()
    chosen = harness.client.put(f"/api/models/{slug}/dataset", json={"dataset": dataset["slug"]})
    chosen.raise_for_status()
    return chosen.json()


BLANK_DATASET = "blank"


def dataset_slugs(client: TestClient, headers: dict[str, str] | None = None) -> set[str]:
    return {item["slug"] for item in client.get("/api/datasets", headers=headers).json()}


def listed_dataset(client: TestClient, slug: str) -> dict[str, Any]:
    return next(item for item in client.get("/api/datasets").json() if item["slug"] == slug)


def listed_source(client: TestClient, source_id: int) -> dict[str, Any]:
    return next(item for item in client.get("/api/sources").json() if item["id"] == source_id)


def blank_dataset(client: TestClient, headers: dict[str, str] | None = None) -> str:
    if BLANK_DATASET in dataset_slugs(client, headers):
        return BLANK_DATASET
    files = {"file": ("blank.csv", b"id\n1\n", "text/csv")}
    source = client.post("/api/sources", files=files, headers=headers)
    source.raise_for_status()
    dataset = client.post(
        "/api/datasets", json={"name": BLANK_DATASET, "source_id": source.json()["id"]}, headers=headers
    )
    dataset.raise_for_status()
    return dataset.json()["slug"]


def fake_adapter() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        payload = b'{"r": 16}'
        info = tarfile.TarInfo("adapter_config.json")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("tried to reach the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    yield


def names_model_for_tests() -> Path | None:
    folder = os.environ.get(TEST_NAMES_MODEL_ENV, "").strip()
    return Path(folder).expanduser() if folder and ready(Path(folder).expanduser()) else None


@pytest.fixture
def presidio(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    folder = names_model_for_tests()
    if folder is None:
        pytest.skip(f"set {TEST_NAMES_MODEL_ENV} to a spaCy pipeline folder to run the real Presidio tests")
    monkeypatch.setenv(MODEL_ENV, str(folder))
    yield folder.name


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(home=tmp_path / "home", web_dist=tmp_path / "web")


@pytest.fixture
def provider() -> Iterator[FakeProvider]:
    with fake_provider() as fake:
        yield fake


@pytest.fixture
def embedder() -> Iterator[FakeEmbedder]:
    with fake_embedder() as found:
        yield found


@pytest.fixture
def postgres() -> Iterator[str]:
    url = POSTGRES
    if url is None:
        pytest.skip(NO_POSTGRES)
    name = f"minibrain_{uuid.uuid4().hex[:8]}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'create database "{name}"'))
    yield url.rsplit("/", 1)[0] + f"/{name}"
    with admin.connect() as connection:
        connection.execute(text(f'drop database "{name}" with (force)'))
    admin.dispose()


@pytest.fixture
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, harness: "Harness") -> Iterator[Path]:
    with harness.sessions() as session:
        write(session, f"{POLICY_PREFIX}model_sources", "any")
        session.commit()
    with serve_hub(tmp_path / "hub") as (root, port):
        monkeypatch.setenv("MINIBRAIN_HF_ENDPOINT", f"http://127.0.0.1:{port}")
        monkeypatch.delenv("MINIBRAIN_OFFLINE", raising=False)
        monkeypatch.delenv("HF_TOKEN", raising=False)
        yield root


@pytest.fixture
def store_kind() -> str:
    return FOLDER


@pytest.fixture(scope="session")
def moto() -> Iterator[FakeS3]:
    with fake_s3() as server:
        yield server


def storage_body(server: FakeS3, bucket: str) -> dict[str, Any]:
    return {
        "kind": BUCKET,
        "endpoint": server.endpoint,
        "bucket": bucket,
        "prefix": "minibrain",
        "region": "",
        "access_key": ACCESS_KEY,
        "secret": SECRET_KEY,
    }


def use_bucket(harness: Harness, server: FakeS3) -> str:
    bucket = f"minibrain-{secrets.token_hex(6)}"
    server.bucket(bucket)
    harness.client.put("/api/settings/storage", json=storage_body(server, bucket)).raise_for_status()
    if not harness.app.state.store.writes_remote:
        raise RuntimeError(f"storage did not switch to {bucket}")
    return bucket


@pytest.fixture(scope="session")
def migrated_database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("template") / DATABASE_FILE
    migrate(f"sqlite:///{path}")
    return path


def seed_database(settings: Settings, template: Path) -> None:
    if settings.database is not None:
        return
    for source in template.parent.glob(f"{template.name}*"):
        shutil.copyfile(source, settings.home / source.name)


@pytest.fixture
def harness(
    settings: Settings, store_kind: str, migrated_database: Path, request: pytest.FixtureRequest
) -> Iterator[Harness]:
    settings.home.mkdir(parents=True)
    seed_database(settings, migrated_database)
    backend = FakeBackend()
    app = create_app(settings=settings, backend=backend, background=False, config_max_age=0)
    with RoutedClient(app) as client:
        sign_in(app, client)
        token = settings.secret("gateway_token")
        gateway = create_gateway_app(
            "http://testserver", token, settings.home / "gateway", http=client, backend=backend, background=False
        )
        with TestClient(gateway) as routed:
            client.gateway = (gateway, routed)
            found = Harness(
                app=app,
                client=client,
                settings=settings,
                backend=backend,
                sessions=app.state.sessions,
                gateway=gateway,
                store_kind=store_kind,
            )
            if store_kind == BUCKET:
                use_bucket(found, request.getfixturevalue("moto"))
            yield found


@pytest.fixture
def clock(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> FrozenClock:
    found = FrozenClock(datetime.now(UTC))

    class Frozen:
        @staticmethod
        def now(_tz: tzinfo | None = None) -> datetime:
            return found.moment

    monkeypatch.setattr(registry_models, "datetime", Frozen)
    monkeypatch.setattr(harness.app.state.gpus, "clock", found.monotonic)
    return found


@pytest.fixture
def pressure(harness: Harness) -> Iterator[CoordinatorPressure]:
    found: CoordinatorPressure = harness.app.state.pressure
    found.free_disk = lambda: QUIET_DISK
    yield found
