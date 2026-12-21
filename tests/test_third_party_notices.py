import io
import json
import re
import shutil
import tarfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, cast

import pytest

import hatch_build
from scripts import third_party_notices
from scripts.check_licences import PYPI
from scripts.third_party_notices import HEAD, Notice, RemoteFile, generate, licence_paths, render, wheel_texts

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "third_party_notices"
EXPECTED = FIXTURE / "expected.md"
MIT = "MIT License\n\nCopyright (c) 2024 Someone\n\nPermission is hereby granted"
BSD = "BSD 3-Clause License\n\nCopyright (c) 2013-2024, Kim Davies and contributors."
KERNEL_URL = "https://files.example/causal_conv1d-1.7.0.tar.gz"


def wheel(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def sdist(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, text in files.items():
            data = text.encode()
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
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
    assert "CUDA image" not in text
    assert text.count("Apache text") == 1
    assert "### alpha 1.0 (LICENSE), zeta 2.0 (LICENSE)\n\n~~~text\nApache text\n~~~" in text
    assert "~~~~text\nAlpha notice ~~~\n~~~~" in text
    assert "- left-pad 1.3.0 (no licence file)" in text


def padded_wheel(files: dict[str, str], size: int) -> bytes:
    data = wheel(files)
    return b"\0" * (size - len(data)) + data


def fixture_project(tmp_path: Path) -> tuple[Path, dict[str, bytes]]:
    root = tmp_path / "project"
    shutil.copytree(FIXTURE, root)
    lock = tomllib.loads((root / "uv.lock").read_text())["package"]
    locked = {item["name"]: item["wheels"][0] for item in lock if "wheels" in item}
    files = {
        locked["six"]["url"]: padded_wheel({"six.py": "", "six-1.17.0.dist-info/LICENSE": MIT}, locked["six"]["size"]),
        locked["idna"]["url"]: padded_wheel({"idna-3.10.dist-info/LICENSE.md": BSD + "\n"}, locked["idna"]["size"]),
        KERNEL_URL: sdist({"causal_conv1d-1.7.0/setup.py": "", "causal_conv1d-1.7.0/AUTHORS": "Tri Dao"}),
    }
    return root, files


def web_listing(tmp_path: Path) -> dict[str, list[dict[str, Any]]]:
    left_pad, once = tmp_path / "node_modules" / "left-pad", tmp_path / "node_modules" / "once"
    left_pad.mkdir(parents=True)
    once.mkdir(parents=True)
    (left_pad / "LICENSE").write_text(MIT)
    (once / "README.md").write_text("Run a function exactly one time")
    return {
        "MIT": [{"name": "left-pad", "versions": ["1.3.0"], "paths": [str(left_pad)]}],
        "ISC": [{"name": "once", "versions": ["1.4.0"], "paths": [str(once)]}],
    }


def test_the_notices_come_from_the_lockfiles_without_the_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, files = fixture_project(tmp_path)
    pypi = {
        PYPI.format(name="six", version="1.17.0"): {"info": {"license_expression": "MIT"}},
        PYPI.format(name="idna", version="3.10"): {"info": {"license_expression": "BSD-3-Clause"}},
        PYPI.format(name="causal-conv1d", version="1.7.0"): {
            "info": {"license": "BSD"},
            "urls": [{"packagetype": "sdist", "url": KERNEL_URL, "size": len(files[KERNEL_URL])}],
        },
    }

    def fetch(url: str, byte_range: str | None = None) -> bytes:
        start, end = (int(part) for part in (byte_range or "").removeprefix("bytes=").split("-"))
        return files[url][start : end + 1]

    def urlopen(url: str, timeout: float = 0) -> io.BytesIO:
        assert url == KERNEL_URL, f"the generator reached the network for {url}"
        return io.BytesIO(files[url])

    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setattr(third_party_notices, "fetch_bytes", fetch)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    text = generate(root, pypi.__getitem__, lambda: web_listing(tmp_path))

    head = HEAD.read_text().rstrip("\n") + "\n"
    assert text.startswith(head)
    assert text.removeprefix(head) == EXPECTED.read_text()


def build_hook(root: Path, target: str) -> hatch_build.CustomBuildHook:
    return hatch_build.CustomBuildHook(str(root), {}, cast(Any, None), cast(Any, None), str(root / "dist"), target)


def built_ui(root: Path, modules: bool) -> None:
    (root / "web" / "dist").mkdir(parents=True, exist_ok=True)
    (root / "web" / "dist" / "index.html").write_text("<html></html>")
    if modules:
        (root / "web" / "node_modules").mkdir(exist_ok=True)


def test_a_build_without_the_notices_fails_and_names_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built_ui(tmp_path, modules=False)
    monkeypatch.setattr(hatch_build.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match=r"uv run --no-project python -m scripts\.third_party_notices"):
        build_hook(tmp_path, "wheel").initialize("standard", {"force_include": {}})


def test_a_build_from_a_checkout_writes_the_notices_once_the_web_dependencies_are_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    generator = tmp_path / "scripts" / "third_party_notices.py"
    generator.parent.mkdir()
    generator.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        "if not Path('web/node_modules').is_dir():\n"
        "    sys.exit('web/node_modules is missing')\n"
        "Path('THIRD_PARTY_NOTICES.md').write_text('# Third-party notices\\n')\n"
    )
    monkeypatch.setattr(hatch_build.CustomBuildHook, "build_web", lambda _hook, web: built_ui(web.parent, True))
    hook = build_hook(tmp_path, "wheel")
    build_data: dict[str, Any] = {"force_include": {}}
    hook.initialize("standard", build_data)
    hook.finalize("standard", build_data, str(tmp_path / "dist" / "minibrain.whl"))
    notices = tmp_path / "THIRD_PARTY_NOTICES.md"
    assert notices.read_text() == "# Third-party notices\n"
    assert build_data["force_include"][str(notices)] == "minibrain/THIRD_PARTY_NOTICES.md"


@pytest.mark.parametrize(
    ("target", "packaged"), [("wheel", "minibrain/THIRD_PARTY_NOTICES.md"), ("sdist", "THIRD_PARTY_NOTICES.md")]
)
def test_the_wheel_and_the_sdist_carry_the_notices(tmp_path: Path, target: str, packaged: str) -> None:
    (tmp_path / "PKG-INFO").write_text("Name: minibrain\n")
    (tmp_path / "web" / "dist").mkdir(parents=True)
    (tmp_path / "web" / "dist" / "index.html").write_text("<html></html>")
    (tmp_path / "THIRD_PARTY_NOTICES.md").write_text("# Third-party notices\n")
    build_data: dict[str, Any] = {"force_include": {}}
    build_hook(tmp_path, target).initialize("standard", build_data)
    assert build_data["force_include"][str(tmp_path / "THIRD_PARTY_NOTICES.md")] == packaged


def test_an_image_built_from_a_checkout_without_the_notices_writes_them_first() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    stage = dockerfile.split("AS notices", 1)[1].split("\nFROM ", 1)[0]
    sources = [
        name for line in re.findall(r"^COPY (?!--from)(.+) \S+$", stage, flags=re.MULTILINE) for name in line.split()
    ]
    allowed = {line[1:] for line in (ROOT / ".dockerignore").read_text().splitlines() if line.startswith("!")}
    for name in sources:
        assert name == "THIRD_PARTY_NOTICES.m[d]" or (ROOT / name).is_file(), name
        assert name.replace("[d]", "d") in allowed or name.startswith("deploy/image/"), name
    assert {"scripts/third_party_notices.py", "scripts/check_licences.py", "uv.lock"} <= set(sources)
    assert "if [ ! -f THIRD_PARTY_NOTICES.md ]" in stage and "python -m scripts.third_party_notices" in stage
    wheel = dockerfile.split("AS wheel-build", 1)[1].split("\nFROM ", 1)[0]
    assert "COPY --from=notices /src/THIRD_PARTY_NOTICES.md ./" in wheel
    assert "uv build --wheel" in wheel
    assert "/THIRD_PARTY_NOTICES.md" in (ROOT / ".gitignore").read_text().splitlines()


def test_the_build_info_folder_is_removed_once_the_wheel_is_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIBRAIN_BUILD_COMMIT", "abc123")
    hook = build_hook(tmp_path, "wheel")
    written = Path(hook.build_info(tmp_path))
    assert json.loads(written.read_text())["commit"] == "abc123"
    hook.finalize("standard", {}, str(tmp_path / "dist" / "minibrain.whl"))
    assert not written.parent.exists()
