import subprocess
from pathlib import Path
from typing import Any

import pytest

from minibrain import cli, uninstall, upgrade


class Machine:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, kind: upgrade.Kind = "uv-tool") -> None:
        self.home = tmp_path / "home"
        (self.home / "artifacts").mkdir(parents=True)
        (self.home / "artifacts" / "adapter.bin").write_bytes(b"x" * 2048)
        self.ran: list[list[str]] = []
        self.prompts: list[str] = []
        self.answer = ""
        self.code = 0
        self.running: list[int] = []
        monkeypatch.setenv("MINIBRAIN_HOME", str(self.home))
        monkeypatch.delenv("MINIBRAIN_DATABASE_URL", raising=False)
        monkeypatch.setattr(uninstall, "detect", lambda: upgrade.Install(kind, Path("/somewhere")))
        monkeypatch.setattr(uninstall, "find_uv", lambda: "/fake/bin/uv")
        monkeypatch.setattr(uninstall, "running_processes", lambda: self.running)
        monkeypatch.setattr(uninstall.subprocess, "run", self.run)
        monkeypatch.setattr("builtins.input", self.ask)
        self.terminal(monkeypatch, True)

    def terminal(self, monkeypatch: pytest.MonkeyPatch, present: bool) -> None:
        monkeypatch.setattr(uninstall.sys.stdin, "isatty", lambda: present)

    def run(self, command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        self.ran.append(command)
        return subprocess.CompletedProcess(command, self.code)

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.answer


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr("sys.argv", ["minibrain", *args])
    try:
        cli.main()
    except SystemExit as stop:
        return int(stop.code or 0)
    return 0


UNINSTALL = ["/fake/bin/uv", "tool", "uninstall", "minibrain"]


def test_a_running_minibrain_is_never_uninstalled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch, tmp_path)
    machine.running = [4242]
    assert run_main(monkeypatch, "uninstall", "--delete-data") == 1
    assert machine.ran == []
    assert machine.home.exists()
    assert "minibrain is running on this machine (process 4242). Stop it first" in capsys.readouterr().err


def test_delete_data_removes_the_tool_and_the_data_folder_without_asking(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch, tmp_path)
    assert run_main(monkeypatch, "uninstall", "--delete-data") == 0
    assert machine.ran == [UNINSTALL]
    assert machine.prompts == []
    assert not machine.home.exists()
    out = capsys.readouterr().out
    assert f"Deleted the data folder {machine.home}." in out
    assert "uv itself and the PATH line in your shell's startup file stay" in out


def test_keep_data_keeps_the_folder_without_asking(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch, tmp_path)
    assert run_main(monkeypatch, "uninstall", "--keep-data") == 0
    assert machine.ran == [UNINSTALL]
    assert machine.prompts == []
    assert machine.home.exists()
    assert f"The data folder stays: {machine.home}" in capsys.readouterr().out


@pytest.mark.parametrize(("answer", "deleted"), [("yes", True), ("YES", True), ("", False), ("y", False)])
def test_only_a_typed_yes_deletes_the_data_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, answer: str, deleted: bool
) -> None:
    machine = Machine(monkeypatch, tmp_path)
    machine.answer = answer
    assert run_main(monkeypatch, "uninstall") == 0
    [prompt] = machine.prompts
    assert str(machine.home) in prompt
    assert "(2.0 KB)" in prompt
    assert machine.home.exists() != deleted


def test_without_a_terminal_the_data_folder_stays(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    machine = Machine(monkeypatch, tmp_path)
    machine.terminal(monkeypatch, False)
    assert run_main(monkeypatch, "uninstall") == 0
    assert machine.prompts == []
    assert machine.home.exists()
    assert "no terminal to ask in" in capsys.readouterr().out


def test_a_failed_uv_uninstall_deletes_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    machine = Machine(monkeypatch, tmp_path)
    machine.code = 2
    assert run_main(monkeypatch, "uninstall", "--delete-data") == 1
    assert machine.home.exists()


def test_delete_and_keep_cannot_both_be_given(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    machine = Machine(monkeypatch, tmp_path)
    assert run_main(monkeypatch, "uninstall", "--delete-data", "--keep-data") == 2
    assert machine.ran == []


@pytest.mark.parametrize(
    ("kind", "shown"),
    [
        ("docker", "docker rm -f minibrain"),
        ("docker", "docker volume rm minibrain-data"),
        ("pip", "pip uninstall minibrain"),
        ("editable", "delete the checkout"),
    ],
)
def test_other_installs_print_the_commands_and_change_nothing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    kind: upgrade.Kind,
    shown: str,
) -> None:
    machine = Machine(monkeypatch, tmp_path, kind)
    assert run_main(monkeypatch, "uninstall", "--delete-data") == 0
    assert machine.ran == []
    assert machine.home.exists()
    assert shown in capsys.readouterr().out


@pytest.mark.parametrize(
    ("command", "runs"),
    [
        (["/home/me/.local/bin/minibrain", "serve"], True),
        (["/opt/python/bin/python3.12", "-P", "-m", "minibrain.cli", "worker", "--parent", "1"], True),
        (["/home/me/.local/bin/minibrain", "check"], False),
        (["vim", "serve"], False),
    ],
)
def test_minibrain_processes_are_told_apart_from_other_commands(command: list[str], runs: bool) -> None:
    assert uninstall.runs_minibrain(command) == runs
