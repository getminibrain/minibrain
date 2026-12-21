import threading
import time
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.auth.engine_calls import call_token
from minibrain.base_models import base_model
from minibrain.gateway.config import hold_of
from minibrain.models import on_demand
from minibrain.models.deployments import deployed_rows, served_name
from minibrain.models.health import NO_MEMORY
from minibrain.models.on_demand import (
    ALWAYS_ON,
    FIXED,
    ON_DEMAND,
    last_request_of,
    loaded_now,
    requested,
    unload,
    unloadable,
)
from minibrain.registry.models import Deployment, DeploymentLoad, EngineGrant, now
from minibrain.serve.backend import CompletionRequest, ModelLoadError
from minibrain.serve.engine import create_engine_app
from minibrain.serve.engines import HOLD_POLL_SECONDS, DemandBackend, Demanded, Wakes
from minibrain.serve.host import EngineHost
from tests.conftest import FrozenClock, Harness
from tests.security.test_v1_error_text import SECRET_PLACES
from tests.test_compute import RACK
from tests.test_deploy_pools import BASE, BIG_LAPTOP, deploy, deployment, host, join, on_coordinator, reconcile
from tests.test_flow import SLUG
from tests.test_gpu_placement import TWO_GPUS
from tests.test_no_data import create_bare
from tests.test_notifications import of_kind, sync
from tests.test_problems import kinds, problems
from tests.test_streaming import Streaming
from tests.test_teardown import add_base

ROOM = "Placement needed its GPUs for Tiny"
ONE_GPU = replace(TWO_GPUS, gpus=TWO_GPUS.gpus[:1], usable_bytes=TWO_GPUS.gpus[0].memory_bytes)
ASK = {"model": SLUG, "messages": [{"role": "user", "content": "Where is my parcel?"}], "max_tokens": 16}


def set_class(harness: Harness, name: str, kind: str) -> None:
    with harness.sessions() as session:
        found = next(item for row, item in deployed_rows(session) if served_name(row) == name)
        found.gpu_class = kind
        session.commit()


def placed_model(harness: Harness, node: Any = RACK, replicas: int = 1) -> tuple[EngineHost, list[str]]:
    on_coordinator(harness, BIG_LAPTOP)
    body = join(harness, "rack", node)
    create_bare(harness, name="Support Triage")
    assert deploy(harness, "rack", replicas=replicas).status_code == 200
    set_class(harness, SLUG, ON_DEMAND)
    engine_host, started = host(harness, body)
    reconcile(engine_host)
    return engine_host, started


def announce(harness: Harness, state: str = "ready", in_flight: int = 0, copy: int = 1, base: str = BASE) -> None:
    body = {"id": f"e-{base}-{copy}", "host": RACK.host, "url": f"http://gpu-01:{9000 + copy}", "base_model": base}
    body |= {"engine": "sglang", "state": state, "pool": "rack", "managed": True, "in_flight": in_flight}
    if state == "failed":
        body |= {"code": NO_MEMORY, "error": "CUDA out of memory on gpu-01 in pool rack"}
    response = harness.client.post("/internal/gateway/engines", json=body, headers=harness.gateway_headers)
    assert response.status_code == 200, response.text


def take(harness: Harness, place: tuple[str, str] = (BASE, "rack")) -> list[str]:
    with harness.sessions() as session:
        found = unload(session, place, ROOM)
        session.commit()
    return found


def unloaded(harness: Harness, engine_host: EngineHost, clock: FrozenClock, copies: int = 1) -> None:
    for copy in range(1, copies + 1):
        announce(harness, copy=copy)
    assert take(harness) == [SLUG]
    clock.advance(seconds=3)
    for copy in range(1, copies + 1):
        announce(harness, copy=copy)
    reconcile(engine_host)
    reconcile(engine_host)
    for copy in range(1, copies + 1):
        announce(harness, "stopped", copy=copy)


def activity(harness: Harness, action: str) -> list[dict[str, Any]]:
    events = harness.client.get(f"/api/models/{SLUG}/activity").json()["events"]
    return [event for event in events if event["action"] == action]


def grants(harness: Harness) -> list[str]:
    with harness.sessions() as session:
        return [row.slot for row in session.scalars(select(EngineGrant))]


def loads(harness: Harness) -> list[tuple[str, float | None]]:
    with harness.sessions() as session:
        return [
            (row.outcome, row.seconds) for row in session.scalars(select(DeploymentLoad).order_by(DeploymentLoad.id))
        ]


def loading(harness: Harness) -> bool:
    with harness.sessions() as session:
        return session.scalar(select(Deployment.load_asked_at)) is not None


def ask_coordinator(client: TestClient, headers: dict[str, str]) -> Callable[[str, str | None], Demanded]:
    def ask(base: str, pool: str | None) -> Demanded:
        found = client.post("/internal/gateway/demand", json={"base": base, "pool": pool}, headers=headers).json()
        return Demanded(found["starts"], found["reason"], found["waiting_for"], found["failure"], found["held_by"])

    return ask


class Gate:
    def __init__(self, engine: TestClient) -> None:
        self.engine = engine
        self.state = "loading"

    def refused(self, method: str, url: str) -> httpx.Response:
        status = 500 if self.state == "failed" else 503
        detail = "Out of memory loading qwen3-0.6b on gpu-01" if self.state == "failed" else "loading"
        return httpx.Response(status, json={"detail": detail}, request=httpx.Request(method, url))

    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        if self.state != "ready" and url.endswith("/generate"):
            return self.refused(method, url)
        return self.engine.request(method, url, **kwargs)

    def stream(self, method: str, url: str, **kwargs: Any) -> Any:
        if self.state != "ready":
            return nullcontext(self.refused(method, url))
        return self.engine.stream(method, url, **kwargs)


class Load:
    def __init__(
        self, harness: Harness, engine_host: EngineHost, clock: FrozenClock, ready_after: float = 30.0
    ) -> None:
        self.harness = harness
        self.engine_host = engine_host
        self.clock = clock
        self.ready_after = ready_after
        self.ready = False
        self.ticks = 0.0
        self.naps = 0
        self.failure = False
        self.gate: Gate | None = None

    def now(self) -> float:
        return self.ticks

    def sleep(self, seconds: float) -> None:
        self.ticks += seconds
        self.naps += 1
        if self.naps == 1:
            reconcile(self.engine_host)
        if self.naps == 1 and BASE in self.engine_host.running:
            announce(self.harness, "loading")
        if not self.ready and self.ticks >= self.ready_after:
            self.ready = True
            self.clock.advance(seconds=12)
            state = "failed" if self.failure else "ready"
            announce(self.harness, state)
            if self.gate is not None:
                self.gate.state = state


def gateway_backend(harness: Harness, engine: TestClient, step: Load, ask: Any = None) -> DemandBackend:
    config = harness.app.state.gateway_config
    step.gate = Gate(engine)
    backend = DemandBackend(
        lambda: config.current().engines,
        harness.settings.secret("gateway_token"),
        ask or ask_coordinator(harness.client, harness.gateway_headers),
        http=step.gate,
        clock=step.now,
        sleep=step.sleep,
        holds=lambda key, pool: hold_of(config.current(), key, pool),
    )
    harness.gateway.state.backend = backend
    return backend


@pytest.fixture
def engine(harness: Harness, tmp_path: Path) -> Iterator[TestClient]:
    app = create_engine_app(
        base_model(BASE),
        "http://coordinator",
        "t",
        tmp_path / "engine",
        backend=Streaming(),
        http=harness.client,
        call_token=call_token(harness.settings.secret("gateway_token"), "rack"),
    )
    with TestClient(app) as found:
        yield found


def app_key(harness: Harness) -> dict[str, str]:
    secret = harness.client.post("/api/keys", json={"name": "app", "all_models": True}).json()["secret"]
    return {"Authorization": f"Bearer {secret}"}


def test_placement_unloads_an_on_demand_model_cleanly_and_it_reads_unloaded_never_down(
    harness: Harness, clock: FrozenClock
) -> None:
    engine_host, started = placed_model(harness)
    assert started == [BASE] and grants(harness) == [BASE]
    announce(harness)
    assert take(harness) == [SLUG]
    reconcile(engine_host)
    assert started == [BASE]
    clock.advance(seconds=3)
    announce(harness, in_flight=1)
    reconcile(engine_host)
    assert started == [BASE]
    announce(harness)
    reconcile(engine_host)
    reconcile(engine_host)
    assert started == [] and grants(harness) == []
    announce(harness, "stopped")
    config = harness.app.state.gateway_config.current()
    assert BASE not in config.engines and BASE not in config.placements and config.unloaded == {BASE: ["rack"]}
    found = deployment(harness)
    assert (found["state"], found["label"], found["unload_reason"]) == ("unloaded", "Base model · Unloaded", ROOM)
    assert found["failure"] is None
    assert "model_down" not in kinds(problems(harness.client))
    sync(harness)
    assert of_kind(harness.client, "model_down") == []
    [line] = activity(harness, "model.unload")
    assert (line["text"], line["detail"], line["tone"]) == (f"unloaded {SLUG} to free its GPUs", ROOM, "neutral")


def can_take(harness: Harness) -> bool:
    with harness.sessions() as session:
        return unloadable(session, (BASE, "rack"))


def test_fixed_and_always_on_models_are_never_unloaded(harness: Harness) -> None:
    placed_model(harness)
    for kind in (FIXED, ALWAYS_ON):
        set_class(harness, SLUG, kind)
        assert not can_take(harness)
        assert take(harness) == []
        assert deployment(harness)["state"] != "unloaded"
    set_class(harness, SLUG, ON_DEMAND)
    assert can_take(harness)
    assert take(harness) == [SLUG]


def test_a_request_for_an_unloaded_model_waits_while_it_loads_then_gets_its_answer(
    harness: Harness, clock: FrozenClock, engine: TestClient
) -> None:
    engine_host, started = placed_model(harness)
    unloaded(harness, engine_host, clock)
    step = Load(harness, engine_host, clock)
    gateway_backend(harness, engine, step)
    answer = harness.client.post("/v1/chat/completions", json=ASK, headers=app_key(harness))
    assert answer.status_code == 200, answer.text
    assert answer.json()["choices"][0]["message"]["content"].endswith("Hello there.")
    assert started == [BASE]
    assert loads(harness) == [("ready", 12.0)]
    found = deployment(harness)
    assert found["state"] != "unloaded" and found["load_seconds"] == 12.0
    [line] = activity(harness, "model.load")
    assert (line["text"], line["detail"], line["tone"]) == (
        f"loaded {SLUG} on request in 12 s",
        "a request arrived while it was unloaded",
        "success",
    )


def test_a_stream_for_an_unloaded_model_streams_once_it_has_loaded(
    harness: Harness, clock: FrozenClock, engine: TestClient
) -> None:
    engine_host, _ = placed_model(harness)
    unloaded(harness, engine_host, clock)
    gateway_backend(harness, engine, Load(harness, engine_host, clock))
    reply = harness.client.post("/v1/chat/completions", json=ASK | {"stream": True}, headers=app_key(harness))
    assert reply.status_code == 200, reply.text
    chunks = [line.removeprefix("data: ") for line in reply.text.split("\n\n") if line.startswith("data: {")]
    assert len(chunks) > 2 and reply.text.rstrip().endswith("data: [DONE]")
    assert '"content": "lo "' in reply.text and loads(harness) == [("ready", 12.0)]


def test_a_load_that_waits_for_a_gpu_held_by_an_always_on_model_times_out_saying_so(
    harness: Harness, clock: FrozenClock, engine: TestClient
) -> None:
    engine_host, started = placed_model(harness, ONE_GPU)
    unloaded(harness, engine_host, clock)
    add_base(harness)
    assert deploy(harness, "rack", name="tiny").status_code == 200
    set_class(harness, "tiny", ALWAYS_ON)
    reconcile(engine_host)
    assert started == ["tiny"]
    assert harness.client.put("/api/policies/load_hold_minutes", json={"value": 1}).status_code == 200
    step = Load(harness, engine_host, clock, ready_after=float("inf"))
    gateway_backend(harness, engine, step)
    reply = harness.client.post("/v1/chat/completions", json=ASK, headers=app_key(harness))
    assert reply.status_code == 503 and reply.headers["retry-after"] == "30"
    error = reply.json()["error"]
    assert (error["type"], error["code"]) == ("server_error", "model_load_timeout")
    assert error["message"].startswith(
        f"{SLUG} did not finish loading within 1 minute: it is waiting for a GPU held by an Always on model; "
        "try again in 30 s (request "
    )
    assert not any(place in error["message"] for place in SECRET_PLACES)
    assert 60 <= step.ticks <= 61 and started == ["tiny"]


def test_a_load_that_fails_returns_why_it_failed(harness: Harness, clock: FrozenClock, engine: TestClient) -> None:
    engine_host, _ = placed_model(harness)
    unloaded(harness, engine_host, clock)
    step = Load(harness, engine_host, clock)
    step.failure = True
    gateway_backend(harness, engine, step)
    reply = harness.client.post("/v1/chat/completions", json=ASK, headers=app_key(harness))
    assert reply.status_code == 503
    error = reply.json()["error"]
    assert error["code"] == "model_load_failed"
    assert error["message"].startswith(f"{SLUG} could not load: out of memory (request ")
    assert not any(place in error["message"] for place in SECRET_PLACES)
    harness.app.state.gateway_config.current()
    with harness.sessions() as session:
        on_demand.settle(session)
    assert loads(harness) == [("failed", 12.0)]
    [line] = activity(harness, "model.load")
    assert (line["text"], line["detail"], line["tone"]) == (
        f"could not load {SLUG} on request",
        "Out of memory",
        "failed",
    )


def test_requests_held_together_share_one_load(harness: Harness, clock: FrozenClock, engine: TestClient) -> None:
    engine_host, started = placed_model(harness)
    unloaded(harness, engine_host, clock)
    config = harness.app.state.gateway_config
    backend = DemandBackend(
        lambda: config.current().engines,
        harness.settings.secret("gateway_token"),
        ask_coordinator(harness.client, harness.gateway_headers),
        http=engine,
        holds=lambda key, pool: hold_of(config.current(), key, pool),
    )
    harness.gateway.state.backend = backend
    auth = app_key(harness)
    answers: list[int] = []
    callers = [
        threading.Thread(
            target=lambda: answers.append(
                harness.client.post("/v1/chat/completions", json=ASK, headers=auth).status_code
            )
        )
        for _ in range(6)
    ]
    for caller in callers:
        caller.start()
    deadline = time.monotonic() + 30
    while not loading(harness) and time.monotonic() < deadline:
        time.sleep(0.05)
    reconcile(engine_host)
    announce(harness)
    for caller in callers:
        caller.join(timeout=30)
    assert answers == [200] * 6
    assert started == [BASE] and loads(harness) == [("ready", 0.0)]
    assert len(activity(harness, "model.load")) == 1


def test_concurrent_asks_on_one_gateway_make_one_call() -> None:
    release = threading.Event()
    calls: list[str] = []

    def ask(base: str, pool: str | None) -> Demanded:
        calls.append(base)
        release.wait(5)
        return Demanded(True)

    wakes = Wakes(ask)
    found: list[Demanded] = []
    threads = [threading.Thread(target=lambda: found.append(wakes(BASE, "rack"))) for _ in range(8)]
    for thread in threads:
        thread.start()
    time.sleep(0.3)
    release.set()
    for thread in threads:
        thread.join(timeout=5)
    assert calls == [BASE] and found == [Demanded(True)] * 8


def test_two_coordinators_asked_at_once_load_an_unloaded_model_once(harness: Harness, clock: FrozenClock) -> None:
    engine_host, _ = placed_model(harness)
    unloaded(harness, engine_host, clock)
    with harness.sessions() as first, harness.sessions() as second:
        mine = requested(first, BASE, "rack")
        theirs = requested(second, BASE, "rack")
        assert [item.unloaded_at is not None for item in mine + theirs] == [True, True]
        assert loaded_now(first, mine[0], now())
        first.commit()
        assert not loaded_now(second, theirs[0], now())
        second.commit()
    assert deployment(harness)["loading"]
    with harness.sessions() as session:
        loading = session.scalars(select(Deployment).where(Deployment.load_asked_at.is_not(None))).all()
    assert len(loading) == 1


def test_an_unloaded_model_with_replicas_loads_one_copy_first_then_the_rest(
    harness: Harness, clock: FrozenClock
) -> None:
    engine_host, started = placed_model(harness, replicas=2)
    assert sorted(started) == [BASE, f"{BASE}#2"]
    unloaded(harness, engine_host, clock, copies=2)
    assert started == []
    ask = ask_coordinator(harness.client, harness.gateway_headers)
    assert ask(BASE, "rack").starts
    assert harness.app.state.gateway_config.current().placements[BASE] == {"rack": 1}
    reconcile(engine_host)
    assert started == [BASE]
    announce(harness)
    assert harness.app.state.gateway_config.current().placements[BASE] == {"rack": 2}
    reconcile(engine_host)
    assert sorted(started) == [BASE, f"{BASE}#2"]


def test_each_deployment_keeps_when_a_request_last_reached_it(harness: Harness) -> None:
    placed_model(harness)
    with harness.sessions() as session:
        found = session.scalar(select(Deployment))
        assert found is not None and found.last_request_at is None
        made = last_request_of(found)
    answer = harness.client.post("/v1/chat/completions", json=ASK, headers=app_key(harness))
    assert answer.status_code == 200, answer.text
    harness.flush_logs()
    with harness.sessions() as session:
        found = session.scalar(select(Deployment))
        assert found is not None and found.last_request_at is not None
        assert last_request_of(found) == found.last_request_at >= made
    assert deployment(harness)["last_request_at"] is not None


def test_a_worker_waiting_for_work_hears_of_a_load_at_once(harness: Harness, clock: FrozenClock) -> None:
    engine_host, _ = placed_model(harness)
    unloaded(harness, engine_host, clock)
    worker = {"id": "w-gpu-01", "host": RACK.host, "kinds": ["train"], "pool": "rack", "hardware": RACK.as_dict()}
    took: list[float] = []

    def check_in() -> None:
        began = time.monotonic()
        response = harness.internal("/check-in", {"worker": worker, "job": True, "wait": 20})
        assert response.status_code == 200, response.text
        took.append(time.monotonic() - began)

    waiting = threading.Thread(target=check_in)
    waiting.start()
    time.sleep(1.0)
    assert ask_coordinator(harness.client, harness.gateway_headers)(BASE, "rack").starts
    waiting.join(timeout=30)
    assert took and took[0] < 10


def test_a_call_already_held_takes_a_new_load_hold_at_its_next_check() -> None:
    moments = [0.0]
    hold = {"seconds": 300.0}

    def sleep(seconds: float) -> None:
        moments[0] += seconds
        if moments[0] >= 10:
            hold["seconds"] = 60.0

    backend = DemandBackend(
        dict,
        "token",
        lambda _base, _pool: Demanded(True, waiting_for="gpu", held_by="an Always on model"),
        clock=lambda: moments[0],
        sleep=sleep,
        holds=lambda _key, _pool: hold["seconds"],
    )
    request = CompletionRequest(base_model(BASE), [{"role": "user", "content": "hi"}], None, 8)
    with pytest.raises(ModelLoadError) as raised:
        backend.complete(request)
    assert raised.value.code == "model_load_timeout" and "within 1 minute" in raised.value.public
    assert 60.0 <= moments[0] <= 60.0 + HOLD_POLL_SECONDS


def test_a_held_call_keeps_waiting_when_the_copy_it_waited_for_is_unloaded_again() -> None:
    moments = [0.0]
    asked: list[float] = []
    copy = {"id": "e-1", "url": "http://gpu-01:9001", "pool": "rack", "state": "loading"}

    def engines() -> dict[str, list[dict[str, str]]]:
        if 20 <= moments[0] < 40:
            return {BASE: [copy]}
        return {BASE: [copy | {"state": "ready"}]} if moments[0] >= 150 else {}

    class Engine:
        def request(
            self, method: str, url: str, *, content: Any = None, json: Any = None, headers: Any = None
        ) -> httpx.Response:
            sent = httpx.Request(method, url)
            if moments[0] < 150:
                return httpx.Response(503, json={"detail": "loading"}, request=sent)
            return httpx.Response(200, json={"text": "answered", "stopped": True}, request=sent)

        def stream(self, method: str, url: str, *, headers: Any = None, json: Any = None) -> Any:
            return nullcontext(self.request(method, url))

    def ask(_base: str, _pool: str | None) -> Demanded:
        asked.append(moments[0])
        return Demanded(True, "waits for training job 7", "gpu", None, "a training or scoring job")

    def sleep(seconds: float) -> None:
        moments[0] += seconds

    backend = DemandBackend(
        engines, "token", ask, http=Engine(), clock=lambda: moments[0], sleep=sleep, holds=lambda _k, _p: 300.0
    )
    request = CompletionRequest(base_model(BASE), [{"role": "user", "content": "hi"}], None, 8, pool="rack")
    assert backend.complete(request).text == "answered"
    assert 150.0 <= moments[0] <= 151.0 and any(40 <= moment < 150 for moment in asked)
