import argparse
import re
import sys
import tarfile
import zipfile
from pathlib import Path

WHEEL_FILES = [
    r"minibrain/.+\.py",
    r"minibrain/build\.json",
    r"minibrain/CHANGELOG\.md",
    r"minibrain/THIRD_PARTY_NOTICES\.md",
    r"minibrain/auth/common_passwords\.(txt|LICENSE)",
    r"minibrain/catalog/catalog\.json",
    r"minibrain/data/names_models\.json",
    r"minibrain/presets/[a-z_]+\.yaml",
    r"minibrain/tasks/[a-z0-9_-]+/[a-z0-9_.-]+\.jsonl",
    r"minibrain/registry/migrations/script\.py\.mako",
    r"minibrain/demo_data/demo_[a-z0-9_]+\.(csv|parquet|jsonl)",
    r"minibrain/demo_data/demo_shop\.sqlite",
    r"minibrain/demo_data/demo_hr_policies/[a-z0-9-]+\.md",
    r"minibrain/docs/assets/screenshots/[a-z0-9-]+\.(webp|png|jpg)",
    r"minibrain/web/(index\.html|favicon\.ico)",
    r"minibrain/web/assets/[A-Za-z0-9_.-]+\.(js|css|svg|woff2?)",
    r"minibrain-[^/]+\.dist-info/(METADATA|WHEEL|RECORD|entry_points\.txt|licenses/LICENSE)",
]
SDIST_TOP = {
    ".dockerignore",
    ".gitignore",
    ".python-version",
    ".shellcheckrc",
    "CHANGELOG.md",
    "CLA.md",
    "CONTRIBUTING.md",
    "Dockerfile",
    "LICENSE",
    "PKG-INFO",
    "README.md",
    "ROADMAP.md",
    "SECURITY.md",
    "THIRD_PARTY_NOTICES.md",
    "compose.yaml",
    "hatch_build.py",
    "install.sh",
    "mise.toml",
    "pyproject.toml",
    "uv.lock",
}
SDIST_FOLDERS = {".github", "demo_data", "deploy", "docs", "handbook", "minibrain", "scripts", "tests", "web"}
FORBIDDEN_PARTS = re.compile(
    r"^(\.env(\.(?!example$).+)?|\.minibrain.*|\.gates|\.e2e|\.venv|venv|node_modules|\.git|\.claude|__pycache__"
    r"|\.pytest_cache|\.ruff_cache|\.names-models|id_rsa|id_ed25519|id_ecdsa|master\.key|\.pypirc|\.npmrc|\.netrc"
    r"|credentials(\.json)?|minibrain-backup-.*)$"
)
FORBIDDEN_SUFFIXES = re.compile(
    r"\.(db|db-wal|db-shm|sqlite3|key|pem|p12|pfx|jks|log|bak|pyc|tar|tar\.[a-z0-9]+|tgz|zip)$"
)
SQLITE_ALLOWED = re.compile(r"(^|/)demo_data/demo_shop\.sqlite$")
WHEEL_PATTERN = re.compile("|".join(f"(?:{pattern})" for pattern in WHEEL_FILES))


def forbidden(path: str) -> str | None:
    parts = path.split("/")
    for part in parts:
        if FORBIDDEN_PARTS.match(part):
            return f"{path}: {part} must never ship"
    if FORBIDDEN_SUFFIXES.search(path):
        return f"{path}: this kind of file must never ship"
    if path.endswith(".sqlite") and not SQLITE_ALLOWED.search(path):
        return f"{path}: only the demo shop database may ship"
    return None


def wheel_problems(names: list[str]) -> list[str]:
    problems = []
    for name in names:
        if name.endswith("/"):
            continue
        found = forbidden(name)
        if found:
            problems.append(found)
        elif not WHEEL_PATTERN.fullmatch(name):
            problems.append(f"{name}: not a kind of file the wheel ships")
    return problems


def sdist_problems(names: list[str]) -> list[str]:
    problems = []
    for name in names:
        root, _, path = name.partition("/")
        if not root.startswith("minibrain-"):
            problems.append(f"{name}: outside the sdist's minibrain-<version> folder")
            continue
        if not path or path.endswith("/"):
            continue
        found = forbidden(path)
        if found:
            problems.append(found)
            continue
        top = path.split("/", 1)[0]
        if "/" in path and top not in SDIST_FOLDERS:
            problems.append(f"{path}: {top}/ is not a folder the sdist ships")
        elif "/" not in path and path not in SDIST_TOP:
            problems.append(f"{path}: not a top-level file the sdist ships")
    return problems


def problems_of(path: Path) -> list[str]:
    if path.name.endswith(".whl"):
        with zipfile.ZipFile(path) as wheel:
            return wheel_problems(wheel.namelist())
    if path.name.endswith(".tar.gz"):
        with tarfile.open(path) as sdist:
            links = [member.name for member in sdist.getmembers() if member.issym() or member.islnk()]
            return [f"{name}: links must never ship" for name in links] + sdist_problems(sdist.getnames())
    return [f"{path.name}: neither a wheel nor an sdist"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail when a wheel or sdist holds a file it must not ship")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    failed = False
    for path in args.files:
        found = problems_of(path)
        failed = failed or bool(found)
        print(f"{path.name}: {'ok' if not found else f'{len(found)} unexpected files'}")
        for problem in found:
            print(f"  {problem}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
