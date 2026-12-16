import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from scripts.check_package import main, problems_of

WHEEL = [
    "minibrain/__init__.py",
    "minibrain/app.py",
    "minibrain/CHANGELOG.md",
    "minibrain/THIRD_PARTY_NOTICES.md",
    "minibrain/build.json",
    "minibrain/presets/classify.yaml",
    "minibrain/tasks/general_mix/general-chat-1.jsonl",
    "minibrain/demo_data/demo_shop.sqlite",
    "minibrain/demo_data/demo_banking77.csv",
    "minibrain/demo_data/demo_hr_policies/annual-leave.md",
    "minibrain/web/index.html",
    "minibrain/web/assets/index-Cbg-Kza2.css",
    "minibrain/web/assets/app-AbC_12.js",
    "minibrain-0.3.0.dist-info/METADATA",
    "minibrain-0.3.0.dist-info/RECORD",
]
SDIST = [
    "pyproject.toml",
    "uv.lock",
    "minibrain/app.py",
    "tests/test_app.py",
    "deploy/compose/.env.example",
    "demo_data/demo_shop.sqlite",
    "web/src/main.tsx",
]


def wheel(folder: Path, names: list[str]) -> Path:
    path = folder / "minibrain-0.3.0-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        for name in names:
            archive.writestr(name, b"x")
    return path


def sdist(folder: Path, names: list[str], link: str | None = None) -> Path:
    path = folder / "minibrain-0.3.0.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        for name in names:
            member = tarfile.TarInfo(f"minibrain-0.3.0/{name}")
            member.size = 1
            archive.addfile(member, io.BytesIO(b"x"))
        if link:
            member = tarfile.TarInfo(f"minibrain-0.3.0/{link}")
            member.type = tarfile.SYMTYPE
            member.linkname = "/etc/passwd"
            archive.addfile(member)
    return path


def test_the_files_a_release_ships_pass(tmp_path: Path) -> None:
    assert problems_of(wheel(tmp_path, WHEEL)) == []
    assert problems_of(sdist(tmp_path, SDIST)) == []
    assert main([str(tmp_path / "minibrain-0.3.0-py3-none-any.whl"), str(tmp_path / "minibrain-0.3.0.tar.gz")]) == 0


@pytest.mark.parametrize(
    "extra",
    [
        "minibrain/.env",
        "minibrain/.minibrain/secrets/master.key",
        "minibrain/demo_data/customers.sqlite",
        "minibrain/minibrain.db",
        "minibrain/certs/server.pem",
        "minibrain/minibrain-backup-20261216.tar.zst",
        "minibrain/__pycache__/app.cpython-312.pyc",
        "minibrain/notes.txt",
        "minibrain/web/assets/payload.html",
        "secrets.json",
    ],
)
def test_a_wheel_with_an_unexpected_file_fails(tmp_path: Path, extra: str) -> None:
    [problem] = problems_of(wheel(tmp_path, [*WHEEL, extra]))
    assert problem.startswith(extra)
    assert main([str(tmp_path / "minibrain-0.3.0-py3-none-any.whl")]) == 1


@pytest.mark.parametrize(
    "extra",
    [
        ".env",
        "deploy/compose/.env.production",
        ".minibrain/minibrain.db",
        "web/.e2e/home/minibrain.db",
        ".gates/logs/gate.log",
        ".claude/settings.local.json",
        "tests/fixtures/id_rsa",
        "web/node_modules/vite/index.js",
        "private/plan.md",
        "notes.md",
        "minibrain-backup-20261216.tar",
    ],
)
def test_an_sdist_with_an_unexpected_file_fails(tmp_path: Path, extra: str) -> None:
    [problem] = problems_of(sdist(tmp_path, [*SDIST, extra]))
    assert problem.startswith(extra)


def test_an_sdist_with_a_link_fails(tmp_path: Path) -> None:
    [problem] = problems_of(sdist(tmp_path, SDIST, link="tests/fixtures/passwd"))
    assert "links must never ship" in problem
