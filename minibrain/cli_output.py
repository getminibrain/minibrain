import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from minibrain.versions import library_version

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

GROUPS: dict[str, dict[str, str]] = {
    "Run": {
        "serve": "Run main: the UI, the API, the gateway and a local worker",
        "worker": "Join a pool from another machine to run jobs and serve models",
        "gateway": "Answer /v1 on its own machine, even while main restarts",
        "engine": "Serve one model on a machine without a worker",
    },
    "Set up": {
        "admin": "Create an admin account, reset a password or print a setup link",
        "config": "Print the effective settings as minibrain.yaml",
        "extensions": "List, install or download DuckDB extensions for data sources",
        "keys": "Check and rotate encryption keys, encrypt older files",
    },
    "Automate": {
        "run": "Match a model to its minibrain.yaml, score it, train if needed",
        "mcp": "Serve MCP over stdio to agents such as Claude and Cursor",
        "openapi": "Print the OpenAPI schema of main's API",
    },
    "Operate": {
        "backup": "Write the database, data and settings to one archive",
        "restore": "Check a backup and restore it into an empty install",
        "audit": "Check the audit log's hash chain",
    },
}
SUMMARIES = {name: summary for commands in GROUPS.values() for name, summary in commands.items()}

EXAMPLES: dict[str, tuple[str, ...]] = {
    "admin": (
        "minibrain admin create --email admin@example.com",
        "printf '%s\\n' \"$ADMIN_PASSWORD\" | minibrain admin create --email admin@example.com --password-stdin",
        "minibrain admin reset-password --email admin@example.com",
        "minibrain admin setup-link --url https://minibrain.example.com",
    ),
    "run": (
        "minibrain run models/support-triage/minibrain.yaml",
        "MINIBRAIN_URL=https://minibrain.example.com minibrain run minibrain.yaml --timeout 3600",
    ),
    "backup": (
        "minibrain backup",
        "minibrain backup --output /backups/minibrain.tar.gz",
        "minibrain backup --output - | ssh backup-host 'cat > minibrain.tar'",
    ),
    "restore": (
        "minibrain restore minibrain-backup-20261201-120000.tar",
        "minibrain restore /backups/minibrain.tar.gz --force",
        "ssh backup-host 'cat minibrain.tar' | minibrain restore -",
    ),
}


def version() -> str:
    return library_version("minibrain") or "unknown"


def coloured(stream: TextIO) -> bool:
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    return stream.isatty()


def paint(text: str, style: str, on: bool) -> str:
    return f"{style}{text}{RESET}" if on else text


def help_text(styled: bool) -> str:
    width = max(len(name) for name in SUMMARIES) + 2
    lines = [f"{paint('minibrain', BOLD, styled)} v{version()}", paint(SLOGAN, DIM, styled)]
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


def start_line(role: str, home: Path) -> str:
    return f"minibrain v{version()} · {role} · home {home}"


def say(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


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
