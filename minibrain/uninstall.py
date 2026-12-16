import os
import shutil
import subprocess
import sys
from itertools import pairwise
from pathlib import Path

import psutil

from minibrain.cli_output import size_text
from minibrain.settings import home_folder
from minibrain.upgrade import IMAGE, Install, detect, find_uv

RUNNING_COMMANDS = {"serve", "coordinator", "gateway", "worker", "engine"}
PROGRAMS = {"minibrain", "minibrain.cli"}
DATABASE_ENV = "MINIBRAIN_DATABASE_URL"
UV_REMOVAL_DOCS = "https://docs.astral.sh/uv/getting-started/installation/#uninstallation"
YES = "yes"


def runs_minibrain(command: list[str]) -> bool:
    return any(Path(part).name in PROGRAMS and following in RUNNING_COMMANDS for part, following in pairwise(command))


def running_processes() -> list[int]:
    found: list[int] = []
    for process in psutil.process_iter(["pid", "cmdline"]):
        command = process.info.get("cmdline") or []
        if process.info["pid"] != os.getpid() and runs_minibrain(command):
            found.append(process.info["pid"])
    return found


def folder_size(folder: Path) -> int:
    total = 0
    for root, _, files in os.walk(folder):
        for name in files:
            path = Path(root) / name
            if not path.is_symlink():
                total += path.stat().st_size
    return total


def asked_to_delete(home: Path) -> bool:
    if not sys.stdin.isatty():
        print(f"Keeping the data folder {home}: no terminal to ask in. --delete-data deletes it.", flush=True)
        return False
    prompt = f"Delete the data folder {home} ({size_text(folder_size(home))})? Type yes to delete, Enter to keep: "
    try:
        answer = input(prompt)
    except EOFError:
        return False
    return answer.strip().lower() == YES


def deletes_data(home: Path, delete: bool, keep: bool) -> bool:
    if keep or not home.exists():
        return False
    return delete or asked_to_delete(home)


def data_lines(home: Path, deleted: bool) -> list[str]:
    lines = [f"Deleted the data folder {home}." if deleted else f"The data folder stays: {home}"]
    if os.environ.get(DATABASE_ENV):
        lines.append(f"The Postgres database in {DATABASE_ENV} and any bucket stay: remove them with their own tools.")
    return lines


def refuse(reason: str) -> int:
    print(f"minibrain uninstall: {reason}", file=sys.stderr, flush=True)
    return 1


def uninstall_uv_tool(delete: bool, keep: bool) -> int:
    running = running_processes()
    if running:
        listed = ", ".join(str(pid) for pid in running)
        return refuse(
            f"minibrain is running on this machine (process {listed}). Stop it first, with Ctrl-C where "
            "minibrain serve runs or by stopping its service, then run minibrain uninstall again."
        )
    uv = find_uv()
    if uv is None:
        return refuse("uv is not on PATH: put it back on PATH and run this again")
    home = home_folder()
    deleting = deletes_data(home, delete, keep)
    done = subprocess.run([uv, "tool", "uninstall", "minibrain"], stdin=subprocess.DEVNULL, check=False)
    if done.returncode != 0:
        return refuse(f"uv tool uninstall failed (exit code {done.returncode}); nothing was deleted")
    if deleting:
        shutil.rmtree(home)
    removal = (
        "uv itself and the PATH line in your shell's startup file stay; remove them by hand if nothing else uses "
        f"them: {UV_REMOVAL_DOCS}"
    )
    say(["Removed minibrain.", *data_lines(home, deleting), removal])
    return 0


def docker_lines() -> list[str]:
    return [
        "minibrain runs in a container: remove it from the host, not from inside.",
        "  docker rm -f minibrain",
        f"  docker image rm {IMAGE}:<tag>",
        "The data stays in the minibrain-data volume until docker volume rm minibrain-data deletes it.",
        "Compose: docker compose down keeps the data; docker compose down -v deletes it too.",
    ]


def pip_lines(install: Install) -> list[str]:
    head = f"minibrain is installed with pip in {install.where}. Remove it in that environment:"
    return [head, "  pip uninstall minibrain", *data_lines(home_folder(), False)]


def editable_lines(install: Install) -> list[str]:
    head = f"minibrain runs from a checkout at {install.where}: delete the checkout to remove it."
    return [head, *data_lines(home_folder(), False)]


def say(lines: list[str]) -> None:
    print("\n".join(lines), flush=True)


def uninstall_command(delete: bool, keep: bool) -> int:
    install = detect()
    if install.kind == "uv-tool":
        return uninstall_uv_tool(delete, keep)
    if install.kind == "docker":
        say(docker_lines())
    elif install.kind == "pip":
        say(pip_lines(install))
    else:
        say(editable_lines(install))
    return 0
