import ipaddress
import logging
import os
import secrets
import ssl
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpcore
import httpx
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from minibrain.pinned_http import PinnedBackend, SocketOption
from minibrain.releases import refusal

HTTPS = "https"
MINIMUM_VERSION = ssl.TLSVersion.TLSv1_2
RENEW_BEFORE = timedelta(days=30)
CERTIFICATES_PATH = "/internal/gateway/certificates"
MAX_WAIT_SECONDS = 30.0
CONNECTIONS = 100
KEPT_CONNECTIONS = 20
KEEP_ALIVE_SECONDS = 5.0

log = logging.getLogger("minibrain.tls")

Ask = Callable[[str], str | None]


class CertificateRefusedError(Exception):
    pass


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def loopback_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def stays_plain(url: str) -> bool:
    return loopback_host(host_of(url))


def unroutable_host(host: str) -> bool:
    try:
        found = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    mapped = found.ipv4_mapped if isinstance(found, ipaddress.IPv6Address) else None
    checked = mapped or found
    if checked.is_loopback:
        return False
    return checked.is_unspecified or checked.is_link_local or checked.is_multicast or checked.is_reserved


def address_problem(url: str) -> str | None:
    if not url.isprintable() or " " in url:
        return "an engine address takes printable characters and no spaces"
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return f"{url} is not an address"
    if parts.scheme not in ("http", HTTPS) or not parts.hostname:
        return "an engine address is http:// or https://, a host and a port"
    if "@" in parts.netloc or parts.path not in ("", "/") or parts.query or parts.fragment or url.endswith(("?", "#")):
        return "an engine address is a host and a port only, with no user, path, query or fragment"
    if unroutable_host(parts.hostname) or port == 0:
        return f"{parts.hostname} is not an address gateways can reach an engine at"
    return None


def secure(url: str) -> bool:
    return urlsplit(url).scheme == HTTPS


def with_scheme(url: str, scheme: str) -> str:
    return urlunsplit(urlsplit(url)._replace(scheme=scheme))


def general_name(host: str) -> x509.GeneralName:
    try:
        return x509.IPAddress(ipaddress.ip_address(host))
    except ValueError:
        return x509.DNSName(host)


def fingerprint(certificate: x509.Certificate) -> str:
    return certificate.fingerprint(hashes.SHA256()).hex()


def new_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def signing_request(key: ec.EllipticCurvePrivateKey) -> str:
    request = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([])).sign(key, hashes.SHA256())
    return request.public_bytes(serialization.Encoding.PEM).decode()


def write_private(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(data)


def server_context(key: ec.EllipticCurvePrivateKey, certificate: str) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = MINIMUM_VERSION
    password = secrets.token_bytes(32)
    sealed = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(password),
    )
    with tempfile.TemporaryDirectory(prefix="minibrain-tls-") as folder:
        key_path, chain_path = Path(folder) / "engine.key", Path(folder) / "engine.pem"
        write_private(key_path, sealed)
        write_private(chain_path, certificate.encode())
        context.load_cert_chain(chain_path, key_path, password=password)
    return context


def expiry_of(certificate: str) -> datetime:
    return x509.load_pem_x509_certificate(certificate.encode()).not_valid_after_utc


class ServingCertificate:
    def __init__(self, ask: Ask) -> None:
        self.ask = ask
        self.current: ssl.SSLContext | None = None
        self.expires: datetime | None = None
        self.listening = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.listening.minimum_version = MINIMUM_VERSION
        self.listening.sni_callback = self.choose

    def choose(self, connection: ssl.SSLObject | ssl.SSLSocket, _name: str | None, _context: ssl.SSLContext) -> None:
        if self.current is not None:
            connection.context = self.current

    def renew(self) -> bool:
        key = new_key()
        issued = self.ask(signing_request(key))
        if issued is None:
            return False
        self.current = server_context(key, issued)
        self.expires = expiry_of(issued)
        return True

    def due(self, moment: datetime | None = None) -> bool:
        return self.expires is None or self.expires - (moment or datetime.now(UTC)) < RENEW_BEFORE


def asker(client: Any, token: str, body: dict[str, Any]) -> Ask:
    headers = {"Authorization": f"Bearer {token}"}

    def ask(request: str) -> str | None:
        response = client.request("POST", CERTIFICATES_PATH, json=body | {"csr": request}, headers=headers)
        if 400 <= response.status_code < 500:
            raise CertificateRefusedError(refusal(response))
        response.raise_for_status()
        found = response.json().get("certificate")
        return str(found) if found else None

    return ask


def obtain(serving: ServingCertificate, sleep: Callable[[float], None] = time.sleep) -> bool:
    delay = 1.0
    while True:
        try:
            return serving.renew()
        except CertificateRefusedError:
            raise
        except (httpx.HTTPError, OSError) as error:
            log.warning(
                "could not get this engine's certificate from the coordinator (%s); trying again in %.0f s",
                error,
                delay,
            )
        sleep(delay)
        delay = min(delay * 2, MAX_WAIT_SECONDS)


def engine_server(app: Any, host: str, port: int, serving: ServingCertificate | None) -> uvicorn.Server:
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    if serving is not None:
        config.load()
        config.ssl = serving.listening
    return uvicorn.Server(config)


@dataclass(frozen=True)
class EngineTrust:
    required: bool = False
    authority: str = ""
    revoked: str = ""

    @staticmethod
    def from_dict(found: dict[str, Any]) -> "EngineTrust":
        return EngineTrust(
            required=bool(found.get("required", False)),
            authority=str(found.get("authority") or ""),
            revoked=str(found.get("revoked") or ""),
        )

    def as_dict(self) -> dict[str, Any]:
        return {"required": self.required, "authority": self.authority, "revoked": self.revoked}

    def refuses(self, url: str) -> bool:
        return self.required and not secure(url) and not stays_plain(url)

    def context(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = MINIMUM_VERSION
        if not self.authority:
            return context
        with tempfile.TemporaryDirectory(prefix="minibrain-tls-") as folder:
            bundle = Path(folder) / "engines.pem"
            bundle.write_text(self.authority + self.revoked)
            context.load_verify_locations(cafile=bundle)
        context.verify_flags |= ssl.VERIFY_X509_STRICT
        if self.revoked:
            context.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
        return context


Identities = Callable[[str, int], frozenset[str]]


class IdentityRefused(httpcore.ConnectError):
    pass


def subject_values(certificate: x509.Certificate, oid: x509.ObjectIdentifier) -> set[str]:
    return {str(attribute.value) for attribute in certificate.subject.get_attributes_for_oid(oid)}


def identity_problem(peer: bytes | None, pool: str, engines: frozenset[str]) -> str | None:
    if not peer:
        return "the engine presented no certificate"
    certificate = x509.load_der_x509_certificate(peer)
    pools = subject_values(certificate, NameOID.ORGANIZATIONAL_UNIT_NAME)
    if pools != {pool}:
        return f"its certificate was issued to pool {', '.join(sorted(pools)) or 'none'}, not {pool}"
    named = subject_values(certificate, NameOID.USER_ID)
    if named and engines and not named & engines:
        return "its certificate was issued to another engine of this pool"
    return None


class IdentityStream(httpcore.NetworkStream):
    def __init__(self, stream: httpcore.NetworkStream, pool: str, engines: frozenset[str]) -> None:
        self.stream = stream
        self.pool = pool
        self.engines = engines

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return self.stream.read(max_bytes, timeout)

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.stream.write(buffer, timeout)

    def close(self) -> None:
        self.stream.close()

    def start_tls(
        self, ssl_context: ssl.SSLContext, server_hostname: str | None = None, timeout: float | None = None
    ) -> httpcore.NetworkStream:
        secured = self.stream.start_tls(ssl_context, server_hostname, timeout)
        found = secured.get_extra_info("ssl_object")
        peer = found.getpeercert(True) if found is not None else None
        problem = identity_problem(peer, self.pool, self.engines)
        if problem is not None:
            secured.close()
            raise IdentityRefused(problem)
        return secured

    def get_extra_info(self, info: str) -> Any:
        return self.stream.get_extra_info(info)


class IdentityBackend(PinnedBackend):
    def __init__(self, pool: str, identities: Identities) -> None:
        super().__init__()
        self.pool = pool
        self.identities = identities

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[SocketOption] | None = None,
    ) -> httpcore.NetworkStream:
        stream = super().connect_tcp(host, port, timeout, local_address, socket_options)
        return IdentityStream(stream, self.pool, self.identities(host, port))


class EngineTransport(httpx.HTTPTransport):
    def __init__(self, context: ssl.SSLContext, network: httpcore.NetworkBackend) -> None:
        super().__init__(trust_env=False)
        self._pool = httpcore.ConnectionPool(
            ssl_context=context,
            network_backend=network,
            max_connections=CONNECTIONS,
            max_keepalive_connections=KEPT_CONNECTIONS,
            keepalive_expiry=KEEP_ALIVE_SECONDS,
        )


class TrustedClient:
    def __init__(self, timeout: httpx.Timeout) -> None:
        self.timeout = timeout
        self.lock = threading.RLock()
        self.trust = EngineTrust()
        self.client = httpx.Client(timeout=timeout, verify=self.trust.context())
        self.remote: dict[str, httpx.Client] = {}

    def follow(self, trust: EngineTrust) -> httpx.Client:
        with self.lock:
            if trust != self.trust:
                self.client = httpx.Client(timeout=self.timeout, verify=trust.context())
                self.remote = {}
                self.trust = trust
            return self.client

    def for_pool(self, trust: EngineTrust, pool: str, local: bool, identities: Identities) -> httpx.Client:
        with self.lock:
            found = self.follow(trust)
            if local:
                return found
            if pool not in self.remote:
                transport = EngineTransport(trust.context(), IdentityBackend(pool, identities))
                self.remote[pool] = httpx.Client(timeout=self.timeout, transport=transport, trust_env=False)
            return self.remote[pool]


def untrusted_reason(error: BaseException) -> str | None:
    found: BaseException | None = error
    seen: set[int] = set()
    while found is not None and id(found) not in seen:
        if isinstance(found, ssl.SSLCertVerificationError):
            return str(found.verify_message or found.reason or found)
        if isinstance(found, IdentityRefused):
            return str(found)
        seen.add(id(found))
        found = found.__cause__ or found.__context__
    return None
