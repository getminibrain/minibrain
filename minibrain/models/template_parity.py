from dataclasses import dataclass

from minibrain.base_models import BaseModelSpec
from minibrain.ml.examples import TurnText, turn_texts
from minibrain.models.registry import base_template, spec_for
from minibrain.registry.models import BaseModel
from minibrain.serve.backend import CompletionRequest, chat_prompt
from minibrain.serve.rendering import Message, Renderer
from minibrain.settings import Settings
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


def template_problem(settings: Settings, model: BaseModel) -> str | None:
    renderer = base_template(settings, model)
    if renderer is None:
        return f"{model.name} has no chat template to train with."
    problem = parity_problem(renderer, spec_for(settings, model))
    if problem is None:
        return None
    return f"{model.name}'s chat template {problem}; minibrain trains only on prompts laid out as they are served."
