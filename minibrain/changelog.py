import datetime
import re
from collections.abc import Callable
from dataclasses import dataclass
from itertools import takewhile
from pathlib import Path

from minibrain.settings import REPO_ROOT

FILE = "CHANGELOG.md"
SCREENSHOTS = "docs/assets/screenshots"
MOST_HIGHLIGHTS = 5
RELEASE = re.compile(
    r"^## (?:\[(?P<linked>[^\]\s]+)\]\([^)\s]+\)|(?P<plain>[^\s\[]+)) - (?P<date>\d{4}-\d{2}-\d{2})\s*$"
)
UNRELEASED = "## Unreleased"
PRERELEASE = re.compile(r"\d(?:a|b|rc)\d+$")
BULLET = "- "
CONTINUED = "  "
SUBSECTION = "### "
HIGHLIGHTS = "Highlights"
COUNTED = ("Added", "Changed", "Fixed", "Breaking changes", "Security")
TITLED = re.compile(r"^\*\*(?P<title>[^*]+)\*\*\s*(?P<text>.*)$")
DARK_SOURCE = re.compile(r"<source\b[^>]*\bmedia=\"\(prefers-color-scheme: dark\)\"[^>]*>")
IMAGE = re.compile(r"<img\b[^>]*>")
ATTRIBUTE = re.compile(r"\b(?P<name>src|srcset|alt)=\"(?P<value>[^\"]*)\"")
SCREENSHOT_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*\.(?:webp|png|jpg)$")


@dataclass(frozen=True)
class Screenshot:
    light: str
    dark: str
    alt: str


@dataclass(frozen=True)
class Highlight:
    title: str | None
    text: str
    screenshot: Screenshot | None = None


@dataclass(frozen=True)
class Release:
    version: str
    date: datetime.date | None
    summary: str | None
    highlights: list[Highlight]
    counts: dict[str, int]


def bundled() -> Path:
    packaged = Path(__file__).resolve().parent / FILE
    return packaged if packaged.is_file() else REPO_ROOT / FILE


def screenshot_file(name: str, changelog: Path | None = None) -> Path | None:
    if not SCREENSHOT_NAME.match(name):
        return None
    found = (changelog or bundled()).parent / SCREENSHOTS / name
    return found if found.is_file() else None


def version_of(heading: str) -> str | None:
    found = RELEASE.match(heading)
    return None if found is None else found["linked"] or found["plain"]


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


def subsections(lines: list[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in lines:
        if line.startswith(SUBSECTION):
            current = found.setdefault(line.removeprefix(SUBSECTION).strip(), [])
        elif current is not None:
            current.append(line)
    return found


def items(lines: list[str]) -> list[list[str]]:
    found: list[list[str]] = []
    for line in lines:
        if line.startswith(BULLET):
            found.append([line.removeprefix(BULLET)])
        elif found and (line.startswith(CONTINUED) or not line.strip()):
            found[-1].append(line.strip())
        elif line.strip():
            break
    return found


def attributes(tag: str) -> dict[str, str]:
    return {match["name"]: match["value"] for match in ATTRIBUTE.finditer(tag)}


def screenshot_name(path: str | None) -> str | None:
    if path is None or not path.startswith(f"{SCREENSHOTS}/"):
        return None
    name = path.removeprefix(f"{SCREENSHOTS}/")
    return name if SCREENSHOT_NAME.match(name) else None


def screenshot(markup: str) -> Screenshot | None:
    source = DARK_SOURCE.search(markup)
    image = IMAGE.search(markup)
    if source is None or image is None:
        return None
    light = screenshot_name(attributes(image[0]).get("src"))
    dark = screenshot_name(attributes(source[0]).get("srcset"))
    if light is None or dark is None:
        return None
    return Screenshot(light=light, dark=dark, alt=attributes(image[0]).get("alt", ""))


def highlight(lines: list[str]) -> Highlight:
    words = [line for line in lines if line and not line.startswith("<")]
    markup = " ".join(line for line in lines if line.startswith("<"))
    text = " ".join(words)
    titled = TITLED.match(text)
    if titled is None:
        return Highlight(title=None, text=text, screenshot=screenshot(markup))
    return Highlight(
        title=titled["title"].strip().rstrip("."), text=titled["text"].strip(), screenshot=screenshot(markup)
    )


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
    heading, lines = found
    paragraphs, _ = blocks(list(takewhile(lambda line: not line.startswith(SUBSECTION), lines)))
    parts = subsections(lines)
    listed = {name: len(items(parts.get(name, []))) for name in COUNTED}
    if HIGHLIGHTS in parts:
        chosen = [highlight(item) for item in items(parts[HIGHLIGHTS])]
    else:
        chosen = [Highlight(title=None, text=bullet) for bullet in blocks(lines)[1]]
    summary = paragraphs[0] if paragraphs else None
    counts = {name: count for name, count in listed.items() if count}
    return Release(version, released_on(heading), summary, chosen[:MOST_HIGHLIGHTS], counts)


def heads(version: str) -> Callable[[str], bool]:
    def opens(line: str) -> bool:
        return version_of(line) == version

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
