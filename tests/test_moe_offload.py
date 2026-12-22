import ctypes
import io
import json
import re
import struct
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from minibrain.base_models import BaseModelSpec, ExpertLayout
from minibrain.models.catalog import bundled, upsert
from minibrain.models.gguf import read_header, variant_facts
from minibrain.models.gpus import FRACTION_ENV
from minibrain.models.hardware import GIB, Gpu, Hardware, NodeReport
from minibrain.models.offload import experts_pool_fit
from minibrain.models.registry import first_shard, spec_for
from minibrain.models.sync import validate
from minibrain.registry.models import BaseModel, BaseModelStatus
from minibrain.serve.llamacpp_backend import LOOKUP_TABLE, LlamaCppBackend, TensorOverride, cpu_tensors
from minibrain.tasks.rebase import serve_only
from tests.conftest import LABELS, Harness, blank_dataset
from tests.test_compute import RACK
from tests.test_deploy_pools import deploy, join, on_coordinator, reconcile
from tests.test_flow import SLUG, create_model
from tests.test_gpu_placement import started_on

ENTRY = "qwen4-35b-a3b"
Q4 = f"{ENTRY}:ud-q4_k_xl:gguf"
Q8 = f"{ENTRY}:q8_0:gguf"
Q4_KEY = "qwen4-35b-a3b-ud-q4_k_xl-gguf"
UNSLOTH = "unsloth/Qwen4-35B-A3B-GGUF"
QWEN4_GGUFS = Path(__file__).parent / "fixtures" / "qwen4_gguf_variants.json"


def gguf_variants() -> list[dict[str, Any]]:
    return json.loads(QWEN4_GGUFS.read_text())


def variant(variant_id: str) -> dict[str, Any]:
    return next(item for item in gguf_variants() if item["id"] == variant_id)


def bundled_entry() -> dict[str, Any]:
    return next(item for item in bundled()["entries"] if item["id"] == ENTRY)


def entry_with_ggufs() -> dict[str, Any]:
    entry = bundled_entry()
    return entry | {"variants": entry["variants"] + gguf_variants()}


def offer_ggufs(harness: Harness) -> None:
    with harness.sessions() as session:
        upsert(session, entry_with_ggufs())
        session.commit()


def layout(variant_id: str) -> ExpertLayout:
    found = ExpertLayout.of(variant(variant_id)["files"])
    assert found is not None
    return found


def gpu_box(gpu: int, ram: int) -> Hardware:
    return Hardware("box", "NVIDIA RTX", "cuda", gpu * GIB, ram * GIB, "GPU memory", 1, "edge", gpu * GIB)


def fit_on(variant_id: str, gpu: int, ram: int) -> dict[str, Any]:
    found = layout(variant_id)
    return experts_pool_fit(found.weights, {}, [gpu_box(gpu, ram)], found)


def test_qwen4_offers_no_gguf_until_llama_cpp_python_reads_its_pre_tokenizer() -> None:
    assert validate(bundled())
    entry = bundled_entry()
    assert [item["id"] for item in entry["variants"]] == [f"{ENTRY}:bf16:safetensors", f"{ENTRY}:fp8:safetensors"]
    assert "GGUF" not in entry["description"]


def test_a_gguf_split_in_two_keeps_its_experts_in_one_file_and_its_lookup_table_in_the_other() -> None:
    assert validate({"snapshot": "2026-12-16", "entries": [entry_with_ggufs()]})
    for variant_id, quant in ((Q4, "UD-Q4_K_XL"), (Q8, "Q8_0")):
        found = variant(variant_id)
        assert (found["repo"], found["format"], found["runtimes"]) == (UNSLOTH, "gguf", ["llama.cpp"])
        weights = [item for item in found["files"] if item["path"].endswith(".gguf")]
        assert [item["path"] for item in weights] == [
            f"{quant}/Qwen4-35B-A3B-{quant}-0000{part}-of-00002.gguf" for part in (1, 2)
        ]
        assert all(len(item["sha256"]) == 64 for item in weights)
        assert weights[0]["experts"]["layers"] == 40 and weights[1]["in_ram"] is True
        assert found["weights_bytes"] == sum(item["size"] for item in weights)
        assert layout(variant_id).in_ram == weights[1]["size"]
    assert layout(Q4).weights < 37 * GIB < layout(Q8).weights


BOTH = ("ud-q4_k_xl", "q8_0")
UNSLOTH_MOE = {
    "qwen3.6-35b-a3b": (BOTH, 0),
    "qwen3.5-122b-a10b": (BOTH, 0),
    "qwen3.5-397b-a17b": (("ud-q4_k_xl",), 0),
    "qwen3-coder-next": (BOTH, 0),
    "qwen3-coder-30b-a3b-instruct": (BOTH, 0),
    "qwen3-235b-a22b": (BOTH, 0),
    "gemma-4-26b-a4b-it": (BOTH, 0),
    "glm-4.5-air": (BOTH, 1),
    "glm-4.7-flash": (BOTH, 1),
    "glm-4.7": (BOTH, 3),
    "glm-5.2": (("ud-q4_k_xl",), 3),
    "gpt-oss-20b": (("q8_0",), 0),
    "gpt-oss-120b": (("q8_0",), 0),
}
SHARDS = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$")


@pytest.mark.parametrize(("entry_id", "expected"), sorted(UNSLOTH_MOE.items()))
def test_moe_entries_carry_pinned_unsloth_ggufs_whose_experts_can_stay_in_ram(
    entry_id: str, expected: tuple[tuple[str, ...], int]
) -> None:
    entry = next(item for item in bundled()["entries"] if item["id"] == entry_id)
    ggufs = [item for item in entry["variants"] if item["format"] == "gguf"]
    quants, first = expected
    assert [item["precision"] for item in ggufs] == list(quants)
    for found in ggufs:
        assert found["repo"].startswith("unsloth/") and re.fullmatch(r"[0-9a-f]{40}", found["revision"])
        assert found["runtimes"] == ["llama.cpp"] and found["weights_bytes"] < 500e9
        weights = [item for item in found["files"] if item["path"].endswith(".gguf")]
        assert all(re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) for item in weights)
        parts = [SHARDS.search(item["path"]) for item in weights]
        if parts[0] is not None:
            assert [(part.group(1), part.group(2)) for part in parts if part] == [
                (f"{number:05d}", f"{len(weights):05d}") for number in range(1, len(weights) + 1)
            ]
        found_layout = ExpertLayout.of(found["files"])
        assert found_layout is not None and found_layout.first == first
        assert 0.8 * found_layout.weights < found_layout.experts < found_layout.weights


def test_a_synced_catalogue_may_name_one_quant_folder_for_gguf_files_only() -> None:
    entry = bundled_entry()
    named = [
        dict(entry, variants=[dict(variant(Q4), files=[{"path": path, "size": 1}])])
        for path in (
            "UD-Q4_K_XL/model.safetensors",
            "a/b/model.gguf",
            "../model.gguf",
        )
    ]
    for item in named:
        with pytest.raises(Exception, match="with a folder in it"):
            validate({"snapshot": "2026-12-16", "entries": [item]})
    assert first_shard("Q8_0/Qwen4-35B-A3B-Q8_0-00001-of-00002.gguf")
    assert not first_shard("Q8_0/Qwen4-35B-A3B-Q8_0-00002-of-00002.gguf")


def test_qwen4_gguf_serves_only_and_training_says_so(harness: Harness) -> None:
    offer_ggufs(harness)
    with harness.sessions() as session:
        session.add(installed_q4())
        session.commit()
        found = serve_only(session, harness.settings, Q4_KEY)
    assert found is not None
    assert found.reason == (
        "Qwen4 35B A3B UD-Q4_K_XL is GGUF, which serves only. Switch to Qwen4 35B A3B BF16 to train."
    )


@pytest.mark.parametrize(
    ("variant_id", "gpu", "ram", "level", "in_ram"),
    [
        (Q4, 16, 32, "fits", 26),
        (Q4, 24, 32, "fits", 15),
        (Q4, 48, 32, "fits", 0),
        (Q8, 24, 64, "fits", 26),
        (Q8, 24, 32, "insufficient", None),
        (Q4, 8, 32, "insufficient", None),
        (Q4, 4, 256, "insufficient", None),
    ],
)
def test_the_planner_keeps_as_many_experts_on_the_gpu_as_fit_and_the_rest_in_ram(
    variant_id: str, gpu: int, ram: int, level: str, in_ram: int | None
) -> None:
    found = fit_on(variant_id, gpu, ram)
    assert (found["level"], found.get("experts_in_ram")) == (level, in_ram)
    if level == "fits":
        assert found["needed_bytes"] <= gpu * GIB * 0.8
        assert found["ram_bytes"] <= ram * GIB * 0.85


def test_the_refusals_say_whether_ram_or_the_gpu_is_short() -> None:
    assert "has 32 GB of RAM (27 GB after 15% headroom)" in fit_on(Q8, 24, 32)["basis"]
    assert "the experts of the other 26 and its 20 GB lookup table in RAM" in fit_on(Q8, 24, 64)["basis"]
    assert fit_on(Q4, 4, 256)["basis"].startswith("Even with the experts of all 40 layers in RAM")


def test_a_cpu_keeps_everything_in_ram_as_before() -> None:
    found = layout(Q4)
    cpu = Hardware("cpu-01", "EPYC", "cpu", 64 * GIB, 64 * GIB, "RAM", 0, "edge")
    fit = experts_pool_fit(found.weights, {}, [cpu], found)
    assert (fit["level"], fit.get("experts_in_ram")) == ("fits", None)
    assert fit["needed_bytes"] > found.weights
    small = replace(cpu, memory_bytes=32 * GIB, ram_bytes=32 * GIB)
    assert experts_pool_fit(found.weights, {}, [small], found)["level"] == "insufficient"


def gpu_node(gpu: int, ram: int = 64) -> NodeReport:
    return replace(
        RACK, host=f"rtx-{gpu}", ram_bytes=ram * GIB, gpus=[Gpu("NVIDIA RTX", gpu * GIB)], engines=["llamacpp"]
    )


def spec_q4(tmp_path: Path) -> BaseModelSpec:
    return BaseModelSpec(
        key=Q4_KEY,
        repo=UNSLOTH,
        revision=variant(Q4)["revision"],
        license="apache-2.0",
        path=str(tmp_path),
        format="gguf",
        weights_file="model.gguf",
        experts=layout(Q4),
    )


def test_the_engine_puts_the_first_layers_experts_and_the_table_on_the_cpu(tmp_path: Path) -> None:
    patterns = cpu_tensors(spec_q4(tmp_path), gpu_node(24), {})
    assert patterns[0] == r"blk\.0\.ffn_(up|down|gate|gate_up)_(ch|)exps"
    assert len(patterns) == 15 + 1 and patterns[-1] == LOOKUP_TABLE
    assert len(cpu_tensors(spec_q4(tmp_path), gpu_node(24), {FRACTION_ENV: "0.50"})) == 27 + 1
    assert cpu_tensors(spec_q4(tmp_path), replace(gpu_node(24), accelerator="cpu", gpus=[]), {}) == ()
    assert cpu_tensors(replace(spec_q4(tmp_path), experts=None), gpu_node(24), {}) == ()


def test_the_engine_starts_at_the_first_layer_with_experts(tmp_path: Path) -> None:
    spec = replace(spec_q4(tmp_path), experts=replace(layout(Q4), first=3))
    patterns = cpu_tensors(spec, gpu_node(24), {})
    assert patterns[0] == r"blk\.3\.ffn_(up|down|gate|gate_up)_(ch|)exps"
    assert patterns[14] == r"blk\.17\.ffn_(up|down|gate|gate_up)_(ch|)exps" and patterns[15] == LOOKUP_TABLE


def fake_llama_cpp(loaded: list[list[str]]) -> tuple[ModuleType, ModuleType]:
    package = ModuleType("llama_cpp")
    library = ModuleType("llama_cpp.llama_cpp")

    class Function:
        def __init__(self) -> None:
            self.argtypes: list[Any] = []
            self.restype: Any = None

        def __call__(self) -> int:
            return 0xC0FFEE

    def default_params() -> Any:
        return SimpleNamespace(tensor_buft_overrides=None)

    class Llama:
        def __init__(self, model_path: str, n_ctx: int, n_gpu_layers: int, verbose: bool) -> None:
            assert n_gpu_layers == -1 and Path(model_path).name == "model.gguf"
            address = library.llama_model_default_params().tensor_buft_overrides
            loaded.append(overrides_at(address) if address else [])

    library.__dict__.update(_lib=SimpleNamespace(ggml_backend_cpu_buffer_type=Function()))
    library.__dict__["llama_model_default_params"] = default_params
    package.__dict__.update(Llama=Llama, llama_cpp=library)
    return package, library


def overrides_at(address: int) -> list[str]:
    found: list[str] = []
    index = 0
    while (entry := TensorOverride.from_address(address + index * ctypes.sizeof(TensorOverride))).pattern:
        assert entry.buft == 0xC0FFEE
        found.append(entry.pattern.decode())
        index += 1
    return found


def test_llama_cpp_loads_with_the_offload_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    loaded: list[list[str]] = []
    package, library = fake_llama_cpp(loaded)
    monkeypatch.setitem(sys.modules, "llama_cpp", package)
    monkeypatch.setitem(sys.modules, "llama_cpp.llama_cpp", library)
    (tmp_path / "model.gguf").write_bytes(b"GGUF")
    spec = spec_q4(tmp_path)
    LlamaCppBackend(gpu_node(16), {}).load(spec)
    assert len(loaded[0]) == 26 + 1 and loaded[0][-1] == LOOKUP_TABLE
    LlamaCppBackend(gpu_node(16), {}).load(replace(spec, experts=None))
    assert loaded[1] == []
    assert library.llama_model_default_params().tensor_buft_overrides is None


def gguf_bytes(numbers: dict[str, int], tensors: list[tuple[str, int]]) -> bytes:
    def text(value: str) -> bytes:
        return struct.pack("<Q", len(value)) + value.encode()

    body = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(numbers))
    for key, value in numbers.items():
        body += text(key) + struct.pack("<IQ", 10, value)
    for name, offset in tensors:
        body += text(name) + struct.pack("<IQIQ", 1, 8, 0, offset)
    return body


def test_the_catalogue_builder_reads_expert_sizes_from_the_gguf_header() -> None:
    numbers = {"qwen4exp.block_count": 3, "qwen4exp.nextn_predict_layers": 1}
    tensors = [("token_embd.weight", 0), ("blk.0.ffn_up_exps.weight", 100), ("blk.0.ffn_down_exps.weight", 300)]
    tensors += [("blk.1.attn_q.weight", 500), ("blk.1.ffn_gate_exps.weight", 600), ("blk.2.ffn_up_exps.weight", 900)]
    header = read_header(io.BytesIO(gguf_bytes(numbers, tensors)))
    assert header.loaded_layers() == 2
    table = read_header(io.BytesIO(gguf_bytes({}, [("per_layer_token_embd.weight", 0)])))
    files = {"a.gguf": (header, header.data_start + 1000), "b.gguf": (table, table.data_start + 64)}
    assert variant_facts(files) == {"a.gguf": {"experts": {"bytes": 700, "layers": 2}}, "b.gguf": {"in_ram": True}}
    with pytest.raises(ValueError, match="not a GGUF file"):
        read_header(io.BytesIO(b"PK\x03\x04"))


def test_experts_after_leading_dense_layers_and_across_shards_add_up_from_their_first_layer() -> None:
    meta = read_header(io.BytesIO(gguf_bytes({"glm4moe.block_count": 4, "glm4moe.nextn_predict_layers": 1}, [])))
    first = [("blk.0.ffn_up.weight", 0), ("blk.1.ffn_gate_exps.weight", 100), ("blk.2.ffn_up_exps.weight", 300)]
    second = [("blk.2.ffn_down_exps.weight", 0), ("blk.3.ffn_down_exps.weight", 50)]
    shards = [read_header(io.BytesIO(gguf_bytes({}, tensors))) for tensors in (first, second)]
    files = {"m-1.gguf": (meta, meta.data_start), "m-2.gguf": (shards[0], shards[0].data_start + 500)}
    files["m-3.gguf"] = (shards[1], shards[1].data_start + 120)
    assert variant_facts(files) == {"m-2.gguf": {"experts": {"bytes": 450, "layers": 2, "first": 1}}}
    gap = read_header(io.BytesIO(gguf_bytes({"x.block_count": 4}, first[1:2] + second[1:])))
    with pytest.raises(ValueError, match="not one run of layers"):
        variant_facts({"gap.gguf": (gap, gap.data_start + 200)})


def installed_q4() -> BaseModel:
    found = variant(Q4)
    return BaseModel(
        id=Q4_KEY,
        source="download",
        name="Qwen4 35B A3B UD-Q4_K_XL",
        catalog_id=ENTRY,
        variant_id=Q4,
        files=found["files"],
        size_bytes=found["size_bytes"],
        status=BaseModelStatus.AVAILABLE,
        repo=UNSLOTH,
        revision=found["revision"],
    )


def placement_of(harness: Harness, base: str) -> dict[str, dict[str, Any]]:
    found = harness.client.get(f"/api/models/{SLUG}/placement", params={"base": base}).json()
    return {pool["name"]: pool for pool in found["pools"]}


def test_deploy_suggests_the_gguf_variant_on_a_gpu_too_small_and_on_a_cpu(harness: Harness) -> None:
    offer_ggufs(harness)
    on_coordinator(harness, replace(RACK, host="small", accelerator="cpu", gpus=[], ram_bytes=GIB, usable_bytes=GIB))
    join(harness, "edge", gpu_node(24))
    join(
        harness,
        "cpus",
        replace(RACK, host="cpu-01", accelerator="cpu", gpus=[], ram_bytes=128 * GIB, usable_bytes=128 * GIB),
    )
    join(harness, "big", RACK)
    create_model(harness)
    pools = placement_of(harness, ENTRY)
    assert pools["edge"]["fit"]["level"] == "insufficient"
    assert pools["edge"]["gguf_variant"] == {
        "key": Q4_KEY,
        "name": "Qwen4 35B A3B UD-Q4_K_XL",
        "catalog_id": ENTRY,
        "installed": False,
        "llama_cpp": True,
        "reason": "too_large",
        "experts_in_ram": True,
    }
    assert pools["cpus"]["gguf_variant"]["reason"] == "cpu"
    assert pools["cpus"]["gguf_variant"]["experts_in_ram"] is False
    assert pools["big"]["gguf_variant"] is None
    catalogue = harness.client.get("/api/catalog", params={"pool": "edge"}).json()
    entry = next(item for item in catalogue["entries"] if item["id"] == ENTRY)
    suggested = {item["id"]: item["suggested"] for item in entry["variants"]}
    assert suggested == {f"{ENTRY}:bf16:safetensors": False, f"{ENTRY}:fp8:safetensors": False, Q4: True, Q8: False}
    q4 = next(item for item in entry["variants"] if item["id"] == Q4)
    assert (q4["fit"]["experts_in_ram"], q4["fit"]["expert_layers"]) == (15, 40)


def sparse_files(folder: Path, files: list[dict[str, Any]]) -> None:
    for item in files:
        target = folder / item["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as handle:
            handle.truncate(item["size"])


def test_a_gguf_moe_larger_than_the_gpu_is_granted_the_gpu_and_starts(harness: Harness) -> None:
    offer_ggufs(harness)
    with harness.sessions() as session:
        session.add(installed_q4())
        session.commit()
    sparse_files(harness.settings.home / "models" / Q4_KEY, variant(Q4)["files"])
    launched, engine_host = started_on(harness, gpu_node(24), "edge")
    body = {"dataset": blank_dataset(harness.client), "name": "Support Triage", "preset": "classify"}
    created = harness.client.post("/api/models", json=body | {"labels": list(LABELS), "base_model": Q4_KEY})
    assert created.status_code == 201, created.text
    assert deploy(harness, "edge").status_code == 200
    reconcile(engine_host)
    [env] = launched
    assert env["slot"] == Q4_KEY and float(env[FRACTION_ENV]) > 0.8
    with harness.sessions() as session:
        spec = spec_for(harness.settings, session.get_one(BaseModel, Q4_KEY))
    assert spec.weights_file == variant(Q4)["files"][1]["path"] and spec.experts == layout(Q4)
    assert len(cpu_tensors(spec, gpu_node(24), env)) == 15 + 1
