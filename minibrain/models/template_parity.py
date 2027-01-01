from dataclasses import dataclass
from typing import Any

from minibrain.base_models import BaseModelSpec
from minibrain.ml.examples import TurnText, turn_texts
from minibrain.serve.backend import CompletionRequest, chat_prompt
from minibrain.serve.rendering import Message, Renderer, TemplateText
from minibrain.tasks.contracts import FREE_TEXT
from minibrain.tasks.examples import ASSISTANT, USER, Example, Turn, single
from minibrain.tasks.prompting import Prompting


@dataclass(frozen=True)
class Sample:
    what: str
    prompting: Prompting
    example: Example


SAMPLES = (
    Sample("instructions", Prompting("Answer in one word.", FREE_TEXT), single("Where is my parcel?", "Shipped")),
    Sample(
        "few-shot examples",
        Prompting("Sort the ticket.", FREE_TEXT, (single("I was charged twice", "billing"),)),
        single("The app crashes on start", "bug"),
    ),
    Sample(
        "an earlier answer",
        Prompting("", FREE_TEXT),
        Example((Turn(USER, "Hi, I need help"), Turn(ASSISTANT, "Sure, with what?"), Turn(USER, "My order")), "On it"),
    ),
)


@dataclass(frozen=True)
class Rendered:
    trained: list[TurnText]
    served: list[str]
    answers: list[str]


def served_prompt(renderer: Renderer, spec: BaseModelSpec, prompt: list[Message]) -> str:
    return chat_prompt(renderer, CompletionRequest(base=spec, messages=prompt, adapter=None, max_tokens=None))


def rendered(renderer: Renderer, spec: BaseModelSpec, sample: Sample) -> Rendered:
    turns = sample.prompting.trained_on(sample.example)
    trained = turn_texts(renderer, sample.prompting, sample.example, spec.template_kwargs)
    served = [served_prompt(renderer, spec, prompt) for prompt, _ in turns]
    return Rendered(trained, served, [str(completion["content"]) for _, completion in turns])


def sample_problem(renderer: Renderer, spec: BaseModelSpec, sample: Sample) -> str | None:
    try:
        found = rendered(renderer, spec, sample)
    except MemoryError:
        raise
    except Exception as error:
        return f"fails on a conversation with {sample.what}: {error}"
    for text, served, answer in zip(found.trained, found.served, found.answers, strict=True):
        if text.context != served:
            return f"renders a conversation with {sample.what} differently for training and for serving"
        if answer not in text.completion:
            return f"leaves the answer out of the training text of a conversation with {sample.what}"
    return None


def parity_problem(renderer: Renderer, spec: BaseModelSpec) -> str | None:
    return next((found for sample in SAMPLES if (found := sample_problem(renderer, spec, sample))), None)


def rendered_problem(request: dict[str, Any]) -> str | None:
    renderer = TemplateText(str(request["template"]), dict(request.get("tokens") or {}))
    return parity_problem(renderer, BaseModelSpec.from_dict(request["spec"]))
