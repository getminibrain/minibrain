import io
import tomllib
import zipfile
from pathlib import Path

import pytest

from scripts import third_party_notices
from scripts.check_licences import python_pins
from scripts.third_party_notices import (
    GENERATED,
    NOTICES,
    Notice,
    RemoteFile,
    hand_written,
    licence_paths,
    render,
    wheel_texts,
)

ROOT = Path(__file__).resolve().parent.parent
MIT = "MIT License\n\nCopyright (c) 2024 Someone\n\nPermission is hereby granted"


def wheel(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def test_licence_files_come_from_the_dist_info_folder() -> None:
    names = [
        "tool/__init__.py",
        "tool/LICENSE",
        "tool-1.0.dist-info/METADATA",
        "tool-1.0.dist-info/LICENSE.txt",
        "tool-1.0.dist-info/NOTICE",
        "tool-1.0.dist-info/licenses/LICENSE",
        "tool-1.0.dist-info/licenses/third_party/zlib/COPYING",
        "tool-1.0.dist-info/RECORD",
    ]
    assert licence_paths(names) == [
        "tool-1.0.dist-info/LICENSE.txt",
        "tool-1.0.dist-info/NOTICE",
        "tool-1.0.dist-info/licenses/LICENSE",
        "tool-1.0.dist-info/licenses/third_party/zlib/COPYING",
    ]


def test_a_wheel_without_a_licence_file_falls_back_to_its_metadata_text() -> None:
    folded = MIT.replace("\n", "\n        ")
    files = {"tool-1.0.dist-info/METADATA": f"Metadata-Version: 2.1\nName: tool\nLicense: {folded}\n\nbody"}
    with zipfile.ZipFile(io.BytesIO(wheel(files))) as archive:
        [(name, text)] = wheel_texts(archive)
    assert name == "METADATA License" and "Copyright (c) 2024 Someone" in text
    with zipfile.ZipFile(io.BytesIO(wheel({"tool-1.0.dist-info/METADATA": "Name: tool\nLicense: MIT\n"}))) as archive:
        assert wheel_texts(archive) == []


def test_a_remote_wheel_is_read_with_range_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    data = wheel({"tool-1.0.dist-info/licenses/LICENSE": MIT + "\r\n", "tool/big.bin": "x" * 200_000})
    asked: list[str] = []

    def fetch(_url: str, byte_range: str | None = None) -> bytes:
        assert byte_range is not None
        asked.append(byte_range)
        start, end = (int(part) for part in byte_range.removeprefix("bytes=").split("-"))
        return data[start : end + 1]

    monkeypatch.setattr(third_party_notices, "fetch_bytes", fetch)
    remote = io.BufferedReader(RemoteFile("https://files.example/tool.whl", len(data)), buffer_size=4096)
    with zipfile.ZipFile(remote) as archive:
        assert wheel_texts(archive) == [("licenses/LICENSE", MIT)]
    fetched = sum(int(item.split("-")[1]) - int(item.split("=")[1].split("-")[0]) + 1 for item in asked)
    assert fetched < len(data) / 4


def test_texts_shared_by_packages_are_printed_once_after_the_tables() -> None:
    notices = [
        Notice("python", "zeta", "2.0", "Apache-2.0", (("LICENSE", "Apache text"),)),
        Notice("python", "alpha", "1.0", "Apache-2.0", (("LICENSE", "Apache text"), ("NOTICE", "Alpha notice ~~~"))),
    ]
    web = [Notice("web", "left-pad", "1.3.0", "WTFPL", ())]
    text = render("# Third-party notices\n\nHand-written.\n", notices, web)
    assert text.startswith("# Third-party notices\n\nHand-written.\n\n## Python packages\n")
    assert "| alpha | 1.0 | Apache-2.0 |\n| zeta | 2.0 | Apache-2.0 |" in text
    assert "## Web packages\n\n| Package | Version | Licence |\n|---|---|---|\n| left-pad | 1.3.0 | WTFPL |" in text
    assert text.count("Apache text") == 1
    assert "### alpha 1.0 (LICENSE), zeta 2.0 (LICENSE)\n\n~~~text\nApache text\n~~~" in text
    assert "~~~~text\nAlpha notice ~~~\n~~~~" in text
    assert "- left-pad 1.3.0 (no licence file)" in text
    assert hand_written(text) == "# Third-party notices\n\nHand-written.\n"


def table_names(text: str, heading: str) -> set[tuple[str, str]]:
    section = text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]
    rows = [
        line.split(" | ") for line in section.splitlines() if line.startswith("| ") and not line.startswith("| Package")
    ]
    return {(row[0].removeprefix("| ").lower(), row[1]) for row in rows}


def test_the_notices_list_every_locked_python_package() -> None:
    text = NOTICES.read_text()
    assert set(python_pins()) == table_names(text, GENERATED)
    assert "## Web packages" in text and "## Licence texts" in text
    assert all(name in text for name in ("DuckDB extensions", "IFEval", "GSM8K", "MMLU"))


def test_the_wheel_and_the_image_carry_the_notices_beside_the_changelog() -> None:
    included = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert included["force-include"]["THIRD_PARTY_NOTICES.md"] == "minibrain/THIRD_PARTY_NOTICES.md"
    assert included["force-include"]["CHANGELOG.md"] == "minibrain/CHANGELOG.md"
    assert "COPY CHANGELOG.md LICENSE THIRD_PARTY_NOTICES.md " in (ROOT / "Dockerfile").read_text()
