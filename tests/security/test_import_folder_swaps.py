import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from minibrain.ml.context import FinalError, load_spec
from minibrain.models import importer
from minibrain.models.files import Progress

SECRET = "MASTER-KEY-NOT-FOR-WORKERS"
CONFIG = {"architectures": ["Qwen3ForCausalLM"]}


def prepared(tmp_path: Path) -> tuple[Path, Path, Path]:
    secret = tmp_path / "home" / "secrets" / "master.key"
    secret.parent.mkdir(parents=True)
    secret.write_text(SECRET)
    folder = tmp_path / "incoming" / "model"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text(json.dumps(CONFIG))
    (folder / "model.safetensors").write_bytes(b"weights")
    (folder / "tokenizer.json").write_text("{}")
    out = tmp_path / "home" / "models" / "imported"
    spec = tmp_path / "spec.json"
    body = {"source_type": "folder", "location": str(folder), "out": str(out), "result": str(tmp_path / "r.json")}
    spec.write_text(json.dumps(body))
    return spec, folder, secret


def swapping(folder: Path, secret: Path, name: str, back: bool) -> Any:
    real = importer.write_stream

    def write(chunks: Iterator[bytes], target: Path, progress: Progress, path: str) -> str:
        if path == name:
            original = folder / name
            kept = folder / f".{name}.kept"
            os.replace(original, kept)
            original.symlink_to(secret)
            try:
                return real(chunks, target, progress, path)
            finally:
                if back:
                    original.unlink()
                    os.replace(kept, original)
        return real(chunks, target, progress, path)

    return write


@pytest.mark.parametrize("back", [False, True])
def test_a_file_swapped_for_a_link_while_it_is_imported_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, back: bool
) -> None:
    spec, folder, secret = prepared(tmp_path)
    monkeypatch.setattr(importer, "write_stream", swapping(folder, secret, "tokenizer.json", back))
    with pytest.raises(FinalError, match="the folder changed while it was read"):
        importer.main(load_spec(spec))
    copied = [path.read_bytes() for path in (tmp_path / "home" / "models").rglob("*") if path.is_file()]
    assert all(SECRET.encode() not in data for data in copied)


def test_an_untouched_folder_imports(tmp_path: Path) -> None:
    spec, _, _ = prepared(tmp_path)
    importer.main(load_spec(spec))
    assert (tmp_path / "home" / "models" / "imported" / "tokenizer.json").read_text() == "{}"
