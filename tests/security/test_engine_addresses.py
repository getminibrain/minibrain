from typing import Any

import httpx
import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.ml.completion import Completion
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engines import EngineBackend
from tests.conftest import Harness
from tests.placed import place_trial
from tests.test_engine_tls import RACK_WORKER, engine_token, signing_request

POOL = "rack"
UNREACHABLE = [
    "http://127.0.0.1:18650/probe?x=",
    "http://gpu-1:8300/admin",
    "http://gpu-1:8300?",
    "http://gpu-1:8300/#",
    "http://user:secret@gpu-1:8300",
    "http://gpu-1:8300\\@elsewhere:80",
    "http://gpu-1:8300 /x",
    "http://gpu-1:8300\n",
    "ftp://gpu-1:21",
    "gpu-1:8300",
    "http://:8300",
    "http://gpu-1:0",
    "http://gpu-1:99999",
    "http://0.0.0.0:8300",
    "http://[::]:8300",
    "http://169.254.169.254:80",
    "http://[fe80::1]:8300",
    "http://[::ffff:169.254.169.254]:80",
    "http://224.0.0.1:8300",
    "http://240.0.0.1:8300",
]
REACHABLE = ["http://gpu-1:8300", "http://10.0.0.5:8300/", "http://127.0.0.1:8300", "http://[::1]:8300", "http://gpu-1"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def announced(harness: Harness, url: str, number: int) -> Any:
    body = {"id": f"rack-engine-{number}", "host": RACK_WORKER["host"], "url": url, "engine": "vllm", "pool": POOL}
    body |= {"base_model": QWEN3_0_6B.key, "state": "ready"}
    return harness.client.post("/internal/gateway/engines", json=body, headers=bearer(harness.join_token(POOL)))


def failed(harness: Harness, url: str, number: int) -> Any:
    worker = RACK_WORKER | {"pool": POOL}
    failure = {"id": f"rack-engine-{number}", "base_model": QWEN3_0_6B.key, "pool": POOL, "host": worker["host"]}
    failure |= {"url": url, "reason": "crashed", "error": "gone"}
    return harness.internal("/engines/failed", {"worker": worker, "failure": failure})


def certified(harness: Harness, token: str, url: str) -> Any:
    body = {"id": "rack-engine", "host": RACK_WORKER["host"], "pool": POOL, "url": url, "csr": signing_request()[1]}
    return harness.client.post("/internal/gateway/certificates", json=body, headers=bearer(token))


def test_a_machine_announces_only_an_address_gateways_can_reach_as_an_engine(harness: Harness) -> None:
    place_trial(harness, QWEN3_0_6B.key, POOL)
    for number, url in enumerate(UNREACHABLE):
        assert announced(harness, url, number).status_code == 422, url
        assert failed(harness, url, number).status_code == 422, url
    config = harness.app.state.gateway_config.rebuild()
    assert config.engines.get(QWEN3_0_6B.key, []) == []
    for number, url in enumerate(REACHABLE):
        assert announced(harness, url, number).status_code == 200, url


@pytest.mark.parametrize("url", [url.replace("http://", "https://", 1) for url in UNREACHABLE[:8]])
def test_a_certificate_is_asked_only_for_an_address_gateways_can_reach(harness: Harness, url: str) -> None:
    token = engine_token(harness)
    assert certified(harness, token, url).status_code == 422
    assert certified(harness, token, "https://gpu-1.test:8300").status_code == 200


def test_a_gateway_never_calls_an_engine_address_with_a_path_left_in_an_older_record(harness: Harness) -> None:
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json=Completion("ok", 1, 1, True, 0.0).as_dict())

    replicas = {QWEN3_0_6B.key: [{"url": "http://127.0.0.1:18650/probe?x=", "pool": POOL, "state": "ready"}]}
    backend = EngineBackend(
        lambda: replicas,
        harness.settings.secret("gateway_token"),
        http=httpx.Client(transport=httpx.MockTransport(answer)),
        trust=lambda: {"required": True, "authority": "", "revoked": ""},
    )
    with pytest.raises(EngineUnavailableError, match="no engine serves"):
        backend.complete(CompletionRequest(QWEN3_0_6B, [{"role": "user", "content": "hi"}], None, 8))
    assert seen == []
