import base64
import io
import json
import logging
import secrets
import tarfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import MetaData, select

from minibrain import shared_secrets, siem
from minibrain.api.deps import local_node
from minibrain.auth.accounts import SESSION_COOKIE, find_local, set_password
from minibrain.backup.create import create_backup
from minibrain.config_export import export, render
from minibrain.encryption.keys import key_file
from minibrain.policy import load as load_policy
from minibrain.recent_logs import RECENT
from minibrain.registry.audit_chain import seal_all
from minibrain.registry.models import AuditEvent, Job, JobStatus
from minibrain.telemetry.prometheus import SCRAPE_CREDENTIAL_ENV, load_metrics_access
from minibrain.telemetry.usage import payload
from tests.conftest import ADMIN_EMAIL, Harness, sign_in
from tests.fake_provider import Failure, FakeProvider
from tests.test_accounts import csrf
from tests.test_flow import SLUG, create_on_data
from tests.test_observability import scraped
from tests.test_reference_models import allow, reference_body, run_job, score

PASSWORD = f"Correct horse {secrets.token_hex(6)} staple"
CONNECTION_SECRET = f"warehouse-{secrets.token_hex(10)}"
NEW_CONNECTION_SECRET = f"rotated-{secrets.token_hex(10)}"
PROVIDER_KEY = f"sk-test-{secrets.token_hex(12)}"
BUCKET_SECRET = f"bucket-{secrets.token_hex(12)}"
COLLECTOR_TOKEN = f"collector-{secrets.token_hex(12)}"
FORGED_KEY = f"mb_{secrets.token_urlsafe(24)}"
SCRAPE_TOKEN = f"scrape-{secrets.token_hex(12)}"
WAREHOUSE = {
    "name": "Warehouse",
    "kind": "postgres",
    "host": "127.0.0.1",
    "port": 9,
    "database": "analytics",
    "user": "reader",
    "ssl_mode": "disable",
}
BUCKET = {
    "kind": "s3",
    "endpoint": "http://127.0.0.1:9",
    "bucket": "backups",
    "prefix": "minibrain",
    "region": "",
    "access_key": "AKIAEXAMPLE",
    "secret": BUCKET_SECRET,
}


@dataclass
class Flow:
    harness: Harness
    secrets: dict[str, str] = field(default_factory=dict)
    replies: list[tuple[str, str]] = field(default_factory=list)
    logs: str = ""

    def kept(self, label: str, reply: Response) -> Response:
        self.replies.append((label, reply.text))
        return reply

    def call(self, method: str, path: str, client: TestClient | None = None, **extra: Any) -> Response:
        return self.kept(f"{method} {path}", (client or self.harness.client).request(method, path, **extra))


def connections(flow: Flow) -> None:
    created = flow.call("POST", "/api/connections", json=WAREHOUSE | {"secret": CONNECTION_SECRET})
    assert created.status_code == 201, created.text
    found = created.json()["id"]
    flow.call("POST", f"/api/connections/{found}/test")
    flow.call("POST", "/api/connections/test", json=WAREHOUSE | {"secret": CONNECTION_SECRET})
    flow.call("PUT", f"/api/connections/{found}", json=WAREHOUSE | {"secret": NEW_CONNECTION_SECRET})
    flow.call("GET", "/api/connections")
    flow.call("GET", f"/api/connections/{found}/tables")


def provider_calls(flow: Flow, fake: FakeProvider) -> None:
    allow(flow.harness)
    created = flow.call("POST", "/api/reference-models", json=reference_body(fake, key=PROVIDER_KEY))
    assert created.status_code == 201, created.text
    found = created.json()["id"]
    flow.call("POST", f"/api/reference-models/{found}/test")
    fake.always = Failure(401, f"Incorrect API key provided: {PROVIDER_KEY}")
    flow.call("POST", f"/api/reference-models/{found}/test")
    flow.call("POST", "/api/reference-models/test", json=reference_body(fake, key=PROVIDER_KEY))
    score(flow.harness, found)
    run_job(flow.harness)
    with flow.harness.sessions() as session:
        failed = session.scalars(select(Job.id).where(Job.status == JobStatus.FAILED)).all()
    assert failed, "the reference run should fail on the refused key"
    for job in failed:
        flow.call("GET", f"/api/jobs/{job}")
        flow.call("GET", f"/api/jobs/{job}/events")
    flow.call("GET", f"/api/models/{SLUG}/reference-runs")
    flow.call("GET", "/api/reference-models")


def api_keys(flow: Flow) -> None:
    created = flow.harness.client.post("/api/keys", json={"name": "app", "models": [{"kind": "custom", "key": SLUG}]})
    assert created.status_code == 201, created.text
    flow.secrets["api key"] = created.json()["secret"]
    bearer = {"Authorization": f"Bearer {flow.secrets['api key']}"}
    flow.call("POST", f"/api/models/{SLUG}/deploy", json={"deployed": True})
    chat = {"model": SLUG, "messages": [{"role": "user", "content": "I was charged twice"}]}
    flow.call("POST", "/v1/chat/completions", headers=bearer, json=chat)
    flow.call("POST", "/v1/chat/completions", headers={"Authorization": f"Bearer {FORGED_KEY}"}, json=chat)
    flow.call("GET", "/v1/models", headers={"Authorization": f"Bearer {FORGED_KEY}"})
    flow.call("GET", "/api/models", headers=bearer)
    flow.call("GET", "/api/models", headers={"Authorization": f"Bearer {FORGED_KEY}"})
    flow.harness.flush_logs()
    flow.call("GET", "/api/requests")
    flow.call("GET", "/api/keys")
    flow.call("DELETE", f"/api/keys/{created.json()['id']}")


def sign_ins(flow: Flow) -> None:
    with flow.harness.sessions() as session:
        user = find_local(session, ADMIN_EMAIL)
        assert user is not None
        set_password(session, user, PASSWORD)
        session.commit()
    browser = TestClient(flow.harness.app, base_url="https://testserver")
    flow.call("POST", "/api/auth/login", browser, json={"email": ADMIN_EMAIL, "password": f"x{PASSWORD}"})
    signed = flow.call("POST", "/api/auth/login", browser, json={"email": ADMIN_EMAIL, "password": PASSWORD})
    assert signed.status_code == 200, signed.text
    flow.secrets["session token"] = browser.cookies[SESSION_COOKIE]
    flow.call("GET", "/api/me", browser)
    change = {"current_password": PASSWORD, "password": PASSWORD + "!"}
    flow.call("POST", "/api/me/password", browser, json=change, headers=csrf(browser))


def settings_with_secrets(flow: Flow) -> None:
    flow.call("POST", "/api/settings/storage/test", json=BUCKET)
    flow.call("PUT", "/api/settings/storage", json=BUCKET)
    headers = flow.call("PUT", "/api/policies/otel_headers", json={"value": f"Authorization=Bearer {COLLECTOR_TOKEN}"})
    assert headers.status_code == 200, headers.text
    flow.call("GET", "/api/policies")
    flow.call("GET", "/api/system/install")
    flow.call("GET", "/api/settings/storage")


def master_key_forms(harness: Harness) -> dict[str, str]:
    lines = [line.strip() for line in key_file(harness.settings).path.read_text().splitlines() if line.strip()]
    found = {f"master key line {index}": line for index, line in enumerate(lines)}
    return found


def known(flow: Flow) -> dict[str, str]:
    harness = flow.harness
    tokens = {name: harness.settings.secret(name) for name in shared_secrets.TOKENS}
    plain = {
        "password": PASSWORD,
        "replaced connection password": CONNECTION_SECRET,
        "new connection password": NEW_CONNECTION_SECRET,
        "provider key": PROVIDER_KEY,
        "bucket secret": BUCKET_SECRET,
        "collector token": COLLECTOR_TOKEN,
        "forged key": FORGED_KEY,
        "scrape token": SCRAPE_TOKEN,
    }
    return flow.secrets | tokens | plain | master_key_forms(harness)


@pytest.fixture
def flow(
    harness: Harness, provider: FakeProvider, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> Flow:
    caplog.set_level(logging.DEBUG)
    found = Flow(harness)
    monkeypatch.setenv(SCRAPE_CREDENTIAL_ENV, SCRAPE_TOKEN)
    scraped(harness, load_metrics_access())
    create_on_data(harness)
    connections(found)
    provider_calls(found, provider)
    api_keys(found)
    settings_with_secrets(found)
    sign_ins(found)
    sign_in(harness.app, harness.client)
    found.secrets = known(found)
    formatter = logging.Formatter("%(name)s %(levelname)s %(message)s")
    found.logs = "\n".join(formatter.format(record) for record in caplog.records) + RECENT.text()
    return found


def shown_in(text: str, values: dict[str, str]) -> list[str]:
    return sorted(
        name for name, value in values.items() if value and (value in text or json.dumps(value)[1:-1] in text)
    )


def test_secrets_never_reach_the_logs(flow: Flow) -> None:
    assert flow.logs.count("\n") > 10
    assert shown_in(flow.logs, flow.secrets) == []


def test_secrets_never_reach_a_response(flow: Flow) -> None:
    errors = [(label, text) for label, text in flow.replies if '"detail"' in text or '"error"' in text]
    assert len(errors) >= 5
    leaked = {label: shown_in(text, flow.secrets) for label, text in flow.replies if shown_in(text, flow.secrets)}
    assert leaked == {}


def table_rows(harness: Harness) -> dict[str, str]:
    meta = MetaData()
    with harness.sessions() as session:
        bind = session.get_bind()
        meta.reflect(bind)
        return {
            table.name: json.dumps([list(row) for row in session.execute(table.select())], default=str)
            for table in meta.sorted_tables
        }


def test_secrets_never_reach_the_database_in_plain_text(flow: Flow) -> None:
    tables = table_rows(flow.harness)
    assert {"audit_events", "job_events", "jobs", "request_logs"} <= set(tables)
    assert json.loads(tables["audit_events"])
    leaked = {name: shown_in(text, flow.secrets) for name, text in tables.items() if shown_in(text, flow.secrets)}
    assert leaked == {}


def written_files(home: Path) -> Iterator[Path]:
    for path in sorted(home.rglob("*")):
        relative = path.relative_to(home).parts
        if path.is_file() and relative[0] not in ("keys", "secrets"):
            yield path


def test_secrets_never_reach_a_file_but_the_key_and_token_files(flow: Flow) -> None:
    files = list(written_files(flow.harness.settings.home))
    assert files
    leaked = {
        str(path.relative_to(flow.harness.settings.home)): shown_in(path.read_bytes().decode("latin-1"), flow.secrets)
        for path in files
    }
    assert {name: found for name, found in leaked.items() if found} == {}


NEVER_STORED = frozenset({"password", "session token", "bucket secret", "replaced connection password"})


def test_diagnostics_scrub_every_secret_even_one_a_library_logged(flow: Flow) -> None:
    logger = logging.getLogger("minibrain.connections")
    for name, value in flow.secrets.items():
        logger.error("could not connect with %s %s to postgresql://reader:%s@db/analytics", name, value, value)
    reply = flow.harness.client.get("/api/system/diagnostics")
    assert reply.status_code == 200
    with zipfile.ZipFile(io.BytesIO(reply.content)) as archive:
        texts = {name: archive.read(name).decode() for name in archive.namelist()}
    assert any("could not connect" in text for text in texts.values())
    stored = {name: value for name, value in flow.secrets.items() if name not in NEVER_STORED}
    assert {name: shown_in(text, stored) for name, text in texts.items() if shown_in(text, stored)} == {}


def test_a_backup_without_the_master_key_holds_no_secret_in_the_clear(flow: Flow, tmp_path: Path) -> None:
    archive = tmp_path / "backup.tar"
    with archive.open("wb") as sink:
        create_backup(flow.harness.settings, sink, keys=False)
    with tarfile.open(archive) as opened:
        members = {info.name: (opened.extractfile(info) or io.BytesIO()).read() for info in opened.getmembers()}
    assert not any(name.startswith("home/keys/") for name in members)
    raw_keys = [base64.b64decode(value) for name, value in flow.secrets.items() if name.startswith("master key line")]
    leaked = {
        name: shown_in(data.decode("latin-1"), flow.secrets)
        + [f"raw master key {index}" for index, key in enumerate(raw_keys) if key in data]
        for name, data in members.items()
    }
    assert {name: found for name, found in leaked.items() if found} == {}


def test_secrets_never_reach_the_usage_statistics(flow: Flow) -> None:
    harness = flow.harness
    with harness.sessions() as session:
        sent = payload(session, harness.settings, local_node(harness.app), "id", load_policy(session))
    assert shown_in(json.dumps(sent), flow.secrets) == []


def test_secrets_never_reach_a_siem_message(flow: Flow) -> None:
    with flow.harness.sessions() as session:
        assert seal_all(session) > 0
        messages = [siem.message(event, "coordinator", "1.0") for event in session.scalars(select(AuditEvent))]
    assert len(messages) > 10
    leaked = {index: shown_in(item.decode(), flow.secrets) for index, item in enumerate(messages)}
    assert {index: found for index, found in leaked.items() if found} == {}


def test_secrets_never_reach_the_config_export(flow: Flow) -> None:
    with flow.harness.sessions() as session:
        text = render(*export(session, flow.harness.settings))
    assert "connections" in text
    assert shown_in(text, flow.secrets) == []


def test_secrets_never_reach_metrics_cards_or_the_ai_bill_of_materials(flow: Flow) -> None:
    client = flow.harness.client
    scrape = client.get("/metrics", headers={"Authorization": f"Bearer {SCRAPE_TOKEN}"})
    assert scrape.status_code == 200 and "# TYPE" in scrape.text
    texts = {"metrics": scrape.text}
    for path in ("card.json", "card.md", "aibom.json"):
        reply = client.get(f"/api/models/{SLUG}/versions/0/{path}")
        assert reply.status_code == 200, (path, reply.text)
        texts[path] = reply.text
    secrets_but_scrape = {name: value for name, value in flow.secrets.items() if name != "scrape token"}
    assert {
        name: shown_in(text, secrets_but_scrape) for name, text in texts.items() if shown_in(text, secrets_but_scrape)
    } == {}
