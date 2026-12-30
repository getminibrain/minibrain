import argparse
import datetime
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from scripts.release_notes import (
    CHANGELOG,
    HIGHLIGHTS,
    PRERELEASE,
    ROOT,
    UNRELEASED,
    check,
    entry_sections,
    git,
    highlights,
    missing_notes,
    release_heading,
    releases,
    unreleased,
)

VERSION = re.compile(r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?:(?P<pre>a|b|rc)(?P<number>\d+))?$")
PRE_RANK = {"a": 0, "b": 1, "rc": 2}
STABLE_RANK = 3
SEMVER_PRERELEASE = re.compile(r"(\d)((?:a|b|rc)\d+)$")
IMAGE = re.escape("ghcr.io/getminibrain/minibrain")
MIGRATIONS = "minibrain/registry/migrations/versions"
MIGRATION = re.compile(r"^(?P<revision>\d{4})_\w+\.py$")
UPGRADE_TEST = "tests/test_upgrades.py"
PREVIOUS = re.compile(r'^PREVIOUS = Release\("(?P<version>[^"]+)", "(?P<revision>\d+)"\)$', re.MULTILINE)
SHOWN_HIGHLIGHTS = 5
EXAMPLES = (
    ".github/ISSUE_TEMPLATE/bug.yml",
    ".github/ISSUE_TEMPLATE/feature_request.yml",
    "docs/install/air-gapped.md",
    "docs/install/compose.md",
    "docs/install/docker.md",
    "docs/install/installer.md",
    "docs/install/machines.md",
    "docs/install/python.md",
    "docs/install/verify-release.md",
    "docs/operate/usage-statistics.md",
    "docs/reference/cli.md",
)


class ReleaseError(Exception):
    pass


def semver(version: str) -> str:
    return SEMVER_PRERELEASE.sub(r"\1-\2", version)


def cuda(version: str) -> str:
    return f"{version}-cuda"


def same(version: str) -> str:
    return version


@dataclass(frozen=True)
class Pin:
    path: str
    pattern: re.Pattern[str]
    value: Callable[[str], str]

    def found(self, root: Path) -> list[str]:
        return [match["value"] for match in self.pattern.finditer((root / self.path).read_text())]

    def write(self, root: Path, version: str) -> None:
        file = root / self.path
        text, count = self.pattern.subn(lambda match: swap(match, self.value(version)), file.read_text())
        if count == 0:
            raise ReleaseError(f"{self.path}: no line matches {self.pattern.pattern}")
        file.write_text(text)


def swap(match: re.Match[str], value: str) -> str:
    start, end = match.span("value")
    whole = match.group(0)
    offset = match.start()
    return whole[: start - offset] + value + whole[end - offset :]


PINS = (
    Pin("pyproject.toml", re.compile(r'^version = "(?P<value>[^"]+)"$', re.MULTILINE), same),
    Pin("uv.lock", re.compile(r'^name = "minibrain"\nversion = "(?P<value>[^"]+)"$', re.MULTILINE), same),
    Pin("deploy/helm/minibrain/Chart.yaml", re.compile(r"^version: (?P<value>\S+)$", re.MULTILINE), semver),
    Pin("deploy/helm/minibrain/Chart.yaml", re.compile(r'^appVersion: "(?P<value>[^"]+)"$', re.MULTILINE), same),
    Pin(
        "deploy/helm/minibrain/values-airgapped.yaml",
        re.compile(r"^image:\n(?:  .*\n)*?  tag: (?P<value>\S+)$", re.MULTILINE),
        cuda,
    ),
    Pin("deploy/compose/compose.yaml", re.compile(rf"\$\{{MINIBRAIN_IMAGE:-{IMAGE}:(?P<value>[^}}]+)\}}"), cuda),
    Pin("deploy/compose/.env.example", re.compile(rf"^MINIBRAIN_IMAGE={IMAGE}:(?P<value>\S+)$", re.MULTILINE), cuda),
    Pin(
        "web/openapi.json",
        re.compile(r'^  "info": \{\n    "title": "minibrain",\n    "version": "(?P<value>[^"]+)"$', re.MULTILINE),
        same,
    ),
)


def order(version: str) -> tuple[int, int, int, int, int]:
    found = VERSION.match(version)
    if found is None:
        raise ReleaseError(f"{version} is not a release version: use X.Y.Z, or X.Y.ZrcN, X.Y.ZbN or X.Y.ZaN")
    rank = PRE_RANK[found["pre"]] if found["pre"] else STABLE_RANK
    return (int(found["major"]), int(found["minor"]), int(found["patch"]), rank, int(found["number"] or 0))


def stable(version: str) -> bool:
    return PRERELEASE.search(version) is None


def current(root: Path) -> str:
    [version] = PINS[0].found(root)
    return version


def stable_before(changelog: str, version: str) -> list[str]:
    older = [entry.version for entry in releases(changelog) if stable(entry.version)]
    return sorted((found for found in older if order(found) < order(version)), key=order, reverse=True)


def previous_release(changelog: str, version: str) -> str | None:
    return next(iter(stable_before(changelog, version)), None)


def upgrade_test(root: Path) -> tuple[str, str]:
    found = PREVIOUS.search((root / UPGRADE_TEST).read_text())
    if found is None:
        raise ReleaseError(f'{UPGRADE_TEST} has no line \'PREVIOUS = Release("X.Y.Z", "NNNN")\'')
    return found["version"], found["revision"]


def revisions(names: list[str]) -> list[str]:
    return sorted(match["revision"] for name in names if (match := MIGRATION.match(Path(name).name)))


def own_revisions(root: Path) -> list[str]:
    return revisions([file.name for file in (root / MIGRATIONS).iterdir()])


def tagged(root: Path, version: str) -> bool:
    return bool(git("tag", "--list", f"v{version}", cwd=root, check=False).strip())


def upgrade_start(root: Path, changelog: str, version: str) -> str | None:
    head = own_revisions(root)[-1]
    older = stable_before(changelog, version)
    return next((found for found in older if newest_revision(root, found) != head), None)


def upgrade_problems(root: Path, version: str, changelog: str) -> list[str]:
    previous, revision = upgrade_test(root)
    entries = {entry.version for entry in releases(changelog)}
    problems: list[str] = []
    if previous not in entries or not stable(previous):
        problems.append(f"{UPGRADE_TEST}: PREVIOUS names {previous}, which is not a stable release in CHANGELOG.md")
    elif order(previous) > order(version):
        problems.append(f"{UPGRADE_TEST}: PREVIOUS names {previous}, newer than {version}")
    newest = previous_release(changelog, version)
    if newest is not None and previous in entries and order(previous) < order(newest) and tagged(root, newest):
        start = upgrade_start(root, changelog, version)
        if start is not None and order(previous) < order(start):
            problems.append(f"{UPGRADE_TEST}: PREVIOUS names {previous}; start it from {start} (upgrade-from {start})")
    if revision not in own_revisions(root):
        problems.append(f"{UPGRADE_TEST}: PREVIOUS names revision {revision}, which is not in {MIGRATIONS}")
    return problems


def mismatches(root: Path = ROOT) -> list[str]:
    version = current(root)
    try:
        order(version)
    except ReleaseError as error:
        return [f"pyproject.toml: {error}"]
    problems: list[str] = []
    for pin in PINS[1:]:
        found = pin.found(root)
        expected = pin.value(version)
        if not found:
            problems.append(f"{pin.path}: no line matches {pin.pattern.pattern}")
        problems += [f"{pin.path}: {value}, expected {expected}" for value in found if value != expected]
    changelog = root / CHANGELOG.name
    try:
        problem = missing_notes(version, changelog)
        problems += [problem] if problem else []
        problems += upgrade_problems(root, version, changelog.read_text())
    except (ValueError, ReleaseError) as error:
        problems.append(str(error))
    return problems


def cut_changelog(text: str, version: str, date: datetime.date) -> str:
    if version in {entry.version for entry in releases(text)}:
        return text
    if unreleased(text) is None:
        raise ReleaseError(f"CHANGELOG.md has nothing under '{UNRELEASED}' to become {version}'s entry")
    heading = release_heading(version, date)
    newest = next(iter(releases(text)), None)
    if newest is not None and newest.date > date:
        raise ReleaseError(f"{heading} would be older than {newest.version}, released {newest.date}")
    return re.sub(rf"^{UNRELEASED}$", heading, text, count=1, flags=re.MULTILINE)


def newest_revision(root: Path, version: str) -> str:
    listed = git("ls-tree", "--name-only", f"v{version}", f"{MIGRATIONS}/", cwd=root, check=False)
    found = revisions(listed.split())
    if not found:
        raise ReleaseError(f"no migrations at tag v{version}: fetch the tags (git fetch --tags) and run this again")
    return found[-1]


def start_upgrade_test(root: Path, version: str) -> tuple[str, str]:
    if not stable(version):
        raise ReleaseError(f"the upgrade test starts from a stable release, not {version}")
    revision = newest_revision(root, version)
    file = root / UPGRADE_TEST
    upgrade_test(root)
    line = f'PREVIOUS = Release("{version}", "{revision}")'
    file.write_text(PREVIOUS.sub(line, file.read_text(), count=1))
    return version, revision


def example(version: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\d.]){re.escape(version)}(?!\.?\d|(?:a|b|rc)\d)")


def refresh_examples(root: Path, before: str, after: str) -> dict[str, int]:
    changed: dict[str, int] = {}
    for path in EXAMPLES:
        file = root / path
        text, count = example(before).subn(after, file.read_text())
        if count:
            file.write_text(text)
            changed[path] = count
    return changed


def bump(root: Path, version: str, date: datetime.date) -> list[str]:
    order(version)
    was = current(root)
    if VERSION.match(was) and order(version) < order(was):
        raise ReleaseError(f"{version} is older than {was}, the version in pyproject.toml")
    changelog = root / CHANGELOG.name
    text = changelog.read_text()
    said = [f"Version {was} → {version}"]
    if stable(version):
        problems = check(version, "HEAD", changelog, cwd=root)
        if problems:
            raise ReleaseError("\n".join(["CHANGELOG.md is not ready for a stable release:", *problems]))
        changelog.write_text(cut_changelog(text, version, date))
        said.append(f"CHANGELOG.md: '{UNRELEASED}' is now '{release_heading(version, date)}'")
    elif highlights(version, changelog) is None:
        raise ReleaseError(f"CHANGELOG.md has nothing under '{UNRELEASED}': a pre-release shows it in What's new")
    for pin in PINS:
        pin.write(root, version)
    said.append(f"Set in {', '.join(sorted({pin.path for pin in PINS}))}")
    previous = previous_release(text, version)
    started, _ = upgrade_test(root)
    start = upgrade_start(root, text, version)
    if start is not None and order(started) < order(start):
        moved, revision = start_upgrade_test(root, start)
        said.append(f"{UPGRADE_TEST}: starts from {moved}, revision {revision}; run it, rows may need {moved}'s shape")
    if stable(version) and previous is not None:
        for path, count in refresh_examples(root, previous, version).items():
            said.append(f"{path}: examples of {previous} now name {version} ({count})")
    return said


def what_is_new(root: Path, version: str) -> list[str]:
    shown = entry_sections(highlights(version, root / CHANGELOG.name) or "").get(HIGHLIGHTS, [])
    if not shown:
        return [f"What's new has no '### {HIGHLIGHTS}': write up to {SHOWN_HIGHLIGHTS}, the most important first"]
    return [f"What's new shows these {len(shown)} highlights, in this order:"] + [
        f"  {line[:150]}" for line in shown[:SHOWN_HIGHLIGHTS]
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set the release version everywhere it is pinned, and check it")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="fail when a pinned version, the changelog or the upgrade test disagrees")
    bumping = commands.add_parser("bump", help="set a new version everywhere and, for a stable one, cut the changelog")
    bumping.add_argument("version", help="the new version, such as 0.3.0rc1 or 0.3.0")
    bumping.add_argument("--date", type=datetime.date.fromisoformat, default=datetime.date.today())
    starting = commands.add_parser("upgrade-from", help="start the upgrade test from a stable release once it is out")
    starting.add_argument("version", help="the stable release, such as 0.3.0")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if args.command == "bump":
            said = bump(args.root, args.version, args.date) + what_is_new(args.root, args.version)
        elif args.command == "upgrade-from":
            version, revision = start_upgrade_test(args.root, args.version)
            said = [f"{UPGRADE_TEST}: starts from {version}, revision {revision}"]
        else:
            said = []
    except ReleaseError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    problems = mismatches(args.root)
    sys.stdout.write("".join(f"{line}\n" for line in said))
    if problems:
        sys.stderr.write("".join(f"{problem}\n" for problem in problems))
        return 1
    sys.stdout.write(f"Version {current(args.root)}: the pinned versions, the changelog and the upgrade test agree\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
