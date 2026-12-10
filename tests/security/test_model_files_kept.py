import json
from pathlib import Path

import pytest

from minibrain.ml.context import FinalError
from minibrain.models.hubadd import HubAddError, describe
from minibrain.models.importer import validate
from minibrain.models.rules import needed
from minibrain.models.sources import StorageSource

CONFIG = {"architectures": ["Qwen3ForCausalLM"], "model_type": "qwen3"}
NEVER_KEPT = [
    "pytorch_model.bin",
    "model.pt",
    "optimizer.pth",
    "training_args.bin",
    "rng_state.pkl",
    "model.ckpt",
    "modeling_qwen.py",
    "tokenization_custom.py",
    "sub/model.safetensors",
    "../model.safetensors",
    "consolidated.safetensors",
]


@pytest.mark.parametrize("path", NEVER_KEPT)
def test_only_top_level_safetensors_and_named_files_are_ever_kept(path: str) -> None:
    assert not needed(path)


def sibling(path: str) -> dict[str, object]:
    return {"rfilename": path, "size": 100, "lfs": {"sha256": "0" * 64, "size": 100}}


def test_a_hub_repository_with_pickle_weights_only_is_refused() -> None:
    info = {"sha": "a" * 40, "siblings": [sibling("config.json"), sibling("pytorch_model.bin")]}
    with pytest.raises(HubAddError, match="only loads safetensors"):
        describe("org/tiny", info, CONFIG)


def test_a_hub_repository_lists_no_code_pickle_or_nested_files() -> None:
    names = ["config.json", "model.safetensors", "tokenizer.json", *[path for path in NEVER_KEPT if "." in path]]
    info = {"sha": "a" * 40, "siblings": [sibling(name) for name in names]}
    files = [item["path"] for item in describe("org/tiny", info, CONFIG)["variants"][0]["files"]]
    assert all("/" not in path and not path.endswith((".py", ".bin", ".pt", ".pth", ".pkl", ".ckpt")) for path in files)
    assert "model.safetensors" in files


def folder(tmp_path: Path, files: dict[str, bytes]) -> StorageSource:
    root = tmp_path / "incoming"
    root.mkdir()
    for name, data in files.items():
        (root / name).write_bytes(data)
    return StorageSource(str(root))


def test_an_import_with_pickle_weights_only_is_refused(tmp_path: Path) -> None:
    source = folder(
        tmp_path,
        {"config.json": json.dumps(CONFIG).encode(), "pytorch_model.bin": b"\x80\x04", "tokenizer.json": b"{}"},
    )
    with pytest.raises(FinalError, match="pickle weights can run code"):
        validate(source, source.files())


def test_an_import_never_follows_a_link_in_the_folder(tmp_path: Path) -> None:
    secret = tmp_path / "home" / "secrets" / "master.key"
    secret.parent.mkdir(parents=True)
    secret.write_text("MASTER-KEY-NOT-FOR-WORKERS")
    source = folder(tmp_path, {"config.json": json.dumps(CONFIG).encode(), "model.safetensors": b"w"})
    (Path(source.url) / "tokenizer.json").symlink_to(secret)
    (Path(source.url) / "extra.safetensors").symlink_to(secret)
    assert [item["path"] for item in source.files()] == ["config.json", "model.safetensors"]
