import socket
import ssl
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain import pinned_http
from minibrain.auth.engine_calls import call_token
from minibrain.auth.engine_certificates import KEY_NAME, leaf, new_authority
from minibrain.base_models import QWEN3_0_6B
from minibrain.registry.models import AuditEvent, EngineCertificate, Setting, now
from minibrain.serve import tls
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engine import create_engine_app, engine_tls
from minibrain.serve.engines import EngineBackend, free_port
from minibrain.serve.tls import (
    RENEW_BEFORE,
    Ask,
    EngineTrust,
    ServingCertificate,
    TrustedClient,
    asker,
    engine_server,
    fingerprint,
    obtain,
    with_scheme,
)
from tests.conftest import FakeBackend, Harness
from tests.placed import place_trial
from tests.test_compute import RACK
from tests.test_engines import CPU, wait_until
from tests.test_routing import FakeEngines

NAME = "engine.test"
OTHER = "other.test"
POOL = "rack"
CERTIFICATES = "/internal/gateway/certificates"
MACHINE = f"/api/compute/pools/{POOL}/machines/{RACK.host}"
RACK_WORKER = {"id": "w-rack", "host": RACK.host, "kinds": ["train"], "pool": POOL, "hardware": RACK.as_dict()}
CHAT = [{"role": "user", "content": "hello"}]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def engine_token(harness: Harness, worker: dict[str, Any] = RACK_WORKER) -> str:
    response = harness.internal("/check-in", {"worker": worker})
    assert response.status_code == 200, response.text
    return str(response.json()["engine_token"])


def signing_request() -> tuple[ec.EllipticCurvePrivateKey, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    request = x509.CertificateSigningRequestBuilder().subject_name(x509.Name([])).sign(key, hashes.SHA256())
    return key, request.public_bytes(serialization.Encoding.PEM).decode()


def ask_body(url: str, pool: str = POOL, host: str = RACK.host) -> dict[str, Any]:
    return {"id": f"e-{pool}-{host}", "host": host, "pool": pool, "url": url, "csr": signing_request()[1]}


def asked(harness: Harness, token: str, url: str, pool: str = POOL, host: str = RACK.host) -> Any:
    return harness.client.post(CERTIFICATES, json=ask_body(url, pool, host), headers=bearer(token))


def announce_engine(harness: Harness, token: str, state: str) -> None:
    body = {"id": f"e-{POOL}-{RACK.host}", "host": RACK.host, "url": f"https://{NAME}:1", "base_model": "qwen3-0.6b"}
    body |= {"engine": "sglang", "state": state, "pool": POOL}
    assert harness.client.post("/internal/gateway/engines", json=body, headers=bearer(token)).status_code == 200


def age_certificates(harness: Harness) -> None:
    with harness.sessions() as session:
        for row in session.scalars(select(EngineCertificate)):
            row.issued_at = now() - timedelta(minutes=10)
        session.commit()


def trust(harness: Harness) -> dict[str, Any]:
    return harness.app.state.gateway_config.current().engine_tls


def authority_of(harness: Harness) -> x509.Certificate:
    return x509.load_pem_x509_certificate(trust(harness)["authority"].encode())


def serving_for(harness: Harness, token: str, name: str, port: int) -> ServingCertificate:
    body = {"id": f"e-{name}", "host": RACK.host, "pool": POOL, "url": f"https://{name}:{port}"}
    serving = ServingCertificate(asker(harness.client, token, body))
    assert serving.renew()
    return serving


def rogue(name: str) -> Ask:
    authority = new_authority(now())

    def ask(request: str) -> str:
        key = cast(ec.EllipticCurvePublicKey, x509.load_pem_x509_csr(request.encode()).public_key())
        return leaf(authority, key, name, POOL, now(), "e-rogue").public_bytes(serialization.Encoding.PEM).decode()

    return ask


@pytest.fixture
def names(monkeypatch: pytest.MonkeyPatch) -> None:
    real = socket.getaddrinfo
    checked = pinned_http.reachable

    def resolve(host: Any, *args: Any, **kwargs: Any) -> Any:
        return real("127.0.0.1" if host in (NAME, OTHER) else host, *args, **kwargs)

    def reachable(host: str, loopback: bool = False) -> list[str]:
        return ["127.0.0.1"] if host in (NAME, OTHER) else checked(host, loopback)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(pinned_http, "reachable", reachable)


def engine_app(harness: Harness, backend: FakeBackend, pool: str = POOL) -> FastAPI:
    expected = call_token(harness.settings.secret("gateway_token"), pool)
    home = harness.settings.home / "engine"
    return create_engine_app(
        QWEN3_0_6B, "http://coordinator", "t", home, backend=backend, call_token=expected, node=CPU
    )


@contextmanager
def running(app: FastAPI, serving: ServingCertificate | None, port: int | None = None) -> Iterator[int]:
    port = port or free_port()
    server = engine_server(app, "127.0.0.1", port, serving)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        yield port
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def gateway(harness: Harness, url: str, pool: str = POOL) -> EngineBackend:
    replicas = {QWEN3_0_6B.key: [{"url": url, "pool": pool, "state": "ready"}]}
    return EngineBackend(lambda: replicas, harness.settings.secret("gateway_token"), trust=lambda: trust(harness))


def ask_gateway(backend: EngineBackend) -> str:
    return backend.complete(CompletionRequest(QWEN3_0_6B, CHAT, None, 8)).text


def refusal(backend: EngineBackend) -> str:
    with pytest.raises(EngineUnavailableError) as caught:
        ask_gateway(backend)
    return str(caught.value)


def remove_rack_machine(harness: Harness) -> None:
    assert harness.client.post(f"{MACHINE}/drain").status_code == 204
    assert harness.client.delete(MACHINE).status_code == 204


def actions(harness: Harness, prefix: str) -> list[AuditEvent]:
    with harness.sessions() as session:
        found = select(AuditEvent).where(AuditEvent.action.like(f"{prefix}%")).order_by(AuditEvent.id)
        return list(session.scalars(found))


def test_an_engine_on_another_machine_gets_a_certificate_from_coordinator(harness: Harness) -> None:
    token = engine_token(harness)
    issued = asked(harness, token, f"https://{NAME}:8443")
    assert issued.status_code == 200, issued.text
    certificate = x509.load_pem_x509_certificate(issued.json()["certificate"].encode())
    authority = authority_of(harness)
    certificate.verify_directly_issued_by(authority)
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert names.get_values_for_type(x509.DNSName) == [NAME]
    usage = certificate.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert list(usage) == [ExtendedKeyUsageOID.SERVER_AUTH]
    assert certificate.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is False
    assert isinstance(certificate.public_key(), ec.EllipticCurvePublicKey)
    assert isinstance(certificate.signature_hash_algorithm, hashes.SHA256)
    lifetime = certificate.not_valid_after_utc - certificate.not_valid_before_utc
    assert 89 <= lifetime.days <= 91
    by_address = asked(harness, token, "https://10.0.0.5:9000")
    found = x509.load_pem_x509_certificate(by_address.json()["certificate"].encode())
    addresses = found.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert [str(item) for item in addresses.get_values_for_type(x509.IPAddress)] == ["10.0.0.5"]
    with harness.sessions() as session:
        rows = session.scalars(select(EngineCertificate).order_by(EngineCertificate.id)).all()
        assert [(row.pool, row.host, row.name) for row in rows] == [
            (POOL, "gpu-01", NAME),
            (POOL, "gpu-01", "10.0.0.5"),
        ]
        assert rows[0].fingerprint == fingerprint(certificate) and rows[0].source == harness.joins[POOL][:12]
        sealed = session.get(Setting, f"secret.{KEY_NAME}")
        assert sealed is not None and "sealed" in sealed.value and "PRIVATE KEY" not in str(sealed.value)
    issue = actions(harness, "engine_certificate.issue")[0]
    assert issue.target == NAME and issue.detail["serial"] == format(certificate.serial_number, "x")
    assert actions(harness, "engine_certificate.authority")[0].detail["fingerprint"] == fingerprint(authority)
    info = harness.client.get("/api/system/install").json()["network"]["engine_tls"]
    assert info == info | {"on": True, "locked": False, "authority": fingerprint(authority), "certificates": 2}


def test_coordinator_certifies_only_what_an_engine_may_claim(harness: Harness) -> None:
    token = engine_token(harness)
    for url, problem in [
        (f"http://{NAME}:8443", "https:// address"),
        ("https://127.0.0.1:8443", "localhost serves plain HTTP"),
        ("https://localhost:8443", "localhost serves plain HTTP"),
    ]:
        refused = asked(harness, token, url)
        assert refused.status_code == 422 and problem in refused.json()["detail"], url
    forged = ask_body(f"https://{NAME}:1") | {"csr": "-----BEGIN CERTIFICATE REQUEST-----\nAAAA\n"}
    assert harness.client.post(CERTIFICATES, json=forged, headers=bearer(token)).status_code == 422
    elsewhere = asked(harness, token, f"https://{NAME}:1", pool="lab")
    assert elsewhere.status_code == 403 and "pool rack only" in elsewhere.json()["detail"]
    assert (
        harness.client.post(CERTIFICATES, json=ask_body(f"https://{NAME}:1"), headers=bearer("nope")).status_code == 401
    )


def test_each_pool_gets_its_own_certificate_naming_its_pool_and_engine(harness: Harness) -> None:
    place_trial(harness, QWEN3_0_6B.key, POOL)
    rack = engine_token(harness)
    lab = engine_token(harness, RACK_WORKER | {"id": "w-lab", "host": "gpu-02", "pool": "lab"})
    announce_engine(harness, rack, "ready")
    issued = asked(harness, rack, f"https://{NAME}:1")
    assert issued.status_code == 200
    for_lab = asked(harness, lab, f"https://{NAME}:3", pool="lab", host="gpu-02")
    assert for_lab.status_code == 200
    subjects = [
        x509.load_pem_x509_certificate(found.json()["certificate"].encode()).subject for found in (issued, for_lab)
    ]
    pools = [subject.get_attributes_for_oid(NameOID.ORGANIZATIONAL_UNIT_NAME)[0].value for subject in subjects]
    engines = [subject.get_attributes_for_oid(NameOID.USER_ID)[0].value for subject in subjects]
    assert pools == [POOL, "lab"] and engines == [f"e-{POOL}-{RACK.host}", "e-lab-gpu-02"]
    posing = ask_body(f"https://{NAME}:3", pool="lab", host="gpu-02") | {"id": f"e-{POOL}-{RACK.host}"}
    refused = harness.client.post(CERTIFICATES, json=posing, headers=bearer(lab))
    assert refused.status_code == 403


@pytest.mark.usefixtures("names")
def test_a_gateway_reaches_an_engine_over_tls_and_checks_its_certificate(harness: Harness) -> None:
    token = engine_token(harness)
    backend = FakeBackend(output="over tls")
    port = free_port()
    with running(engine_app(harness, backend), serving_for(harness, token, NAME, port), port):
        assert ask_gateway(gateway(harness, f"https://{NAME}:{port}")) == "over tls"
        assert backend.requests[0].messages == CHAT
        mismatch = refusal(gateway(harness, f"https://{OTHER}:{port}"))
        assert "failed this gateway's TLS check" in mismatch and "Hostname mismatch" in mismatch
    assert len(backend.requests) == 1


@pytest.mark.usefixtures("names")
def test_a_gateway_refuses_an_engine_whose_certificate_coordinator_did_not_issue(harness: Harness) -> None:
    assert asked(harness, engine_token(harness), f"https://{OTHER}:1").status_code == 200
    backend = FakeBackend()
    impostor = ServingCertificate(rogue(NAME))
    assert impostor.renew()
    with running(engine_app(harness, backend), impostor) as port:
        refused = refusal(gateway(harness, f"https://{NAME}:{port}"))
    assert "failed this gateway's TLS check" in refused and "unable to get local issuer certificate" in refused
    assert backend.requests == []


@pytest.mark.usefixtures("names")
def test_removing_a_machine_revokes_its_certificates(harness: Harness) -> None:
    assert harness.internal("/register", RACK_WORKER).status_code == 200
    token = engine_token(harness)
    backend = FakeBackend()
    port = free_port()
    with running(engine_app(harness, backend), serving_for(harness, token, NAME, port), port):
        reached = gateway(harness, f"https://{NAME}:{port}")
        assert ask_gateway(reached) == "billing"
        remove_rack_machine(harness)
        refused = refusal(gateway(harness, f"https://{NAME}:{port}"))
    assert "certificate revoked" in refused and len(backend.requests) == 1
    with harness.sessions() as session:
        row = session.scalars(select(EngineCertificate)).one()
        assert row.revoked_at is not None and row.revoked_reason == "machine removed"
        serial = row.serial
    revocations = x509.load_pem_x509_crl(trust(harness)["revoked"].encode())
    assert revocations.get_revoked_certificate_by_serial_number(int(serial, 16)) is not None
    assert revocations.is_signature_valid(cast(ec.EllipticCurvePublicKey, authority_of(harness).public_key()))
    revoked = actions(harness, "engine_certificate.revoke")[0]
    assert revoked.target == "rack/gpu-01" and revoked.detail["serials"] == [serial]
    info = harness.client.get("/api/system/install").json()["network"]["engine_tls"]
    assert info["certificates"] == 0


@pytest.mark.usefixtures("names")
def test_rotating_the_join_token_revokes_the_certificates_it_vouched_for(harness: Harness) -> None:
    token = engine_token(harness)
    backend = FakeBackend()
    port = free_port()
    with running(engine_app(harness, backend), serving_for(harness, token, NAME, port), port):
        assert ask_gateway(gateway(harness, f"https://{NAME}:{port}")) == "billing"
        rotated = harness.client.post("/api/compute/join-tokens", json={"pool": POOL})
        assert rotated.status_code == 201
        assert "certificate revoked" in refusal(gateway(harness, f"https://{NAME}:{port}"))
    with harness.sessions() as session:
        assert session.scalars(select(EngineCertificate)).one().revoked_reason == "join token rotated"


@pytest.mark.usefixtures("names")
def test_each_start_gets_a_new_key_and_a_renewal_takes_effect_without_a_restart(harness: Harness) -> None:
    token = engine_token(harness)
    port = free_port()
    serving = serving_for(harness, token, NAME, port)
    assert not serving.due() and serving.expires is not None
    assert serving.due(serving.expires - RENEW_BEFORE + RENEW_BEFORE / 2)
    client = ssl.create_default_context(cadata=trust(harness)["authority"])

    def presented() -> str:
        with socket.create_connection((NAME, port)) as raw, client.wrap_socket(raw, server_hostname=NAME) as wrapped:
            der = wrapped.getpeercert(binary_form=True)
        assert der is not None
        return fingerprint(x509.load_der_x509_certificate(der))

    with running(engine_app(harness, FakeBackend()), serving, port):
        first = presented()
        assert serving.renew()
        second = presented()
    assert first != second
    with harness.sessions() as session:
        rows = session.scalars(select(EngineCertificate).order_by(EngineCertificate.id)).all()
        assert [row.fingerprint for row in rows] == [first, second]
        assert all(row.revoked_at is None for row in rows)


def test_engines_and_gateways_speak_tls_1_2_or_later(harness: Harness) -> None:
    token = engine_token(harness)
    port = free_port()
    serving = serving_for(harness, token, NAME, port)
    gateway_side = EngineTrust.from_dict(trust(harness)).context()
    assert serving.current is not None
    for context in (serving.listening, serving.current, gateway_side):
        assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert gateway_side.verify_mode == ssl.CERT_REQUIRED and gateway_side.check_hostname
    assert gateway_side.verify_flags & ssl.VERIFY_CRL_CHECK_LEAF
    with running(engine_app(harness, FakeBackend()), serving, port):
        client = ssl.create_default_context(cadata=trust(harness)["authority"])
        with socket.create_connection(("127.0.0.1", port)) as raw, client.wrap_socket(raw, server_hostname=NAME) as tls:
            assert tls.version() in ("TLSv1.2", "TLSv1.3")


def test_engines_on_localhost_stay_plain(harness: Harness) -> None:
    calls = FakeEngines(set())
    secured = engine_tls(cast(Any, calls), "t", "http://127.0.0.1:9000", POOL, "gpu-01", "e-1", QWEN3_0_6B.key)
    assert (secured.url, secured.serving, secured.refused) == ("http://127.0.0.1:9000", None, None)
    assert calls.calls == []
    required = EngineTrust.from_dict(trust(harness))
    assert required.required is True
    assert not required.refuses("http://127.0.0.1:9000") and not required.refuses("http://localhost:9000")
    assert required.refuses("http://gpu-01:9000") and not required.refuses("https://gpu-01:9000")
    backend = FakeBackend()
    with running(engine_app(harness, backend, "local"), None) as port:
        assert ask_gateway(gateway(harness, f"http://127.0.0.1:{port}", "local")) == "billing"
    plain = refusal(gateway(harness, "http://gpu-01:9000"))
    assert plain.startswith("the engine for qwen3-0.6b in pool rack serves plain HTTP at http://gpu-01:9000")


def test_turning_engine_tls_off_is_audited_and_engines_serve_plain(harness: Harness) -> None:
    place_trial(harness, QWEN3_0_6B.key, POOL)
    token = engine_token(harness)
    assert harness.client.put("/api/policies/engine_tls", json={"value": False}).status_code == 200
    [changed] = actions(harness, "policy.update")
    assert (changed.target, changed.detail["from"], changed.detail["to"]) == ("engine_tls", True, False)
    assert asked(harness, token, f"https://{NAME}:1").json() == {"certificate": None}
    announce = {"id": "e", "host": "gpu-01", "url": "http://gpu-01:1", "base_model": "qwen3-0.6b"}
    announce |= {"engine": "sglang", "state": "loading", "pool": POOL}
    answered = harness.client.post("/internal/gateway/engines", json=announce, headers=bearer(token))
    assert answered.json()["tls"] is False
    assert trust(harness)["required"] is False
    fake = FakeEngines(set())
    replicas = {QWEN3_0_6B.key: [{"url": "http://gpu-01:9000", "pool": POOL, "state": "ready"}]}
    backend = EngineBackend(
        lambda: replicas, harness.settings.secret("gateway_token"), fake, trust=lambda: trust(harness)
    )
    assert ask_gateway(backend) == "http://gpu-01:9000"
    secured = engine_tls(harness.client, token, "http://gpu-01:9000", POOL, "gpu-01", "e-1", QWEN3_0_6B.key)
    assert (secured.url, secured.serving) == ("http://gpu-01:9000", None)
    info = harness.client.get("/api/system/install").json()["network"]["engine_tls"]
    assert (info["on"], info["locked"]) == (False, False)


def test_engine_tls_can_be_locked_from_the_environment(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIBRAIN_POLICY_ENGINE_TLS", "false")
    found = {item["name"]: item for item in harness.client.get("/api/policies").json()}["engine_tls"]
    assert (found["value"], found["locked"], found["source"]) == (False, True, "environment")
    assert harness.client.put("/api/policies/engine_tls", json={"value": True}).status_code == 409
    info = harness.client.get("/api/system/install").json()["network"]["engine_tls"]
    assert (info["on"], info["locked"], info["source"]) == (False, True, "environment")


class Coordinator:
    def __init__(self, reply: dict[str, Any], status: int = 200) -> None:
        self.reply = reply
        self.status = status
        self.bodies: list[dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        self.bodies.append(dict(kwargs.get("json") or {}))
        return httpx.Response(self.status, json=self.reply, request=httpx.Request(method, url))


def restarts(home: Path, url: str, reply: dict[str, Any], serving: ServingCertificate | None = None) -> bool:
    restarted = threading.Event()
    app = create_engine_app(
        QWEN3_0_6B,
        "http://coordinator",
        "t",
        home,
        backend=FakeBackend(),
        http=cast(Any, Coordinator(reply)),
        url=url,
        pool=POOL,
        node=CPU,
        tls=serving,
        restart=restarted.set,
    )
    with TestClient(app):
        return restarted.wait(3)


def test_an_engine_restarts_when_engine_tls_is_switched(harness: Harness, tmp_path: Path) -> None:
    token = engine_token(harness)
    assert restarts(tmp_path, "http://gpu-01:9000", {"call_token": "c", "tls": True})
    assert not restarts(tmp_path, "http://127.0.0.1:9000", {"call_token": "c", "tls": True})
    assert not restarts(tmp_path, "http://gpu-01:9000", {"call_token": "c", "tls": False})
    serving = serving_for(harness, token, NAME, 1)
    assert restarts(tmp_path, f"https://{NAME}:1", {"call_token": "c", "tls": False}, serving)
    assert not restarts(tmp_path, f"https://{NAME}:1", {"call_token": "c", "tls": True}, serving)


def test_a_refused_certificate_shows_on_the_engine_and_nothing_is_served(tmp_path: Path) -> None:
    detail = "the coordinator already certified gpu-01 for gpu-02 in pool lab until 2027-01-01"
    refused = Coordinator({"detail": detail}, status=409)
    secured = engine_tls(cast(Any, refused), "t", "http://gpu-01:9000", POOL, "gpu-01", "e-1", QWEN3_0_6B.key)
    assert secured.serving is None and secured.url == "http://gpu-01:9000"
    assert secured.refused is not None
    assert secured.refused["error"] == f"Cannot serve qwen3-0.6b in pool rack (gpu-01) over TLS: {detail}."
    coordinator = Coordinator({"call_token": "c", "tls": True})
    app = create_engine_app(
        QWEN3_0_6B,
        "http://coordinator",
        "t",
        tmp_path,
        backend=FakeBackend(),
        http=cast(Any, coordinator),
        url=secured.url,
        pool=POOL,
        node=CPU,
        refused=secured.refused,
        call_token="c",
    )
    with TestClient(app, headers=bearer("c")) as engine:
        assert wait_until(lambda: any(body.get("state") == "failed" for body in coordinator.bodies))
        answer = engine.get("/health")
        assert answer.status_code == 500 and answer.json()["detail"] == secured.refused["error"]
    failed = next(body for body in coordinator.bodies if body.get("state") == "failed")
    assert failed["error"] == secured.refused["error"] and failed["url"] == "http://gpu-01:9000"


def test_the_engine_url_switches_to_https_once_coordinator_issues_a_certificate(harness: Harness) -> None:
    token = engine_token(harness)
    url = f"http://{NAME}:8443"
    secured = engine_tls(harness.client, token, url, POOL, "gpu-01", "e-1", QWEN3_0_6B.key)
    assert secured.url == with_scheme(url, "https") and secured.serving is not None
    with harness.sessions() as session:
        assert session.scalars(select(EngineCertificate)).one().engine_id == "e-1"


def test_an_engine_waits_for_coordinator_before_it_serves_tls(harness: Harness) -> None:
    token = engine_token(harness)
    real = asker(harness.client, token, ask_body(f"https://{NAME}:1"))
    answers: list[str] = []

    def flaky(request: str) -> str | None:
        answers.append(request)
        if len(answers) < 3:
            raise httpx.ConnectError("the coordinator is restarting")
        return real(request)

    slept: list[float] = []
    serving = ServingCertificate(flaky)
    assert obtain(serving, slept.append) and serving.current is not None
    assert slept == [1.0, 2.0]


def test_two_trust_changes_at_once_leave_the_gateway_on_the_newest(monkeypatch: pytest.MonkeyPatch) -> None:
    older = EngineTrust(required=True, authority="older")
    newer = EngineTrust(required=True, authority="newer")
    built: dict[int, EngineTrust] = {}
    building_older = threading.Event()

    def context(trust: EngineTrust) -> ssl.SSLContext:
        if trust == older:
            building_older.set()
            time.sleep(0.3)
        made = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        built[id(made)] = trust
        return made

    class Recorded(httpx.Client):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self.trust = built.get(id(kwargs.get("verify")))

    monkeypatch.setattr(EngineTrust, "context", context)
    monkeypatch.setattr(tls.httpx, "Client", Recorded)
    trusted = TrustedClient(httpx.Timeout(1.0))
    first = threading.Thread(target=trusted.follow, args=(older,))
    first.start()
    building_older.wait(5)
    trusted.follow(newer)
    first.join()
    assert cast(Recorded, trusted.follow(newer)).trust == newer
