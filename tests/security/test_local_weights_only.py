import json
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from minibrain.base_models import QWEN3_0_6B, BaseModelSpec, MissingWeightsError
from minibrain.ml import context, export, runtime, strategies, train
from minibrain.ml.context import FINAL_EXIT, load_spec, run_child
from minibrain.serve import sglang_backend, vllm_backend
from minibrain.serve.weights import gguf_path, local_dir

REPAIR = "repair the base model"


def incomplete(tmp_path: Path) -> BaseModelSpec:
    folder = tmp_path / "models" / "qwen3-0.6b"
    folder.mkdir(parents=True)
    (folder / "tokenizer.json").write_text("{}")
    return replace(QWEN3_0_6B, path=str(folder))


def loaders(spec: BaseModelSpec) -> dict[str, Callable[[], Any]]:
    return {
        "tokenizer": lambda: runtime.load_tokenizer(spec),
        "weights": lambda: runtime.load_base_model(spec, "cpu"),
        "quantized weights": lambda: strategies.load_training_model(spec, "cpu", {"strategy": "qlora"}),
        "dtype": lambda: train.base_dtype(spec),
        "generation settings": lambda: export.generation_config(spec, cast(Any, None)),
        "engine folder": lambda: local_dir(spec),
        "vLLM": lambda: vllm_backend.launch_command(spec, Path("vllm.sock")),
        "SGLang": lambda: sglang_backend.launch_command(spec, 18451),
        "GGUF": lambda: gguf_path(replace(spec, weights_file="model.gguf", format="gguf")),
    }


@pytest.mark.parametrize("case", ["missing config", "no path"])
def test_a_base_whose_local_copy_is_incomplete_fails_without_a_request(
    tmp_path: Path, no_network: None, case: str
) -> None:
    spec = incomplete(tmp_path) if case == "missing config" else replace(QWEN3_0_6B, path=None)
    for load in loaders(spec).values():
        with pytest.raises(MissingWeightsError, match=REPAIR):
            load()


def test_a_job_whose_base_is_incomplete_fails_for_good_with_the_repair_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps({"result": str(tmp_path / "result.json"), "base_spec": QWEN3_0_6B.as_dict()}))
    monkeypatch.setattr(sys, "argv", ["job", str(spec_path)])
    monkeypatch.setattr(context, "JOB_PROCESS", threading.Event())
    monkeypatch.setattr(context, "leave_when_orphaned", lambda *_: None)

    def main(spec: Any) -> None:
        runtime.load_tokenizer(spec.base)

    with pytest.raises(SystemExit) as ended:
        run_child(main)
    assert ended.value.code == FINAL_EXIT
    assert REPAIR in capsys.readouterr().out
    assert load_spec(spec_path).base.path is None
