import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "install.sh"
SHELL = shutil.which("sh") or "/bin/sh"
VERSION = "9.8.7"
WHEEL = f"minibrain-{VERSION}-py3-none-any.whl"

FAKE_UV = """#!/bin/sh
case "$1 $2" in
    "tool dir") printf '%s\\n' "$FAKE_BIN" ;;
    "tool list")
        if [ -n "${FAKE_EXTRAS:-}" ]; then
            printf 'minibrain v0.2.0 [extras: %s]\\n- minibrain\\n' "$FAKE_EXTRAS"
        fi
        ;;
    "tool install")
        mkdir -p "$FAKE_BIN"
        for spec in "$@"; do :; done
        printf '%s\\n' "$spec" >"$FAKE_BIN/installed-from"
        cat >"$FAKE_BIN/minibrain" <<'EOF'
#!/bin/sh
printf '%s\\n' "$PWD" >"$FAKE_BIN/started-in"
printf '%s\\n' "$*" >"$FAKE_BIN/started-with"
EOF
        chmod +x "$FAKE_BIN/minibrain"
        ;;
    "tool update-shell") exit 0 ;;
esac
"""


def release(folder: Path) -> str:
    folder.mkdir()
    wheel = folder / WHEEL
    wheel.write_bytes(b"not a real wheel")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    (folder / "SHA256SUMS").write_text(f"{digest}  {WHEEL}\n")
    return folder.as_uri()


def install(
    tmp_path: Path,
    *args: str,
    bin_on_path: bool = False,
    extra_env: dict[str, str] | None = None,
    fakes: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    tools = tmp_path / "tools"
    tools.mkdir()
    for name, script in {"uv": FAKE_UV, **(fakes or {})}.items():
        tool = tools / name
        tool.write_text(script)
        tool.chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    bin_dir = home / ".local" / "bin"
    path = f"{tools}:/usr/bin:/bin"
    if bin_on_path:
        path = f"{bin_dir}:{path}"
    env = {
        "PATH": path,
        "HOME": str(home),
        "FAKE_BIN": str(bin_dir),
        "MINIBRAIN_RELEASE_BASE": release(tmp_path / "release"),
        "MINIBRAIN_TELEMETRY": "0",
        **(extra_env or {}),
    }
    run = subprocess.run(
        [SHELL, str(INSTALLER), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        start_new_session=True,
        check=False,
    )
    return run, bin_dir


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_without_a_terminal_it_prints_one_command_that_works_and_the_next_steps(tmp_path: Path) -> None:
    run, bin_dir = install(tmp_path)
    assert run.returncode == 0, run.stderr
    lines = run.stdout.splitlines()
    headline = next(line for line in lines if line.startswith(f"minibrain {VERSION} installed in "))
    assert " s · " in headline
    assert "  Start:    ~/.local/bin/minibrain serve  (new terminals: minibrain serve)" in lines
    assert "  Guide:    https://getminibrain.com/docs/get-started/quickstart" in lines
    assert "$HOME" not in run.stdout
    assert "\033[" not in run.stdout
    assert "Start minibrain now?" not in run.stdout
    assert not (bin_dir / "started-with").exists()


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_a_command_already_on_path_is_printed_bare(tmp_path: Path) -> None:
    run, _ = install(tmp_path, bin_on_path=True)
    assert run.returncode == 0, run.stderr
    assert "  Start:    minibrain serve  " in run.stdout.splitlines()


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_start_runs_serve_from_the_home_folder_and_skips_the_steps(tmp_path: Path) -> None:
    run, bin_dir = install(tmp_path, "--start")
    assert run.returncode == 0, run.stderr
    assert "Starting minibrain. Its setup link opens in your browser" in run.stdout
    assert "Start:" not in run.stdout
    assert (bin_dir / "started-with").read_text().strip() == "serve"
    assert Path((bin_dir / "started-in").read_text().strip()).resolve() == (tmp_path / "home").resolve()


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_no_start_never_starts_it(tmp_path: Path) -> None:
    run, bin_dir = install(tmp_path, "--no-start")
    assert run.returncode == 0, run.stderr
    assert "  Start:    " in run.stdout
    assert not (bin_dir / "started-with").exists()


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
@pytest.mark.parametrize("args", [("--no-start",), ("--start",), ("--docker", "--cpu")])
def test_it_says_usage_counts_are_sent_and_how_to_turn_them_off(tmp_path: Path, args: tuple[str, ...]) -> None:
    run, _ = install(tmp_path, *args, fakes={"docker": FAKE_DOCKER})
    assert run.returncode == 0, run.stderr
    lines = run.stdout.splitlines()
    said = next(line for line in lines if "anonymous usage counts" in line)
    assert "MINIBRAIN_TELEMETRY=0" in said
    assert " in " in lines[lines.index(said) - 1]


def installed_from(tmp_path: Path, bin_dir: Path) -> str:
    return (bin_dir / "installed-from").read_text().strip().replace(str(tmp_path), "<tmp>")


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_a_reinstall_keeps_the_extras_of_the_install_it_replaces(tmp_path: Path) -> None:
    run, bin_dir = install(tmp_path, "--no-start", extra_env={"FAKE_EXTRAS": "postgres, qlora"})
    assert run.returncode == 0, run.stderr
    assert ", extras postgres,qlora)" in run.stdout
    from_ = installed_from(tmp_path, bin_dir)
    assert from_.startswith("minibrain[postgres,qlora] @ file://")
    assert from_.endswith(f"/{WHEEL}")


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_without_extras_it_installs_the_wheel_alone(tmp_path: Path) -> None:
    run, bin_dir = install(tmp_path, "--no-start")
    assert run.returncode == 0, run.stderr
    installing = next(line for line in run.stdout.splitlines() if line.startswith("Installing minibrain"))
    assert "extras" not in installing
    assert installed_from(tmp_path, bin_dir).endswith(f"/{WHEEL}")
    assert not installed_from(tmp_path, bin_dir).startswith("minibrain[")


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_extras_option_replaces_the_installed_extras(tmp_path: Path) -> None:
    run, bin_dir = install(tmp_path, "--no-start", "--extras", "hsm", extra_env={"FAKE_EXTRAS": "postgres"})
    assert run.returncode == 0, run.stderr
    assert installed_from(tmp_path, bin_dir).startswith("minibrain[hsm] @ file://")


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_extras_env_names_them_and_empty_drops_them(tmp_path: Path) -> None:
    (tmp_path / "named").mkdir()
    (tmp_path / "none").mkdir()
    run, bin_dir = install(tmp_path / "named", "--no-start", extra_env={"MINIBRAIN_EXTRAS": "postgres,qlora"})
    assert run.returncode == 0, run.stderr
    assert installed_from(tmp_path, bin_dir).startswith("minibrain[postgres,qlora] @ file://")
    run, bin_dir = install(
        tmp_path / "none", "--no-start", extra_env={"MINIBRAIN_EXTRAS": "", "FAKE_EXTRAS": "postgres"}
    )
    assert run.returncode == 0, run.stderr
    assert not installed_from(tmp_path, bin_dir).startswith("minibrain[")


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_extras_that_are_not_names_are_refused(tmp_path: Path) -> None:
    run, bin_dir = install(tmp_path, "--no-start", "--extras", "postgres;rm")
    assert run.returncode == 1
    assert "not a list of extras: postgres;rm" in run.stderr
    assert not (bin_dir / "installed-from").exists()


FAKE_DOCKER = """#!/bin/sh
printf '%s\\n' "$*" >>"$HOME/docker-calls"
case "$1 $2" in
    "image inspect") printf 'ghcr.io/getminibrain/minibrain@sha256:%s\\n' "$(printf 'a%.0s' $(seq 64))" ;;
esac
exit 0
"""
SIGNED = "#!/bin/sh\nexit 0\n"
UNSIGNED = "#!/bin/sh\necho 'no matching signatures' >&2\nexit 1\n"
DIGEST = "ghcr.io/getminibrain/minibrain@sha256:" + "a" * 64


@pytest.mark.skipif(os.name != "posix", reason="the installer is a POSIX shell script")
def test_docker_prints_the_verified_digest_and_removes_an_image_that_fails_its_signature(tmp_path: Path) -> None:
    (tmp_path / "signed").mkdir()
    (tmp_path / "unsigned").mkdir()
    signed, _ = install(tmp_path / "signed", "--docker", "--cpu", fakes={"docker": FAKE_DOCKER, "cosign": SIGNED})
    assert signed.returncode == 0, signed.stderr
    assert f"-v minibrain-data:/data {DIGEST}" in signed.stdout
    unsigned, _ = install(tmp_path / "unsigned", "--docker", "--cpu", fakes={"docker": FAKE_DOCKER, "cosign": UNSIGNED})
    assert unsigned.returncode != 0 and "the image was removed" in unsigned.stderr
    calls = (tmp_path / "unsigned" / "home" / "docker-calls").read_text()
    assert f"rmi ghcr.io/getminibrain/minibrain:latest {DIGEST}" in calls
