import hashlib
import json
import random
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent / "general_mix"
DEFAULT_SHARE = 0.1
MOST_SHARE = 0.5


@dataclass(frozen=True)
class GeneralMix:
    name: str
    version: int
    sha256: str
    source: str
    licence: str

    @property
    def path(self) -> Path:
        return FOLDER / f"{self.name}-{self.version}.jsonl"

    def record(self, rows: int, share: float) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "sha256": self.sha256,
            "source": self.source,
            "licence": self.licence,
            "share": share,
            "rows": rows,
        }


MIX = GeneralMix(
    name="general-chat",
    version=1,
    sha256="e3fa561232b1017e55a17d44b99c7d78dcfb5fa30769cbb334e2accfcb001984",
    source="OpenAssistant/oasst2",
    licence="Apache-2.0",
)


class MixMismatchError(ValueError):
    pass


@cache
def mix_rows() -> tuple[dict[str, str], ...]:
    lines = MIX.path.read_text(encoding="utf-8").splitlines()
    return tuple(json.loads(line) for line in lines if line.strip())


@cache
def mix_digest() -> str:
    return hashlib.sha256(MIX.path.read_bytes()).hexdigest()


def general_rows(task_rows: int, share: float) -> int:
    if share <= 0 or task_rows <= 0:
        return 0
    capped = min(share, MOST_SHARE)
    return min(round(task_rows * capped / (1 - capped)), len(mix_rows()))


def recorded_mix(recipe: dict[str, Any]) -> dict[str, Any] | None:
    found = recipe.get("general_mix")
    if not isinstance(found, dict) or int(found.get("rows") or 0) <= 0:
        return None
    if found.get("sha256") != mix_digest():
        raise MixMismatchError(
            f"this worker carries another release's general instruction mix than {found.get('name')} "
            f"v{found.get('version')}; update it to the coordinator's release"
        )
    return found


def shuffled_rows(seed: int) -> Iterator[dict[str, str]]:
    rows = mix_rows()
    for index in random.Random(seed).sample(range(len(rows)), len(rows)):
        yield rows[index]


def chat_of(row: dict[str, str]) -> tuple[list[dict[str, str]], dict[str, str]]:
    return [{"role": "user", "content": row["prompt"]}], {"role": "assistant", "content": row["answer"]}
