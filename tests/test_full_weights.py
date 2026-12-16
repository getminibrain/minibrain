import itertools
from pathlib import Path
from typing import Any

import pytest
import torch
from fastapi.testclient import TestClient
from sqlalchemy import select

from minibrain.base_models import QWEN3_0_6B, BaseModelSpec, trained_spec
from minibrain.gateway.config import local_engines
from minibrain.ml import strategies
from minibrain.ml.context import JobSpec
from minibrain.ml.evaluate import scored_spec
from minibrain.models.full_versions import base_key_of, full_version, version_engine_spec
from minibrain.models.hardware import LOCAL_POOL
from minibrain.models.placement import weights_of
from minibrain.registry.models import Model
from minibrain.serve import engine as engine_module
from minibrain.serve.backend import CompletionRequest, EngineUnavailableError
from minibrain.serve.engine import create_engine_app
from minibrain.serve.engines import DemandBackend, Demanded
from minibrain.teardown import custom_targets
from tests.conftest import FakeBackend, Harness
from tests.test_deploy_pools import BIG_LAPTOP, host, join, on_coordinator, reconcile, worker_body
from tests.test_engines import CPU, wait_until, with_engines
from tests.test_flow import SLUG, bearer
from tests.test_training_methods import VERSIONS, complete_training, ready_baseline, score, train

BASE = QWEN3_0_6B.key


def full_version_ready(harness: Harness) -> int:
    assert train(harness, method="full").status_code == 201
    complete_training(harness, full=True)
    score(harness, 0.9)
    return max(item["number"] for item in harness.client.get(VERSIONS).json())


def lora_version_ready(harness: Harness) -> int:
    assert train(harness).status_code == 201
    complete_training(harness)
    score(harness, 0.9)
    return max(item["number"] for item in harness.client.get(VERSIONS).json())


def ask(harness: Harness, model: str) -> CompletionRequest:
    body = {"model": model, "messages": [{"role": "user", "content": "I was charged twice"}]}
    reply = harness.client.post("/v1/chat/completions", headers=bearer(harness), json=body)
    assert reply.status_code == 200, reply.text
    return harness.backend.requests[-1]


def weights_id(harness: Harness, number: int) -> str:
    return harness.client.get(f"{VERSIONS}/{number}/files").json()["artifact_id"]


def promote(harness: Harness, number: int) -> None:
    response = harness.client.post(f"{VERSIONS}/{number}/promote", json={})
    assert response.status_code == 200, response.text


def engine_headers(harness: Harness, pool: str) -> dict[str, str]:
    token = harness.internal("/check-in", worker_body(pool)).json()["engine_token"]
    return {"Authorization": f"Bearer {token}"}


def placements(harness: Harness) -> dict[str, dict[str, int]]:
    return harness.app.state.gateway_config.rebuild().placements


def test_each_full_version_runs_as_its_own_engine_on_its_own_weights(harness: Harness) -> None:
    ready_baseline(harness)
    first, second = full_version_ready(harness), full_version_ready(harness)
    for number in (first, second):
        served = ask(harness, f"{SLUG}@{number}")
        assert served.adapter is None
        assert served.base.key == f"{SLUG}@{number}" and served.base.path is None
        assert served.base.artifact is not None and served.base.artifact["id"] == weights_id(harness, number)
        assert served.base.template_kwargs == QWEN3_0_6B.template_kwargs
    config = harness.app.state.gateway_config.rebuild()
    assert {f"{SLUG}@{first}", f"{SLUG}@{second}", BASE} <= set(config.bases)
    assert config.routes[f"{SLUG}@{first}"].base_model == f"{SLUG}@{first}"


def test_rolling_back_between_a_full_and_a_lora_version_moves_the_engine(harness: Harness) -> None:
    ready_baseline(harness)
    full = full_version_ready(harness)
    promote(harness, full)
    assert placements(harness) == {f"{SLUG}@{full}": {LOCAL_POOL: 1}}
    live = ask(harness, SLUG)
    assert live.base.key == f"{SLUG}@{full}" and live.adapter is None
    lora = lora_version_ready(harness)
    promote(harness, lora)
    assert placements(harness) == {BASE: {LOCAL_POOL: 1}}
    live = ask(harness, SLUG)
    assert live.base.key == BASE and live.adapter is not None and live.adapter.name == f"{SLUG}-v{lora}"
    promote(harness, full)
    assert placements(harness) == {f"{SLUG}@{full}": {LOCAL_POOL: 1}}
    assert ask(harness, SLUG).base.key == f"{SLUG}@{full}"


def test_a_full_version_is_placed_by_the_weights_of_its_base_and_started_by_its_pool(harness: Harness) -> None:
    on_coordinator(harness, BIG_LAPTOP)
    worker = join(harness, "rack")
    ready_baseline(harness)
    full = full_version_ready(harness)
    key = f"{SLUG}@{full}"
    with harness.sessions() as session:
        assert weights_of(session, key) == weights_of(session, BASE)
        assert base_key_of(session, key) == BASE and base_key_of(session, BASE) == BASE
        assert full_version(session, f"{SLUG}@0") is None and full_version(session, "no-such@1") is None
    promote(harness, full)
    moved = harness.client.post(f"/api/models/{SLUG}/deploy", json={"deployed": True, "pool": "rack"})
    assert moved.status_code == 200, moved.text
    engine_host, started = host(harness, worker)
    assert reconcile(engine_host) == {key}
    assert started == [key]
    rack = engine_headers(harness, "rack")
    listing = harness.client.get(f"/internal/gateway/bases/{key}", headers=rack)
    assert listing.status_code == 200, listing.text
    assert listing.json()["files"] == [] and listing.json()["spec"]["artifact"]["id"] == weights_id(harness, full)
    download = harness.client.get(f"/internal/gateway/artifacts/{weights_id(harness, full)}", headers=rack)
    assert download.status_code == 200
    lab = engine_headers(harness, "lab")
    refused = harness.client.get(f"/internal/gateway/artifacts/{weights_id(harness, full)}", headers=lab)
    assert refused.status_code == 403
    assert harness.client.get(f"/internal/gateway/bases/{key}", headers=lab).status_code == 403


def test_coordinator_asks_for_a_full_version_engine_on_the_first_call(harness: Harness) -> None:
    ready_baseline(harness)
    full = full_version_ready(harness)
    with harness.sessions() as session:
        version = full_version(session, f"{SLUG}@{full}")
        assert version is not None
        spec = version_engine_spec(session, harness.settings, version)
    asked: list[str] = []
    ticks = itertools.count()
    backend = DemandBackend(
        dict,
        "t",
        lambda key, _pool: asked.append(key) or Demanded(True),
        clock=lambda: 30.0 * next(ticks),
        sleep=lambda _seconds: None,
    )
    with pytest.raises(EngineUnavailableError):
        backend.complete(CompletionRequest(spec, [{"role": "user", "content": "hi"}], None, 8))
    assert set(asked) == {f"{SLUG}@{full}"}
    config = harness.app.state.gateway_config.rebuild()
    assert local_engines(config, set(asked)) == [f"{SLUG}@{full}"]
    assert config.bases[f"{SLUG}@{full}"]["artifact"] == spec.artifact


def test_an_engine_fetches_full_weights_from_coordinator_before_it_loads(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready_baseline(harness)
    full = full_version_ready(harness)
    loaded: list[BaseModelSpec] = []

    class Loading(FakeBackend):
        def load(self, spec: BaseModelSpec) -> None:
            loaded.append(spec)

    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: Loading())
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        version = next(item for item in model.versions if item.number == full)
        spec = version_engine_spec(session, harness.settings, version)
    app = create_engine_app(
        spec,
        "http://testserver",
        harness.settings.secret("gateway_token"),
        tmp_path / "engine",
        http=harness.client,
        node=with_engines(CPU, "transformers"),
        call_token="t",
    )
    with TestClient(app, headers={"Authorization": "Bearer t"}):
        assert wait_until(lambda: bool(loaded))
    found = loaded[0]
    assert found.key == f"{SLUG}@{full}" and found.artifact is None and found.path is not None
    assert (Path(found.path) / "config.json").is_file() and (Path(found.path) / "model.safetensors").is_file()


def test_scoring_a_full_version_loads_its_weights_and_a_lora_version_the_base(tmp_path: Path) -> None:
    raw: dict[str, Any] = {"base_spec": QWEN3_0_6B.as_dict(), "adapter": str(tmp_path), "version_kind": "full"}
    full = scored_spec(JobSpec(raw=raw, result_path=tmp_path / "result.json"))
    assert full == trained_spec(QWEN3_0_6B, tmp_path)
    lora = scored_spec(JobSpec(raw=raw | {"version_kind": "lora"}, result_path=tmp_path / "result.json"))
    assert lora == QWEN3_0_6B


def test_deleting_a_model_drains_and_releases_its_full_version_engines(harness: Harness) -> None:
    ready_baseline(harness)
    first, second = full_version_ready(harness), full_version_ready(harness)
    promote(harness, second)
    with harness.sessions() as session:
        model = session.scalar(select(Model).where(Model.slug == SLUG))
        assert model is not None
        found = custom_targets(model)
    assert found["base"] == f"{SLUG}@{second}"
    assert {f"{SLUG}@{first}", f"{SLUG}@{second}", BASE} <= set(found["bases"])
    assert found["adapters"] == []


def test_full_fine_tuning_on_a_gpu_without_bf16_keeps_its_weights_in_float32(monkeypatch: pytest.MonkeyPatch) -> None:
    loaded: list[torch.dtype | None] = []
    monkeypatch.setattr(strategies, "half_dtype", lambda _device: torch.float16)
    monkeypatch.setattr(strategies, "load_base_model", lambda _spec, _device, dtype=None: loaded.append(dtype))
    strategies.load_training_model(QWEN3_0_6B, "cuda:0", {}, full=True)
    strategies.load_training_model(QWEN3_0_6B, "cuda:0", {})
    monkeypatch.setattr(strategies, "half_dtype", lambda _device: torch.bfloat16)
    strategies.load_training_model(QWEN3_0_6B, "cuda:0", {}, full=True)
    assert loaded == [torch.float32, None, None]
