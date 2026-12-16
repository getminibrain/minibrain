import argparse
import io
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from minibrain import cli, cli_output
from minibrain.auth.first_run import FirstRun
from minibrain.settings import Settings
from minibrain.telemetry import usage
from minibrain.versions import running

ESCAPE = "\033["
FOOTER = ["Docs: https://getminibrain.com/docs", "Run minibrain <command> --help for its options."]


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture
def plain_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")


def parser_commands() -> set[str]:
    parser = cli.build_parser()
    found = next(action for action in parser._actions if isinstance(action, argparse._SubParsersAction))
    return set(found.choices) - {"help", "engine"}


def listed(text: str) -> list[str]:
    return [line.split()[0] for line in text.splitlines() if line.startswith("  ")]


def run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr("sys.argv", ["minibrain", *args])
    try:
        cli.main()
    except SystemExit as stop:
        return int(stop.code or 0)
    return 0


def test_help_lists_every_command_exactly_once_under_a_group() -> None:
    text = cli_output.help_text(styled=False)
    names = listed(text)
    assert sorted(names) == sorted(parser_commands())
    assert len(names) == len(set(names))
    lines = text.splitlines()
    assert lines[:2] == [f"minibrain v{running()}", "Own your intelligence."]
    assert lines[-2:] == FOOTER
    assert [line for line in lines if line in cli_output.GROUPS] == list(cli_output.GROUPS)
    assert max(len(line) for line in lines) <= 80


def test_the_cli_reference_follows_the_help_groups_in_order() -> None:
    page = (Path(__file__).resolve().parent.parent / "docs" / "reference" / "cli.md").read_text()
    found: dict[str, list[str]] = {}
    for line in page.splitlines():
        if line.startswith("## "):
            found[line.removeprefix("## ")] = []
        elif line.startswith("### minibrain "):
            found[list(found)[-1]].append(line.removeprefix("### minibrain "))
    groups = [group for group, commands in found.items() if commands]
    assert groups == list(cli_output.GROUPS)
    assert {group: found[group] for group in groups} == {
        group: list(commands) for group, commands in cli_output.GROUPS.items()
    }


def test_the_model_file_is_model_yaml_in_the_help() -> None:
    assert "model.yaml" in cli_output.SUMMARIES["run"]
    assert all("minibrain.yaml" not in example for example in cli_output.EXAMPLES["run"])


@pytest.mark.parametrize("args", [(), ("--help",), ("-h",), ("help",)])
def test_the_help_screen_exits_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    assert run_main(monkeypatch, *args) == 0
    assert capsys.readouterr().out == cli_output.help_text(styled=False)


def test_help_with_a_command_shows_its_options_and_examples(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_main(monkeypatch, "help", "backup") == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: minibrain backup ")
    assert cli_output.SUMMARIES["backup"] in out
    assert "examples:\n  minibrain backup\n" in out
    assert run_main(monkeypatch, "help", "nonsense") == 2


@pytest.mark.parametrize("command", ["admin", "audit", "config", "keys"])
def test_a_command_without_its_action_lists_its_actions(
    command: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_main(monkeypatch, command) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"usage: minibrain {command} ")
    assert "actions:" in out


def test_colour_only_on_a_terminal(plain_terminal: None) -> None:
    piped = io.StringIO()
    cli_output.print_help(piped)
    assert ESCAPE not in piped.getvalue()
    terminal = Terminal()
    cli_output.print_help(terminal)
    styled = terminal.getvalue()
    assert f"{cli_output.BOLD}minibrain{cli_output.RESET}" in styled
    assert f"{cli_output.BOLD}Operate{cli_output.RESET}" in styled
    assert f"{cli_output.DIM}{cli_output.SUMMARIES['backup']}{cli_output.RESET}" in styled


@pytest.mark.parametrize(("name", "value"), [("NO_COLOR", "1"), ("TERM", "dumb")])
def test_no_colour_when_asked(plain_terminal: None, monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    terminal = Terminal()
    cli_output.print_help(terminal)
    assert terminal.getvalue() == cli_output.help_text(styled=False)


def test_piped_help_is_plain_text_and_exits_zero() -> None:
    environment = {key: value for key, value in os.environ.items() if key != "NO_COLOR"} | {"TERM": "xterm"}
    done = subprocess.run(
        [sys.executable, "-m", "minibrain.cli"], env=environment, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0
    assert done.stdout.startswith("minibrain ")
    assert ESCAPE not in done.stdout
    assert done.stdout.splitlines()[-2:] == FOOTER


def test_start_line_format(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_output, "running", lambda: "0.1.2")
    line = cli_output.start_line("coordinator on http://localhost:8000", Path("/data/minibrain"))
    assert line == "minibrain v0.1.2 · coordinator on http://localhost:8000 · home /data/minibrain"


def test_serve_says_one_start_line_on_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    cli.announce(
        lambda: True, FirstRun(token="abc"), "http://127.0.0.1:8000", False, "minibrain 0.1.2 · coordinator on x"
    )
    captured = capsys.readouterr()
    assert captured.err == "minibrain 0.1.2 · coordinator on x\n"
    assert "setup#token=abc" in captured.out


def record(level: int, message: str, *args: Any) -> logging.LogRecord:
    return logging.LogRecord(cli_output.SERVER_LOGGER, level, __file__, 1, message, args, None)


def test_server_start_and_stop_chatter_is_dropped_but_problems_are_kept() -> None:
    quiet = cli_output.QuietLifecycle()
    assert not quiet.filter(record(logging.INFO, "Started server process [%d]", 1))
    assert not quiet.filter(record(logging.INFO, "Application startup complete."))
    running = "Uvicorn running on %s://%s:%d (Press CTRL+C to quit)"
    assert not quiet.filter(record(logging.INFO, running, "http", "127.0.0.1", 8000))
    assert quiet.filter(record(logging.INFO, "Waiting for background tasks to complete. (CTRL+C to force quit)"))
    assert quiet.filter(record(logging.ERROR, "[Errno 48] address already in use"))


def test_the_worker_help_names_the_kinds_it_claims_by_default() -> None:
    from minibrain.cli import WORKER_KINDS_HELP
    from minibrain.worker import GPU_KINDS

    assert WORKER_KINDS_HELP.split() == [str(kind) for kind in GPU_KINDS]


def test_an_offline_install_says_once_at_start_what_offline_turns_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(home=tmp_path, web_dist=tmp_path / "web")
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    notice = cli.notice_at_start(settings)
    assert notice == (
        "Offline (MINIBRAIN_OFFLINE=1): no outbound calls, so model downloads, catalogue sync, adding from Hugging "
        "Face, reference models and usage statistics are off"
    )
    cli.announce(lambda: True, FirstRun(), "http://127.0.0.1:8000", False, "minibrain 0.1.2 · serve on x", notice)
    assert capsys.readouterr().err.splitlines() == ["minibrain 0.1.2 · serve on x", notice]
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "0")
    monkeypatch.setattr(usage, "start_notice", lambda _sessions: None)
    assert cli.notice_at_start(settings) is None
