import logging
import threading
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.routing import APIRoute

from minibrain import worker as worker_module
from minibrain.api.internal_gateway import gateway_token
from minibrain.api.internal_gateway import router as internal_gateway
from minibrain.api.machine_release import role_of
from minibrain.cli import stopped_text
from minibrain.gateway.config import EMPTY, GatewayConfig, RemoteConfig
from minibrain.gateway.standalone import create_gateway_app
from minibrain.releases import UPGRADE_DOCS, VERSION_HEADER, VERSION_REFUSED, mismatch, release
from minibrain.versions import running
from minibrain.worker import CoordinatorClient
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_teardown import ENGINE
from tests.test_worker import queued_training
from tests.test_worker_start import RealHttpx, rack_config, started

OLD = "0.0.1"


def told(role: str, theirs: str = OLD) -> str:
    coordinator = running()
    return (
        f"this {role} runs minibrain {theirs} and the coordinator runs {coordinator}: install minibrain "
        f"{release(coordinator)} on this machine "
        f"and start the {role} again ({UPGRADE_DOCS})"
    )


def worker_body(host: str = "gpu-01", **hardware: Any) -> dict[str, Any]:
    return {"id": f"w-{host}", "host": host, "kinds": ["train"], "pool": "rack", "hardware": RACK.as_dict() | hardware}


def as_release(headers: dict[str, str], version: str) -> dict[str, str]:
    return headers | {VERSION_HEADER: version}


def test_the_policy_is_the_same_release_whatever_the_build_tag() -> None:
    assert mismatch("worker", "0.2.0+cu132", "0.2.0") is None
    assert mismatch("worker", "0.2.0", "0.2.0") is None
    assert mismatch("worker", "0.2.1", "0.2.0") is not None
    assert mismatch("gateway", "0.2.0rc1", "0.2.0") is not None


def test_a_worker_on_another_release_stops_at_join_naming_both_versions(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker_module, "version_headers", lambda: {VERSION_HEADER: OLD})
    with pytest.raises(httpx.HTTPStatusError) as refused:
        started(harness, monkeypatch, rack_config(harness), RealHttpx(harness.client))
    assert refused.value.response.status_code == VERSION_REFUSED
    assert stopped_text(refused.value, "http://testserver", approved=False) == (
        f"the coordinator refused this machine: {told('worker')}"
    )


def test_coordinator_checks_the_release_on_every_call_a_worker_makes(harness: Harness) -> None:
    queued_training(harness)
    token = {"Authorization": f"Bearer {harness.join_token('rack')}"}
    register, claim = "/internal/worker/register", "/internal/worker/check-in"
    refused = harness.client.post(register, json=worker_body(), headers=as_release(token, OLD))
    assert (refused.status_code, refused.json()["detail"]) == (VERSION_REFUSED, told("worker"))
    built = harness.client.post(register, json=worker_body(), headers=as_release(token, f"{running()}+cu132"))
    assert built.status_code == 200
    unsaid = harness.client.post(register, json=worker_body(versions={"minibrain": OLD}), headers=token)
    assert (unsaid.status_code, unsaid.json()["detail"]) == (VERSION_REFUSED, told("worker"))
    body = {"worker": worker_body() | {"pool": "local"}, "job": True}
    local = {"Authorization": f"Bearer {harness.token}"}
    assert harness.client.post(claim, json=body, headers=as_release(local, OLD)).status_code == VERSION_REFUSED
    job = harness.client.post(claim, json=body | {"worker": body["worker"] | {"kinds": ["train"]}}, headers=local)
    assert job.status_code == 200, job.text
    beat = f"/internal/worker/jobs/{job.json()['job']['job_id']}/heartbeat"
    lease = {"token": job.json()["job"]["token"]}
    assert harness.client.post(beat, json=lease, headers=as_release(local, OLD)).status_code == VERSION_REFUSED
    assert harness.client.post(beat, json=lease, headers=as_release(local, running())).status_code == 200
    stranger = harness.client.post(register, json=worker_body(), headers=as_release({}, OLD))
    assert stranger.status_code == 401 and running() not in stranger.text


def test_gateways_and_engines_on_another_release_are_refused(harness: Harness) -> None:
    config = harness.client.get("/internal/gateway/config", headers=as_release(harness.gateway_headers, OLD))
    assert (config.status_code, config.json()["detail"]) == (VERSION_REFUSED, told("gateway"))
    engine = ENGINE | {"base_model": "qwen3-0.6b", "pool": "local"}
    announced = harness.client.post(
        "/internal/gateway/engines", json=engine, headers=as_release(harness.gateway_headers, OLD)
    )
    assert (announced.status_code, announced.json()["detail"]) == (VERSION_REFUSED, told("engine"))
    same = harness.client.get("/internal/gateway/config", headers=as_release(harness.gateway_headers, running()))
    assert same.status_code == 200


def test_every_call_only_a_gateway_makes_is_refused_as_a_gateway() -> None:
    gateway_calls = [
        route.path
        for route in internal_gateway.routes
        if isinstance(route, APIRoute) and any(depend.dependency is gateway_token for depend in route.dependencies)
    ]
    assert "/internal/gateway/demand" in gateway_calls
    assert {path: role_of(path) for path in gateway_calls} == dict.fromkeys(gateway_calls, "gateway")


class Recorder:
    def __init__(self) -> None:
        self.headers: list[dict[str, str]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        self.headers.append(dict(kwargs.get("headers") or {}))
        return httpx.Response(304, request=httpx.Request(method, f"http://coordinator{url}"))

    def stream(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError


def test_workers_gateways_and_engines_say_their_release(harness: Harness, tmp_path: Path) -> None:
    assert CoordinatorClient(harness.worker_config()).headers[VERSION_HEADER] == running()
    recorder = Recorder()
    app = create_gateway_app("http://coordinator", "token", tmp_path, http=recorder, background=False)
    app.state.gateway_config.poll(0)
    assert recorder.headers[0][VERSION_HEADER] == running()


def refused_fetch(stop: threading.Event) -> Any:
    def fetch(version: str, wait: float) -> GatewayConfig | None:
        stop.set()
        request = httpx.Request("GET", "http://coordinator/internal/gateway/config")
        response = httpx.Response(VERSION_REFUSED, request=request, json={"detail": told("gateway")})
        raise httpx.HTTPStatusError("refused", request=request, response=response)

    return fetch


def test_a_refused_gateway_keeps_serving_its_saved_config_and_logs_why(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cache = tmp_path / "gateway-config.json"
    cache.write_text(EMPTY.to_json())
    stop = threading.Event()
    source = RemoteConfig(refused_fetch(stop), cache, "http://coordinator")
    with caplog.at_level(logging.ERROR, logger="minibrain.gateway"):
        source.follow(stop)
    assert source.current() == EMPTY
    assert f"the coordinator refused this gateway: {told('gateway')}" in caplog.text
