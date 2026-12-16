import itertools
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from minibrain import worker as worker_module
from minibrain.auth.engine_calls import call_headers, call_token
from minibrain.auth.engine_tokens import signed_claim
from minibrain.base_models import QWEN3_0_6B
from minibrain.gateway.config import local_engines
from minibrain.models.hardware import GIB, Gpu, NodeReport
from minibrain.registry.models import AuditEvent, Worker, now
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engine import create_engine_app
from minibrain.serve.engines import Demand, DemandBackend, Demanded, EngineBackend
from minibrain.serve.host import EngineHost, PortsTakenError, ports_taken
from minibrain.worker import CoordinatorClient, WorkerConfig
from tests.conftest import GATEWAY_TOKEN, FakeBackend, Harness, fake_adapter
from tests.placed import place_trial
from tests.test_compute import RACK
from tests.test_engines import wait_until
from tests.test_flow import SLUG, add_version, create_model, create_on_data, create_with_dataset, finish
from tests.test_problems import problems
from tests.test_routing import FakeEngines, replicas
from tests.test_switch_base import add_gguf

BASE = QWEN3_0_6B.key
SMALL = replace(RACK, host="pi-01", accelerator="cpu", usable_bytes=GIB // 8, gpus=[], ram_bytes=GIB // 4)
LAPTOP = replace(RACK, host="laptop", accelerator="mps", usable_bytes=GIB // 4, gpus=[Gpu("Apple GPU", GIB // 4)])
BIG_LAPTOP = replace(LAPTOP, usable_bytes=64 * GIB, gpus=[Gpu("Apple GPU", 64 * GIB)])


def join(harness: Harness, pool: str, node: NodeReport = RACK, worker: str | None = None) -> dict[str, Any]:
    body = {"id": worker or f"w-{node.host}", "host": node.host, "kinds": ["train"], "pool": pool}
    body["hardware"] = node.as_dict()
    assert harness.internal("/register", body).status_code == 200
    return body


def deploy(harness: Harness, pool: str | None = None, name: str = SLUG, **extra: Any) -> Any:
    body = {"deployed": True} | ({"pool": pool} if pool is not None else {}) | extra
    return harness.client.post(f"/api/models/{name}/deploy", json=body)


def on_coordinator(harness: Harness, node: NodeReport) -> None:
    harness.app.state.node = node


def reconcile(engine_host: EngineHost) -> set[str]:
    reply = engine_host.client.check_in(engine_host.running_keys(), False, 0.0, engine_host.waiting())
    engine_host.apply(reply)
    return set(engine_host.running)


def host(harness: Harness, body: dict[str, Any]) -> tuple[EngineHost, list[str]]:
    config = WorkerConfig(
        api_url="http://testserver",
        token=harness.join_token(body["pool"]),
        home=harness.settings.home / body["id"],
        pool=body["pool"],
    )
    config.id, config.host, config.hardware = body["id"], body["host"], body["hardware"]
    started: list[str] = []

    class Child:
        def __init__(self, key: str) -> None:
            self.key = key
            started.append(key)

        def shutdown(self) -> None:
            started.remove(self.key)

    found = EngineHost(
        config, CoordinatorClient(config, http=harness.client), launch=lambda key, _token, _env: Child(key)
    )
    return found, started


def deployment(harness: Harness, name: str = SLUG) -> dict[str, Any]:
    return next(row for row in harness.client.get("/api/models").json() if row["key"] == name)["deployment"]


def audits(harness: Harness) -> list[dict[str, Any]]:
    with harness.sessions() as session:
        found = session.scalars(select(AuditEvent).where(AuditEvent.action == "model.deploy").order_by(AuditEvent.id))
        return [event.detail for event in found]


def test_deploy_runs_on_the_pool_asked_for_and_says_so(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    join(harness, "rack")
    create_model(harness)
    response = deploy(harness, "rack")
    assert response.status_code == 200, response.text
    found = deployment(harness)
    assert (found["pool"], found["replicas"]) == ("rack", 1)
    assert {"version": None, "pool": "rack", "replicas": 1}.items() <= audits(harness)[-1].items()
    config = harness.app.state.gateway_config.current()
    assert config.routes[SLUG].pool == "rack" and config.placements[BASE] == {"rack": 1}
    placement = harness.client.get(f"/api/models/{SLUG}/placement").json()
    assert placement["pool"] == "rack" and placement["automatic"] == "local"
    rack = next(pool for pool in placement["pools"] if pool["name"] == "rack")
    assert rack["fit"]["level"] == "fits" and rack["machines"] == 1


def test_unknown_or_too_small_pools_are_refused(harness: Harness) -> None:
    join(harness, "pi", SMALL)
    create_model(harness)
    missing = deploy(harness, "nowhere")
    assert missing.status_code == 422 and missing.json()["detail"] == "There is no compute pool named nowhere"
    small = deploy(harness, "pi")
    assert small.status_code == 422 and "does not fit in pool pi" in small.json()["detail"]
    assert deployment(harness)["state"] == "not_deployed"


def test_automatic_prefers_this_machine_then_the_roomiest_pool(harness: Harness) -> None:
    join(harness, "rack")
    join(harness, "pi", SMALL)
    create_model(harness)
    on_coordinator(harness, BIG_LAPTOP)
    assert harness.client.get(f"/api/models/{SLUG}/placement").json()["automatic"] == "local"
    on_coordinator(harness, LAPTOP)
    assert harness.client.get(f"/api/models/{SLUG}/placement").json()["automatic"] == "rack"
    assert deploy(harness, "auto").json()["deployed"] and deployment(harness)["pool"] == "rack"


def test_nothing_fits_anywhere_is_refused(harness: Harness) -> None:
    on_coordinator(harness, LAPTOP)
    join(harness, "pi", SMALL)
    create_model(harness)
    refused = deploy(harness)
    assert refused.status_code == 422 and "fits in no compute pool" in refused.json()["detail"]


def test_a_new_pool_moves_a_deployed_model_and_keeps_it_when_left_out(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    rack = join(harness, "rack")
    create_model(harness)
    assert deploy(harness).status_code == 200 and deployment(harness)["pool"] == "local"
    engine_host, started = host(harness, rack)
    reconcile(engine_host)
    assert started == []
    assert deploy(harness, "rack").status_code == 200
    assert (deployment(harness)["pool"], deployment(harness)["moving_to"]) == ("local", "rack")
    assert audits(harness)[-1]["from_pool"] == "local"
    reconcile(engine_host)
    assert started == [BASE]
    assert deploy(harness, "local").status_code == 200
    assert (deployment(harness)["pool"], deployment(harness)["moving_to"]) == ("local", None)
    reconcile(engine_host)
    assert started == []


def test_promote_keeps_the_pool_or_takes_a_new_one(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    join(harness, "rack")
    create_on_data(harness)
    finish(harness, "eval", accuracy=0.4)
    promote = f"/api/models/{SLUG}/versions/0/promote"
    assert harness.client.post(promote, json={"pool": "rack"}).status_code == 200
    assert deployment(harness)["pool"] == "rack"
    assert harness.client.post(promote).status_code == 200
    assert deployment(harness)["pool"] == "rack"
    assert harness.client.post(promote, json={"pool": "nowhere"}).status_code == 422


@pytest.mark.usefixtures("clock")
def test_workers_in_the_pool_start_and_stop_its_engines(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    first = join(harness, "rack")
    second = join(harness, "rack", replace(RACK, host="gpu-02"))
    twin = join(harness, "rack", worker="w-zz-twin")
    local = join(harness, "local", replace(RACK, host="cpu-01"))
    create_model(harness)
    hosts = {name: host(harness, body) for name, body in [("a", first), ("b", second), ("t", twin), ("l", local)]}
    assert deploy(harness, "rack").status_code == 200
    for engine_host, _ in hosts.values():
        reconcile(engine_host)
    assert sorted(len(started) for started in [hosts["a"][1], hosts["b"][1]]) == [0, 1]
    assert hosts["t"][1] == [] and hosts["l"][1] == []
    assert deploy(harness, replicas=2).status_code == 200 and deployment(harness)["replicas"] == 2
    for engine_host, _ in hosts.values():
        reconcile(engine_host)
    assert hosts["a"][1] == [BASE] and hosts["b"][1] == [BASE]
    stopped = harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False})
    assert stopped.status_code in (200, 202)
    for engine_host, _ in hosts.values():
        reconcile(engine_host)
    assert hosts["a"][1] == [] and hosts["b"][1] == []


def worker_body(pool: str) -> dict[str, Any]:
    return {"worker": {"id": "w", "host": "h", "kinds": [], "pool": pool}}


def test_engines_answer_only_with_the_worker_token(harness: Harness) -> None:
    body = worker_body("rack")
    assert harness.client.post("/internal/worker/check-in", json=body).status_code == 401
    found = harness.internal("/check-in", body).json()
    assert found["engines"] == [] and signed_claim(harness.settings, found["engine_token"]) is not None
    assert signed_claim(harness.settings, found["engine_token"] + "0") is None
    assert harness.settings.secret("gateway_token") not in str(found)
    local = harness.internal("/check-in", worker_body("local")).json()["engine_token"]
    assert local == harness.settings.secret("gateway_token")
    announce = {"id": "e-local", "host": "h", "url": "http://127.0.0.1:8300", "base_model": BASE}
    announce |= {"engine": "transformers", "state": "loading", "pool": "local"}
    assert harness.client.post("/internal/gateway/engines", json=announce, headers=bearer(local)).status_code == 200


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_worker_token_reaches_no_gateway_endpoint(harness: Harness) -> None:
    worker = bearer(harness.token)
    assert harness.client.get("/internal/gateway/config", headers=worker).status_code == 401
    assert harness.client.get("/internal/gateway/bases", headers=worker).status_code == 401
    engine = {"id": "e", "host": "h", "url": "http://h:1", "base_model": BASE, "engine": "sglang", "state": "ready"}
    assert harness.client.post("/internal/gateway/engines", json=engine, headers=worker).status_code == 401


def test_engine_token_reaches_only_what_engines_need(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    finish(harness, "train")
    place_trial(harness, BASE, "rack")
    token = harness.internal("/check-in", worker_body("rack")).json()["engine_token"]
    engine = bearer(token)
    announce = {"id": "e", "host": "h", "url": "http://h:1", "base_model": BASE, "engine": "sglang", "state": "ready"}
    announced = harness.client.post("/internal/gateway/engines", json=announce | {"pool": "rack"}, headers=engine)
    gateway = harness.settings.secret("gateway_token")
    assert announced.json() == {"call_token": call_token(gateway, "rack"), "tls": True, "restart": False}
    assert call_token(gateway, "rack") != call_token(gateway, "local") and gateway not in announced.text
    elsewhere = harness.client.post("/internal/gateway/engines", json=announce, headers=engine)
    assert elsewhere.status_code == 403 and "pool rack only" in elsewhere.json()["detail"]
    assert harness.client.get("/internal/gateway/bases", headers=engine).status_code == 200
    assert harness.client.get("/internal/gateway/artifacts/nope", headers=engine).status_code == 404
    for method, path in [("GET", "/config"), ("POST", "/logs"), ("POST", "/feedback"), ("POST", "/gateways")]:
        refused = harness.client.request(method, f"/internal/gateway{path}", headers=engine, json={})
        assert refused.status_code == 403 and "engine token" in refused.json()["detail"], path
    adapter = harness.upload(fake_adapter(), "adapter", "tar", "adapter")
    data = harness.upload(b"question,answer\n", "dataset_version", "file", "data.csv")
    assert harness.client.get(f"/internal/gateway/artifacts/{adapter}", headers=engine).status_code == 200
    assert harness.client.get(f"/internal/gateway/artifacts/{data}", headers=engine).status_code == 403
    idle = bearer(harness.internal("/check-in", worker_body("lab")).json()["engine_token"])
    elsewhere_adapter = harness.client.get(f"/internal/gateway/artifacts/{adapter}", headers=idle)
    assert elsewhere_adapter.status_code == 403 and "served in pool lab" in elsewhere_adapter.json()["detail"]
    assert harness.client.get(f"/internal/gateway/artifacts/{data}", headers=harness.gateway_headers).status_code == 200
    forged = bearer(token.replace(".rack.", ".local."))
    assert harness.client.get("/internal/gateway/bases", headers=forged).status_code == 401
    assert harness.client.get("/internal/gateway/bases", headers=bearer("engine.rack.00")).status_code == 401


@pytest.mark.parametrize("pool", ["local", "rack"])
def test_engines_learn_their_call_token_from_coordinator_and_gateways_reach_them(
    harness: Harness, tmp_path: Path, pool: str
) -> None:
    gateway = harness.settings.secret("gateway_token")
    place_trial(harness, BASE, pool)
    credential = gateway if pool == "local" else harness.internal("/check-in", worker_body(pool)).json()["engine_token"]
    fake = FakeBackend(output=pool)
    url = "http://testserver"
    app = create_engine_app(
        QWEN3_0_6B,
        "http://coordinator",
        credential,
        tmp_path,
        backend=fake,
        http=harness.client,
        url=url,
        pool=pool,
        node=RACK,
    )
    elsewhere = "lab" if pool == "local" else "local"
    with TestClient(app) as engine:
        assert wait_until(lambda: engine.get("/health", headers=call_headers(gateway, pool)).status_code == 200)
        assert engine.get("/health", headers=call_headers(gateway, elsewhere)).status_code == 401
        assert engine.post("/generate", json={"messages": []}).status_code == 401
        assert engine.post("/drain", json={}).status_code == 401
        assert fake.requests == []
        backend = EngineBackend(lambda: {BASE: [{"url": url, "state": "ready", "pool": pool}]}, gateway, http=engine)
        assert backend.complete(request(pool)).text == pool
        backend.probe = engine
        backend.check_all()
        assert backend.balancer.state({"url": url}) == "ready"
        wrong = EngineBackend(
            lambda: {BASE: [{"url": url, "state": "ready", "pool": pool}]}, GATEWAY_TOKEN, http=engine
        )
        with pytest.raises(
            EngineUnavailableError, match="answers only gateways that hold the coordinator's gateway token"
        ):
            wrong.complete(request(pool))
        assert len(fake.requests) == 1


def test_pool_credentials_get_only_the_weights_placed_in_their_pool(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    join(harness, "rack")
    create_model(harness)
    assert deploy(harness, "rack").status_code == 200
    rack = bearer(harness.internal("/check-in", worker_body("rack")).json()["engine_token"])
    lab = bearer(harness.internal("/check-in", worker_body("lab")).json()["engine_token"])
    for path in (f"/internal/gateway/bases/{BASE}", f"/internal/gateway/bases/{BASE}/files/config.json"):
        assert harness.client.get(path, headers=rack).status_code != 403, path
        for other in (lab, bearer(harness.join_token("lab"))):
            refused = harness.client.get(path, headers=other)
            assert refused.status_code == 403 and "placed in pool lab" in refused.json()["detail"], path
    with harness.sessions() as session:
        found = session.scalars(select(AuditEvent).where(AuditEvent.action == "join_token.refused")).all()
    assert any(event.detail.get("base_model") == BASE for event in found)


def announce(harness: Harness, state: str, pool: str = "rack") -> None:
    body = {"id": f"e-{pool}", "host": RACK.host, "url": f"http://{pool}:9000", "base_model": BASE}
    body |= {"engine": "sglang", "state": state, "pool": pool, "managed": True}
    response = harness.client.post("/internal/gateway/engines", json=body, headers=harness.gateway_headers)
    assert response.status_code == 200


@pytest.mark.usefixtures("clock")
def test_status_says_where_it_runs_and_waits_for_a_machine(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    join(harness, "rack")
    create_model(harness)
    deploy(harness, "rack")
    assert (deployment(harness)["state"], deployment(harness)["waiting"]) == ("starting", False)
    with harness.sessions() as session:
        session.execute(update(Worker).values(seen_at=now() - timedelta(minutes=5)))
        session.commit()
    waiting = deployment(harness)
    assert waiting["waiting"] and waiting["label"] == "Base model · Waiting for a machine"
    announce(harness, "fetching")
    assert deployment(harness)["label"] == "Base model · Fetching weights"
    announce(harness, "ready")
    assert deployment(harness)["state"] == "running"
    row = next(row for row in harness.client.get("/api/models").json() if row["key"] == SLUG)
    assert row["deployment"]["pool"] == "rack" and [item["pool"] for item in row["replicas"]] == ["rack"]


def test_a_model_waiting_for_a_free_engine_port_says_why_where_its_status_shows(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    body = join(harness, "rack")
    create_model(harness)
    assert deploy(harness, "rack").status_code == 200
    engine_host, started = host(harness, body)
    starts = engine_host.launch

    def taken(_key: str, _token: str, _env: dict[str, str]) -> Any:
        raise PortsTakenError(ports_taken(range(8300, 8301), RACK.host))

    engine_host.launch = taken
    reconcile(engine_host)
    assert engine_host.waiting() == {BASE: "ports"}
    checking = worker_module.Worker(engine_host.config, client=engine_host.client, engines=engine_host)
    assert checking.check_in(0.0) is None
    found = deployment(harness)
    assert (found["state"], found["label"]) == ("starting", "Base model · Waiting for a free port on gpu-01")
    assert found["waiting_for"] == {
        "reason": "ports",
        "host": "gpu-01",
        "label": "Waiting for a free port on gpu-01",
        "fix": "Undeploy another model in pool rack, or restart the worker on gpu-01 with more --engine-ports.",
    }
    [waiting] = [item for item in problems(harness.client) if item["kind"] in ("model_down", "model_waiting")]
    assert (waiting["kind"], waiting["severity"], waiting["text"], waiting["machine"]) == (
        "model_waiting",
        "warning",
        "Support Triage is waiting for a free port on gpu-01",
        "rack/gpu-01",
    )
    engine_host.launch = starts
    reconcile(engine_host)
    reconcile(engine_host)
    assert started == [BASE] and engine_host.waiting() == {}
    assert deployment(harness)["waiting_for"] is None
    [down] = [item for item in problems(harness.client) if item["kind"] == "model_down"]
    assert (down["severity"], down["text"]) == ("critical", "Support Triage is down: no machine is running it")


def test_the_local_worker_starts_no_engine_for_a_model_placed_elsewhere(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    join(harness, "rack")
    create_model(harness)
    deploy(harness, "rack")
    announce(harness, "ready")
    announce(harness, "ready", pool="local")
    config = harness.app.state.gateway_config.rebuild()
    assert local_engines(config, {BASE}) == []
    assert {entry["pool"] for entry in config.engines[BASE]} == {"rack", "local"}


def request(pool: str | None) -> CompletionRequest:
    return CompletionRequest(QWEN3_0_6B, [{"role": "user", "content": "hi"}], None, 8, pool=pool)


A, B, C = "http://a:8200", "http://b:8200", "http://c:8200"


def test_gateway_routes_a_deployment_only_to_healthy_engines_in_its_pool() -> None:
    pools = ["local", "rack", "rack"]
    engines = {BASE: [entry | {"pool": pool} for entry, pool in zip(replicas(A, B, C), pools, strict=True)]}
    fake = FakeEngines(failing={B})
    backend = EngineBackend(lambda: engines, GATEWAY_TOKEN, http=fake)
    answers = {backend.complete(request("rack")).text for _ in range(4)}
    assert answers == {C}
    assert backend.balancer.state({"url": B}) == "down"
    assert backend.complete(request("local")).text == A
    with pytest.raises(EngineUnavailableError, match="in pool gpu"):
        backend.complete(request("gpu"))


def test_the_gateway_waits_for_a_missing_engine_only_when_the_coordinator_starts_one() -> None:
    asked: list[str] = []
    answers = [Demanded(False, "no machine in pool rack is online"), Demanded(True), Demanded(True, "a GPU is busy")]
    ticks = itertools.count()
    backend = DemandBackend(
        dict,
        GATEWAY_TOKEN,
        lambda key, _pool: asked.append(key) or answers[min(len(asked), len(answers)) - 1],
        http=FakeEngines(set()),
        clock=lambda: 30.0 * next(ticks),
        sleep=lambda _seconds: None,
    )
    with pytest.raises(EngineUnavailableError, match="no machine in pool rack is online"):
        backend.complete(request("rack"))
    with pytest.raises(EngineUnavailableError, match="a GPU is busy"):
        backend.complete(request(None))
    assert asked == [BASE, BASE, BASE]


def test_coordinator_keeps_an_engine_running_only_for_a_live_model(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    config = harness.app.state.gateway_config.rebuild()
    assert f"{SLUG}@1" in config.routes and local_engines(config, set()) == []
    promoted = harness.client.post(f"/api/models/{SLUG}/versions/1/promote")
    assert promoted.status_code == 200, promoted.text
    assert local_engines(harness.app.state.gateway_config.rebuild(), set()) == [BASE]


def test_an_engine_no_live_model_needs_stops_once_idle() -> None:
    moment = [0.0]
    demand = Demand(idle=60, clock=lambda: moment[0])
    demand.ask(BASE, "rack")
    moment[0] = 30
    demand.ask(BASE)
    assert demand.placed("rack") == {BASE} and demand.placed("local") == set()
    moment[0] = 91
    assert demand.placed("rack") == set() and demand.pool_of(BASE) is None


CPU_BOX = replace(RACK, host="cpu-01", accelerator="cpu", usable_bytes=24 * GIB, gpus=[], ram_bytes=32 * GIB)


def gguf_variant(harness: Harness, base: str | None = None) -> dict[str, Any]:
    query = {"base": base} if base else {}
    placement = harness.client.get(f"/api/models/{SLUG}/placement", params=query).json()
    return {pool["name"]: pool["gguf_variant"] for pool in placement["pools"]}


def test_a_pool_with_no_gpu_suggests_the_gguf_variant_llama_cpp_runs_faster(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    join(harness, "rack")
    join(harness, "edge", CPU_BOX)
    create_model(harness)
    found = gguf_variant(harness)
    assert found["local"] is None and found["rack"] is None
    assert found["edge"] == {
        "key": "qwen3-0.6b-q8_0-gguf",
        "name": "Qwen3 0.6B Q8_0",
        "catalog_id": BASE,
        "installed": False,
        "llama_cpp": False,
        "reason": "cpu",
        "experts_in_ram": False,
    }
    join(harness, "edge", replace(CPU_BOX, host="cpu-02", engines=["transformers", "llamacpp"]))
    add_gguf(harness)
    assert {"installed": True, "llama_cpp": True}.items() <= gguf_variant(harness)["edge"].items()
    assert gguf_variant(harness, base="qwen3-0.6b-q8_0-gguf")["edge"] is None


def test_a_pool_with_a_gpu_machine_suggests_nothing(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    join(harness, "edge", CPU_BOX)
    join(harness, "edge", replace(RACK, host="gpu-02"))
    create_model(harness)
    assert gguf_variant(harness)["edge"] is None
