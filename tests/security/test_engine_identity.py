import socket
from datetime import timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from minibrain.base_models import QWEN3_0_6B
from minibrain.registry.models import now
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engines import EngineBackend
from minibrain.serve.tls import ServingCertificate, asker, identity_problem
from tests.conftest import FakeBackend, Harness
from tests.placed import place_trial
from tests.test_engine_tls import (
    CERTIFICATES,
    NAME,
    POOL,
    RACK_WORKER,
    engine_app,
    engine_token,
    names,
    running,
    trust,
)
from tests.test_join_tokens import announce, engine_token_for, issue
from tests.test_teardown import BASE

CHAT = [{"role": "user", "content": "secret"}]
LAB_WORKER = RACK_WORKER | {"id": "w-lab", "host": "gpu-02", "pool": "lab"}
PORTS = range(18660, 18700)
pytestmark = pytest.mark.usefixtures(names.__name__)


def free_port() -> int:
    for port in PORTS:
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("no free port in 18660-18699")


def certified(harness: Harness, token: str, pool: str, engine: str, port: int) -> ServingCertificate:
    body = {"id": engine, "host": "gpu-02" if pool == "lab" else RACK_WORKER["host"], "pool": pool}
    serving = ServingCertificate(asker(harness.client, token, body | {"url": f"https://{NAME}:{port}"}))
    assert serving.renew()
    return serving


def gateway_to(harness: Harness, port: int, engine: str) -> EngineBackend:
    replicas = {QWEN3_0_6B.key: [{"id": engine, "url": f"https://{NAME}:{port}", "pool": POOL, "state": "ready"}]}
    return EngineBackend(lambda: replicas, harness.settings.secret("gateway_token"), trust=lambda: trust(harness))


def refusal_of(gateway: EngineBackend) -> str:
    with pytest.raises(EngineUnavailableError) as caught:
        gateway.complete(CompletionRequest(QWEN3_0_6B, CHAT, None, 8))
    return str(caught.value)


def test_a_gateway_sends_nothing_to_an_engine_whose_certificate_another_pool_holds(harness: Harness) -> None:
    place_trial(harness, QWEN3_0_6B.key, POOL)
    lab = engine_token(harness, LAB_WORKER)
    backend = FakeBackend(output="answered by a lab machine")
    port = free_port()
    with running(engine_app(harness, backend), certified(harness, lab, "lab", "e-lab", port), port):
        refused = refusal_of(gateway_to(harness, port, "e-rack"))
    assert "issued to pool lab, not rack" in refused
    assert backend.requests == []


def test_a_gateway_sends_nothing_to_an_engine_whose_certificate_names_another_engine(harness: Harness) -> None:
    place_trial(harness, QWEN3_0_6B.key, POOL)
    rack = engine_token(harness)
    backend = FakeBackend(output="answered by the wrong engine")
    port = free_port()
    with running(engine_app(harness, backend), certified(harness, rack, POOL, "e-rack-other", port), port):
        refused = refusal_of(gateway_to(harness, port, "e-rack"))
    assert "issued to another engine of this pool" in refused
    assert backend.requests == []


def test_a_gateway_reaches_the_engine_its_certificate_names(harness: Harness) -> None:
    place_trial(harness, QWEN3_0_6B.key, POOL)
    rack = engine_token(harness)
    backend = FakeBackend(output="answered by the right engine")
    port = free_port()
    with running(engine_app(harness, backend), certified(harness, rack, POOL, "e-rack", port), port):
        answer = gateway_to(harness, port, "e-rack").complete(CompletionRequest(QWEN3_0_6B, CHAT, None, 8))
    assert answer.text == "answered by the right engine"


def test_a_certificate_always_names_its_engine(harness: Harness) -> None:
    rack = engine_token(harness)
    body = {"id": "", "host": RACK_WORKER["host"], "pool": POOL, "url": f"https://{NAME}:1", "csr": "x"}
    refused = harness.client.post(CERTIFICATES, json=body, headers={"Authorization": f"Bearer {rack}"})
    assert refused.status_code == 422
    key = ec.generate_private_key(ec.SECP256R1())
    unnamed = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, POOL)]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "authority")]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now() - timedelta(minutes=1))
        .not_valid_after(now() + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    problem = identity_problem(unnamed.public_bytes(serialization.Encoding.DER), POOL, frozenset({"e-rack"}))
    assert problem == "its certificate was issued to another engine of this pool"


def test_a_machine_never_takes_over_another_machines_engine_in_its_pool(harness: Harness) -> None:
    place_trial(harness, BASE, "gpu")
    shared = issue(harness)["secret"]
    first = engine_token_for(harness, shared, "gpu", "host-a")
    second = engine_token_for(harness, shared, "gpu", "host-b")
    assert announce(harness, first, "gpu", "host-a", "e-a").status_code == 200
    taken = announce(harness, second, "gpu", "host-b", "e-a")
    assert taken.status_code == 403 and "another machine in its pool" in taken.json()["detail"]
    assert announce(harness, second, "gpu", "host-b", "e-b").status_code == 200
