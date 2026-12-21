import errno
import json
import os
import re
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from minibrain.auth.engine_calls import call_headers, call_token
from minibrain.base_models import QWEN3_0_6B, BaseModelSpec
from minibrain.models import copies
from minibrain.models.copies import BUCKET, CopyError, Progress, ensure
from minibrain.models.files import sha256_of
from minibrain.models.hardware import GIB, LOCAL_POOL, Gpu, NodeReport
from minibrain.registry.models import BaseModel, Deployment
from minibrain.serve import engine as engine_module
from minibrain.serve import engines as engines_module
from minibrain.serve import select
from minibrain.serve.backend import AdapterRef, CompletionRequest, EngineUnavailableError, TransformersBackend
from minibrain.serve.engine import create_engine_app, load_backend
from minibrain.serve.engines import FETCHING, EngineBackend
from minibrain.serve.openai_server import WARM_UP_MESSAGES
from minibrain.serve.select import NoEngineError, choose_engine, installed_engines
from minibrain.serve.sglang_backend import SglangBackend
from minibrain.serve.structured import TokenTrie
from tests.conftest import ENGINE_CALL_TOKEN, ENGINE_CALLS, GATEWAY_TOKEN, FakeBackend, Harness
from tests.fake_hub import FILES
from tests.test_models import add_tiny, download_tiny, pull_base

LINUX_GPU = NodeReport(
    "gpu-01", "linux", "x86_64", 64, 512 * GIB, "cuda", "H100", 80 * GIB, [Gpu("H100", 80 * GIB)], []
)
MAC = NodeReport("mac", "darwin", "arm64", 10, 16 * GIB, "mps", "Apple GPU", 12 * GIB, [], [])
CPU = NodeReport("cpu-01", "linux", "x86_64", 16, 64 * GIB, "cpu", "x86_64, 16 cores", 64 * GIB, [], [])


def with_engines(node: NodeReport, *engines: str) -> NodeReport:
    return replace(node, engines=list(engines))


def test_each_node_picks_its_engine_from_hardware_and_format() -> None:
    assert choose_engine(with_engines(LINUX_GPU, "sglang", "transformers", "llamacpp"), "safetensors") == "sglang"
    assert choose_engine(with_engines(LINUX_GPU, "vllm", "transformers"), "safetensors") == "vllm"
    assert choose_engine(with_engines(MAC, "mlx", "transformers", "llamacpp"), "safetensors") == "mlx"
    assert choose_engine(with_engines(CPU, "transformers", "llamacpp"), "safetensors") == "transformers"
    assert choose_engine(with_engines(CPU, "transformers", "llamacpp"), "gguf") == "llamacpp"
    assert choose_engine(with_engines(MAC, "mlx", "transformers"), "safetensors", "transformers") == "transformers"
    with pytest.raises(NoEngineError, match=r"llama\.cpp"):
        choose_engine(with_engines(MAC, "mlx", "transformers"), "gguf")
    with pytest.raises(NoEngineError, match="not installed on"):
        choose_engine(with_engines(MAC, "mlx", "transformers"), "safetensors", "sglang")
    with pytest.raises(NoEngineError, match="cannot serve"):
        choose_engine(with_engines(CPU, "transformers", "llamacpp"), "safetensors", "llamacpp")


def test_installed_engines_follow_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(select, "importable", lambda _module: True)
    monkeypatch.setattr(select, "sglang_python", lambda: "/opt/sglang/bin/python")
    monkeypatch.setattr(select, "vllm_python", lambda: None)
    assert installed_engines("linux", "x86_64", "cuda") == ["sglang", "transformers", "llamacpp"]
    monkeypatch.setattr(select, "vllm_python", lambda: "/opt/vllm/bin/python")
    assert installed_engines("linux", "x86_64", "cuda") == ["sglang", "vllm", "transformers", "llamacpp"]
    assert installed_engines("linux", "x86_64", "rocm")[0] == "sglang"
    assert installed_engines("linux", "x86_64", "cpu") == ["transformers", "llamacpp"]
    assert installed_engines("darwin", "arm64", "mps") == ["mlx", "transformers", "llamacpp"]


class Broken:
    def load(self, spec: BaseModelSpec) -> None:
        raise RuntimeError(f"cannot load {spec.key}")


def test_engine_falls_back_to_transformers_when_the_chosen_one_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: Broken())
    monkeypatch.setattr(TransformersBackend, "load", lambda _self, _spec: None)
    node = with_engines(MAC, "mlx", "transformers")
    engine, backend = load_backend(QWEN3_0_6B, node, None, lambda _artifact: Path())
    assert engine == "transformers" and isinstance(backend, TransformersBackend)
    with pytest.raises(RuntimeError):
        load_backend(QWEN3_0_6B, node, "mlx", lambda _artifact: Path())


def test_sglang_runs_as_a_process_and_loads_adapters_on_demand(tmp_path: Path) -> None:
    log = tmp_path / "requests.jsonl"
    script = Path(__file__).parent / "fake_sglang.py"
    adapter_dir = tmp_path / "adapter"
    backend = SglangBackend(
        lambda _artifact: adapter_dir,
        command=lambda _spec, port: [sys.executable, str(script), "--port", str(port), "--log", str(log)],
        startup_seconds=30,
    )
    try:
        backend.load(QWEN3_0_6B)
        messages = [{"role": "user", "content": "hello"}]
        base = backend.complete(CompletionRequest(QWEN3_0_6B, messages, None, 8))
        adapter = AdapterRef("support@2", {"id": "x"})
        tuned = backend.complete(CompletionRequest(QWEN3_0_6B, messages, adapter, 8))
        again = backend.complete(CompletionRequest(QWEN3_0_6B, messages, adapter, 8))
    finally:
        backend.close()
    assert (base.text, tuned.text, again.text) == ("base:hello", "support@2:hello", "support@2:hello")
    assert (tuned.prompt_tokens, tuned.completion_tokens, tuned.stopped) == (7, 2, True)
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    loads = [call["body"] for call in calls if call["path"] == "/load_lora_adapter"]
    assert loads == [{"lora_name": "support@2", "lora_path": str(adapter_dir)}]
    chat = [call["body"] for call in calls if call["path"] == "/v1/chat/completions"]
    assert chat[0]["chat_template_kwargs"] == {"enable_thinking": False} and "lora_path" not in chat[0]
    warm = [json.loads(line) for line in log.with_suffix(".warm.jsonl").read_text().splitlines()]
    assert warm == [
        {"path": "/v1/chat/completions", "body": {"model": "qwen3-0.6b", "messages": WARM_UP_MESSAGES, "max_tokens": 1}}
    ]
    assert backend.status() == [{"base_model": "qwen3-0.6b", "device": "sglang", "adapters": ["support@2"]}]


def test_an_engine_writes_how_long_its_first_call_took_to_its_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = Path(__file__).parent / "fake_sglang.py"
    backend = SglangBackend(
        lambda _artifact: tmp_path,
        command=lambda _spec, port: [sys.executable, str(script), "--port", str(port), "--log", str(tmp_path / "l")],
        startup_seconds=30,
    )
    try:
        backend.load(QWEN3_0_6B)
    finally:
        backend.close()
    said = capsys.readouterr().err
    assert re.search(r"^minibrain: SGLang answered its first call for qwen3-0\.6b in \d+\.\d s$", said, re.M), said


def test_an_engine_finds_the_tools_installed_beside_its_python(tmp_path: Path) -> None:
    log = tmp_path / "requests.jsonl"
    script = Path(__file__).parent / "fake_sglang.py"
    backend = SglangBackend(
        lambda _artifact: tmp_path,
        command=lambda _spec, port: [sys.executable, str(script), "--port", str(port), "--log", str(log)],
        startup_seconds=30,
    )
    try:
        backend.load(QWEN3_0_6B)
    finally:
        backend.close()
    started = json.loads(log.with_suffix(".env.json").read_text())
    assert started["PATH"].split(os.pathsep)[0] == str(Path(sys.executable).parent)


def test_mlx_converts_peft_lora_weights(tmp_path: Path) -> None:
    pytest.importorskip("mlx_lm")
    import mlx.core as mx

    from minibrain.serve.mlx_backend import convert_peft

    prefix = "base_model.model.model.layers.0.self_attn.q_proj"
    tensors = {f"{prefix}.lora_A.weight": mx.ones((4, 16)), f"{prefix}.lora_B.weight": mx.zeros((32, 4))}
    mx.save_safetensors(str(tmp_path / "adapter_model.safetensors"), tensors)
    (tmp_path / "adapter_config.json").write_text(json.dumps({"peft_type": "LORA", "r": 4, "lora_alpha": 8}))
    adapter = convert_peft(tmp_path)
    assert (adapter.shape.rank, adapter.shape.scale, adapter.shape.keys) == (4, 2.0, ("self_attn.q_proj",))
    assert adapter.weights["model.layers.0.self_attn.q_proj.lora_a"].shape == (16, 4)
    assert adapter.weights["model.layers.0.self_attn.q_proj.lora_b"].shape == (4, 32)


def test_mlx_masks_every_token_outside_the_choices() -> None:
    pytest.importorskip("mlx_lm")
    import mlx.core as mx

    from minibrain.serve.mlx_backend import choice_processor

    process = choice_processor(TokenTrie([[1, 2, 0], [3, 0]]), 1, 0)
    logits = mx.zeros((1, 5))
    assert mx.isfinite(process(mx.array([9]), logits)).tolist() == [[False, True, False, True, False]]
    assert mx.isfinite(process(mx.array([9, 1]), logits)).tolist() == [[False, False, True, False, False]]


def test_remote_engines_pull_weights_from_coordinator_not_the_hub(harness: Harness, hub: Path, tmp_path: Path) -> None:
    add_tiny(harness)
    download_tiny(harness)
    assert harness.worker(kinds=["download"]).run_once()
    headers = harness.gateway_headers
    listed = harness.client.get("/internal/gateway/bases/tiny", headers=headers).json()
    assert set(FILES) <= {entry["path"] for entry in listed["files"]} and listed["spec"]["path"] is None
    assert harness.client.get("/internal/gateway/bases/tiny/files/../minibrain.db", headers=headers).status_code == 404
    assert harness.client.get("/internal/gateway/bases/tiny", headers={}).status_code == 401
    token = harness.settings.secret("gateway_token")
    spec = pull_base(harness.client, token, "tiny", tmp_path / "weights")
    assert spec.path == str(tmp_path / "weights") and spec.format == "safetensors"
    assert all((tmp_path / "weights" / name).read_bytes() == data for name, data in FILES.items())
    served = Path(harness.client.get("/api/models/tiny").json()["storage_path"]) / "config.json"
    served.write_bytes(served.read_bytes().replace(b"{", b"[", 1))
    (tmp_path / "weights" / "config.json").unlink()
    with pytest.raises(CopyError, match=r"config\.json"):
        pull_base(harness.client, token, "tiny", tmp_path / "weights")
    assert not (tmp_path / "weights" / "config.json").exists()
    assert not [path for path in (tmp_path / "weights").iterdir() if path.name.startswith(".")]


def test_registered_engines_join_the_config(harness: Harness, hub: Path) -> None:
    add_tiny(harness)
    download_tiny(harness)
    assert harness.worker(kinds=["download"]).run_once()
    with harness.sessions() as session:
        model = session.get(BaseModel, "tiny")
        assert model is not None
        model.deployment = Deployment(pool="rack")
        session.commit()
    body = {"id": "e-9", "host": "gpu-09", "url": "http://gpu-09:8200", "base_model": "tiny", "engine": "sglang"}
    body |= {"state": "ready", "pool": "rack"}
    harness.client.post("/internal/gateway/engines", json=body, headers=harness.gateway_headers)
    config = harness.app.state.gateway_config.rebuild()
    assert config.engines["tiny"] == [
        {"id": "e-9", "url": "http://gpu-09:8200", "engine": "sglang", "pool": "rack", "state": "ready"}
    ]


def test_a_copy_that_does_not_fit_its_disk_stops_before_writing_and_says_what_it_needs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = [{"path": name, "size": len(data), "sha256": None} for name, data in FILES.items()]
    total = sum(len(data) for data in FILES.values())

    @contextmanager
    def opener(entry: dict[str, Any]) -> Iterator[Iterator[bytes]]:
        yield iter([FILES[str(entry["path"])]])

    folder = tmp_path / "weights"
    monkeypatch.setattr(copies, "free_bytes", lambda _folder: total - 1)
    with pytest.raises(copies.DiskFullError) as early:
        ensure(folder, files, opener, None)
    assert (early.value.folder, early.value.needed) == (folder, total) and list(folder.iterdir()) == []
    assert str(early.value) == f"{total / GIB:.1f} GB more is needed under {folder} and its disk has 0.0 GB free"

    monkeypatch.setattr(copies, "free_bytes", lambda _folder: total)
    written: list[str] = []

    def fills(target: Path, entry: dict[str, Any], _opener: Any, _progress: Any = None) -> None:
        if written:
            raise OSError(errno.ENOSPC, "No space left on device")
        target.write_bytes(FILES[str(entry["path"])])
        written.append(str(entry["path"]))

    monkeypatch.setattr(copies, "fetch", fills)
    with pytest.raises(copies.DiskFullError) as late:
        ensure(folder, files, opener, None)
    assert late.value.needed == total - len(FILES[written[0]])


def test_ensure_reports_progress_over_the_files_it_fetches(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    for name, data in FILES.items():
        (source / name).write_bytes(data)
    files = [{"path": name, "size": len(data), "sha256": sha256_of(source / name)} for name, data in FILES.items()]
    (tmp_path / "copy").mkdir()
    (tmp_path / "copy" / "config.json").write_bytes(FILES["config.json"])

    @contextmanager
    def opener(entry: dict[str, Any]) -> Iterator[Iterator[bytes]]:
        yield iter([(source / str(entry["path"])).read_bytes()])

    progress = Progress()
    fetched = ensure(tmp_path / "copy", files, opener, None, progress)
    expected = sum(len(data) for name, data in FILES.items() if name != "config.json")
    assert set(fetched) == set(FILES) - {"config.json"}
    assert (progress.done, progress.total, progress.share()) == (expected, expected, 1.0)


def wait_until(check: Callable[[], bool]) -> bool:
    for _ in range(200):
        if check():
            return True
        threading.Event().wait(0.05)
    return False


def test_an_engine_fetches_its_weights_before_it_loads_and_says_so(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release, loaded = threading.Event(), threading.Event()

    def fetch(progress: Progress) -> None:
        progress.total, progress.done = 4 * engine_module.GIB, engine_module.GIB
        release.wait(10)
        progress.done = progress.total

    class Loading(FakeBackend):
        def load(self, spec: BaseModelSpec) -> None:
            loaded.set()

    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: Loading())
    node = with_engines(CPU, "transformers")
    gateway = harness.settings.secret("gateway_token")
    expected = call_token(gateway, LOCAL_POOL)
    app = create_engine_app(
        QWEN3_0_6B, "http://coordinator", "t", tmp_path / "engine", node=node, fetch=fetch, call_token=expected
    )
    with TestClient(app, headers=call_headers(gateway, LOCAL_POOL)) as engine:
        waiting = engine.get("/health")
        assert waiting.status_code == 503 and waiting.json()["detail"]["state"] == FETCHING
        assert "fetching its weights in pool local (cpu-01): 1.0 of 4.0 GB" in waiting.json()["detail"]["message"]
        assert engine.post("/generate", json={"messages": []}).json()["detail"]["state"] == FETCHING
        backend = EngineBackend(
            lambda: {QWEN3_0_6B.key: [{"url": "http://testserver", "state": "loading"}]}, gateway, engine
        )
        request = CompletionRequest(QWEN3_0_6B, [{"role": "user", "content": "x"}], None, 8)
        with monkeypatch.context() as patch:
            patch.setattr(engines_module, "FETCH_WAIT_SECONDS", 0.0)
            with pytest.raises(EngineUnavailableError, match="fetching its weights"):
                backend.complete(request)
        assert not loaded.is_set()
        release.set()
        assert wait_until(lambda: engine.get("/health").status_code == 200)
        assert backend.complete(request).text == "billing"


class Unloading(FakeBackend):
    def __init__(self) -> None:
        super().__init__()
        self.unloaded: list[str] = []

    def status(self) -> list[dict[str, Any]]:
        return [{"base_model": QWEN3_0_6B.key, "adapters": ["support-v1"]}]

    def unload_adapter(self, name: str) -> None:
        self.unloaded.append(name)


def test_engines_answer_only_calls_carrying_the_call_token(tmp_path: Path) -> None:
    backend = Unloading()
    app = create_engine_app(
        QWEN3_0_6B, "http://coordinator", "t", tmp_path / "engine", backend=backend, call_token=ENGINE_CALL_TOKEN
    )
    generate = {"messages": [{"role": "user", "content": "hi"}]}
    drain = {"routes": [], "adapters": ["support-v1"]}
    forged = [{}, {"Authorization": "Bearer wrong"}, {"Authorization": ENGINE_CALL_TOKEN}]
    forged.append(call_headers(GATEWAY_TOKEN, "rack"))
    forged.append({"Authorization": f"Bearer {GATEWAY_TOKEN}"})
    with TestClient(app) as engine:
        for headers in forged:
            for method, path, body in [
                ("POST", "/generate", generate),
                ("POST", "/drain", drain),
                ("GET", "/health", None),
            ]:
                refused = engine.request(method, path, json=body, headers=headers)
                assert refused.status_code == 401, (path, headers)
                assert (
                    refused.json()["detail"]
                    == "this engine answers only gateways that hold the coordinator's gateway token"
                )
        assert backend.requests == [] and backend.unloaded == []
        assert engine.post("/generate", json=generate, headers=ENGINE_CALLS).json()["text"] == "billing"
        assert engine.post("/drain", json=drain, headers=ENGINE_CALLS).json()["loaded"] == ["support-v1"]
        assert backend.unloaded == ["support-v1"]


def test_an_engine_that_has_not_heard_from_coordinator_answers_nobody(tmp_path: Path) -> None:
    backend = Unloading()
    app = create_engine_app(QWEN3_0_6B, "http://coordinator", "t", tmp_path / "engine", backend=backend)
    with TestClient(app, headers=ENGINE_CALLS) as engine:
        assert engine.post("/generate", json={"messages": []}).status_code == 503
        assert engine.post("/drain", json={"adapters": ["support-v1"]}).status_code == 503
        assert backend.requests == [] and backend.unloaded == []


def test_a_failed_fetch_is_reported_and_nothing_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(_progress: Progress) -> None:
        raise CopyError("the bucket answered 403 for model.safetensors")

    monkeypatch.setattr(engine_module, "make_backend", lambda _engine, _materialize, _node: Broken())
    node = with_engines(CPU, "transformers")
    app = create_engine_app(
        QWEN3_0_6B, "http://coordinator", "t", tmp_path / "engine", node=node, fetch=fetch, call_token=ENGINE_CALL_TOKEN
    )
    with TestClient(app, headers=ENGINE_CALLS) as engine:
        assert wait_until(lambda: engine.get("/health").status_code == 500)
        detail = engine.get("/health").json()["detail"]
        assert (
            detail
            == "Could not fetch qwen3-0.6b in pool local (cpu-01): the bucket answered 403 for model.safetensors."
        )


@pytest.mark.usefixtures("hub")
def test_signed_links_are_fetched_fresh_for_each_file(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_tiny(harness)
    download_tiny(harness)
    assert harness.worker(kinds=["download"]).run_once()
    calls: list[str] = []
    listing = engine_module.listing_of

    def counted(client: Any, token: str, key: str) -> dict[str, Any]:
        calls.append(key)
        return listing(client, token, key) | {"store": BUCKET}

    monkeypatch.setattr(engine_module, "listing_of", counted)
    monkeypatch.setattr(copies, "bucket_chunks", lambda _http, entry: copies_coordinator(harness, entry))
    pull_base(harness.client, harness.settings.secret("gateway_token"), "tiny", tmp_path / "weights")
    assert calls == ["tiny"] * (1 + len(FILES))
    assert all((tmp_path / "weights" / name).read_bytes() == data for name, data in FILES.items())


@contextmanager
def copies_coordinator(harness: Harness, entry: dict[str, Any]) -> Iterator[Iterator[bytes]]:
    url = f"/internal/gateway/bases/tiny/files/{entry['path']}"
    yield iter([harness.client.get(url, headers=harness.gateway_headers).content])
