from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from minibrain.base_models import QWEN3_0_6B
from minibrain.ml.planner import gigabytes
from minibrain.models.gpu_book import GpuBook
from minibrain.models.gpus import ALWAYS_ON, CONTEXT_ENV, FIXED, ON_DEMAND, Grant
from minibrain.models.hardware import ENGINE_BUFFERS, FIXED_OVERHEAD, GIB, Gpu, engine_overhead, usable
from minibrain.models.placement import weights_of
from minibrain.models.serving_memory import model_memory
from minibrain.registry.models import EngineGrant
from minibrain.serve.backend import CompletionRequest
from minibrain.serve.sampling import UnsupportedParameterError
from minibrain.serve.vllm_backend import VllmBackend
from tests.conftest import Harness
from tests.test_compute import RACK
from tests.test_deploy_pools import deploy, host, join, reconcile
from tests.test_flow import SLUG, create_model
from tests.test_gpu_sharing import Stub
from tests.test_policies import set_policy
from tests.test_switch_base import GGUF, add_gguf

TWO_GPUS = replace(RACK, gpus=[Gpu("NVIDIA L40S", 48 * GIB)] * 2, usable_bytes=96 * GIB)
ONE_GPU = replace(RACK, host="gpu-one", gpus=[Gpu("NVIDIA L4", 24 * GIB)], usable_bytes=24 * GIB)
OTHER = "qwen3-other"
SECOND = "ops-classifier"
LONG_ASK = CompletionRequest(QWEN3_0_6B, [{"role": "user", "content": "long"}], None, 4096)


def placement(harness: Harness, name: str = SLUG, pool: str = "rack") -> dict[str, Any]:
    response = harness.client.get(f"/api/models/{name}/placement")
    assert response.status_code == 200, response.text
    found = response.json()
    return found | {"here": next(item for item in found["pools"] if item["name"] == pool)}


def test_the_kv_cache_per_token_comes_from_the_config_of_a_dense_gqa_and_an_moe_model(harness: Harness) -> None:
    with harness.sessions() as session:
        dense = model_memory(session, harness.settings, "qwen3-8b")
        moe = model_memory(session, harness.settings, "qwen3-30b-a3b")
        dense_weights = weights_of(session, "qwen3-8b")[0]
        moe_weights = weights_of(session, "qwen3-30b-a3b")[0]
    assert dense.kv_per_token == 36 * 2 * 8 * 128 * 2 == 147_456
    assert moe.kv_per_token == 48 * 2 * 4 * 128 * 2 == 98_304
    assert (dense.context, moe.context) == (40_960, 40_960)
    dense_slots = 8 * 64 * (36 * (7 * 4096 + 2 * 4096 + 2 * 1024 + 3 * 12288) + 2 * (151_936 + 4096)) * 2
    assert dense.adapters == dense_slots
    assert dense.serving == dense_weights + dense_slots + int(3.5 * GIB) + dense_weights // 16 + ENGINE_BUFFERS
    assert dense.serving > int(dense_weights * 1.2) + FIXED_OVERHEAD
    assert dense.share_for(40_960) == dense.serving + 147_456 * 40_960
    assert moe.serving == max(
        int(moe_weights * 1.2) + FIXED_OVERHEAD,
        moe_weights + moe.adapters + engine_overhead(moe_weights) + ENGINE_BUFFERS,
    )
    assert moe.share_for(8192) == moe.serving + 98_304 * 8192
    assert dense.longest_in(dense.share_for(8192)) == 8192
    assert dense.requests_in(dense.share_for(8192) + 147_456 * 8192, 210) == 2 * 8192 // 210
    assert dense.longest_in(dense.serving + 147_456 * 1000) == 768


def test_a_new_deployment_is_always_on_while_the_pool_has_a_free_gpu_and_on_demand_after(harness: Harness) -> None:
    join(harness, "rack", ONE_GPU)
    create_model(harness)
    add_gguf(harness)
    free = placement(harness)["here"]["gpu"]
    assert (free["default_class"], free["always_on"]) == (ALWAYS_ON, None)
    assert free["default_reason"] == "Pool rack has a free GPU for it."
    assert deploy(harness, "rack").status_code == 200
    taken = placement(harness, GGUF)["here"]["gpu"]
    assert taken["default_class"] == ON_DEMAND
    assert taken["always_on"] == taken["default_reason"]
    assert "GPU 0 of gpu-one holds Always on Support Triage" in taken["default_reason"]
    assert deploy(harness, "rack", GGUF).json()["deployment"]["gpu_class"] == ON_DEMAND


def test_an_always_on_or_fixed_deploy_that_does_not_fit_the_pool_is_refused_with_the_reason(harness: Harness) -> None:
    assert set_policy(harness, "gpu_sharing", True) == 200
    join(harness, "rack", ONE_GPU)
    create_model(harness)
    add_gguf(harness)
    assert deploy(harness, "rack", gpu_class=ALWAYS_ON).status_code == 200
    refused = deploy(harness, "rack", GGUF, gpu_class=FIXED)
    assert refused.status_code == 422
    detail = refused.json()["detail"]
    assert detail.startswith("Pool rack has no room left to reserve for Qwen3 0.6B Q8_0 as Fixed: ")
    assert detail.endswith(
        "GPU 0 of gpu-one holds Always on Support Triage. Pick On demand, fewer replicas or another pool."
    )
    assert deploy(harness, "rack", GGUF, gpu_class=ON_DEMAND).status_code == 200


def test_fixed_refuses_less_than_its_minimum_and_needs_gpu_sharing(harness: Harness) -> None:
    join(harness, "rack", TWO_GPUS)
    create_model(harness)
    off = deploy(harness, "rack", gpu_class=FIXED, memory_gb=12)
    assert off.status_code == 422 and off.json()["detail"].startswith("Fixed needs GPU sharing, which is off")
    assert set_policy(harness, "gpu_sharing", True) == 200
    with harness.sessions() as session:
        least = model_memory(session, harness.settings, QWEN3_0_6B.key).share_for(40_960)
    small = deploy(harness, "rack", gpu_class=FIXED, memory_gb=2)
    assert small.status_code == 422
    assert small.json()["detail"] == (
        f"Fixed needs at least {gigabytes(least)} for Support Triage: the weights, the engine's own memory and one "
        "request of 40,960 tokens"
    )
    shorter = deploy(harness, "rack", gpu_class=FIXED, memory_gb=8, longest_request=8192)
    assert shorter.status_code == 200, shorter.text
    sizing = placement(harness)["sizing"]
    assert (sizing["gpu_class"], sizing["memory_gb"], sizing["longest_request"]) == (FIXED, 8.0, 8192)
    assert sizing["kv_bytes_per_token"] == 28 * 2 * 8 * 128 * 2
    too_long = deploy(harness, "rack", gpu_class=FIXED, longest_request=50_000)
    assert too_long.status_code == 422 and "40,960 tokens, its context" in too_long.json()["detail"]


def test_models_on_one_base_share_an_engine_of_the_strongest_class_and_name_who_set_it(harness: Harness) -> None:
    join(harness, "rack", TWO_GPUS)
    create_model(harness)
    create_model(harness, "Ops Classifier")
    assert deploy(harness, "rack", SECOND, gpu_class=ON_DEMAND).status_code == 200
    assert deploy(harness, "rack", gpu_class=ALWAYS_ON).status_code == 200
    rows = {row["key"]: row for row in harness.client.get("/api/models").json()}
    for key in (SLUG, SECOND):
        engine = rows[key]["deployment"]["engine"]
        assert engine == {"gpu_class": ALWAYS_ON, "set_by": "Support Triage", "set_by_key": SLUG}
    assert rows[SECOND]["deployment"]["gpu_class"] == ON_DEMAND
    assert placement(harness, SECOND)["sizing"]["engine"]["set_by"] == "Support Triage"
    with harness.sessions() as session:
        rack = harness.app.state.gpus.hosted(session, TWO_GPUS, f"rack/{TWO_GPUS.host}", [QWEN3_0_6B.key], "w")
    assert rack[QWEN3_0_6B.key].gpu_class == ALWAYS_ON


def test_models_on_one_base_in_two_pools_run_two_engines_each_of_its_own_class(harness: Harness) -> None:
    join(harness, "rack", TWO_GPUS)
    create_model(harness)
    create_model(harness, "Ops Classifier")
    add_gguf(harness)
    assert deploy(harness, "rack", gpu_class=ALWAYS_ON).status_code == 200
    assert deploy(harness, "local", SECOND, gpu_class=ON_DEMAND).status_code == 200
    rows = {row["key"]: row for row in harness.client.get("/api/models").json()}
    assert rows[SLUG]["deployment"]["engine"] is None and rows[SECOND]["deployment"]["engine"] is None
    assert placement(harness, SECOND, "local")["sizing"]["engine"] is None
    assert placement(harness, SLUG)["sizing"]["engine"] is None
    book = GpuBook(harness.sessions, harness.settings)
    node = f"local/{ONE_GPU.host}"
    first = held(harness, book, node, [QWEN3_0_6B.key])[QWEN3_0_6B.key]
    assert isinstance(first, Grant) and first.gpu_class == ON_DEMAND
    assert deploy(harness, "local", GGUF, gpu_class=ALWAYS_ON).status_code == 200
    both = held(harness, book, node, [QWEN3_0_6B.key, GGUF])
    assert both[GGUF] == "Waiting for Ops Classifier to unload on gpu-one"
    assert unloaded_at(harness, SECOND) is not None and unloaded_at(harness, SLUG) is None


def held(harness: Harness, book: GpuBook, node: str, wanted: list[str]) -> dict[str, Any]:
    with harness.sessions() as session:
        return book.hosted(session, ONE_GPU, node, wanted, "w-one")


def activity(harness: Harness, name: str) -> list[dict[str, Any]]:
    return harness.client.get(f"/api/models/{name}/activity").json()["events"]


def unloaded_at(harness: Harness, name: str) -> Any:
    rows = {row["key"]: row for row in harness.client.get("/api/models").json()}
    return rows[name]["deployment"]["unloaded_at"]


REASON = "the least recently used on-demand model, to load Support Triage"


def test_an_always_on_model_unloads_an_on_demand_one_and_says_so_in_activity(harness: Harness) -> None:
    create_model(harness)
    add_gguf(harness)
    assert deploy(harness, name=GGUF, gpu_class=ON_DEMAND).status_code == 200
    book = GpuBook(harness.sessions, harness.settings)
    node = f"local/{ONE_GPU.host}"
    first = held(harness, book, node, [GGUF])
    assert isinstance(first[GGUF], Grant) and first[GGUF].gpu_class == ON_DEMAND
    assert deploy(harness, gpu_class=ALWAYS_ON).status_code == 200
    both = held(harness, book, node, [GGUF, QWEN3_0_6B.key])
    assert both[QWEN3_0_6B.key] == "Waiting for Qwen3 0.6B Q8_0 to unload on gpu-one"
    assert unloaded_at(harness, GGUF) is not None and unloaded_at(harness, SLUG) is None
    [line] = [event for event in activity(harness, GGUF) if event["text"].startswith("unloaded")]
    assert line["text"] == f"unloaded {GGUF} to free its GPUs" and line["detail"] == REASON
    held(harness, book, node, [QWEN3_0_6B.key])
    always = held(harness, book, node, [QWEN3_0_6B.key])[QWEN3_0_6B.key]
    assert isinstance(always, Grant) and (always.gpu_class, always.bytes) == (ALWAYS_ON, usable(24 * GIB))


def test_trials_and_fixed_models_are_never_chosen_to_unload(harness: Harness) -> None:
    create_model(harness)
    assert deploy(harness, gpu_class=ALWAYS_ON).status_code == 200
    book = GpuBook(harness.sessions, harness.settings)
    node = f"local/{ONE_GPU.host}"
    assert isinstance(held(harness, book, node, [OTHER])[OTHER], Grant)
    waiting = held(harness, book, node, [OTHER, QWEN3_0_6B.key])[QWEN3_0_6B.key]
    assert isinstance(waiting, str) and waiting.startswith("Waiting for an idle GPU on gpu-one")


def test_placement_tells_which_on_demand_engines_to_unload_for_room(harness: Harness) -> None:
    join(harness, "rack", ONE_GPU)
    create_model(harness)
    add_gguf(harness)
    assert deploy(harness, "rack", GGUF, gpu_class=ON_DEMAND).status_code == 200
    book = harness.app.state.gpus
    node = f"rack/{ONE_GPU.host}"
    whole = Grant(0, usable(24 * GIB), 24 * GIB, gpu_class=ON_DEMAND)
    with harness.sessions() as session:
        book.reported(session, node, f"w-{ONE_GPU.host}", {GGUF: whole})
    assert deploy(harness, "rack", gpu_class=ALWAYS_ON).status_code == 200
    with harness.sessions() as session:
        room = book.room_for(session, "rack", QWEN3_0_6B.key)
    assert (room.machine, room.unload, room.reason) == (node, [GGUF], None)


def test_a_request_longer_than_the_longest_request_is_refused_with_a_clear_error(tmp_path: Path) -> None:
    backend = VllmBackend(lambda _artifact: tmp_path)
    vllm = "This model's maximum context length is 8192 tokens. However, you requested 9000 tokens."
    with pytest.raises(UnsupportedParameterError, match="longer than the longest request this deployment takes"):
        backend.refused(LONG_ASK, httpx.Response(400, json={"message": vllm}))
    sglang = "The input (9000 tokens) is longer than the model's context length (8192 tokens)."
    with pytest.raises(UnsupportedParameterError, match=r"raise its Longest request \(vLLM: The input"):
        backend.refused(LONG_ASK, httpx.Response(400, json={"error": {"message": sglang}}))


def test_an_unload_is_one_line_on_infrastructure_with_each_gpus_holders(harness: Harness) -> None:
    body = join(harness, "rack", ONE_GPU)
    create_model(harness)
    add_gguf(harness)
    assert deploy(harness, "rack", GGUF, gpu_class=ON_DEMAND).status_code == 200
    book = harness.app.state.gpus
    node = f"rack/{ONE_GPU.host}"
    with harness.sessions() as session:
        first = book.hosted(session, ONE_GPU, node, [GGUF], body["id"])
    assert isinstance(first[GGUF], Grant)
    assert deploy(harness, "rack", gpu_class=ALWAYS_ON).status_code == 200
    with harness.sessions() as session:
        book.hosted(session, ONE_GPU, node, [GGUF, QWEN3_0_6B.key], body["id"])
    pool = next(item for item in harness.client.get("/api/compute/pools").json() if item["name"] == "rack")
    assert [item["text"] for item in pool["decisions"]] == [f"Unloaded Qwen3 0.6B Q8_0, {REASON}"]
    [gpu] = next(item for item in pool["nodes"] if item["host"] == ONE_GPU.host)["gpu_use"]
    holders = {holder["label"]: holder for holder in gpu["holders"]}
    assert holders["Qwen3 0.6B Q8_0"]["unloading"] and holders["Qwen3 0.6B Q8_0"]["gpu_class"] == ON_DEMAND
    assert holders["Support Triage"]["starting"] and holders["Support Triage"]["gpu_class"] == ALWAYS_ON
    assert gpu["usable_bytes"] == usable(24 * GIB) and gpu["free_bytes"] == 0


def test_changing_a_deployments_class_restarts_its_engine_at_the_new_size(harness: Harness) -> None:
    assert set_policy(harness, "gpu_sharing", True) == 200
    body = join(harness, "rack", ONE_GPU)
    create_model(harness)
    assert deploy(harness, "rack", gpu_class=ALWAYS_ON).status_code == 200
    engine_host, started = host(harness, body)
    envs: list[dict[str, str]] = []

    def launch(key: str, _token: str, env: dict[str, str]) -> Stub:
        started.append(key)
        envs.append(env)
        return Stub()

    engine_host.launch = launch
    reconcile(engine_host)
    assert started == [QWEN3_0_6B.key] and engine_host.config.engine_gpus[QWEN3_0_6B.key]["gpu_class"] == ALWAYS_ON
    assert CONTEXT_ENV not in envs[0]
    assert deploy(harness, "rack", gpu_class=ON_DEMAND, longest_request=8192).status_code == 200
    reconcile(engine_host)
    assert started == [QWEN3_0_6B.key, QWEN3_0_6B.key]
    resized = engine_host.config.engine_gpus[QWEN3_0_6B.key]
    with harness.sessions() as session:
        least = model_memory(session, harness.settings, QWEN3_0_6B.key).share_for(8192)
    assert (resized["gpu_class"], resized["bytes"], resized["context"]) == (ON_DEMAND, least, 8192)
    assert envs[1][CONTEXT_ENV] == "8192"
    reconcile(engine_host)
    assert started == [QWEN3_0_6B.key, QWEN3_0_6B.key]


def test_always_on_copies_take_one_gpu_each_of_one_machine(harness: Harness) -> None:
    join(harness, "rack", TWO_GPUS)
    create_model(harness)
    add_gguf(harness)
    assert deploy(harness, "rack", gpu_class=ALWAYS_ON, replicas=2).status_code == 200
    refused = deploy(harness, "rack", GGUF, gpu_class=ALWAYS_ON)
    assert refused.status_code == 422
    where = TWO_GPUS.host
    assert refused.json()["detail"] == (
        f"Pool rack has no room left to reserve for Qwen3 0.6B Q8_0 as Always on: GPU 0 of {where} holds Always on "
        f"Support Triage; GPU 1 of {where} holds Always on Support Triage. Pick On demand, fewer replicas or another "
        "pool."
    )


def test_a_refusal_names_the_model_holding_the_gpu_and_never_the_one_asked_for(harness: Harness) -> None:
    join(harness, "rack", ONE_GPU)
    create_model(harness)
    add_gguf(harness)
    assert deploy(harness, "rack", GGUF, gpu_class=ALWAYS_ON).status_code == 200
    refused = deploy(harness, "rack", gpu_class=ALWAYS_ON)
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "Pool rack has no room left to reserve for Support Triage as Always on: GPU 0 of gpu-one holds Always on "
        "Qwen3 0.6B Q8_0. Pick On demand, fewer replicas or another pool."
    )
    reason = placement(harness)["here"]["gpu"]["default_reason"]
    assert "holds Always on Qwen3 0.6B Q8_0" in reason and "Support Triage" not in reason.partition(": ")[2]


def test_changing_only_the_class_keeps_the_engine_running_on_its_gpu(harness: Harness) -> None:
    body = join(harness, "rack", TWO_GPUS)
    create_model(harness)
    add_gguf(harness)
    assert deploy(harness, "rack", gpu_class=ALWAYS_ON).status_code == 200
    assert deploy(harness, "rack", GGUF, gpu_class=ALWAYS_ON).status_code == 200
    engine_host, started = host(harness, body)
    launches: list[str] = []
    launch = engine_host.launch
    engine_host.launch = lambda key, token, env: launches.append(key) or launch(key, token, env)
    assert reconcile(engine_host) == {QWEN3_0_6B.key, GGUF} and len(started) == 2
    before = dict(engine_host.config.engine_gpus)
    assert deploy(harness, "rack", gpu_class=ON_DEMAND).status_code == 200
    for _ in range(3):
        reconcile(engine_host)
    assert sorted(launches) == sorted([QWEN3_0_6B.key, GGUF])
    after = engine_host.config.engine_gpus
    assert after[QWEN3_0_6B.key] == before[QWEN3_0_6B.key] | {"gpu_class": ON_DEMAND}
    assert after[GGUF] == before[GGUF]
    with harness.sessions() as session:
        row = session.get(EngineGrant, (f"rack/{TWO_GPUS.host}", QWEN3_0_6B.key))
        assert row is not None and row.grant["gpu_class"] == ON_DEMAND
