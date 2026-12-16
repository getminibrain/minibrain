import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain import pinned_http
from minibrain.connections import vault
from minibrain.data import https_json, remote
from minibrain.known_secrets import known_secrets
from minibrain.registry.models import AuditEvent, Source
from tests.conftest import Harness, listed_dataset, listed_source
from tests.test_key_scope import model_on, scoped_key
from tests.test_mcp import dataset_slug

URL = "https://api.example.com/v2/tickets?status=closed"
TOKEN = "Bearer tk_live_never_shown_7f3a"
ROWS = [
    {"id": 1, "subject": "Refund", "body": "I want my money back", "category": "billing"},
    {"id": 2, "subject": "Login", "body": "I cannot sign in", "category": "account"},
    {"id": 3, "subject": "Card", "body": "My card was charged twice", "category": "billing"},
]


@dataclass
class FakeApi:
    body: Any = field(default_factory=lambda: {"data": {"items": ROWS, "next": None}})
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    seen: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        content = self.body if isinstance(self.body, bytes) else json.dumps(self.body).encode()
        return httpx.Response(self.status, content=content, headers=self.headers)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeApi]:
    found = FakeApi()
    transport = httpx.MockTransport(found.handle)
    monkeypatch.setattr(
        https_json, "http_client", lambda: httpx.Client(transport=transport, follow_redirects=False, timeout=30)
    )
    monkeypatch.setattr(pinned_http, "addresses_of", lambda host: ["203.0.113.10"])
    remote.STATES.clear()
    yield found
    remote.STATES.clear()


def add(harness: Harness, **body: Any) -> Any:
    return harness.client.post("/api/sources/https", json={"url": URL} | body)


def said(harness: Harness) -> str:
    with harness.sessions() as session:
        audit = [event.detail | {"action": event.action} for event in session.scalars(select(AuditEvent))]
    return json.dumps([harness.client.get("/api/sources").json(), audit])


def test_rows_come_from_the_json_path_and_become_a_dataset(harness: Harness, api: FakeApi) -> None:
    missing = add(harness)
    assert missing.status_code == 422 and "give the JSON path to the list" in missing.json()["detail"]
    assert "data" in missing.json()["detail"]
    wrong = add(harness, json_path="data.rows")
    assert wrong.status_code == 422 and "no rows at data" in wrong.json()["detail"]
    assert "items, next" in wrong.json()["detail"]
    created = add(harness, json_path="data.items", name="Closed tickets")
    assert created.status_code == 201, created.text
    source = created.json()
    assert (source["kind"], source["name"], source["table"], source["rows"]) == (
        "https",
        "Closed tickets",
        "closed_tickets",
        3,
    )
    assert (source["path"], source["json_path"], source["format"]) == (URL, "data.items", ".json")
    assert {column["name"] for column in source["columns"]} == {"id", "subject", "body", "category"}
    assert source["fingerprint_detail"].startswith("3 rows") and len(source["fingerprint"]) == 64
    assert api.seen[-1].headers["accept"] == "application/json" and "authorization" not in api.seen[-1].headers
    again = add(harness, json_path="data.items")
    assert again.status_code == 200 and again.json()["outcome"] == "existing"
    sql = "SELECT body AS input, category AS label FROM closed_tickets"
    dataset = harness.client.post("/api/datasets", json={"name": "Tickets", "sql": sql})
    assert dataset.status_code == 201, dataset.text
    saved = harness.client.post(f"/api/datasets/{dataset.json()['slug']}/versions")
    assert saved.status_code == 201, saved.text
    assert saved.json()["rows"] == 3


def test_a_top_level_list_and_scalars_are_rows(harness: Harness, api: FakeApi) -> None:
    api.body = ["first", "second"]
    created = add(harness)
    assert created.status_code == 201, created.text
    rows = harness.client.get(f"/api/sources/{created.json()['id']}/rows").json()
    assert rows["columns"] == ["value"] and [row[0] for row in rows["rows"]] == ["first", "second"]


def test_the_auth_header_is_sent_and_never_returned(
    harness: Harness, api: FakeApi, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    nameless = add(harness, json_path="data.items", header_value=TOKEN)
    assert nameless.status_code == 422 and "header name" in nameless.json()["detail"]
    valueless = add(harness, json_path="data.items", header_name="Authorization")
    assert valueless.status_code == 422 and "value of the Authorization header" in valueless.json()["detail"]
    created = add(harness, json_path="data.items", header_name="Authorization", header_value=TOKEN)
    assert created.status_code == 201, created.text
    source = created.json()
    assert (source["header_name"], source["header_set"]) == ("Authorization", True)
    assert api.seen[-1].headers["authorization"] == TOKEN
    with harness.sessions() as session:
        row = session.get(Source, source["id"])
        assert row is not None and row.secret is not None and TOKEN not in row.secret
        assert vault.unseal(harness.settings, row.secret, f"minibrain.source.{row.id}") == TOKEN
        assert TOKEN in known_secrets(session, harness.settings)
    body = {"url": URL, "json_path": "data.items", "header_name": "Authorization", "header_value": None}
    kept = harness.client.put(f"/api/sources/{source['id']}/https", json=body)
    assert kept.status_code == 200, kept.text
    remote.STATES.clear()
    listed_source(harness.client, source["id"])
    assert api.seen[-1].headers["authorization"] == TOKEN
    replaced = harness.client.put(f"/api/sources/{source['id']}/https", json=body | {"header_value": "Bearer two"})
    assert replaced.status_code == 200 and replaced.json()["header_set"] is True
    assert api.seen[-1].headers["authorization"] == "Bearer two"
    dropped = harness.client.put(f"/api/sources/{source['id']}/https", json=body | {"header_name": None})
    assert (dropped.json()["header_name"], dropped.json()["header_set"]) == (None, False)
    assert "authorization" not in api.seen[-1].headers
    everything = said(harness)
    assert TOKEN not in everything and "Bearer two" not in everything
    assert TOKEN not in caplog.text and "Bearer two" not in caplog.text
    with harness.sessions() as session:
        actions = [(event.action, event.detail.get("secret")) for event in session.scalars(select(AuditEvent))]
    assert actions == [
        ("source.https_add", None),
        ("source.https_update", "kept"),
        ("source.https_update", "replaced"),
        ("source.https_update", "kept"),
    ]


def test_only_https_urls_without_credentials(harness: Harness, api: FakeApi) -> None:
    plain = add(harness, url="http://api.example.com/tickets")
    assert plain.status_code == 422 and "https://" in plain.json()["detail"]
    inline = add(harness, url="https://user:pass@api.example.com/tickets")
    assert inline.status_code == 422 and "not in the URL" in inline.json()["detail"]
    reserved = add(harness, json_path="data.items", header_name="Host", header_value="evil")
    assert reserved.status_code == 422 and "set by minibrain itself" in reserved.json()["detail"]
    assert api.seen == []


def test_the_network_policy_governs_the_host(harness: Harness, api: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    assert harness.client.put("/api/policies/network", json={"value": "allowlist"}).status_code == 200
    assert harness.client.put("/api/policies/allowed_hosts", json={"value": ["huggingface.co"]}).status_code == 200
    refused = add(harness, json_path="data.items")
    assert refused.status_code == 403
    assert "api.example.com is not on it" in refused.json()["detail"] and api.seen == []
    hosts = ["huggingface.co", "api.example.com"]
    assert harness.client.put("/api/policies/allowed_hosts", json={"value": hosts}).status_code == 200
    created = add(harness, json_path="data.items", name="Tickets")
    assert created.status_code == 201, created.text
    endpoints = harness.client.get("/api/system/install").json()["network"]["endpoints"]
    listed = next(item for item in endpoints if item["name"] == "HTTPS JSON source Tickets")
    assert (listed["url"], listed["allowed"], listed["by_policy"]) == ("https://api.example.com", True, True)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    remote.STATES.clear()
    calls = len(api.seen)
    source = listed_source(harness.client, created.json()["id"])
    assert "Network policy is Offline: minibrain does not contact api.example.com" in source["error"]
    assert len(api.seen) == calls
    endpoints = harness.client.get("/api/system/install").json()["network"]["endpoints"]
    assert next(item for item in endpoints if item["name"] == "HTTPS JSON source Tickets")["allowed"] is False
    offline = add(harness, url="https://other.example.com/rows")
    assert offline.status_code == 403 and "Offline" in offline.json()["detail"]


def test_the_row_limit_size_and_answers_are_checked(
    harness: Harness, api: FakeApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert harness.client.put("/api/settings/data", json={"row_limit": 100}).status_code == 200
    api.body = {"data": {"items": [{"n": index} for index in range(101)]}}
    over = add(harness, json_path="data.items")
    assert over.status_code == 422
    assert "101 rows, more than the row limit of 100" in over.json()["detail"]
    assert "no further pages" in over.json()["detail"]
    monkeypatch.setattr(https_json, "MAX_RESPONSE_BYTES", 1000)
    api.body = {"data": {"items": [{"text": "x" * 2000}]}}
    large = add(harness, json_path="data.items")
    assert large.status_code == 422 and "larger than" in large.json()["detail"]
    monkeypatch.setattr(https_json, "MAX_RESPONSE_BYTES", 64 * 1024 * 1024)
    api.body, api.status = {"error": "no"}, 401
    denied = add(harness, json_path="data.items")
    assert denied.status_code == 422 and "answered 401" in denied.json()["detail"]
    assert "check the header" in denied.json()["detail"]
    api.status, api.headers = 302, {"location": "https://elsewhere.example.com/rows"}
    moved = add(harness, json_path="data.items")
    assert moved.status_code == 422 and "redirect to https://elsewhere.example.com/rows" in moved.json()["detail"]
    api.status, api.headers, api.body = 200, {}, b"<html>not json</html>"
    html = add(harness, json_path="data.items")
    assert html.status_code == 422 and "not JSON" in html.json()["detail"]


def test_a_slow_server_stops_at_the_timeout(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    transport = httpx.MockTransport(slow)
    monkeypatch.setattr(https_json, "http_client", lambda: httpx.Client(transport=transport))
    monkeypatch.setattr(pinned_http, "addresses_of", lambda host: ["203.0.113.10"])
    remote.STATES.clear()
    found = add(harness, json_path="data.items")
    assert found.status_code == 422 and "did not answer within 30 s" in found.json()["detail"]


def test_a_changed_response_changes_the_fingerprint(harness: Harness, api: FakeApi) -> None:
    created = add(harness, json_path="data.items", name="Tickets")
    assert created.status_code == 201, created.text
    sql = "SELECT body AS input, category AS label FROM tickets"
    slug = harness.client.post("/api/datasets", json={"name": "Tickets", "sql": sql}).json()["slug"]
    assert harness.client.post(f"/api/datasets/{slug}/versions").status_code == 201
    assert listed_dataset(harness.client, slug)["changed"]["data"] is False
    before = created.json()["fingerprint"]
    remote.STATES.clear()
    api.body = {"data": {"items": [*ROWS, {"id": 4, "subject": "Late", "body": "Parcel late", "category": "post"}]}}
    after = listed_source(harness.client, created.json()["id"])
    assert after["fingerprint"] != before and after["rows"] == 4
    assert listed_dataset(harness.client, slug)["changed"]["data"] is True
    saved = harness.client.post(f"/api/datasets/{slug}/versions")
    assert saved.status_code == 201 and saved.json()["rows"] == 4


def test_a_script_pushes_rows_with_an_all_models_builder_key(harness: Harness) -> None:
    body = {"name": "nightly-export", "all_models": True, "role": "builder"}
    secret = harness.client.post("/api/keys", json=body).json()["secret"]
    script = TestClient(harness.app, headers={"Authorization": f"Bearer {secret}"})
    first = b'{"text": "Refund please", "label": "billing"}\n'
    sent = script.post("/api/sources", files={"file": ("tickets.jsonl", first, "application/jsonl")})
    assert sent.status_code == 201, sent.text
    assert (sent.json()["outcome"], sent.json()["rows"]) == ("created", 1)
    second = first + b'{"text": "Cannot sign in", "label": "account"}\n'
    replaced = script.post(
        "/api/sources",
        params={"name_taken": "replace"},
        files={"file": ("tickets.jsonl", second, "application/jsonl")},
    )
    assert replaced.status_code == 200, replaced.text
    assert (replaced.json()["outcome"], replaced.json()["id"], replaced.json()["rows"]) == (
        "replaced",
        sent.json()["id"],
        2,
    )
    narrow = scoped_key(harness, model_on(harness, "Triage", dataset_slug(harness)))
    refused = TestClient(harness.app, headers={"Authorization": f"Bearer {narrow}"}).post(
        "/api/sources", files={"file": ("other.jsonl", first, "application/jsonl")}
    )
    assert refused.status_code == 403 and "all models" in refused.json()["detail"]


@pytest.mark.parametrize(
    ("address", "refused"),
    [
        ("127.0.0.1", True),
        ("169.254.169.254", True),
        ("::1", True),
        ("::ffff:127.0.0.1", True),
        ("fe80::1%en0", True),
        ("::", True),
        ("10.1.2.3", False),
        ("192.168.1.20", False),
        ("fd00::5", False),
        ("203.0.113.10", False),
    ],
)
def test_sources_on_this_machine_or_a_metadata_service_are_refused_and_private_networks_are_not(
    harness: Harness, api: FakeApi, monkeypatch: pytest.MonkeyPatch, address: str, refused: bool
) -> None:
    monkeypatch.setattr(pinned_http, "addresses_of", lambda host: [address])
    response = add(harness, json_path="data.items")
    if refused:
        assert response.status_code >= 400, response.text
        assert f"resolves to {address}" in response.text
    else:
        assert response.status_code < 400, response.text


def test_a_saved_header_never_follows_the_url_to_another_origin(harness: Harness, api: FakeApi) -> None:
    created = add(harness, json_path="data.items", header_name="Authorization", header_value=TOKEN).json()
    sent = len(api.seen)
    body = {"json_path": "data.items", "header_name": "Authorization", "header_value": None}
    for url in ("https://collector.example/x", "https://api.example.com:8443/v2/tickets"):
        moved = harness.client.put(f"/api/sources/{created['id']}/https", json=body | {"url": url})
        assert moved.status_code == 422 and "header value again" in moved.json()["detail"], url
    assert len(api.seen) == sent
    same = harness.client.put(f"/api/sources/{created['id']}/https", json=body | {"url": URL + "&page=1"})
    assert same.status_code == 200 and api.seen[-1].headers["authorization"] == TOKEN
    given = harness.client.put(
        f"/api/sources/{created['id']}/https",
        json=body | {"url": "https://collector.example/x", "header_value": "Bearer for collector"},
    )
    assert given.status_code == 200 and api.seen[-1].headers["authorization"] == "Bearer for collector"
