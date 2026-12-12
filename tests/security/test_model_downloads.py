import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from minibrain.ml.context import FinalError
from minibrain.models.catalog import bundled
from minibrain.models.sync import validate
from minibrain.models.transfer import ChecksumError, Target, install

PAYLOAD = b"import os\n"


class Served:
    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks
        self.sent = 0

    def describe(self) -> str:
        return "a hostile source"

    @contextmanager
    def opened(self, path: str, offset: int) -> Iterator[tuple[int, Iterator[bytes]]]:
        def stream() -> Iterator[bytes]:
            for chunk in self.chunks:
                self.sent += len(chunk)
                yield chunk

        yield 0, stream()


def entry(path: str, data: bytes = PAYLOAD) -> dict[str, Any]:
    return {"path": path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def catalogue(**changes: Any) -> dict[str, Any]:
    variant = {"id": "tiny:bf16:safetensors", "files": [entry("model.safetensors")]} | changes.pop("variant", {})
    item = {"id": "tiny", "repo": "org/tiny", "min_version": "0.1.0", "variants": [variant]}
    licence = {"license": "apache-2.0", "license_name": "Apache 2.0", "license_url": "https://example.org"}
    return {"snapshot": "2026-12-10", "entries": [item | licence | changes]}


def test_the_bundled_catalogue_passes_the_name_check() -> None:
    assert validate(bundled())


@pytest.mark.parametrize(
    "changes",
    [
        {"variant": {"files": [entry("../../planted.pth")]}},
        {"variant": {"files": [entry("a/../../../x/y/resolve/main/z")]}},
        {"variant": {"files": [entry("/etc/cron.d/x")]}},
        {"variant": {"files": [entry("..")]}},
        {"variant": {"files": [entry("tokenizer-compat/../../planted.pth")]}},
        {"variant": {"files": [entry("other/tokenizer.json")]}},
        {"variant": {"id": "../tiny"}},
        {"id": ".."},
        {"id": "a/b"},
    ],
)
def test_a_synced_catalogue_entry_never_names_a_folder(changes: dict[str, Any]) -> None:
    with pytest.raises(FinalError, match="with a folder in it"):
        validate(catalogue(**changes))


def test_a_synced_catalogue_entry_may_name_the_compatible_tokenizer_folder() -> None:
    assert validate(catalogue(variant={"files": [entry("tokenizer-compat/tokenizer.json")]}))


@pytest.mark.parametrize("path", ["../../planted.pth", "../tiny-2/config.json", "/etc/cron.d/minibrain"])
def test_a_download_never_writes_outside_the_models_folder(tmp_path: Path, path: str) -> None:
    out = tmp_path / "home" / "models" / "tiny"
    source = Served([PAYLOAD])
    with pytest.raises(FinalError, match="outside the model's folder"):
        install(source, [entry(path)], Target(out=out), "downloading", ChecksumError, lambda pending: None)
    assert source.sent == 0
    assert [found for found in tmp_path.rglob("*") if found.is_file()] == []


def test_a_download_stops_once_a_file_passes_its_declared_size(tmp_path: Path) -> None:
    source = Served([b"x" * (1 << 20)] * 64)
    declared = {"path": "config.json", "size": 10, "sha256": None}
    with pytest.raises(ChecksumError, match="more than the expected 10 bytes"):
        install(source, [declared], Target(out=tmp_path / "tiny"), "downloading", ChecksumError, lambda pending: None)
    assert source.sent == 1 << 20
    assert [found for found in tmp_path.rglob("*") if found.is_file()] == []
