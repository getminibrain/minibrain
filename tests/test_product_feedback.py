import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from minibrain.api.product_feedback import sender
from minibrain.auth.roles import Role
from minibrain.product_feedback import DESTINATION, LABEL, URL_ENV
from minibrain.versions import library_version
from tests.conftest import ADMIN_EMAIL, Harness, sign_in

TEXT = "Retrain every night when the ticket table grows."
VERSION = library_version("minibrain") or "unknown"


@dataclass
class Sender:
    answer: bool = True
    sent: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def __call__(self, url: str, body: dict[str, Any]) -> bool:
        self.sent.append((url, body))
        return self.answer


@pytest.fixture(autouse=True)
def default_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MINIBRAIN_OFFLINE", raising=False)
    monkeypatch.delenv(URL_ENV, raising=False)


@pytest.fixture
def fake(harness: Harness, no_network: None) -> Iterator[Sender]:
    found = Sender()
    harness.app.dependency_overrides[sender] = lambda: found
    yield found
    harness.app.dependency_overrides.pop(sender, None)


def send(harness: Harness, **fields: Any) -> Any:
    return harness.client.post("/api/product-feedback", json={"kind": "feature", "text": TEXT, **fields})


def set_policy(harness: Harness, name: str, value: Any) -> None:
    response = harness.client.put(f"/api/policies/{name}", json={"value": value})
    assert response.status_code == 200, response.text


def test_the_payload_holds_only_the_typed_fields_and_the_version(harness: Harness, fake: Sender) -> None:
    response = send(harness, role="  ML lead at Acme  ")
    assert response.status_code == 204, response.text
    assert fake.sent == [
        (DESTINATION, {"kind": "feature", "text": TEXT, "role": "ML lead at Acme", "version": VERSION})
    ]
    assert send(harness, kind="problem", text=" The preview hangs ").status_code == 204
    assert fake.sent[-1][1] == {"kind": "problem", "text": "The preview hangs", "version": VERSION}


def test_the_email_goes_only_when_ticked(harness: Harness, fake: Sender) -> None:
    info = harness.client.get("/api/product-feedback").json()
    assert (info["email"], info["can_send"]) == (ADMIN_EMAIL, True)
    assert send(harness).status_code == 204
    assert "email" not in fake.sent[-1][1]
    assert send(harness, reply=True).status_code == 204
    assert fake.sent[-1][1]["email"] == ADMIN_EMAIL


def test_a_viewer_can_send_and_the_text_is_capped(harness: Harness, fake: Sender) -> None:
    sign_in(harness.app, harness.client, "viewer@example.com", Role.VIEWER)
    assert send(harness, text="x" * 4001).status_code == 422
    assert send(harness, text="   ").status_code == 422
    assert send(harness, kind="praise").status_code == 422
    assert send(harness, text="x" * 4000).status_code == 204
    assert len(fake.sent) == 1


def offline_by_env(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")


def offline_by_policy(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    set_policy(harness, "network", "offline")


def allowlist_without_us(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    set_policy(harness, "network", "allowlist")
    set_policy(harness, "allowed_hosts", ["huggingface.co"])


@pytest.mark.parametrize("block", [offline_by_env, offline_by_policy, allowlist_without_us])
def test_a_closed_network_shows_the_fallback_and_sends_nothing(
    harness: Harness, fake: Sender, monkeypatch: pytest.MonkeyPatch, block: Any
) -> None:
    block(harness, monkeypatch)
    info = harness.client.get("/api/product-feedback").json()
    assert info["can_send"] is False and info["reason"]
    assert info["contact_email"] == "hello@getminibrain.com"
    assert info["discussions"] == "https://github.com/getminibrain/minibrain/discussions"
    refused = send(harness, reply=True)
    assert refused.status_code == 409
    assert "hello@getminibrain.com" in refused.json()["detail"]
    assert fake.sent == []


def test_an_allowlist_with_getminibrain_com_lets_it_through(harness: Harness, fake: Sender) -> None:
    set_policy(harness, "network", "allowlist")
    set_policy(harness, "allowed_hosts", ["getminibrain.com"])
    assert harness.client.get("/api/product-feedback").json()["can_send"] is True
    assert send(harness).status_code == 204 and len(fake.sent) == 1


def test_the_destination_is_listed_under_network(harness: Harness) -> None:
    endpoints = harness.client.get("/api/system/install").json()["network"]["endpoints"]
    found = next(item for item in endpoints if item["name"] == LABEL)
    assert (found["url"], found["allowed"], found["by_policy"]) == (DESTINATION, True, True)
    set_policy(harness, "network", "offline")
    endpoints = harness.client.get("/api/system/install").json()["network"]["endpoints"]
    assert next(item for item in endpoints if item["name"] == LABEL)["allowed"] is False


@dataclass
class Received:
    bodies: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    status: int = 204


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[Received]:
    received = Received()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            received.bodies.append((self.headers.get("Content-Type", ""), json.loads(self.rfile.read(length))))
            self.send_response(received.status)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv(URL_ENV, f"http://127.0.0.1:{server.server_address[1]}/feedback")
    yield received
    server.shutdown()
    server.server_close()


def test_coordinator_posts_the_json_to_the_overridden_url(harness: Harness, site: Received) -> None:
    assert send(harness, kind="problem", reply=True).status_code == 204
    assert site.bodies == [
        ("application/json", {"kind": "problem", "text": TEXT, "email": ADMIN_EMAIL, "version": VERSION})
    ]
    site.status = 500
    failed = send(harness)
    assert failed.status_code == 502
    assert "hello@getminibrain.com" in failed.json()["detail"]
