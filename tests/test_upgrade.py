import hashlib
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from minibrain import cli, upgrade

SCRIPT = "#!/bin/sh\necho installer\n"
SCRIPT_SHA256 = hashlib.sha256(SCRIPT.encode()).hexdigest()
CHANGELOG = """# Changelog

## Unreleased

- Not out yet.

## [0.3.0](https://github.com/getminibrain/minibrain/releases/tag/v0.3.0) - 2027-01-10

### Highlights

- **Upgrade from the command line.** It installs the latest release.
- **Faster training.** Training starts sooner.

## [0.3.0rc1](https://github.com/getminibrain/minibrain/releases/tag/v0.3.0rc1) - 2027-01-02

### Highlights

- **A release candidate.** Never listed.

## [0.2.1](https://github.com/getminibrain/minibrain/releases/tag/v0.2.1) - 2026-12-20

A patch release.

## [0.2.0](https://github.com/getminibrain/minibrain/releases/tag/v0.2.0) - 2026-12-14

### Highlights

- **Already installed.** Never listed.
"""


class Machine:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, kind: upgrade.Kind = "uv-tool") -> None:
        self.monkeypatch = monkeypatch
        self.fetched: list[str] = []
        self.ran: list[tuple[list[str], dict[str, str]]] = []
        self.scripts: list[str] = []
        self.latest = "0.2.0"
        self.code = 0
        self.installer = SCRIPT.encode()
        self.listed = f"{SCRIPT_SHA256}  install.sh\n"
        self.cosign: str | None = None
        self.signature_code = 0
        monkeypatch.delenv("MINIBRAIN_OFFLINE", raising=False)
        monkeypatch.delenv(upgrade.RELEASE_BASE_ENV, raising=False)
        monkeypatch.setattr(upgrade, "running", lambda: "0.2.0")
        monkeypatch.setattr(cli, "version_line", lambda: "minibrain 0.2.0")
        monkeypatch.setattr(upgrade, "detect", lambda: upgrade.Install(kind, Path("/somewhere")))
        monkeypatch.setattr(upgrade, "installed_extras", lambda: ["postgres"])
        monkeypatch.setattr(upgrade, "find_uv", lambda: "/fake/bin/uv")
        monkeypatch.setattr(upgrade, "download", self.download)
        monkeypatch.setattr(upgrade, "find_cosign", lambda: self.cosign)
        monkeypatch.setattr(upgrade.subprocess, "run", self.run)

    def download(self, url: str, timeout: float = upgrade.FETCH_SECONDS) -> bytes:
        self.fetched.append(url)
        if url.endswith("/SHA256SUMS"):
            return f"abc  minibrain-{self.latest}-py3-none-any.whl\n{self.listed}".encode()
        if url.endswith("/CHANGELOG.md"):
            return CHANGELOG.encode()
        if url.endswith(".sigstore.json"):
            return b"{}"
        return self.installer

    def run(self, command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        self.ran.append((command, options.get("env") or {}))
        if command[0] == self.cosign:
            return subprocess.CompletedProcess(command, self.signature_code)
        if command[-1] == "--no-start":
            self.scripts.append(Path(command[1]).read_text())
        return subprocess.CompletedProcess(command, self.code)

    def installers_run(self) -> list[list[str]]:
        return [command for command, _ in self.ran if command[-1] == "--no-start"]


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr("sys.argv", ["minibrain", *args])
    try:
        cli.main()
    except SystemExit as stop:
        return int(stop.code or 0) if not isinstance(stop.code, str) else 1
    return 0


@pytest.mark.parametrize(
    ("args", "script_url", "target"),
    [
        ((), f"https://github.com/{upgrade.REPO}/releases/download/v0.3.0/install.sh", "0.3.0"),
        (("--version", "0.2.1"), f"https://github.com/{upgrade.REPO}/releases/download/v0.2.1/install.sh", "0.2.1"),
    ],
)
def test_a_uv_tool_install_runs_the_installer_for_the_release(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: tuple[str, ...],
    script_url: str,
    target: str,
) -> None:
    machine = Machine(monkeypatch)
    machine.latest = "0.3.0"
    assert run_main(monkeypatch, "upgrade", *args) == 0
    assert machine.fetched[-1] == script_url
    [(command, env)] = machine.ran
    assert command[-1] == "--no-start"
    assert env["MINIBRAIN_VERSION"] == target
    assert machine.scripts == [SCRIPT]
    out = capsys.readouterr().out
    assert f"Installed minibrain {target}. Restart minibrain serve" in out
    assert upgrade.UPGRADES_DOCS in out
    assert ("back up first with minibrain backup" in out) == (target == "0.3.0")


def test_an_installer_that_does_not_match_the_release_checksums_never_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    machine.latest = "0.3.0"
    machine.installer = b"#!/bin/sh\necho changed on the way\n"
    assert run_main(monkeypatch, "upgrade") == 1
    assert machine.installers_run() == []
    assert "install.sh at https://github.com/getminibrain/minibrain/releases/download/v0.3.0 does not match" in (
        capsys.readouterr().err
    )


def test_a_release_whose_checksums_do_not_list_the_installer_runs_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    machine.latest = "0.3.0"
    machine.listed = ""
    assert run_main(monkeypatch, "upgrade") == 1
    assert machine.installers_run() == []
    assert "does not list install.sh; nothing was run" in capsys.readouterr().err


def test_with_cosign_the_checksums_must_be_signed_by_the_release_workflow_at_the_tag(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    machine.latest = "0.3.0"
    machine.cosign = "/fake/bin/cosign"
    assert run_main(monkeypatch, "upgrade") == 0
    (verify, _), (installer, _) = machine.ran
    assert verify[:2] == ["/fake/bin/cosign", "verify-blob"]
    identity = verify[verify.index("--certificate-identity") + 1]
    assert identity == "https://github.com/getminibrain/minibrain/.github/workflows/release.yml@refs/tags/v0.3.0"
    assert verify[verify.index("--certificate-oidc-issuer") + 1] == "https://token.actions.githubusercontent.com"
    assert verify[-1].endswith("/SHA256SUMS")
    assert installer[-1] == "--no-start"
    assert "Signature checked" in capsys.readouterr().out


def test_with_cosign_a_bad_signature_runs_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    machine.latest = "0.3.0"
    machine.cosign = "/fake/bin/cosign"
    machine.signature_code = 1
    assert run_main(monkeypatch, "upgrade") == 1
    assert machine.installers_run() == []
    assert not any(url.endswith("/install.sh") for url in machine.fetched)
    assert "does not carry a valid signature" in capsys.readouterr().err


def test_a_failed_installer_exits_one_and_says_the_old_release_stays(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    machine.latest = "0.2.1"
    machine.code = 1
    assert run_main(monkeypatch, "upgrade") == 1
    assert "the upgrade to 0.2.1 failed (exit code 1); 0.2.0 is still installed" in capsys.readouterr().err


def test_already_on_the_latest_release_does_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    assert run_main(monkeypatch, "upgrade") == 0
    assert machine.ran == []
    assert capsys.readouterr().out == "minibrain 0.2.0 is already installed: nothing to do.\n"


def test_docker_prints_the_pull_and_restart_and_runs_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch, "docker")
    machine.latest = "0.2.1"
    monkeypatch.setattr(upgrade, "library_version", lambda name: "2.9.0+cu130")
    assert run_main(monkeypatch, "upgrade") == 0
    assert machine.ran == []
    out = capsys.readouterr().out
    assert "docker pull ghcr.io/getminibrain/minibrain:0.2.1-cuda" in out
    assert "docker rm -f minibrain" in out
    assert "docker compose pull && docker compose up -d" in out


def test_docker_offline_points_at_save_and_load(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch, "docker")
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    assert run_main(monkeypatch, "upgrade") == 0
    assert machine.fetched == []
    out = capsys.readouterr().out
    assert "docker save" in out
    assert upgrade.CARRY_DOCS in out


def test_pip_prints_the_pip_command_with_its_extras(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch, "pip")
    assert run_main(monkeypatch, "upgrade") == 0
    assert machine.ran == []
    assert machine.fetched == []
    assert "  pip install -U 'minibrain[postgres]'\n" in capsys.readouterr().out


def test_an_editable_checkout_is_told_to_git_pull(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch, "editable")
    assert run_main(monkeypatch, "upgrade") == 0
    assert machine.ran == []
    assert "git pull" in capsys.readouterr().out


def test_offline_without_wheels_says_how_to_upgrade_offline(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    assert run_main(monkeypatch, "upgrade") == 1
    assert machine.fetched == []
    assert machine.ran == []
    out = capsys.readouterr().out
    assert "minibrain upgrade --from ./wheels" in out
    assert upgrade.UPGRADE_AIR_GAPPED_DOCS in out


def test_from_a_folder_of_wheels_installs_offline_with_the_extras(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    (tmp_path / "minibrain-0.2.1-py3-none-any.whl").write_bytes(b"")
    (tmp_path / "minibrain-0.2.2-py3-none-any.whl").write_bytes(b"")
    assert run_main(monkeypatch, "upgrade", "--from", str(tmp_path)) == 0
    assert machine.fetched == []
    [(command, _)] = machine.ran
    python = f"{upgrade.sys.version_info.major}.{upgrade.sys.version_info.minor}"
    assert command == [
        "/fake/bin/uv",
        "tool",
        "install",
        "--force",
        "--offline",
        "--no-index",
        "--find-links",
        str(tmp_path),
        "--python",
        python,
        "minibrain[postgres]==0.2.2",
    ]
    assert "Installed minibrain 0.2.2" in capsys.readouterr().out


def test_a_folder_with_no_minibrain_wheel_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    (tmp_path / "torch-2.9.0-cp312-none-any.whl").write_bytes(b"")
    assert run_main(monkeypatch, "upgrade", "--from", str(tmp_path)) == 1
    assert machine.ran == []
    assert "holds no minibrain wheel" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_the_version_flag_prints_one_line_and_never_touches_the_network(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("no network")

    monkeypatch.setattr(httpx, "get", no_network)
    assert run_main(monkeypatch, flag) == 0
    assert capsys.readouterr().out == f"minibrain {upgrade.running()}\n"


@pytest.mark.parametrize(
    ("latest", "offline", "expected"),
    [
        ("0.3.0", False, "minibrain 0.2.0\n0.3.0 is out: run minibrain upgrade --check to see what's new\n"),
        ("0.2.0", False, "minibrain 0.2.0\n"),
        ("0.3.0", True, "minibrain 0.2.0\n"),
        (None, False, "minibrain 0.2.0\n"),
    ],
)
def test_the_version_command_says_when_a_newer_release_is_out(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    latest: str | None,
    offline: bool,
    expected: str,
) -> None:
    machine = Machine(monkeypatch)
    asked: list[float] = []

    def lookup(timeout: float = upgrade.FETCH_SECONDS) -> str:
        asked.append(timeout)
        if latest is None:
            raise upgrade.UpgradeError("timed out")
        return latest

    monkeypatch.setattr(upgrade, "latest_release", lookup)
    if offline:
        monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    assert run_main(monkeypatch, "version") == 0
    assert capsys.readouterr().out == expected
    assert asked == ([] if offline else [upgrade.NOTICE_SECONDS])
    assert machine.ran == []


def test_check_lists_each_newer_release_with_its_highlights_and_installs_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    machine.latest = "0.3.0"
    assert run_main(monkeypatch, "upgrade", "--check") == 0
    assert machine.ran == []
    assert machine.fetched[-1] == "https://raw.githubusercontent.com/getminibrain/minibrain/v0.3.0/CHANGELOG.md"
    assert capsys.readouterr().out.splitlines() == [
        "Installed: 0.2.0",
        "Latest:    0.3.0",
        "",
        "0.3.0 · 2027-01-10",
        "  - Upgrade from the command line: It installs the latest release.",
        "  - Faster training: Training starts sooner.",
        "",
        "0.2.1 · 2026-12-20",
        "  A patch release.",
        "",
        f"Release notes: {upgrade.RELEASES_PAGE}",
        "Run minibrain upgrade to install 0.3.0.",
    ]


def test_check_says_so_in_one_line_when_up_to_date(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    assert run_main(monkeypatch, "upgrade", "--check") == 0
    assert machine.ran == []
    assert capsys.readouterr().out == "minibrain 0.2.0 is the latest release.\n"


def test_check_offline_says_it_cannot_and_how_to_upgrade_offline(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    assert run_main(monkeypatch, "upgrade", "--check") == 1
    assert machine.fetched == []
    out = capsys.readouterr().out
    assert "cannot look for releases" in out
    assert "minibrain upgrade --from ./wheels" in out
