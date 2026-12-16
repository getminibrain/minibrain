import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, distribution, metadata, requires
from pathlib import Path
from typing import Literal

import httpx
from packaging.requirements import Requirement
from packaging.version import InvalidVersion, Version

from minibrain.changelog import PRERELEASE, Highlight, Release, version_of
from minibrain.changelog import release as changelog_release
from minibrain.cli_output import DOCS_URL
from minibrain.models.hub import offline
from minibrain.releases import release
from minibrain.versions import library_version, running

Kind = Literal["uv-tool", "docker", "editable", "pip"]

REPO = "getminibrain/minibrain"
IMAGE = f"ghcr.io/{REPO}"
ISSUER = "https://token.actions.githubusercontent.com"
WORKFLOW = f"https://github.com/{REPO}/.github/workflows/release.yml"
SUMS = "SHA256SUMS"
INSTALLER = "install.sh"
LATEST_BASE = f"https://github.com/{REPO}/releases/latest/download"
RELEASE_BASE_ENV = "MINIBRAIN_RELEASE_BASE"
IMAGE_PREFIX = Path("/opt/minibrain")
DOCKER_MARK = Path("/.dockerenv")
WHEEL = re.compile(r"^minibrain-([^-]+)-py3-none-any\.whl$")
UPGRADES_DOCS = f"{DOCS_URL}/install/upgrades"
BACKUP_DOCS = f"{UPGRADES_DOCS}#upgrade-the-coordinator"
ROLL_BACK_DOCS = f"{UPGRADES_DOCS}#roll-back"
CARRY_DOCS = f"{DOCS_URL}/install/air-gapped#carry-minibrain-across"
UPGRADE_AIR_GAPPED_DOCS = f"{DOCS_URL}/install/air-gapped#upgrade"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
CHANGELOG_URL = "https://raw.githubusercontent.com/" + REPO + "/v{version}/CHANGELOG.md"
WRAP = 78
FETCH_SECONDS = 30.0
NOTICE_SECONDS = 2.0


@dataclass(frozen=True)
class Install:
    kind: Kind
    where: Path


class UpgradeError(Exception):
    pass


def find_uv() -> str | None:
    found = shutil.which("uv")
    if found:
        return found
    bins = [os.environ.get("XDG_BIN_HOME"), str(Path.home() / ".local" / "bin"), str(Path.home() / ".cargo" / "bin")]
    candidates = [Path(folder) / "uv" for folder in bins if folder]
    return next((str(path) for path in candidates if os.access(path, os.X_OK)), None)


def uv_tool_dir() -> Path | None:
    uv = find_uv()
    if uv is None:
        return None
    done = subprocess.run([uv, "tool", "dir"], capture_output=True, text=True, check=False)
    return Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else None


def in_container() -> bool:
    return DOCKER_MARK.exists() or Path(sys.prefix) == IMAGE_PREFIX


def editable_checkout() -> Path | None:
    try:
        found = distribution("minibrain").read_text("direct_url.json")
    except PackageNotFoundError:
        return None
    if not found:
        return None
    url = json.loads(found)
    if not url.get("dir_info", {}).get("editable"):
        return None
    return Path(str(url.get("url", "")).removeprefix("file://"))


def detect() -> Install:
    prefix = Path(sys.prefix).resolve()
    if in_container():
        return Install("docker", prefix)
    tools = uv_tool_dir()
    if tools is not None and prefix.is_relative_to(tools.resolve()):
        return Install("uv-tool", prefix)
    checkout = editable_checkout()
    if checkout is not None:
        return Install("editable", checkout)
    return Install("pip", prefix)


def installed_extras() -> list[str]:
    try:
        named = metadata("minibrain").get_all("Provides-Extra") or []
        lines = requires("minibrain") or []
    except PackageNotFoundError:
        return []
    found = [Requirement(line) for line in lines]
    return [extra for extra in named if extra_installed(extra, found)]


def needs_extra(item: Requirement, extra: str) -> bool:
    marker = item.marker
    return marker is not None and marker.evaluate({"extra": extra}) and not marker.evaluate({"extra": ""})


def extra_installed(extra: str, found: list[Requirement]) -> bool:
    needed = [item.name for item in found if needs_extra(item, extra)]
    return bool(needed) and all(library_version(name) is not None for name in needed)


def spec(extras: list[str], version: str | None) -> str:
    named = f"minibrain[{','.join(extras)}]" if extras else "minibrain"
    return f"{named}=={version}" if version else named


def release_base(version: str | None) -> str:
    mirror = os.environ.get(RELEASE_BASE_ENV, "").rstrip("/")
    if mirror:
        return mirror
    return f"https://github.com/{REPO}/releases/download/v{version}" if version else LATEST_BASE


def download(url: str, timeout: float = FETCH_SECONDS) -> bytes:
    try:
        response = httpx.get(url, follow_redirects=True, timeout=timeout)
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise UpgradeError(f"cannot fetch {url}: {error}") from error
    return response.content


def fetch(url: str, timeout: float = FETCH_SECONDS) -> str:
    return download(url, timeout).decode("utf-8", errors="replace")


def wheel_version(name: str) -> str | None:
    found = WHEEL.match(name)
    return found.group(1) if found else None


def latest_release(timeout: float = FETCH_SECONDS) -> str:
    base = release_base(None)
    for line in fetch(f"{base}/SHA256SUMS", timeout).splitlines():
        parts = line.split()
        found = wheel_version(parts[-1].lstrip("*")) if len(parts) >= 2 else None
        if found:
            return found
    raise UpgradeError(f"SHA256SUMS at {base} lists no minibrain wheel")


def listed_sha256(sums: str, name: str) -> str | None:
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == name:
            return parts[0].lower()
    return None


def find_cosign() -> str | None:
    return shutil.which("cosign")


def signer(target: str) -> str:
    return f"{WORKFLOW}@refs/tags/v{target}"


def check_signature(folder: Path, base: str, target: str) -> None:
    cosign = find_cosign()
    if cosign is None:
        print(
            "cosign is not installed, so only the installer's SHA-256 is checked. "
            "With cosign, this also checks the signature.",
            flush=True,
        )
        return
    bundle = folder / f"{SUMS}.sigstore.json"
    bundle.write_bytes(download(f"{base}/{SUMS}.sigstore.json"))
    command = [cosign, "verify-blob", "--bundle", str(bundle), "--certificate-identity", signer(target)]
    command += ["--certificate-oidc-issuer", ISSUER, str(folder / SUMS)]
    done = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
    if done.returncode != 0:
        raise UpgradeError(f"{SUMS} at {base} does not carry a valid signature from {signer(target)}; nothing was run")
    print(f"Signature checked: {SUMS} was signed by {signer(target)}", flush=True)


def verified_installer(folder: Path, target: str) -> Path:
    base = release_base(target)
    sums = download(f"{base}/{SUMS}")
    (folder / SUMS).write_bytes(sums)
    check_signature(folder, base, target)
    expected = listed_sha256(sums.decode("utf-8", errors="replace"), INSTALLER)
    if expected is None:
        raise UpgradeError(f"{SUMS} at {base} does not list {INSTALLER}; nothing was run")
    script = download(f"{base}/{INSTALLER}")
    if hashlib.sha256(script).hexdigest() != expected:
        raise UpgradeError(f"{INSTALLER} at {base} does not match {SUMS}; nothing was run")
    path = folder / INSTALLER
    path.write_bytes(script)
    print(f"Running the installer of {target} from {base}, checked against {SUMS}", flush=True)
    return path


def parsed(value: str) -> Version | None:
    try:
        return Version(release(value))
    except InvalidVersion:
        return None


def current(target: str, asked: bool) -> str | None:
    ours, theirs = parsed(running()), parsed(target)
    if ours is None or theirs is None:
        return None
    if ours == theirs:
        return f"minibrain {target} is already installed: nothing to do."
    if ours > theirs and not asked:
        return f"minibrain {running()} is newer than the latest release, {target}: nothing to do."
    return None


def notes(target: str) -> list[str]:
    ours, theirs = parsed(running()), parsed(target)
    if ours is None or theirs is None:
        return []
    if theirs < ours:
        return [
            f"{target} is older than {running()}: its coordinator cannot open a database {running()} migrated. "
            f"Put back the copy taken before migrating: {ROLL_BACK_DOCS}"
        ]
    if (ours.major, ours.minor) != (theirs.major, theirs.minor):
        return [
            f"{ours.major}.{ours.minor} to {theirs.major}.{theirs.minor} is a new minor version: read the release "
            f"notes and back up first with minibrain backup (with Postgres, the database's own backup too): "
            f"{BACKUP_DOCS}"
        ]
    return []


def newer_notice() -> str | None:
    if offline():
        return None
    try:
        latest = latest_release(NOTICE_SECONDS)
    except UpgradeError:
        return None
    ours, theirs = parsed(running()), parsed(latest)
    if ours is None or theirs is None or theirs <= ours:
        return None
    return f"{latest} is out: run minibrain upgrade --check to see what's new"


def is_newer(version: str, ours: Version, latest: Version) -> bool:
    found = parsed(version)
    return found is not None and not PRERELEASE.search(version) and ours < found <= latest


def newer_releases(latest: str) -> list[Release]:
    ours, newest = parsed(running()), parsed(latest)
    if ours is None or newest is None:
        return []
    try:
        text = fetch(CHANGELOG_URL.format(version=latest))
    except UpgradeError:
        return []
    versions = [version_of(line) for line in text.splitlines() if line.startswith("## ")]
    chosen = [version for version in versions if version and is_newer(version, ours, newest)]
    return [found for version in chosen if (found := changelog_release(text, version))]


def highlight_lines(found: Highlight) -> list[str]:
    text = f"{found.title}: {found.text}" if found.title else found.text
    return textwrap.wrap(text, WRAP, initial_indent="  - ", subsequent_indent="    ")


def release_lines(found: Release) -> list[str]:
    dated = f" · {found.date.isoformat()}" if found.date else ""
    shown = [line for item in found.highlights for line in highlight_lines(item)]
    fallback = textwrap.wrap(found.summary or f"minibrain {found.version}", WRAP, initial_indent="  ")
    return ["", f"{found.version}{dated}", *(shown or fallback)]


def check_lines() -> tuple[int, list[str]]:
    if offline():
        return 1, offline_lines("minibrain upgrade --check cannot look for releases")
    latest = latest_release()
    ours, newest = parsed(running()), parsed(latest)
    if ours is not None and newest is not None and newest <= ours:
        return 0, [f"minibrain {running()} is the latest release."]
    found = newer_releases(latest)
    lines = [f"Installed: {running()}", f"Latest:    {latest}"]
    lines += [line for item in found for line in release_lines(item)]
    return 0, [*lines, "", f"Release notes: {RELEASES_PAGE}", f"Run minibrain upgrade to install {latest}."]


def restart_lines(target: str) -> list[str]:
    return [
        f"Installed minibrain {target}. Restart minibrain serve (or its systemd service), and the workers and gateways "
        "on other machines, to run it.",
        f"Upgrades: {UPGRADES_DOCS}",
    ]


def wheels_in(folder: Path) -> dict[str, Path]:
    found = {wheel_version(path.name): path for path in folder.glob("minibrain-*-py3-none-any.whl")}
    return {version: path for version, path in found.items() if version is not None}


def wheel_target(folder: Path, version: str | None) -> str:
    if not folder.is_dir():
        raise UpgradeError(f"{folder} is not a folder: give the folder of wheels carried across ({CARRY_DOCS})")
    found = wheels_in(folder)
    if version is not None:
        if version not in found:
            raise UpgradeError(f"{folder} holds no minibrain {version} wheel (minibrain-{version}-py3-none-any.whl)")
        return version
    if not found:
        raise UpgradeError(
            f"{folder} holds no minibrain wheel (minibrain-<version>-py3-none-any.whl): collect the wheels "
            f"on a connected machine as {CARRY_DOCS} says"
        )
    return max(found, key=lambda name: parsed(name) or Version("0"))


def offline_lines(refused: str) -> list[str]:
    return [
        f"Offline (MINIBRAIN_OFFLINE=1): {refused}. To upgrade, collect the wheels on a connected machine, carry "
        "the folder across, and run:",
        "  minibrain upgrade --from ./wheels",
        f"How: {UPGRADE_AIR_GAPPED_DOCS}",
    ]


def run_installer(target: str) -> int:
    with tempfile.TemporaryDirectory(prefix="minibrain-upgrade-") as folder:
        path = verified_installer(Path(folder), target)
        shell = shutil.which("sh") or "/bin/sh"
        env = os.environ | {"MINIBRAIN_VERSION": target}
        done = subprocess.run([shell, str(path), "--no-start"], env=env, stdin=subprocess.DEVNULL, check=False)
        return done.returncode


def run_from_wheels(folder: Path, target: str) -> int:
    uv = find_uv()
    if uv is None:
        raise UpgradeError("uv is not on PATH: it installed minibrain, so put it back on PATH and run this again")
    python = f"{sys.version_info.major}.{sys.version_info.minor}"
    command = [
        uv,
        "tool",
        "install",
        "--force",
        "--offline",
        "--no-index",
        "--find-links",
        str(folder),
        "--python",
        python,
        spec(installed_extras(), target),
    ]
    print(" ".join(command), flush=True)
    return subprocess.run(command, stdin=subprocess.DEVNULL, check=False).returncode


def tag(version: str) -> str:
    torch = library_version("torch") or ""
    return f"{version}-cuda" if "+cu" in torch else version


def docker_lines(target: str) -> list[str]:
    image = f"{IMAGE}:{tag(target)}"
    return [
        "minibrain runs in a container: upgrade it from the host, not from inside.",
        f"  docker pull {image}",
        f"  docker rm -f minibrain, then docker run again with the same flags and {image}",
        f"  Compose: set MINIBRAIN_IMAGE={image} in .env, then docker compose pull && docker compose up -d",
        f"Upgrades: {UPGRADES_DOCS}",
    ]


def pip_lines(install: Install, version: str | None, folder: Path | None) -> list[str]:
    source = f"--no-index --find-links {folder} " if folder else ""
    flag = "" if version else "-U "
    return [
        f"minibrain is installed with pip in {install.where}. Upgrade it in that environment:",
        f"  pip install {flag}{source}'{spec(installed_extras(), version)}'",
        f"Upgrades: {UPGRADES_DOCS}",
    ]


def editable_lines(install: Install) -> list[str]:
    return [
        f"minibrain runs from a checkout at {install.where}. Upgrade it there:",
        "  git pull && uv sync",
        f"Upgrades: {UPGRADES_DOCS}",
    ]


def say_all(lines: list[str]) -> None:
    for line in lines:
        print(line, flush=True)


def upgrade_docker(version: str | None) -> int:
    if offline():
        say_all(
            [
                "Offline (MINIBRAIN_OFFLINE=1): on a connected machine, pull the new image and docker save it, then "
                "docker load it on this host and run it with the same flags.",
                f"How: {CARRY_DOCS}",
            ]
        )
        return 0
    target = version or latest_release()
    done = current(target, version is not None)
    if done:
        say_all([done])
        return 0
    say_all([*notes(target), *docker_lines(target)])
    return 0


def upgrade_uv_tool(version: str | None, folder: Path | None) -> int:
    if folder is None and offline():
        say_all(offline_lines("minibrain upgrade fetches nothing"))
        return 1
    target = wheel_target(folder, version) if folder else version or latest_release()
    done = current(target, version is not None)
    if done:
        say_all([done])
        return 0
    say_all([f"Upgrading minibrain {running()} to {target}.", *notes(target)])
    code = run_from_wheels(folder, target) if folder else run_installer(target)
    if code != 0:
        raise UpgradeError(f"the upgrade to {target} failed (exit code {code}); {running()} is still installed")
    say_all(["", *restart_lines(target)])
    return 0


def upgrade(version: str | None, folder: Path | None) -> int:
    asked = version.removeprefix("v") if version else None
    install = detect()
    if install.kind == "docker":
        return upgrade_docker(asked)
    if install.kind == "editable":
        say_all(editable_lines(install))
        return 0
    if install.kind == "pip":
        say_all(pip_lines(install, asked, folder))
        return 0
    return upgrade_uv_tool(asked, folder)


def check() -> int:
    code, lines = check_lines()
    say_all(lines)
    return code


def upgrade_command(version: str | None, folder: Path | None, checking: bool = False) -> int:
    try:
        return check() if checking else upgrade(version, folder)
    except UpgradeError as error:
        print(f"minibrain upgrade: {error}", file=sys.stderr, flush=True)
        return 1
