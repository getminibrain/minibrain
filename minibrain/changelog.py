import datetime
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from minibrain.settings import REPO_ROOT

FILE = "CHANGELOG.md"
MOST_HIGHLIGHTS = 5
RELEASE = re.compile(r"^## (?P<version>\S+) - (?P<date>\d{4}-\d{2}-\d{2})\s*$")
UNRELEASED = "## Unreleased"
PRERELEASE = re.compile(r"\d(?:a|b|rc)\d+$")
BULLET = "- "
CONTINUED = "  "


@dataclass(frozen=True)
class Release:
    version: str
    date: datetime.date | None
    summary: str | None
    highlights: list[str]


def bundled() -> Path:
    packaged = Path(__file__).resolve().parent / FILE
    return packaged if packaged.is_file() else REPO_ROOT / FILE


def section(text: str, opens: Callable[[str], bool]) -> tuple[str, list[str]] | None:
    found: tuple[str, list[str]] | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            if found is not None:
                return found
            if opens(line):
                found = (line, [])
        elif found is not None:
            found[1].append(line)
    return found


def blocks(lines: list[str]) -> tuple[list[str], list[str]]:
    paragraphs: list[str] = []
    bullets: list[str] = []
    current: list[str] | None = None
    for line in lines:
        if line.startswith(BULLET):
            bullets.append(line.removeprefix(BULLET).strip())
            current = bullets
        elif line.startswith(CONTINUED) and line.strip() and current is bullets and bullets:
            bullets[-1] = f"{bullets[-1]} {line.strip()}"
        elif not line.strip() or line.startswith("#"):
            current = None
        elif current is paragraphs and paragraphs:
            paragraphs[-1] = f"{paragraphs[-1]} {line.strip()}"
        else:
            paragraphs.append(line.strip())
            current = paragraphs
    return paragraphs, bullets


def released_on(heading: str) -> datetime.date | None:
    found = RELEASE.match(heading)
    if found is None:
        return None
    try:
        return datetime.date.fromisoformat(found["date"])
    except ValueError:
        return None


def summarised(version: str, found: tuple[str, list[str]] | None) -> Release | None:
    if found is None:
        return None
    paragraphs, bullets = blocks(found[1])
    return Release(version, released_on(found[0]), paragraphs[0] if paragraphs else None, bullets[:MOST_HIGHLIGHTS])


def heads(version: str) -> Callable[[str], bool]:
    def opens(line: str) -> bool:
        found = RELEASE.match(line)
        return found is not None and found["version"] == version

    return opens


def release(text: str, version: str) -> Release | None:
    return summarised(version, section(text, heads(version)))


def upcoming(text: str, version: str) -> Release | None:
    return summarised(version, section(text, lambda line: line.rstrip() == UNRELEASED))


def running_release(version: str | None, path: Path | None = None) -> Release | None:
    source = path or bundled()
    if version is None or not source.is_file():
        return None
    text = source.read_text(encoding="utf-8")
    found = release(text, version)
    if found is None and PRERELEASE.search(version):
        return upcoming(text, version)
    return found
