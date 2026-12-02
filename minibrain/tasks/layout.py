from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.splits import first_examples
from minibrain.registry.files import MissingArtifactError, dataset_version_location
from minibrain.registry.models import Version, VersionStatus
from minibrain.tasks.examples import SYSTEM, USER, Example
from minibrain.tasks.prompting import Prompting
from minibrain.tasks.service import prompting_of
from minibrain.tasks.sources import Source, with_sources

QUESTION = "<question>"
SAMPLED_ROWS = 500
SHOWN_PASSAGES = 2
SHOWN_TITLES = 3
Part = Literal["message", "system", "shots", "passages"]
MESSAGE_PART: Part = "message"
SYSTEM_PART: Part = "system"
SHOTS_PART: Part = "shots"
PASSAGES_PART: Part = "passages"


def placeholder(number: int) -> Source:
    return Source(number, f"<title {number}>", "", 0, f"<passage {number}>")


@dataclass(frozen=True)
class Layout:
    system: str | None
    shots: int
    message: str
    fewest: int
    most: int
    titles: tuple[tuple[str, int], ...]

    def parts(self) -> dict[Part, Any]:
        return {SYSTEM_PART: self.system, SHOTS_PART: self.shots, MESSAGE_PART: self.message}


def trained_prompt(prompting: Prompting, example: Example) -> list[dict[str, Any]]:
    return prompting.trained_on(example)[-1][0]


def system_of(prompt: Sequence[dict[str, Any]]) -> str | None:
    return str(prompt[0]["content"]) if prompt and prompt[0]["role"] == SYSTEM else None


def layout_of(prompting: Prompting, examples: Sequence[Example]) -> Layout | None:
    grounded = [example for example in examples if example.sources]
    if not grounded:
        return None
    prompt = trained_prompt(prompting, grounded[0])
    if prompt[-1]["role"] != USER or prompt[-1]["content"] != grounded[0].question:
        return None
    counts = [len(example.sources) for example in grounded]
    shown = [placeholder(number) for number in range(1, min(SHOWN_PASSAGES, max(counts)) + 1)]
    titles = Counter(source.title for example in grounded for source in example.sources)
    return Layout(
        system=system_of(prompt),
        shots=0 if prompting.trained else len(prompting.shots),
        message=with_sources(QUESTION, shown),
        fewest=min(counts),
        most=max(counts),
        titles=tuple(titles.most_common(SHOWN_TITLES)),
    )


def version_layout(session: Session, store: ArtifactStore, version: Version) -> Layout | None:
    if version.dataset_version is None or not version.dataset_version.passages:
        return None
    try:
        location = dataset_version_location(session, store, version.dataset_version)
    except MissingArtifactError:
        return None
    return layout_of(prompting_of(version), first_examples(location, SAMPLED_ROWS))


def earlier_version(version: Version) -> Version | None:
    earlier = [
        item
        for item in version.model.versions
        if item.number < version.number and item.status != VersionStatus.DELETING
    ]
    return max(earlier, key=lambda item: item.number, default=None)


def changed_parts(layout: Layout, before: Layout | None) -> list[Part]:
    if before is None:
        return [PASSAGES_PART]
    old, new = before.parts(), layout.parts()
    return [part for part in (MESSAGE_PART, SYSTEM_PART, SHOTS_PART) if old[part] != new[part]]


def request_body(model: str, message: str) -> dict[str, Any]:
    return {"model": model, "messages": [{"role": USER, "content": message}]}
