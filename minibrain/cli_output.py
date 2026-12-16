import argparse
import logging
import os
import shutil
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from minibrain.versions import running

SLOGAN = "Own your intelligence."
DOCS_URL = "https://getminibrain.com/docs"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"
SERVER_LOGGER = "uvicorn.error"
LIFECYCLE = frozenset(
    {
        "Started server process [%d]",
        "Waiting for application startup.",
        "Application startup complete.",
        "Shutting down",
        "Waiting for application shutdown.",
        "Application shutdown complete.",
        "Finished server process [%d]",
    }
)
LISTENING = "Uvicorn running on "
CLEAR_LINE = "\r\033[K"
BAR_WIDTH = 24
BAR_BLOCKS = ("█", "░")
BAR_PLAIN = ("#", "-")
REDRAW_SECONDS = 0.1
SPEED_AFTER_SECONDS = 1.0

GROUPS: dict[str, dict[str, str]] = {
    "Run": {
        "serve": "Run everything on one machine: coordinator, gateway and worker",
        "coordinator": "Run the coordinator alone, on a machine with no GPU",
        "gateway": "Answer /v1 on its own, even while the coordinator restarts",
        "worker": "Join a pool from a GPU machine to run jobs and serve models",
    },
    "Set up": {
        "check": "Check whether this machine fits and how big a model it can use",
        "admin": "Create an admin account, reset a password or print a setup link",
        "config": "Print the effective settings as minibrain.yaml, or check one",
        "extensions": "List, install or download DuckDB extensions for data sources",
        "keys": "Check and rotate encryption keys, encrypt older files",
    },
    "Automate": {
        "run": "Match a model to its model.yaml, score it, train if needed",
        "mcp": "Serve MCP over stdio to agents such as Claude and Cursor",
        "openapi": "Print the OpenAPI schema of the coordinator's API",
    },
    "Operate": {
        "backup": "Write the database, data and settings to one archive",
        "restore": "Check a backup and restore it into an empty install",
        "audit": "Check the audit log's hash chain",
        "version": "Print the installed version and say when a newer release is out",
        "upgrade": "Install a newer release the way this one was installed",
        "uninstall": "Remove minibrain, asking before it deletes the data",
    },
}
SUMMARIES = {name: summary for commands in GROUPS.values() for name, summary in commands.items()}

EXAMPLES: dict[str, tuple[str, ...]] = {
    "check": ("minibrain check", "minibrain check --json"),
    "admin": (
        "minibrain admin create --email admin@example.com",
        "printf '%s\\n' \"$ADMIN_PASSWORD\" | minibrain admin create --email admin@example.com --password-stdin",
        "minibrain admin reset-password --email admin@example.com",
        "minibrain admin setup-link --url https://minibrain.example.com",
    ),
    "run": (
        "minibrain run models/support-triage/model.yaml",
        "MINIBRAIN_URL=https://minibrain.example.com minibrain run model.yaml --timeout 3600",
    ),
    "backup": (
        "minibrain backup",
        "minibrain backup --output /backups/minibrain.tar.gz",
        "minibrain backup --output - | ssh backup-host 'cat > minibrain.tar'",
    ),
    "upgrade": (
        "minibrain upgrade --check",
        "minibrain upgrade",
        "minibrain upgrade --version 0.3.0",
        "MINIBRAIN_OFFLINE=1 minibrain upgrade --from ./wheels",
    ),
    "uninstall": ("minibrain uninstall", "minibrain uninstall --keep-data"),
    "restore": (
        "minibrain restore minibrain-backup-20261201-120000.tar",
        "minibrain restore /backups/minibrain.tar.gz --force",
        "ssh backup-host 'cat minibrain.tar' | minibrain restore -",
    ),
}


def coloured(stream: TextIO) -> bool:
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    return stream.isatty()


def paint(text: str, style: str, on: bool) -> str:
    return f"{style}{text}{RESET}" if on else text


def help_text(styled: bool) -> str:
    width = max(len(name) for name in SUMMARIES) + 2
    lines = [f"{paint('minibrain', BOLD, styled)} v{running()}", paint(SLOGAN, DIM, styled)]
    for group, commands in GROUPS.items():
        lines += ["", paint(group, BOLD, styled)]
        lines += [f"  {name.ljust(width)}{paint(summary, DIM, styled)}" for name, summary in commands.items()]
    lines += ["", f"Docs: {DOCS_URL}", "Run minibrain <command> --help for its options."]
    return "\n".join(lines) + "\n"


def print_help(stream: TextIO | None = None) -> None:
    out = stream or sys.stdout
    out.write(help_text(coloured(out)))
    out.flush()


class HelpScreen(argparse.Action):
    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[Any] | None,
        option_string: str | None = None,
    ) -> None:
        print_help()
        parser.exit()


def about(name: str) -> dict[str, Any]:
    found: dict[str, Any] = {"description": SUMMARIES[name]}
    if name in EXAMPLES:
        found["epilog"] = "\n".join(["examples:", *(f"  {line}" for line in EXAMPLES[name])])
        found["formatter_class"] = argparse.RawDescriptionHelpFormatter
    return found


def version_line() -> str:
    return f"minibrain {running()}"


def start_line(role: str, home: Path) -> str:
    return f"minibrain v{running()} · {role} · home {home}"


def say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def size_text(size: float) -> str:
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if value < 1000 or unit == "TB":
            return f"{value:,.0f} {unit}" if unit == "bytes" else f"{value:,.1f} {unit}"
        value /= 1000
    return f"{size} bytes"


def progress_text(label: str, done: int, total: int | None, seconds: float, blocks: tuple[str, str]) -> str:
    speed = f"{size_text(done / seconds)}/s" if seconds >= SPEED_AFTER_SECONDS else ""
    if not total:
        return "  ".join(part for part in (label, size_text(done), speed) if part)
    share = min(done / total, 1.0)
    filled = round(share * BAR_WIDTH)
    bar = blocks[0] * filled + blocks[1] * (BAR_WIDTH - filled)
    amount = f"{size_text(done)} of {size_text(total)}"
    return "  ".join(part for part in (label, bar, f"{share:.0%}", amount, speed) if part)


class ProgressLine:
    def __init__(self, stream: TextIO) -> None:
        self.stream = stream
        self.live = stream.isatty() and os.environ.get("TERM") != "dumb"
        self.blocks = BAR_BLOCKS if "utf" in (getattr(stream, "encoding", None) or "").lower() else BAR_PLAIN
        self.label = ""
        self.started = 0.0
        self.drawn = 0.0

    def stage(self, label: str) -> None:
        self.label = label
        self.started = time.monotonic()
        self.drawn = 0.0
        self.draw(label)

    def moved(self, done: int, total: int | None) -> None:
        moment = time.monotonic()
        if moment - self.drawn < REDRAW_SECONDS and done != total:
            return
        self.drawn = moment
        self.draw(progress_text(self.label, done, total, moment - self.started, self.blocks))

    def draw(self, text: str) -> None:
        if not self.live:
            return
        width = shutil.get_terminal_size().columns - 1
        self.stream.write(f"{CLEAR_LINE}{text[:width]}")
        self.stream.flush()

    def close(self) -> None:
        if self.live:
            self.stream.write(CLEAR_LINE)
            self.stream.flush()


class QuietLifecycle(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno != logging.INFO:
            return True
        message = str(record.msg)
        return message not in LIFECYCLE and not message.startswith(LISTENING)


def quiet_lifecycle() -> None:
    logger = logging.getLogger(SERVER_LOGGER)
    if not any(isinstance(item, QuietLifecycle) for item in logger.filters):
        logger.addFilter(QuietLifecycle())
