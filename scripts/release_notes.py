import argparse
import datetime
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
SERVER = "https://github.com"
REPO = "getminibrain/minibrain"
SITE = "https://getminibrain.com"
DOCS = f"{SITE}/docs"
CHANGELOG_PAGE = f"{SITE}/docs/changelog"
OIDC_ISSUER = "https://token.actions.githubusercontent.com"
HEADER = re.compile(r"^(?P<kind>[a-z]+)(?:\((?P<scope>[^)]+)\))?(?P<breaking>!)?: (?P<summary>.+)$")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
BREAKING = "Breaking changes"
OTHER = "Other changes"
SECTIONS = {
    "feat": "Features",
    "fix": "Fixes",
    "perf": "Performance",
    "refactor": "Refactoring",
    "docs": "Documentation",
    "build": "Build",
    "ci": "CI",
    "test": "Tests",
    "style": "Style",
    "chore": "Chores",
    "revert": "Reverts",
}
ORDER = [BREAKING, *SECTIONS.values(), OTHER]
FIELD = "\x1f"
RECORD = "\x1e"
UNRELEASED = "## Unreleased"
VERSION_TEXT = r"\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?"
RELEASE_HEADING = re.compile(
    rf"^## (?:\[(?P<linked>{VERSION_TEXT})\]\((?P<link>[^)\s]+)\)|(?P<plain>{VERSION_TEXT}))"
    r" - (?P<date>\d{4}-\d{2}-\d{2})$"
)
PRERELEASE = re.compile(r"(a|b|rc|\.dev)\d+")
PRERELEASE_TAGS = ("v*a[0-9]*", "v*b[0-9]*", "v*rc[0-9]*", "v*.dev[0-9]*")
GITHUB_LIMIT = 125_000
NOTES_LIMIT = GITHUB_LIMIT - 5_000
HIGHLIGHTS = "Highlights"
ADDED = "Added"
CHANGED = "Changed"
FIXED = "Fixed"
SECURITY = "Security"
ENTRY_SECTIONS = (HIGHLIGHTS, ADDED, CHANGED, FIXED, BREAKING, SECURITY)
REQUIRED_SECTIONS = (ADDED, FIXED, BREAKING)
FEWEST_HIGHLIGHTS = 2
MOST_HIGHLIGHTS = 5
DRAFTED = {"Features": ADDED, "Fixes": FIXED, "Performance": CHANGED, BREAKING: BREAKING}
SECURITY_SCOPES = frozenset({"security", "auth", "sign-in", "access", "keys", "secrets", "audit", "encryption", "tls"})
INTERNAL_SCOPES = frozenset({"e2e", "handbook", "dev", "roadmap", "product", "ci", "test", "tests"})
SUBSECTION = "### "
IMAGE_PATH = re.compile(r"\b(?P<attribute>src|srcset)=\"(?P<path>docs/[^\"]+)\"")
SCREENSHOT = re.compile(r"\b(?:src|srcset)=\"(?P<path>docs/assets/screenshots/[^\"]+)\"")
THEMES = ("-light.", "-dark.")


@dataclass(frozen=True)
class Change:
    sha: str
    section: str
    scope: str | None
    summary: str

    def render(self) -> str:
        scope = f"**{self.scope}:** " if self.scope else ""
        return f"- {scope}{self.summary} ({self.sha})"

    def render_linked(self, repo: str) -> str:
        scope = f"**{self.scope}:** " if self.scope else ""
        return f"- {scope}{self.summary} ([{self.sha}]({SERVER}/{repo}/commit/{self.sha}))"


@dataclass(frozen=True)
class Release:
    version: str
    date: datetime.date
    notes: str
    link: str | None = None


def releases(text: str) -> list[Release]:
    found: list[Release] = []
    heading: tuple[str, datetime.date, str | None] | None = None
    lines: list[str] = []

    def close() -> None:
        if heading is not None:
            found.append(Release(heading[0], heading[1], "\n".join(lines).strip(), heading[2]))

    for number, line in enumerate(text.splitlines(), start=1):
        if not line.startswith("## "):
            lines.append(line)
            continue
        close()
        lines = []
        if line == UNRELEASED:
            heading = None
            continue
        match = RELEASE_HEADING.match(line)
        if match is None:
            raise ValueError(f"CHANGELOG.md line {number}: expected '## [X.Y.Z](link) - YYYY-MM-DD' or '{UNRELEASED}'")
        try:
            heading = (match["linked"] or match["plain"], datetime.date.fromisoformat(match["date"]), match["link"])
        except ValueError as error:
            raise ValueError(f"CHANGELOG.md line {number}: {error}") from error
    close()
    return found


def release_link(version: str, repo: str = REPO) -> str:
    return f"{SERVER}/{repo}/releases/tag/v{version}"


def release_heading(version: str, date: datetime.date, repo: str = REPO) -> str:
    return f"## [{version}]({release_link(version, repo)}) - {date.isoformat()}"


def unreleased(text: str) -> str | None:
    lines: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line == UNRELEASED
        elif inside:
            lines.append(line)
    return "\n".join(lines).strip() or None


def highlights(version: str, path: Path = CHANGELOG) -> str | None:
    if not path.exists():
        return None
    text = path.read_text()
    entry = next((release for release in releases(text) if release.version == version), None)
    if entry is not None:
        return entry.notes
    return unreleased(text) if PRERELEASE.search(version) else None


def missing_notes(version: str, path: Path = CHANGELOG) -> str | None:
    if highlights(version, path) is not None:
        return None
    entry = f"## {version} - YYYY-MM-DD"
    if PRERELEASE.search(version):
        return f"{path.name} has no '{entry}' entry and nothing under '{UNRELEASED}': a pre-release shows one of them"
    return f"{path.name} has no '{entry}' entry: write one before releasing"


def parse(sha: str, subject: str, body: str = "") -> Change:
    found = HEADER.match(subject.strip())
    if found is None or found["kind"] not in SECTIONS:
        section = BREAKING if BREAKING_FOOTER.search(body) else OTHER
        return Change(sha, section, None, subject.strip())
    breaking = bool(found["breaking"]) or bool(BREAKING_FOOTER.search(body))
    section = BREAKING if breaking else SECTIONS[found["kind"]]
    return Change(sha, section, found["scope"], found["summary"].strip())


def git(*args: str, cwd: Path = ROOT, check: bool = True) -> str:
    executable = shutil.which("git")
    if executable is None:
        raise RuntimeError("git is not installed")
    done = subprocess.run([executable, *args], cwd=cwd, capture_output=True, text=True, check=False)
    if check and done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout if done.returncode == 0 else ""


def previous_tag(ref: str, cwd: Path = ROOT, *, stable: bool = False) -> str | None:
    skipped = [option for pattern in PRERELEASE_TAGS for option in ("--exclude", pattern)] if stable else []
    found = git(
        "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", *skipped, f"{ref}^", cwd=cwd, check=False
    ).strip()
    return found or None


def changes(ref: str, since: str | None, cwd: Path = ROOT) -> list[Change]:
    span = f"{since}..{ref}" if since else ref
    log = git("log", "--no-merges", f"--format=%h{FIELD}%s{FIELD}%b{RECORD}", span, cwd=cwd)
    records = [record.strip("\n") for record in log.split(RECORD) if record.strip()]
    return [parse(*record.split(FIELD, 2)) for record in records]


def drafted_section(change: Change) -> str | None:
    if change.scope in INTERNAL_SCOPES or change.section not in DRAFTED:
        return None
    if change.section != BREAKING and change.scope in SECURITY_SCOPES:
        return SECURITY
    return DRAFTED[change.section]


def drafted(found: list[Change]) -> dict[str, list[Change]]:
    grouped: dict[str, list[Change]] = {name: [] for name in ENTRY_SECTIONS if name != HIGHLIGHTS}
    for change in found:
        section = drafted_section(change)
        if section is not None:
            grouped[section].append(change)
    return grouped


def draft(found: list[Change], since: str | None, repo: str = REPO) -> str:
    grouped = drafted(found)
    lines = [UNRELEASED, "", f"### {HIGHLIGHTS}", ""]
    for section, entries in grouped.items():
        if entries:
            lines += [f"### {section}", "", *(change.render_linked(repo) for change in entries), ""]
    left = len(found) - sum(len(entries) for entries in grouped.values())
    counted = f"since {since}" if since else "in the history"
    lines.append(f"{len(found)} commits {counted}; the {left} that users do not see are left out.")
    return "\n".join(lines) + "\n"


def entry_sections(notes: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in notes.splitlines():
        if line.startswith(SUBSECTION):
            current = found.setdefault(line.removeprefix(SUBSECTION).strip(), [])
        elif current is not None and line.startswith("- "):
            current.append(line)
    return found


def themed_twin(path: str) -> str | None:
    light, dark = THEMES
    if light in path:
        return path.replace(light, dark)
    return path.replace(dark, light) if dark in path else None


def screenshot_problems(notes: str, root: Path) -> list[str]:
    problems: list[str] = []
    shown = {match["path"] for match in SCREENSHOT.finditer(notes)}
    for path in sorted(shown):
        twin = themed_twin(path)
        if not (root / path).is_file():
            problems.append(f"{path} is not in the repository")
        if twin is None:
            problems.append(f"{path} names no theme: show a -light and -dark pair")
        elif twin not in shown and not (root / twin).is_file():
            problems.append(f"{path} has no {twin} for the other theme")
    return problems


def entry_of(version: str, text: str) -> tuple[Release | None, str | None]:
    entry = next((found for found in releases(text) if found.version == version), None)
    return entry, entry.notes if entry is not None else unreleased(text)


def entry_problems(version: str, text: str, root: Path, repo: str = REPO) -> list[str]:
    entry, notes = entry_of(version, text)
    where = f"## {version}" if entry is not None else UNRELEASED
    if notes is None:
        return [f"CHANGELOG.md has nothing under '{UNRELEASED}' or '## {version}'"]
    problems: list[str] = []
    if entry is not None and entry.link != release_link(version, repo):
        problems.append(f"'{where}' should link its GitHub release: {release_heading(version, entry.date, repo)}")
    sections = entry_sections(notes)
    allowed = ", ".join(ENTRY_SECTIONS)
    problems += [f"'{where}' has '### {name}': use {allowed}" for name in sections if name not in ENTRY_SECTIONS]
    shown = len(sections.get(HIGHLIGHTS, []))
    if HIGHLIGHTS in sections and not FEWEST_HIGHLIGHTS <= shown <= MOST_HIGHLIGHTS:
        problems.append(f"'{where}' has {shown} highlights: write {FEWEST_HIGHLIGHTS} to {MOST_HIGHLIGHTS}")
    return problems + screenshot_problems(notes, root)


def missing_sections(notes: str, found: list[Change], since: str | None) -> list[str]:
    present = entry_sections(notes)
    counted = f"since {since}" if since else "so far"
    problems: list[str] = []
    for section, entries in drafted(found).items():
        if section in REQUIRED_SECTIONS and entries and section not in present:
            listed = ", ".join(change.sha for change in entries[:5])
            problems.append(f"{len(entries)} commits {counted} belong under '### {section}', missing: {listed}")
    return problems


def check(version: str, ref: str, path: Path = CHANGELOG, repo: str = REPO, cwd: Path = ROOT) -> list[str]:
    if PRERELEASE.search(version):
        return []
    text = path.read_text()
    problems = entry_problems(version, text, path.parent, repo)
    _, notes = entry_of(version, text)
    if notes is None:
        return problems
    since = previous_tag(ref, cwd, stable=True)
    return problems + missing_sections(notes, changes(ref, since, cwd), since)


def changelog_link(version: str, repo: str) -> str:
    if PRERELEASE.search(version):
        return f"{SERVER}/{repo}/blob/v{version}/CHANGELOG.md"
    return f"{CHANGELOG_PAGE}#v{version}"


def install_lines(version: str, repo: str, image: str) -> list[str]:
    files = f"{SERVER}/{repo}/releases/download/v{version}"
    guide = f"{DOCS}/install/requirements#choose-how-to-install"
    wheel_name = f"minibrain-{version}-py3-none-any.whl"
    wheel = f"{files}/{wheel_name}"
    identity = f"--certificate-identity {SERVER}/{repo}/.github/workflows/release.yml@refs/tags/v{version}"
    issuer = f"--certificate-oidc-issuer {OIDC_ISSUER}"
    return [
        "## Install",
        "",
        f"- Installer: `curl -LsSf {files}/install.sh | MINIBRAIN_VERSION={version} sh`",
        f"- PyPI: `uv tool install --python 3.12 minibrain=={version}`",
        f"- Wheel: `uv tool install --python 3.12 {wheel}`",
        f"- Docker, CPU: `docker run -p 127.0.0.1:8000:8000 -v minibrain-data:/data {image}:{version}`",
        f"- Docker, NVIDIA CUDA 13.2: `{image}:{version}-cuda`",
        "",
        "## Verify",
        "",
        "Every file has a Sigstore bundle (`<file>.sigstore.json`) and every image a signature, signed keyless by this",
        "release's workflow run. With [cosign](https://docs.sigstore.dev/cosign/system_config/installation/):",
        "",
        f"- Files: `cosign verify-blob --bundle SHA256SUMS.sigstore.json {identity} {issuer} SHA256SUMS`, then",
        "  `sha256sum --check --ignore-missing SHA256SUMS`",
        f"- Images: `cosign verify {identity} {issuer} {image}:{version}`",
        f"- PyPI: `uvx pypi-attestations verify pypi --repository {SERVER}/{repo} pypi:{wheel_name}`",
        f"- Provenance: `gh attestation verify <file or oci://{image}:{version}> --repo {repo}`",
        f"- Offline and air-gapped: [Verify a release]({DOCS}/install/verify-release)",
        "",
        f"Guide: [Installation]({guide})",
    ]


def commit_lines(found: list[Change]) -> list[str]:
    lines: list[str] = []
    for section in ORDER:
        entries = [change.render() for change in found if change.section == section]
        if entries:
            lines += [f"### {section}", "", *entries, ""]
    return lines or ["No commits.", ""]


def absolute_images(notes: str, version: str, repo: str) -> str:
    raw = f"https://raw.githubusercontent.com/{repo}/v{version}"
    return IMAGE_PATH.sub(lambda match: f'{match["attribute"]}="{raw}/{match["path"]}"', notes)


def render(
    found: list[Change], *, version: str, since: str | None, repo: str, image: str, notes: str | None = None
) -> str:
    shown = absolute_images(notes, version, repo) if notes else None
    head = ["## What's new", "", shown, "", f"[Changelog]({changelog_link(version, repo)})", ""] if shown else []
    head += install_lines(version, repo, image)
    head += ["", f"## Changes since {since}" if since else "## Changes", ""]
    tail = [f"**Full changelog**: {SERVER}/{repo}/compare/{since}...v{version}", ""] if since else []
    body = "\n".join([*head, *commit_lines(found), *tail])
    if len(body) <= NOTES_LIMIT:
        return body
    shortened = [f"{len(found)} commits, too many to list here: GitHub takes up to {GITHUB_LIMIT:,} characters.", ""]
    return "\n".join([*head, *shortened, *tail])


def write_notes(args: argparse.Namespace) -> int:
    problem = missing_notes(args.version, args.changelog)
    if problem is not None:
        sys.stderr.write(f"{problem}\n")
        return 1
    notes = highlights(args.version, args.changelog)
    since = previous_tag(args.ref, stable=not PRERELEASE.search(args.version))
    body = render(
        changes(args.ref, since), version=args.version, since=since, repo=args.repo, image=args.image, notes=notes
    )
    sys.stdout.write(body)
    return 0


def write_draft(args: argparse.Namespace) -> int:
    since = previous_tag(args.ref, stable=True)
    sys.stdout.write(draft(changes(args.ref, since), since, args.repo))
    return 0


def check_entry(args: argparse.Namespace) -> int:
    if PRERELEASE.search(args.version):
        sys.stdout.write(f"{args.version} is a pre-release: its changelog entry may stay short\n")
        return 0
    problems = check(args.version, args.ref, args.changelog, args.repo)
    if problems:
        sys.stderr.write("".join(f"{problem}\n" for problem in problems))
        return 1
    sys.stdout.write(f"The changelog entry of {args.version} covers every kind of change since the last release\n")
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "notes": write_notes,
    "draft": write_draft,
    "check": check_entry,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Release notes from CHANGELOG.md and Conventional Commits")
    parser.add_argument(
        "command",
        nargs="?",
        choices=tuple(COMMANDS),
        default="notes",
        help="notes (default): the GitHub release body; draft: the changelog sections from the commits since the last "
        "stable release; check: fail a stable release whose entry misses Added, Fixed or Breaking changes",
    )
    parser.add_argument("--version", help="the version being released, without the leading v")
    parser.add_argument("--ref", default="HEAD", help="the commit or tag being released")
    parser.add_argument("--repo", default=REPO, help="owner/name on GitHub")
    parser.add_argument("--image", default="ghcr.io/getminibrain/minibrain", help="the container image name")
    parser.add_argument("--changelog", type=Path, default=CHANGELOG, help="the changelog to take the highlights from")
    args = parser.parse_args(argv)
    if args.command != "draft" and not args.version:
        parser.error(f"{args.command} needs --version")
    try:
        return COMMANDS[args.command](args)
    except ValueError as error:
        sys.stderr.write(f"{error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
