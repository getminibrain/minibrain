import contextlib
import datetime
import ipaddress
import re
import socket
import ssl
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from minibrain import pinned_http
from minibrain.data import https_json
from minibrain.data.sources import SourceError


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


PORT = free_port()
TLS_PORT = free_port()
HOST = "rebind.example"
PUBLIC = "203.0.113.10"


@dataclass
class Listener:
    port: int
    accepted: list[tuple[str, int]] = field(default_factory=list)
    requests: list[bytes] = field(default_factory=list)


def serve(listener: Listener, wrap: Callable[[socket.socket], Any] | None) -> Iterator[Listener]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", listener.port))
    server.listen(4)

    def answer() -> None:
        while True:
            try:
                connection, peer = server.accept()
            except OSError:
                return
            listener.accepted.append(peer)
            try:
                stream = wrap(connection) if wrap is not None else connection
                listener.requests.append(stream.recv(65536))
                body = b'[{"text": "pinned", "label": "ok"}]'
                stream.sendall(
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n"
                    b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body
                )
                stream.close()
            except (OSError, ssl.SSLError):
                connection.close()

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    try:
        yield listener
    finally:
        with contextlib.suppress(OSError):
            server.shutdown(socket.SHUT_RDWR)
        server.close()
        thread.join(timeout=5)


@pytest.fixture
def plain_listener() -> Iterator[Listener]:
    yield from serve(Listener(PORT), None)


@dataclass
class Dials:
    seen: list[tuple[str, int]] = field(default_factory=list)


@pytest.fixture
def dials(monkeypatch: pytest.MonkeyPatch) -> Dials:
    found = Dials()
    real_connect = socket.socket.connect

    def only_our_listeners(self: socket.socket, address: Any) -> None:
        found.seen.append(address)
        if address not in (("127.0.0.1", PORT), ("127.0.0.1", TLS_PORT)):
            raise ConnectionRefusedError("refused by the test so no packet leaves this machine")
        real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", only_our_listeners)
    return found


def answers(monkeypatch: pytest.MonkeyPatch, *addresses: str) -> None:
    pending = list(addresses)
    real = socket.getaddrinfo

    def resolve(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if host != HOST:
            return real(host, port, *args, **kwargs)
        if not pending:
            raise socket.gaierror(socket.EAI_NONAME, "unknown")
        address = pending.pop(0) if len(pending) > 1 else pending[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port or 0))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)


def test_a_host_that_answers_loopback_after_the_check_is_never_connected(
    monkeypatch: pytest.MonkeyPatch, plain_listener: Listener, dials: Dials
) -> None:
    answers(monkeypatch, PUBLIC, "127.0.0.1")
    with pytest.raises(SourceError, match=re.escape("resolves to 127.0.0.1")):
        https_json.fetch(https_json.HttpsRequest(f"https://{HOST}:{PORT}/rows"))
    assert plain_listener.accepted == []
    assert dials.seen == []


@pytest.mark.parametrize("second", ["169.254.169.254", str(ipaddress.IPv4Address(0)), "224.0.0.1", "240.0.0.1"])
def test_every_off_limits_answer_is_refused_at_connect_time(
    monkeypatch: pytest.MonkeyPatch, dials: Dials, second: str
) -> None:
    answers(monkeypatch, PUBLIC, second)
    with pytest.raises(SourceError, match=re.escape(f"resolves to {second}")):
        https_json.fetch(https_json.HttpsRequest(f"https://{HOST}:{PORT}/rows"))
    assert dials.seen == []


def test_a_host_that_stops_resolving_is_refused(monkeypatch: pytest.MonkeyPatch, dials: Dials) -> None:
    answers(monkeypatch)
    with pytest.raises(SourceError, match="does not resolve"):
        https_json.fetch(https_json.HttpsRequest(f"https://{HOST}:{PORT}/rows"))
    assert dials.seen == []


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "2130706433", "0x7f.1", "[::ffff:127.0.0.1]"])
def test_loopback_spellings_are_refused(plain_listener: Listener, dials: Dials, host: str) -> None:
    with pytest.raises(SourceError, match="resolves to"):
        https_json.fetch(https_json.HttpsRequest(f"https://{host}:{PORT}/rows"))
    assert plain_listener.accepted == []


def test_the_pinned_transport_never_uses_unix_sockets() -> None:
    with pytest.raises(pinned_http.AddressRefused):
        pinned_http.PinnedBackend().connect_unix_socket("/var/run/docker.sock")


def certificate(folder: Path) -> tuple[Path, Path]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = folder / "cert.pem", folder / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    return cert_path, key_path


def test_the_checked_address_is_dialled_with_the_host_name_for_tls_and_host(
    monkeypatch: pytest.MonkeyPatch, dials: Dials, tmp_path: Path
) -> None:
    cert_path, key_path = certificate(tmp_path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    names: list[str | None] = []
    context.sni_callback = lambda _socket, name, _context: names.append(name)
    monkeypatch.setenv("SSL_CERT_FILE", str(cert_path))
    monkeypatch.setattr(pinned_http, "off_limits", lambda address, loopback=False: False)
    answers(monkeypatch, "127.0.0.1")
    listener = Listener(TLS_PORT)
    for running in serve(listener, lambda connection: context.wrap_socket(connection, server_side=True)):
        response = https_json.fetch(https_json.HttpsRequest(f"https://{HOST}:{TLS_PORT}/rows"))
        assert response.body == b'[{"text": "pinned", "label": "ok"}]'
        assert running.requests and f"host: {HOST}:{TLS_PORT}".encode() in running.requests[0].lower()
    assert names == [HOST]
    assert dials.seen == [("127.0.0.1", TLS_PORT)]
