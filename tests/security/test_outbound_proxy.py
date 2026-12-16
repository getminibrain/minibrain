import base64
import http.client
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

from minibrain import pinned_http
from minibrain.outbound import OutboundRefusedError, outbound_client, rule_of
from minibrain.pinned_http import NO_PROXY_ENV, OFF_LIMITS, PROXY_ENV
from minibrain.upstream.forward import LocalForwarder
from tests.conftest import Harness
from tests.fake_provider import FakeProvider
from tests.test_reference_models import allow, reference_body

PASSWORD = "proxy-pass-7f3a"
DESTINATION = "llm.example.test"


@dataclass
class FakeProxy:
    upstream: int
    port: int = 0
    seen: list[tuple[str, str, str]] = field(default_factory=list)

    def url(self) -> str:
        return f"http://corp-user:{PASSWORD}@127.0.0.1:{self.port}"


def handler_for(proxy: FakeProxy) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return None

        def do_CONNECT(self) -> None:
            proxy.seen.append(("CONNECT", self.path, self.headers.get("Proxy-Authorization", "")))
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def relay(self) -> None:
            proxy.seen.append((self.command, self.path, self.headers.get("Proxy-Authorization", "")))
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            target = urlsplit(self.path)
            upstream = http.client.HTTPConnection("127.0.0.1", proxy.upstream, timeout=10)
            headers = {name: value for name, value in self.headers.items() if name.lower() != "proxy-authorization"}
            upstream.request(self.command, target.path, body=body, headers=headers)
            answer = upstream.getresponse()
            payload = answer.read()
            self.send_response(answer.status)
            self.send_header("Content-Type", answer.getheader("Content-Type") or "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            upstream.close()

        do_GET = relay
        do_POST = relay

    return Handler


@contextmanager
def fake_proxy(upstream: int) -> Iterator[FakeProxy]:
    proxy = FakeProxy(upstream)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(proxy))
    proxy.port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield proxy
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def proxy(provider: FakeProvider, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeProxy]:
    with fake_proxy(provider.port) as found:
        monkeypatch.setenv(PROXY_ENV, found.url())
        monkeypatch.setattr(pinned_http, "addresses_of", lambda host: [])
        yield found


def through_proxy(provider: FakeProvider, **body: Any) -> dict[str, Any]:
    path = urlsplit(provider.url("openai")).path
    return reference_body(provider, **({"base_url": f"http://{DESTINATION}{path}"} | body))


def network(harness: Harness, mode: str, hosts: list[str]) -> None:
    for name, value in (("allowed_hosts", hosts), ("network", mode)):
        response = harness.client.put(f"/api/policies/{name}", json={"value": value})
        assert response.status_code == 200, response.text


def test_reference_calls_go_through_the_proxy_only_after_the_network_policy_allows_the_host(
    harness: Harness, provider: FakeProvider, proxy: FakeProxy, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    allow(harness)
    network(harness, "allowlist", ["api.example.test"])
    refused = harness.client.post("/api/reference-models/test", json=through_proxy(provider)).json()
    assert refused["ok"] is False and DESTINATION in refused["message"] and proxy.seen == []
    network(harness, "allowlist", [DESTINATION])
    answered = harness.client.post("/api/reference-models/test", json=through_proxy(provider)).json()
    assert answered["ok"] is True, answered
    credentials = base64.b64encode(f"corp-user:{PASSWORD}".encode()).decode()
    assert proxy.seen == [("POST", f"http://{DESTINATION}/openai/v1/chat/completions", f"Basic {credentials}")]
    tunnelled = harness.client.post(
        "/api/reference-models/test", json=through_proxy(provider, base_url=f"https://{DESTINATION}/v1")
    ).json()
    assert tunnelled["ok"] is False and proxy.seen[-1][:2] == ("CONNECT", f"{DESTINATION}:443")
    audit = harness.client.get("/api/audit").text
    assert PASSWORD not in caplog.text + str(refused) + str(answered) + str(tunnelled) + audit


def test_a_destination_that_resolves_to_a_metadata_address_never_reaches_the_proxy(
    harness: Harness, proxy: FakeProxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pinned_http, "addresses_of", lambda host: ["169.254.169.254"])
    forwarder = LocalForwarder(harness.sessions, harness.settings)
    with pytest.raises(httpx.ConnectError, match=OFF_LIMITS):
        forwarder.http.post(f"http://{DESTINATION}/v1/chat/completions", json={})
    with pytest.raises(httpx.ConnectError, match=OFF_LIMITS):
        forwarder.http.get("http://169.254.169.254/latest/meta-data/")
    assert proxy.seen == []


def test_downloads_use_the_proxy_after_the_policy_and_listed_hosts_go_direct(
    provider: FakeProvider, proxy: FakeProxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    rule = rule_of({"network": "allowlist", "allowed_hosts": ["hub.example.test", "127.0.0.1"]})
    with outbound_client(rule, timeout=10) as client, pytest.raises(OutboundRefusedError):
        client.get(f"http://{DESTINATION}/openai/v1/models")
    assert proxy.seen == []
    with outbound_client(rule, timeout=10) as client:
        client.get("http://hub.example.test/openai/v1/models")
        client.get(f"http://127.0.0.1:{provider.port}/openai/v1/models")
    assert [path for _, path, _ in proxy.seen] == ["http://hub.example.test/openai/v1/models"]
    monkeypatch.setenv(NO_PROXY_ENV, ".example.test")
    with outbound_client(rule, timeout=2) as client, pytest.raises(httpx.ConnectError):
        client.get("http://hub.example.test/openai/v1/models")
    assert len(proxy.seen) == 1
