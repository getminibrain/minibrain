import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

WEB_DIR = "web"
DIST_DIR = "web/dist"
PACKAGED_DIR = "minibrain/web"
BUILD_INFO = "minibrain/build.json"
SDIST_METADATA = "PKG-INFO"
NOTICES = "THIRD_PARTY_NOTICES.md"
PACKAGED_NOTICES = "minibrain/THIRD_PARTY_NOTICES.md"
NOTICES_MODULE = "scripts.third_party_notices"
NOTICES_COMMAND = f"uv run --no-project python -m {NOTICES_MODULE}"
WEB_MODULES = "web/node_modules"
CHANGELOG = "CHANGELOG.md"
SCREENSHOT = re.compile(r"docs/assets/screenshots/[a-z0-9][a-z0-9-]*\.(?:webp|png|jpg)")


def notices_file(root: Path) -> str:
    found = root / NOTICES
    if not found.is_file():
        raise RuntimeError(f"{NOTICES} is missing; write it from the lockfiles first: {NOTICES_COMMAND}")
    return str(found)


def write_notices(root: Path) -> None:
    if (root / NOTICES).is_file() or not (root / WEB_MODULES).is_dir():
        return
    subprocess.run([sys.executable, "-m", NOTICES_MODULE], cwd=root, check=True)


def changelog_screenshots(root: Path) -> list[str]:
    changelog = root / CHANGELOG
    found = sorted(set(SCREENSHOT.findall(changelog.read_text(encoding="utf-8")))) if changelog.is_file() else []
    missing = [path for path in found if not (root / path).is_file()]
    if missing:
        raise RuntimeError(f"{CHANGELOG} shows screenshots that are not in the repository: {', '.join(missing)}")
    return found


class CustomBuildHook(BuildHookInterface):
    info_folder: Path | None = None

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        if version == "editable":
            return
        root = Path(self.root)
        from_sdist = (root / SDIST_METADATA).is_file()
        if not from_sdist:
            self.build_web(root / WEB_DIR)
        if not (root / DIST_DIR / "index.html").is_file():
            raise RuntimeError("web/dist is missing; install pnpm so the build can produce it")
        if not from_sdist:
            write_notices(root)
        notices = notices_file(root)
        sdist = self.target_name == "sdist"
        build_data["force_include"][str(root / DIST_DIR)] = DIST_DIR if sdist else PACKAGED_DIR
        build_data["force_include"][notices] = NOTICES if sdist else PACKAGED_NOTICES
        if not sdist:
            for path in changelog_screenshots(root):
                build_data["force_include"][str(root / path)] = f"minibrain/{path}"
        if not from_sdist:
            build_data["force_include"][self.build_info(root)] = BUILD_INFO

    def build_info(self, root: Path) -> str:
        commit = os.environ.get("MINIBRAIN_BUILD_COMMIT", "").strip() or self.git_commit(root)
        folder = Path(tempfile.mkdtemp(prefix="minibrain-build-"))
        self.info_folder = folder
        target = folder / "build.json"
        target.write_text(json.dumps({"commit": commit or None, "built_at": datetime.now(UTC).isoformat()}))
        return str(target)

    def finalize(self, version: str, build_data: dict[str, Any], artifact_path: str) -> None:
        if self.info_folder is not None:
            shutil.rmtree(self.info_folder, ignore_errors=True)
            self.info_folder = None

    def git_commit(self, root: Path) -> str | None:
        git = shutil.which("git")
        found = subprocess.run([git, "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True) if git else None
        return found.stdout.strip() if found and found.returncode == 0 else None

    def build_web(self, web: Path) -> None:
        pnpm = shutil.which("pnpm")
        if pnpm is None:
            self.app.display_warning("pnpm not found; packaging the existing web/dist as it is")
            return
        subprocess.run([pnpm, "install", "--frozen-lockfile"], cwd=web, check=True)
        subprocess.run([pnpm, "build"], cwd=web, check=True)
