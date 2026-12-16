import secrets
import socket
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar

import pytest
from fastapi.testclient import TestClient

from minibrain.auth.roles import Role
from minibrain.pinned_http import off_limits
from tests.conftest import Harness

METADATA_ADDRESS = "169.254.169.254"
METADATA_NAME = "metadata.attack.test"
LOOPBACK_NAME = "loopback.attack.test"
NAMES = {METADATA_NAME: METADATA_ADDRESS, LOOPBACK_NAME: "127.0.0.1"}


@dataclass
class Dials:
    refused: list[str] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=lambda: dict(NAMES))


@pytest.fixture
def dials(monkeypatch: pytest.MonkeyPatch) -> Dials:
    found = Dials()
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect

    def getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        name = host.decode() if isinstance(host, bytes) else host
        if isinstance(name, str) and name.lower().rstrip(".") in found.names:
            host = found.names[name.lower().rstrip(".")]
        return real_getaddrinfo(host, port, *args, **kwargs)

    def connect(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if isinstance(host, str) and off_limits(host, loopback=True):
            found.refused.append(host)
            raise ConnectionRefusedError(f"the test refused a connection to {host}")
        real_connect(self, address)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", connect)
    return found


@dataclass(frozen=True)
class Hit:
    method: str
    path: str
    headers: dict[str, str]


class Recorder(BaseHTTPRequestHandler):
    hits: ClassVar[list[Hit]] = []

    def answer(self) -> None:
        self.hits.append(Hit(self.command, self.path, {key.lower(): value for key, value in self.headers.items()}))
        body = b"{}"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = answer

    def log_message(self, format: str, *args: object) -> None:
        return


@dataclass
class Target:
    url: str
    port: int
    hits: list[Hit]


@pytest.fixture
def internal_target() -> Iterator[Target]:
    handler = type("TargetRecorder", (Recorder,), {"hits": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = int(server.server_address[1])
    try:
        yield Target(f"http://127.0.0.1:{port}", port, handler.hits)
    finally:
        server.shutdown()
        server.server_close()


@dataclass
class Canaries:
    values: dict[str, str] = field(default_factory=dict)

    def new(self, label: str, prefix: str = "canary") -> str:
        value = f"{prefix}-{secrets.token_hex(12)}"
        self.values[label] = value
        return value

    def found_in(self, text: str) -> list[str]:
        return sorted(label for label, value in self.values.items() if value in text)


@pytest.fixture
def canaries() -> Canaries:
    return Canaries()


@pytest.fixture
def people(harness: Harness) -> dict[str, TestClient]:
    return {
        "admin": harness.client,
        "builder": harness.person(Role.BUILDER, "attacker-builder@example.com"),
        "viewer": harness.person(Role.VIEWER, "attacker-viewer@example.com"),
        "nobody": TestClient(harness.app),
    }
