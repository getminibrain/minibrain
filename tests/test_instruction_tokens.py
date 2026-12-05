import json
import shutil
import sys
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from minibrain.models import tokens
from minibrain.models.copies import BUCKET
from minibrain.registry.models import BaseModel, Model
from tests.conftest import Harness
from tests.test_flow import create_model

FIXTURES = Path(__file__).parent / "fixtures" / "tokenizers"
URL = "/api/models/support-triage/instructions/tokens"


def base_in(harness: Harness, folder: Path, files: list[dict[str, Any]] | None = None) -> None:
    create_model(harness)
    folder.mkdir(parents=True, exist_ok=True)
    with harness.sessions() as session:
        model = session.query(Model).filter_by(slug="support-triage").one()
        base = BaseModel(
            id=model.base_model, source="local", name="Base", status="available", path=str(folder), files=files or []
        )
        session.merge(base)
        session.commit()


def counted(harness: Harness, text: str) -> dict[str, Any]:
    response = harness.client.post(URL, json={"text": text})
    assert response.status_code == 200, response.text
    return response.json()


def copy_fixture(name: str, folder: Path) -> None:
    shutil.copytree(FIXTURES / name, folder, dirs_exist_ok=True)


def without_module(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    found = tokens.find_spec
    monkeypatch.setattr(tokens, "find_spec", lambda name: None if name == missing else found(name))


def test_instruction_tokens_use_the_base_tokenizer_and_its_context_window(harness: Harness, tmp_path: Path) -> None:
    folder = tmp_path / "base"
    base_in(harness, folder)
    assert counted(harness, "hello world") == {"tokens": None, "reason": tokens.NO_TOKENIZER, "context_tokens": None}
    copy_fixture("word", folder)
    (folder / "config.json").write_text(json.dumps({"max_position_embeddings": 4096}))
    assert counted(harness, "hello world again") == {"tokens": 3, "reason": None, "context_tokens": 4096}
    assert counted(harness, "hello <|end|> world")["tokens"] == 3
    assert harness.client.post(URL, json={"text": "x" * 32001}).status_code == 422


def test_a_tokenizer_json_without_added_tokens_is_counted(harness: Harness, tmp_path: Path) -> None:
    folder = tmp_path / "base"
    base_in(harness, folder)
    copy_fixture("no_added_tokens", folder)
    assert counted(harness, "hello world again") == {"tokens": 3, "reason": None, "context_tokens": None}


def test_a_placeholder_tokenizer_answers_null_with_a_reason(harness: Harness, tmp_path: Path) -> None:
    folder = tmp_path / "base"
    base_in(harness, folder)
    (folder / "tokenizer.json").write_text("{}  ")
    (folder / "tokenizer_config.json").write_text("{}  ")
    found = counted(harness, "hello world")
    assert found["tokens"] is None
    assert found["reason"].startswith("The base model's tokenizer could not be read: ")


def test_a_sentencepiece_tokenizer_without_its_package_says_so(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "base"
    base_in(harness, folder)
    (folder / "tokenizer.model").write_bytes(b"\x0a\x00")
    (folder / "tokenizer_config.json").write_text(json.dumps({"tokenizer_class": "LlamaTokenizer"}))
    without_module(monkeypatch, "sentencepiece")
    assert counted(harness, "hello")["reason"] == "Counting needs the sentencepiece package on the coordinator"


def fake_llama_cpp() -> ModuleType:
    module = ModuleType("llama_cpp")
    module.__spec__ = ModuleSpec("llama_cpp", None)

    class Llama:
        def __init__(self, model_path: str, vocab_only: bool, verbose: bool) -> None:
            assert vocab_only and Path(model_path).name == "base-Q8_0.gguf"

        def tokenize(self, text: bytes, add_bos: bool, special: bool) -> list[int]:
            assert not add_bos
            return list(range(len(text.split())))

    module.__dict__["Llama"] = Llama
    return module


def test_a_gguf_base_counts_with_llama_cpp_or_says_what_it_needs(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "base"
    base_in(harness, folder, [{"path": "base-Q8_0.gguf", "size": 4}])
    (folder / "base-Q8_0.gguf").write_bytes(b"GGUF")
    without_module(monkeypatch, "llama_cpp")
    assert counted(harness, "one two")["reason"] == "Counting needs the llama-cpp-python package on the coordinator"
    monkeypatch.undo()
    tokens.loaded.cache_clear()
    monkeypatch.setitem(sys.modules, "llama_cpp", fake_llama_cpp())
    assert counted(harness, "one two three") == {"tokens": 3, "reason": None, "context_tokens": None}


def test_a_base_in_object_storage_answers_null_with_a_reason(harness: Harness, tmp_path: Path) -> None:
    base_in(harness, tmp_path / "base")
    with harness.sessions() as session:
        model = session.query(Model).filter_by(slug="support-triage").one()
        base = session.get(BaseModel, model.base_model)
        assert base is not None
        base.store = BUCKET
        session.commit()
    assert counted(harness, "hello") == {"tokens": None, "reason": tokens.IN_BUCKET, "context_tokens": None}
