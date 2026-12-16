import hashlib
import sqlite3
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from minibrain.app import create_app
from minibrain.auth.engine_calls import call_token
from minibrain.auth.roles import Role
from minibrain.backup.databases import sqlite_path
from minibrain.base_models import base_model
from minibrain.gateway.standalone import create_gateway_app
from minibrain.jobs.queue import enqueue
from minibrain.ml.completion import Completion
from minibrain.models.hardware import LOCAL_POOL
from minibrain.registry.files import store_for
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    ApiKey,
    Artifact,
    AuditEvent,
    BaseModel,
    BaseModelStatus,
    Gateway,
    Job,
    JobKind,
    JobStatus,
    Teardown,
    TeardownKind,
    Version,
    now,
)
from minibrain.registry.service import create_model
from minibrain.serve.backend import CompletionRequest
from minibrain.serve.engine import create_engine_app
from minibrain.teardown import remove_version
from tests.conftest import (
    ADMIN_EMAIL,
    ENGINE_CALL_TOKEN,
    ENGINE_CALLS,
    FakeBackend,
    Harness,
    blank_dataset,
    engine_drain,
    give_data,
)
from tests.test_flow import SLUG, add_key, add_version, bearer, create_with_dataset, deploy, finish

pytestmark = pytest.mark.both_stores

BASE = "tiny"
WEIGHTS = {"config.json": b'{"architectures": ["Qwen3ForCausalLM"]}', "model.safetensors": b"weights" * 300}
CHAT = {"messages": [{"role": "user", "content": "I was charged twice"}]}
ENGINE = {"id": "e-1", "host": "gpu-1", "url": "https://gpu-1:8300", "engine": "transformers", "state": "ready"}


class FakeEngines:
    def __init__(self, *reports: dict[str, Any]) -> None:
        self.reports = list(reports)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def request(self, method: str, url: str, *, json: Any = None, **_: Any) -> httpx.Response:
        self.calls.append((url, json))
        report = self.reports.pop(0) if len(self.reports) > 1 else self.reports[0]
        return httpx.Response(200, json=report, request=httpx.Request(method, url))


class BlockingBackend:
    def __init__(self, adapters: set[str]) -> None:
        self.adapters = set(adapters)
        self.started = threading.Event()
        self.release = threading.Event()
        self.unloaded: list[str] = []

    def complete(self, request: CompletionRequest) -> Completion:
        self.started.set()
        self.release.wait(5)
        return Completion(text="billing", prompt_tokens=1, completion_tokens=1, stopped=True, seconds=0.0)

    def status(self) -> list[dict[str, Any]]:
        return [{"base_model": "qwen3-0.6b", "adapters": sorted(self.adapters)}]

    def unload_adapter(self, name: str) -> None:
        self.unloaded.append(name)
        self.adapters.discard(name)


def drained(**changes: Any) -> dict[str, Any]:
    return {"in_flight": 0, "total": 0, "loaded": []} | changes


def add_base(harness: Harness, key: str = BASE, name: str = "Tiny") -> Path:
    folder = harness.settings.home / "models" / key
    folder.mkdir(parents=True)
    files = []
    for path, data in WEIGHTS.items():
        (folder / path).write_bytes(data)
        files.append({"path": path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    with harness.sessions() as session:
        size = sum(len(data) for data in WEIGHTS.values())
        session.add(
            BaseModel(
                id=key,
                source="download",
                name=name,
                files=files,
                size_bytes=size,
                status=BaseModelStatus.AVAILABLE,
                repo="test/tiny",
                revision="a" * 40,
            )
        )
        session.commit()
    return folder


def add_custom(harness: Harness, name: str, trained: bool = False) -> str:
    slug = harness.client.post(
        "/api/models",
        json={
            "dataset": blank_dataset(harness.client),
            "preset": "classify",
            "labels": ["billing", "bug"],
            "name": name,
            "base_model": BASE,
        },
    ).json()["slug"]
    if trained:
        give_data(harness, slug)
        assert harness.client.post(f"/api/models/{slug}/dataset-versions").status_code == 201
        created = harness.client.post(f"/api/models/{slug}/versions", json={"kind": "lora", "max_rows": 100})
        assert created.status_code == 201, created.text
        finish(harness, "train")
        finish(harness, "eval", accuracy=0.8)
    return slug


def trained_and_live(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    deploy(harness, 1)


def row(harness: Harness, key: str, kind: str = "custom") -> dict[str, Any] | None:
    found = harness.client.get("/api/models").json()
    return next((item for item in found if item["kind"] == kind and item["key"] == key), None)


def shown(harness: Harness, key: str, kind: str = "custom") -> dict[str, Any]:
    found = row(harness, key, kind)
    assert found is not None, f"{kind} {key} is not listed"
    return found


def events(harness: Harness, action: str) -> list[AuditEvent]:
    with harness.sessions() as session:
        return list(session.scalars(select(AuditEvent).where(AuditEvent.action == action).order_by(AuditEvent.id)))


def teardowns(harness: Harness) -> list[Teardown]:
    with harness.sessions() as session:
        return list(session.scalars(select(Teardown).order_by(Teardown.id)))


def adapter_ids(harness: Harness) -> set[str]:
    with harness.sessions() as session:
        return {item for item in session.scalars(select(Version.adapter_artifact_id)) if item}


def report_gateway(harness: Harness, routes: list[str], host: str = "edge-1") -> None:
    body = {"id": "gateway-edge", "host": host, "version": "v1", "routes": routes, "bases": []}
    response = harness.client.post("/internal/gateway/gateways", json=body, headers=harness.gateway_headers)
    assert response.status_code == 204


def register_engine(harness: Harness, base: str, managed: bool = False, state: str = "ready") -> None:
    body = ENGINE | {"base_model": base, "managed": managed, "state": state}
    response = harness.client.post("/internal/gateway/engines", json=body, headers=harness.gateway_headers)
    assert response.status_code == 200


def age(harness: Harness, minutes: int) -> None:
    with harness.sessions() as session:
        session.execute(update(Teardown).values(started_at=now() - timedelta(minutes=minutes)))
        session.commit()


def test_deleting_a_model_shows_deleting_until_its_files_and_records_are_gone(harness: Harness) -> None:
    create_with_dataset(harness)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    adapters = adapter_ids(harness)
    headers = bearer(harness)
    started = harness.client.delete(f"/api/models/{SLUG}")
    assert started.status_code == 202
    teardown = started.json()["teardown"]
    assert (teardown["kind"], teardown["state"], teardown["label"]) == ("delete", "running", "Deleting")
    assert teardown["started_by"] == ADMIN_EMAIL
    pinned = harness.client.post("/v1/chat/completions", headers=headers, json=CHAT | {"model": f"{SLUG}@0"})
    assert pinned.status_code == 404
    assert harness.client.post(f"/api/models/{SLUG}/versions", json={"kind": "prompt"}).status_code == 409
    harness.settle()
    assert row(harness, SLUG) is None and teardowns(harness) == []
    assert not any(store_for(harness.settings).has(item) for item in adapters)
    [begun] = events(harness, "model.delete")
    [done] = events(harness, "model.delete_finished")
    assert (begun.actor, done.actor, done.target, done.detail["outcome"]) == (ADMIN_EMAIL, ADMIN_EMAIL, SLUG, "done")
    assert done.detail["removed"]["versions"] == 2 and done.detail["removed"]["artifacts"] == len(adapters)


def test_a_live_model_is_deleted_only_with_undeploy_and_stops_first(harness: Harness) -> None:
    trained_and_live(harness)
    refused = harness.client.delete(f"/api/models/{SLUG}")
    assert refused.status_code == 409 and "undeploy it first" in refused.json()["detail"]
    started = harness.client.delete(f"/api/models/{SLUG}", params={"undeploy": True}).json()
    assert started["teardown"]["undeploy"] is True and started["deployment"]["state"] == "stopping"
    harness.settle()
    assert row(harness, SLUG) is None
    assert events(harness, "model.delete")[0].detail["undeploy"] is True


def versions_of(harness: Harness) -> list[int]:
    return [item["number"] for item in harness.client.get(f"/api/models/{SLUG}/versions").json()]


@pytest.mark.usefixtures("clock")
def test_a_live_version_is_deleted_with_undeploy_once_its_engines_stop_serving_it(harness: Harness) -> None:
    trained_and_live(harness)
    register_engine(harness, "qwen3-0.6b")
    report_gateway(harness, [SLUG, f"{SLUG}@1"])
    harness.app.state.teardowns.drain = engine_drain(
        FakeEngines(drained(loaded=[f"{SLUG}-v1"]), drained()), harness.settings
    )
    refused = harness.client.delete(f"/api/models/{SLUG}/versions/1")
    assert refused.status_code == 409
    assert refused.json()["detail"] == f"{SLUG}@1 is live; pass undeploy=true to undeploy Support Triage and delete it"
    assert shown(harness, SLUG)["deployment"]["state"] != "not_deployed" and events(harness, "model.undeploy") == []
    started = harness.client.delete(f"/api/models/{SLUG}/versions/1", params={"undeploy": True})
    assert started.status_code == 202 and started.json()["status"] == "deleting"
    found = shown(harness, SLUG)
    assert found["deployment"]["state"] == "stopping" and found["current_version"] is None
    report_gateway(harness, [])
    harness.app.state.teardowns.run_once()
    assert shown(harness, SLUG)["teardown"]["waiting"] == [f"the engine in pool local (gpu-1) to unload {SLUG}-v1"]
    assert versions_of(harness) == [1, 0]
    harness.settle()
    assert versions_of(harness) == [0]
    assert shown(harness, SLUG)["deployment"]["state"] == "not_deployed"
    [undeployed] = events(harness, "model.undeploy")
    [begun] = events(harness, "version.delete")
    [done] = events(harness, "version.delete_finished")
    assert (undeployed.target, undeployed.detail["version"], undeployed.actor) == (SLUG, 1, ADMIN_EMAIL)
    assert (begun.target, begun.detail["undeploy"], done.detail["outcome"]) == (f"{SLUG}@1", True, "done")
    assert events(harness, "model.undeploy_finished")[0].id < done.id


def test_a_live_version_with_a_running_job_stays_live_until_the_job_is_cancelled(harness: Harness) -> None:
    trained_and_live(harness)
    assert harness.client.post(f"/api/models/{SLUG}/rescore").status_code == 200
    while harness.claim(["eval"]) is not None:
        pass
    refused = harness.client.delete(f"/api/models/{SLUG}/versions/1", params={"undeploy": True})
    assert refused.status_code == 409 and "has a job running" in refused.json()["detail"]
    assert shown(harness, SLUG)["deployment"]["state"] != "not_deployed" and teardowns(harness) == []


def test_the_baseline_stays_even_with_undeploy(harness: Harness) -> None:
    create_with_dataset(harness)
    deploy(harness, 0)
    refused = harness.client.delete(f"/api/models/{SLUG}/versions/0", params={"undeploy": True})
    assert refused.status_code == 409 and "baseline" in refused.json()["detail"]
    assert teardowns(harness) == [] and versions_of(harness) == [0]


@pytest.mark.usefixtures("clock")
def test_undeploy_shows_stopping_until_every_gateway_and_engine_confirms(harness: Harness) -> None:
    trained_and_live(harness)
    register_engine(harness, "qwen3-0.6b")
    report_gateway(harness, [SLUG, f"{SLUG}@1"])
    engines = FakeEngines(
        drained(in_flight=2, total=2, loaded=[f"{SLUG}-v1"]), drained(loaded=[f"{SLUG}-v1"]), drained()
    )
    harness.app.state.teardowns.drain = engine_drain(engines, harness.settings)
    stopped = harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False})
    assert stopped.status_code == 202 and stopped.json()["teardown"]["label"] == "Stopping"
    harness.app.state.teardowns.run_once()
    found = shown(harness, SLUG)
    assert found["deployment"]["state"] == "stopping"
    assert found["teardown"]["waiting"] == [
        f"the gateway on edge-1 to stop routing {SLUG} and {SLUG}@1",
        "the engine in pool local (gpu-1) to finish 2 requests in flight",
    ]
    report_gateway(harness, [])
    harness.app.state.teardowns.run_once()
    assert shown(harness, SLUG)["teardown"]["waiting"] == [f"the engine in pool local (gpu-1) to unload {SLUG}-v1"]
    harness.app.state.teardowns.run_once()
    found = shown(harness, SLUG)
    assert found["teardown"] is None and found["deployment"]["state"] == "not_deployed"
    routes = [SLUG, f"{SLUG}@0", f"{SLUG}@1"]
    assert engines.calls[0] == ("https://gpu-1:8300/drain", {"routes": routes, "adapters": [f"{SLUG}-v1"]})
    [done] = events(harness, "model.undeploy_finished")
    assert done.detail["outcome"] == "done" and done.detail["stopped"]["adapters"] == [f"{SLUG}-v1"]


@pytest.mark.usefixtures("clock")
def test_versions_do_not_answer_while_their_model_is_being_undeployed(harness: Harness) -> None:
    trained_and_live(harness)
    headers = bearer(harness)
    pinned = CHAT | {"model": f"{SLUG}@1"}
    assert harness.client.post("/v1/chat/completions", headers=headers, json=pinned).status_code == 200
    report_gateway(harness, [SLUG])
    assert harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False}).status_code == 202
    refused = harness.client.post("/v1/chat/completions", headers=headers, json=pinned)
    message = f"{SLUG} is being undeployed, so its versions do not answer until it has stopped"
    assert refused.status_code == 404 and refused.json()["error"]["message"] == message
    listed = harness.client.get("/v1/models", headers=headers).json()["data"]
    assert [item["id"] for item in listed] == []
    tried = harness.client.post("/api/playground/chat/completions", json=pinned)
    assert tried.status_code == 409 and tried.json()["detail"] == message
    targets = harness.client.get("/api/playground/models").json()["targets"]
    assert not any(item["key"] == SLUG for item in targets)
    report_gateway(harness, [])
    harness.settle()
    assert harness.client.post("/v1/chat/completions", headers=headers, json=pinned).status_code == 200


@pytest.mark.usefixtures("clock")
def test_a_stop_that_is_never_confirmed_fails_with_the_reason_and_retries(harness: Harness) -> None:
    trained_and_live(harness)
    report_gateway(harness, [SLUG])
    harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False})
    age(harness, 11)
    harness.app.state.teardowns.run_once()
    found = shown(harness, SLUG)
    assert found["deployment"]["state"] == "stop_failed"
    assert found["teardown"]["label"] == "Stop failed"
    assert f"the gateway on edge-1 to stop routing {SLUG}" in found["teardown"]["error"]
    assert events(harness, "model.undeploy_finished")[0].detail["outcome"] == "failed"
    report_gateway(harness, [])
    retried = harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False})
    assert retried.status_code == 202 and retried.json()["teardown"]["state"] == "running"
    harness.settle()
    assert shown(harness, SLUG)["teardown"] is None
    assert [event.detail.get("retry") for event in events(harness, "model.undeploy")] == [None, 2]


def test_deploying_again_cancels_a_stop_in_progress(harness: Harness) -> None:
    trained_and_live(harness)
    report_gateway(harness, [SLUG])
    harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False})
    assert harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": True}).status_code == 200
    assert teardowns(harness) == [] and shown(harness, SLUG)["deployment"]["state"] != "stopping"


def test_a_teardown_resumes_after_a_restart(harness: Harness) -> None:
    create_with_dataset(harness)
    assert harness.client.delete(f"/api/models/{SLUG}").status_code == 202
    restarted = create_app(settings=harness.settings, backend=FakeBackend(), background=False, config_max_age=0)
    assert restarted.state.teardowns.run_once() == 1
    assert row(harness, SLUG) is None and teardowns(harness) == []


@pytest.mark.usefixtures("clock")
def test_deleting_and_undeploying_twice_is_one_operation(harness: Harness) -> None:
    trained_and_live(harness)
    report_gateway(harness, [SLUG])
    assert harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False}).status_code == 202
    assert harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False}).status_code == 202
    assert len(teardowns(harness)) == 1 and len(events(harness, "model.undeploy")) == 1
    first = harness.client.delete(f"/api/models/{SLUG}")
    second = harness.client.delete(f"/api/models/{SLUG}")
    assert (first.status_code, second.status_code) == (202, 202)
    assert [item.kind for item in teardowns(harness)] == ["delete"]
    assert len(events(harness, "model.delete")) == 1
    report_gateway(harness, [])
    harness.settle()
    assert row(harness, SLUG) is None


def test_a_base_with_models_built_on_it_is_deleted_only_with_cascade(harness: Harness) -> None:
    add_base(harness)
    add_custom(harness, "Foo")
    add_custom(harness, "Wef")
    refused = harness.client.delete(f"/api/models/{BASE}")
    assert refused.status_code == 409
    assert refused.json()["detail"].startswith("Foo and Wef are trained on Tiny; delete them first")
    assert row(harness, BASE, "base") is not None and teardowns(harness) == []


def test_cascade_deletes_the_base_and_every_model_built_on_it(harness: Harness) -> None:
    folder = add_base(harness)
    foo = add_custom(harness, "Foo", trained=True)
    wef = add_custom(harness, "Wef")
    assert harness.client.post(f"/api/models/{foo}/versions/0/promote").status_code == 200
    add_key(harness, ("custom", foo), name="foo-only")
    adapters = adapter_ids(harness)
    live = harness.client.delete(f"/api/models/{BASE}", params={"cascade": True})
    assert live.status_code == 409 and "Foo is live" in live.json()["detail"]
    started = harness.client.delete(f"/api/models/{BASE}", params={"cascade": True, "undeploy": True})
    assert started.status_code == 202
    teardown = started.json()["teardown"]
    assert (teardown["label"], teardown["models"], teardown["cascade"]) == ("Deleting", ["Foo", "Wef"], True)
    assert {shown(harness, slug)["teardown"]["part_of"] for slug in (foo, wef)} == {"Tiny"}
    harness.settle()
    assert [row(harness, key, kind) for key, kind in ((foo, "custom"), (wef, "custom"), (BASE, "base"))] == [None] * 3
    assert not folder.exists() and teardowns(harness) == []
    assert not any(store_for(harness.settings).has(item) for item in adapters)
    with harness.sessions() as session:
        assert [key.scopes for key in session.query(ApiKey)] == [[]]
    started_events = {event.target: event.detail for event in events(harness, "model.delete")}
    assert started_events[BASE]["cascade"] == [foo, wef] and started_events[foo]["with_base"] == "Tiny"
    finished = {event.target: event.detail for event in events(harness, "model.delete_finished")}
    assert set(finished) == {foo, wef, BASE} and finished[BASE]["models"] == ["Foo", "Wef"]


def test_a_base_goes_only_with_the_models_built_on_it_and_takes_its_files(harness: Harness) -> None:
    folder = add_base(harness)
    foo = add_custom(harness, "Foo")
    refused = harness.client.delete(f"/api/models/{BASE}")
    assert refused.status_code == 409 and refused.json()["detail"].endswith("delete them with it (cascade=true)")
    assert harness.client.post(f"/api/models/{BASE}/remove-files").status_code in (404, 405)
    assert folder.is_dir() and shown(harness, BASE, "base")["availability"]["state"] == "available"
    assert shown(harness, foo)["health"] is None and teardowns(harness) == []
    started = harness.client.delete(f"/api/models/{BASE}", params={"cascade": True})
    assert started.status_code == 202 and started.json()["teardown"]["models"] == ["Foo"]
    harness.settle()
    assert not folder.exists() and row(harness, BASE, "base") is None and row(harness, foo) is None
    assert events(harness, "model.delete_finished")[-1].detail["removed"]["size_bytes"] == sum(
        map(len, WEIGHTS.values())
    )


def test_a_failed_delete_shows_the_reason_and_retry_finishes_it(harness: Harness) -> None:
    folder = add_base(harness)
    folder.parent.chmod(0o500)
    try:
        assert harness.client.delete(f"/api/models/{BASE}").status_code == 202
        harness.settle()
        found = shown(harness, BASE, "base")
        assert found["teardown"]["label"] == "Delete failed"
        assert "could not remove" in found["teardown"]["error"] and "ermission denied" in found["teardown"]["error"]
        assert events(harness, "model.delete_finished")[0].detail["outcome"] == "failed"
    finally:
        folder.parent.chmod(0o700)
    retried = harness.client.delete(f"/api/models/{BASE}")
    assert retried.status_code == 202 and retried.json()["teardown"]["state"] == "running"
    harness.settle()
    assert row(harness, BASE, "base") is None and not folder.exists()
    assert [event.detail["outcome"] for event in events(harness, "model.delete_finished")] == ["failed", "done"]


@pytest.mark.usefixtures("clock")
def test_released_engines_stop_once_nothing_routes_their_base(harness: Harness) -> None:
    add_base(harness)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    register_engine(harness, BASE, managed=True)
    harness.app.state.teardowns.drain = engine_drain(FakeEngines(drained()), harness.settings)
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": False}).status_code == 202
    harness.app.state.teardowns.run_once()
    assert shown(harness, BASE, "base")["teardown"]["waiting"] == ["the engine in pool local (gpu-1) to stop"]
    harness.app.state.teardowns.run_once()
    assert BASE not in harness.app.state.gateway_config.rebuild().placements
    register_engine(harness, BASE, managed=True, state="stopped")
    harness.app.state.teardowns.run_once()
    assert shown(harness, BASE, "base")["teardown"] is None
    assert [event.action for event in events(harness, "model.undeploy")] == ["model.undeploy"]


def test_who_can_delete_and_undeploy(harness: Harness) -> None:
    add_base(harness)
    foo = add_custom(harness, "Foo")
    harness.client.post(f"/api/models/{foo}/deploy", json={"deployed": True})
    viewer = harness.person(Role.VIEWER)
    builder = harness.person(Role.BUILDER)
    assert viewer.delete(f"/api/models/{foo}").status_code == 403
    assert viewer.post(f"/api/models/{foo}/deploy", json={"deployed": False}).status_code == 403
    assert builder.delete(f"/api/models/{BASE}", params={"cascade": True}).status_code == 403
    assert builder.post(f"/api/models/{foo}/deploy", json={"deployed": False}).status_code == 202
    assert builder.delete(f"/api/models/{foo}").status_code == 202
    assert events(harness, "model.delete")[0].actor == "builder@example.com"
    harness.settle()
    assert harness.client.delete(f"/api/models/{BASE}").status_code == 202


def test_engines_finish_requests_in_flight_before_unloading_an_adapter(tmp_path: Path) -> None:
    backend = BlockingBackend(adapters={"foo-v1"})
    app = create_engine_app(
        base_model("qwen3-0.6b"),
        "http://coordinator",
        "t",
        tmp_path / "engine",
        backend=backend,
        call_token=ENGINE_CALL_TOKEN,
    )
    body = {"messages": CHAT["messages"], "route": "foo", "adapter": {"name": "foo-v1", "artifact": {}}}
    with TestClient(app, headers=ENGINE_CALLS) as engine:
        flying = threading.Thread(target=lambda: engine.post("/generate", json=body))
        flying.start()
        assert backend.started.wait(5)
        drain = {"routes": ["foo"], "adapters": ["foo-v1"]}
        assert engine.post("/drain", json=drain).json() == {"in_flight": 1, "total": 1, "loaded": ["foo-v1"]}
        assert backend.unloaded == []
        backend.release.set()
        flying.join(5)
        assert engine.post("/drain", json=drain).json() == {"in_flight": 0, "total": 0, "loaded": []}
        assert backend.unloaded == ["foo-v1"]


@pytest.mark.usefixtures("clock")
def test_teardowns_drain_engines_with_the_call_token_of_their_pool(harness: Harness, tmp_path: Path) -> None:
    trained_and_live(harness)
    adapter = f"{SLUG}-v1"
    backend = BlockingBackend(adapters={adapter})
    expected = call_token(harness.settings.secret("gateway_token"), LOCAL_POOL)
    app = create_engine_app(
        base_model("qwen3-0.6b"), "http://coordinator", "t", tmp_path, backend=backend, call_token=expected
    )
    body = ENGINE | {"url": "https://testserver", "base_model": "qwen3-0.6b"}
    assert (
        harness.client.post("/internal/gateway/engines", json=body, headers=harness.gateway_headers).status_code == 200
    )
    with TestClient(app) as engine:
        assert engine.post("/drain", json={"adapters": [adapter]}).status_code == 401
        assert backend.unloaded == []
        harness.app.state.teardowns.drain = engine_drain(engine, harness.settings)
        assert harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": False}).status_code == 202
        harness.app.state.teardowns.run_once()
    assert backend.unloaded == [adapter]
    assert shown(harness, SLUG)["teardown"] is None


def test_standalone_gateways_report_what_they_route(harness: Harness, tmp_path: Path) -> None:
    trained_and_live(harness)
    token = harness.settings.secret("gateway_token")
    app = create_gateway_app("http://coordinator", token, tmp_path / "gateway", http=harness.client, background=False)
    source = app.state.gateway_config
    assert source.poll(0)
    source.report(source.current())
    with harness.sessions() as session:
        found = session.scalars(select(Gateway).where(Gateway.kind == "standalone")).one()
    assert SLUG in found.routes and "qwen3-0.6b" in found.bases


def test_a_base_being_deleted_takes_no_new_models_and_a_failed_delete_restarts_with_the_current_ones(
    harness: Harness,
) -> None:
    folder = add_base(harness)
    add_custom(harness, "Foo")
    started = harness.client.delete(f"/api/models/{BASE}", params={"cascade": True})
    assert started.status_code == 202
    refused = harness.client.post(
        "/api/models", json={"dataset": blank_dataset(harness.client), "name": "Late", "base_model": BASE}
    )
    assert refused.status_code == 409 and refused.json()["detail"] == "Tiny is being deleted; pick another base"
    with harness.sessions() as session:
        create_model(session, "Late", "general", BASE)
        session.commit()
    harness.settle()
    failed = shown(harness, BASE, "base")["teardown"]
    assert (failed["state"], failed["added"]) == ("failed", ["Late"])
    again = harness.client.delete(f"/api/models/{BASE}", params={"cascade": True})
    assert again.status_code == 202 and again.json()["teardown"]["models"] == ["Late"]
    harness.settle()
    assert row(harness, BASE, "base") is None and row(harness, "late") is None and not folder.exists()


def trained_version(harness: Harness) -> str:
    create_with_dataset(harness)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    [adapter] = adapter_ids(harness)
    return adapter


def test_deleting_a_trained_version_deletes_its_adapter(harness: Harness) -> None:
    adapter = trained_version(harness)
    assert harness.client.delete(f"/api/models/{SLUG}/versions/1?undeploy=true").status_code in (202, 204)
    harness.settle()
    with harness.sessions() as session:
        assert session.get(Artifact, adapter) is None
    assert not store_for(harness.settings).has(adapter)


def test_an_adapter_a_queued_job_trains_from_is_kept(harness: Harness) -> None:
    adapter = trained_version(harness)
    with harness.sessions() as session:
        enqueue(session, JobKind.TRAIN, {"start_adapter": adapter})
        session.commit()
    assert harness.client.delete(f"/api/models/{SLUG}/versions/1?undeploy=true").status_code in (202, 204)
    harness.settle()
    with harness.sessions() as session:
        assert session.get(Artifact, adapter) is not None
    assert store_for(harness.settings).has(adapter)


def test_files_are_deleted_only_once_their_rows_are_gone_for_good(harness: Harness) -> None:
    adapter = trained_version(harness)
    store = store_for(harness.settings)
    with harness.sessions() as session:
        session.execute(update(Job).where(Job.status.in_(ACTIVE_JOB_STATUSES)).values(status=JobStatus.CANCELLED))
        session.commit()
        version = session.scalars(select(Version).where(Version.adapter_artifact_id == adapter)).one()
        remove_version(session, harness.settings, version)
        assert store.has(adapter)
        session.rollback()
    assert store.has(adapter)
    with harness.sessions() as session:
        version = session.scalars(select(Version).where(Version.adapter_artifact_id == adapter)).one()
        remove_version(session, harness.settings, version)
        session.commit()
    assert not store.has(adapter)


def test_a_base_a_job_names_in_its_parameters_waits_for_that_job(harness: Harness) -> None:
    add_base(harness)
    with harness.sessions() as session:
        judging = enqueue(session, JobKind.JUDGE, {"judge": BASE})
        scoring = enqueue(session, JobKind.EVAL, {"base_spec": {"key": BASE}})
        judging.status = JobStatus.RUNNING
        session.commit()
    refused = harness.client.delete(f"/api/models/{BASE}")
    assert refused.status_code == 409, refused.text
    assert {job["id"] for job in refused.json()["jobs"]} == {judging.id, scoring.id}
    assert harness.client.delete(f"/api/models/{BASE}", params={"cancel_jobs": True}).status_code == 202
    harness.app.state.teardowns.run_once()
    assert row(harness, BASE, "base") is not None
    assert shown(harness, BASE, "base")["teardown"]["waiting"] == [f"job #{judging.id} (Judge) to stop"]


def writable(harness: Harness) -> bool:
    connection = sqlite3.connect(sqlite_path(harness.settings.database_url), timeout=0, isolation_level=None)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("ROLLBACK")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        connection.close()


def test_asking_engines_to_drain_holds_no_database_write_lock(harness: Harness) -> None:
    trained_and_live(harness)
    register_engine(harness, "qwen3-0.6b")
    seen: list[bool] = []

    def drain(*_args: Any) -> dict[str, Any]:
        seen.append(writable(harness))
        return drained(loaded=[f"{SLUG}-v1"])

    harness.app.state.teardowns.drain = drain
    assert harness.client.delete(f"/api/models/{SLUG}", params={"undeploy": True}).status_code == 202
    with harness.sessions() as session:
        found = session.scalars(select(Teardown)).one()
        found.detail = {**found.detail, "jobs": [999]}
        session.commit()
    harness.app.state.teardowns.run_once()
    assert seen and all(seen)


def test_a_version_on_a_base_being_deleted_cannot_go_live(harness: Harness) -> None:
    add_base(harness)
    slug = add_custom(harness, "Triage on tiny", trained=True)
    with harness.sessions() as session:
        session.add(Teardown(kind=TeardownKind.DELETE, base_model_id=BASE, name="Tiny", actor="admin"))
        session.commit()
    refused = harness.client.post(f"/api/models/{slug}/versions/1/promote")
    assert refused.status_code == 409 and "being deleted" in refused.json()["detail"]
