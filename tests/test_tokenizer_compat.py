from dataclasses import replace
from pathlib import Path

import pytest

from minibrain.base_models import QWEN3_0_6B, tokenizer_folder
from minibrain.ml.runtime import load_tokenizer
from minibrain.models.rules import needed
from minibrain.models.templates import template_in_files
from minibrain.serve.sglang_backend import launch_command
from minibrain.serve.vllm_backend import launch_command as vllm_command
from tests.tiny_model import tiny_tokenizer

COMPAT_TEMPLATE = "{{ 'compat' }}"
REMOTE_CONFIG = (
    '{"tokenizer_class": "Qwen4Tokenizer", "auto_map": {"AutoTokenizer": ["tokenization_qwen4.Qwen4Tokenizer", null]}}'
)


@pytest.mark.parametrize(
    ("path", "kept"),
    [
        ("tokenizer-compat/tokenizer.json", True),
        ("tokenizer-compat/tokenizer_config.json", True),
        ("tokenizer-compat/chat_template.jinja", True),
        ("tokenizer-compat/tokenization_qwen4.py", False),
        ("tokenizer-compat/model.safetensors", False),
        ("tokenizer-compat/../model.safetensors", False),
        ("other/tokenizer.json", False),
        ("tokenization_qwen4.py", False),
    ],
)
def test_the_compatible_tokenizer_folder_is_kept_and_nothing_else_nested(path: str, kept: bool) -> None:
    assert needed(path) is kept


def model_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "qwen4"
    (folder / "tokenizer-compat").mkdir(parents=True)
    (folder / "config.json").write_text("{}")
    (folder / "tokenizer_config.json").write_text(REMOTE_CONFIG)
    tiny_tokenizer().save_pretrained(str(folder / "tokenizer-compat"))
    (folder / "tokenizer-compat" / "chat_template.jinja").write_text(COMPAT_TEMPLATE)
    return folder


def test_a_model_with_a_compatible_tokenizer_loads_it_without_remote_code(tmp_path: Path) -> None:
    folder = model_folder(tmp_path)
    spec = replace(QWEN3_0_6B, path=str(folder))
    assert tokenizer_folder(folder) == folder / "tokenizer-compat"
    assert load_tokenizer(spec).encode("hello")
    assert tokenizer_folder(tmp_path) == tmp_path


def test_the_compatible_chat_template_is_read_first(tmp_path: Path) -> None:
    folder = model_folder(tmp_path)

    def read(name: str) -> bytes | None:
        found = folder / name
        return found.read_bytes() if found.is_file() else None

    assert template_in_files(read) == COMPAT_TEMPLATE


def test_sglang_and_vllm_are_given_the_compatible_tokenizer(tmp_path: Path) -> None:
    folder = model_folder(tmp_path)
    spec = replace(QWEN3_0_6B, path=str(folder))
    compat = str(folder / "tokenizer-compat")
    assert launch_command(spec, 1)[-2:] == ["--tokenizer-path", compat]
    assert vllm_command(spec, tmp_path / "vllm.sock")[-2:] == ["--tokenizer", compat]
    plain = replace(spec, path=str(tmp_path))
    (tmp_path / "config.json").write_text("{}")
    assert "--tokenizer-path" not in launch_command(plain, 1)
    assert "--tokenizer" not in vllm_command(plain, tmp_path / "vllm.sock")
