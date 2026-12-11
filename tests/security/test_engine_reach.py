import itertools
import socket
from typing import Any

import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engines import EngineBackend, free_port
from tests.conftest import FakeBackend, Harness
from tests.placed import place_trial
from tests.test_engine_tls import RACK_WORKER, engine_app, running

POOL = "rack"
NAMES = {"inside.test": "127.0.0.1", "metadata.test": "169.254.169.254", "nowhere.test": "::"}
CHAT = [{"role": "user", "content": "hi"}]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    real = socket.getaddrinfo

    def resolve(host: Any, *args: Any, **kwargs: Any) -> Any:
        return real(NAMES.get(host, host), *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)


def announce(harness: Harness, url: str, token: str, pool: str = POOL) -> Any:
    body = {"id": f"e-{pool}", "host": RACK_WORKER["host"], "url": url, "engine": "vllm", "pool": pool}
    body |= {"base_model": QWEN3_0_6B.key, "state": "ready"}
    return harness.client.post("/internal/gateway/engines", json=body, headers=bearer(token))


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:8300", "http://localhost:8300", "http://[::1]:8300", "http://127.9.9.9:1"]
)
def test_a_machine_of_a_remote_pool_never_announces_a_loopback_address(harness: Harness, url: str) -> None:
    place_trial(harness, QWEN3_0_6B.key, POOL)
    found = announce(harness, url, harness.join_token(POOL))
    assert found.status_code == 422 and "never at a loopback address" in found.json()["detail"]
    worker = RACK_WORKER | {"pool": POOL}
    failure = {"id": "e-rack", "base_model": QWEN3_0_6B.key, "pool": POOL, "host": worker["host"], "url": url}
    failure |= {"reason": "crashed", "error": "gone"}
    assert harness.internal("/engines/failed", {"worker": worker, "failure": failure}).status_code == 422
    assert announce(harness, url, harness.settings.secret("gateway_token"), pool="local").status_code == 200


def replica_backend(harness: Harness, url: str, pool: str, required: bool) -> EngineBackend:
    replicas = {QWEN3_0_6B.key: [{"url": url, "pool": pool, "state": "ready"}]}
    trust = {"required": required, "authority": "", "revoked": ""}
    ticks = itertools.count()
    return EngineBackend(
        lambda: replicas,
        harness.settings.secret("gateway_token"),
        trust=lambda: trust,
        clock=lambda: 40.0 * next(ticks),
        sleep=lambda _seconds: None,
    )


@pytest.mark.usefixtures("resolver")
@pytest.mark.parametrize("required", [False, True], ids=["engine TLS off", "engine TLS on"])
@pytest.mark.parametrize("name", sorted(NAMES))
def test_a_gateway_never_reaches_a_remote_engine_whose_name_resolves_to_an_off_limits_address(
    harness: Harness, name: str, required: bool
) -> None:
    backend = FakeBackend(output="reached")
    port = free_port()
    with running(engine_app(harness, backend), None, port):
        scheme = "https" if required else "http"
        gateway = replica_backend(harness, f"{scheme}://{name}:{port}", POOL, required)
        with pytest.raises(EngineUnavailableError):
            gateway.complete(CompletionRequest(QWEN3_0_6B, CHAT, None, 8))
    assert backend.requests == []


def test_the_local_pool_still_reaches_its_engines_on_loopback(harness: Harness) -> None:
    backend = FakeBackend(output="reached")
    port = free_port()
    with running(engine_app(harness, backend, pool="local"), None, port):
        gateway = replica_backend(harness, f"http://127.0.0.1:{port}", "local", True)
        assert gateway.complete(CompletionRequest(QWEN3_0_6B, CHAT, None, 8)).text == "reached"
