from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from minibrain.data.sources import ExampleRow
from minibrain.data.splits import counted_labels, example_of
from minibrain.presets import CHOOSE, JSON_KIND, LABEL_SET, Preset, PresetError, preset
from minibrain.registry.models import Model, VersionKind
from minibrain.registry.service import NotFoundError
from minibrain.tasks.contracts import FREE_TEXT, JSON, Contract, ContractError, label_set, proposed_schema
from minibrain.tasks.contracts import suggested_contract as suggested
from minibrain.tasks.examples import ASSISTANT, Example, Message
from minibrain.tasks.prompting import Prompting
from minibrain.tasks.rewrites import rewrites_inputs
from minibrain.tasks.service import contract_of, instructions_for

SHOWN = 10
ANY_OBJECT = Contract(kind=JSON, schema={"type": "object"})


@dataclass(frozen=True)
class Viewpoint:
    preset: str
    instructions: str
    model: str | None = None


@dataclass(frozen=True)
class Transcript:
    messages: list[Message]
    changed_by: tuple[str, ...] = ()


def answers_of(rows: Sequence[ExampleRow]) -> list[str]:
    return [expected.strip() for _, _, expected in rows if expected and expected.strip()]


def labels_of(answers: Sequence[str]) -> list[str]:
    return counted_labels(Counter(answers), len(answers))


def data_contract(chosen: Preset, rows: Sequence[ExampleRow]) -> Contract:
    answers = answers_of(rows)
    labels = labels_of(answers)
    if chosen.contract == LABEL_SET:
        try:
            return label_set(labels)
        except ContractError:
            return FREE_TEXT
    if chosen.contract == JSON_KIND:
        return proposed_schema(answers) or ANY_OBJECT
    if chosen.contract == CHOOSE:
        return suggested(labels, answers).contract
    return FREE_TEXT


def preset_view(key: str, rows: Sequence[ExampleRow]) -> Viewpoint:
    try:
        chosen = preset(key)
    except PresetError as error:
        raise NotFoundError(str(error)) from error
    return Viewpoint(preset=chosen.key, instructions=chosen.instructions(data_contract(chosen, rows), trained=True))


def model_view(model: Model) -> Viewpoint:
    return Viewpoint(
        preset=model.preset,
        instructions=instructions_for(model, contract_of(model), VersionKind.LORA),
        model=model.slug,
    )


def suggested_preset(rows: Sequence[ExampleRow]) -> str:
    answers = answers_of(rows)
    found = suggested(labels_of(answers), answers)
    pairs = [(text, expected) for _, text, expected in rows if text and expected]
    if found.contract == FREE_TEXT and rewrites_inputs(pairs):
        return "rewrite"
    return found.preset


def transcript(example: Example, instructions: str) -> list[Message]:
    prompting = Prompting(instructions=instructions, contract=FREE_TEXT, trained=True)
    return [*prompting.messages(example.messages()), {"role": ASSISTANT, "content": example.expected}]


def transcripts(
    rows: Sequence[ExampleRow], view: Viewpoint, changed_by: Sequence[tuple[str, ...]] | None = None, shown: int = SHOWN
) -> list[Transcript]:
    marks = list(changed_by) if changed_by is not None else [()] * len(rows)
    found: list[Transcript] = []
    for row, marked in zip(rows, marks, strict=True):
        example = example_of(*row)
        if example is None:
            continue
        found.append(Transcript(messages=transcript(example, view.instructions), changed_by=marked))
        if len(found) == shown:
            break
    return found
