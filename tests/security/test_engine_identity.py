import socket

import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engines import EngineBackend
from minibrain.serve.tls import ServingCertificate, asker
from tests.conftest import FakeBackend, Harness
from tests.placed import place_trial
from tests.test_engine_tls import NAME, POOL, RACK_WORKER, engine_app, engine_token, names, running, trust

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
