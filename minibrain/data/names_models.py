import json
import logging
import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

import regex

NAMES_FOLDER = "pii"
MANIFESTS = Path(__file__).with_name("names_models.json")
LARGE = "en_core_web_lg"
SMALL = "en_core_web_sm"
PREFERENCE = (LARGE, SMALL)
MODEL_ENV = "MINIBRAIN_PII_MODEL"
NO_MODEL = "none"
Source = Literal["download", "environment"]
DOWNLOADED: Source = "download"
ENVIRONMENT: Source = "environment"
MODEL_NAME = regex.compile(r"[A-Za-z_][A-Za-z0-9_]*")
READY_FILES = ("config.cfg", "meta.json")
STAGING_SUFFIX = ".download"

log = logging.getLogger("minibrain.data")


@dataclass(frozen=True)
class NamesChoice:
    name: str
    repo: str
    revision: str
    version: str
    files: tuple[dict[str, Any], ...]

    @property
    def size_bytes(self) -> int:
        return sum(int(entry["size"]) for entry in self.files)

    @property
    def recommended(self) -> bool:
        return self.name == LARGE


@dataclass(frozen=True)
class NamesModel:
    name: str
    path: Path
    version: str | None
    source: Source


@cache
def names_choices() -> dict[str, NamesChoice]:
    found = json.loads(MANIFESTS.read_text())
    return {
        name: NamesChoice(name, item["repo"], item["revision"], item["version"], tuple(item["files"]))
        for name, item in found.items()
    }


def names_choice(name: str) -> NamesChoice | None:
    return names_choices().get(name)


def names_folder(home: Path) -> Path:
    return home / NAMES_FOLDER


def choice_folder(home: Path, name: str) -> Path:
    return names_folder(home) / name


def staging_folder(home: Path, name: str) -> Path:
    return names_folder(home) / f".{name}{STAGING_SUFFIX}"


def ready(folder: Path) -> bool:
    return all((folder / name).is_file() for name in READY_FILES)


def version_of(folder: Path) -> str | None:
    try:
        found = json.loads((folder / "meta.json").read_text())
    except (OSError, ValueError):
        return None
    return str(found.get("version")) if isinstance(found, dict) and found.get("version") else None


def names_off() -> bool:
    return os.environ.get(MODEL_ENV, "").strip().lower() == NO_MODEL


def chosen_by_environment() -> str | None:
    wanted = os.environ.get(MODEL_ENV, "").strip()
    return wanted if wanted and wanted.lower() != NO_MODEL else None


@cache
def warn_unusable(wanted: str, folder: str) -> None:
    log.warning("%s=%s: no spaCy pipeline in %s, so names and places are not looked for", MODEL_ENV, wanted, folder)


def folder_named(home: Path | None, wanted: str) -> Path | None:
    if "/" in wanted or wanted.startswith(("~", ".")):
        return Path(wanted).expanduser()
    if home is not None and MODEL_NAME.fullmatch(wanted):
        return choice_folder(home, wanted)
    return None


def found_model(folder: Path, source: Source) -> NamesModel:
    return NamesModel(folder.name, folder, version_of(folder), source)


def names_model(home: Path | None) -> NamesModel | None:
    if names_off():
        return None
    wanted = chosen_by_environment()
    if wanted is not None:
        folder = folder_named(home, wanted)
        if folder is None or not ready(folder):
            warn_unusable(wanted, str(folder or wanted))
            return None
        return found_model(folder, ENVIRONMENT)
    if home is None:
        return None
    for name in PREFERENCE:
        folder = choice_folder(home, name)
        if ready(folder):
            return found_model(folder, DOWNLOADED)
    return None


def downloaded(home: Path, name: str) -> bool:
    return ready(choice_folder(home, name))
