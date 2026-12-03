from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from minibrain.serve.dialects import THINK_CLOSE, THINK_OPEN
from minibrain.serve.rendering import Message, Renderer, chat_text
from minibrain.tasks.examples import Example
from minibrain.tasks.prompting import Prompting

ANSWER_MARK = "\ue000"
CLOSED_THOUGHT = f"{THINK_CLOSE}\n\n"


@dataclass(frozen=True)
class TurnText:
    context: str
    completion: str


@dataclass(frozen=True)
class Encoded:
    tokens: list[int]
    offset: int

    @property
    def completion(self) -> list[int]:
        return self.tokens[self.offset :]

    def row(self) -> dict[str, list[int]]:
        mask = [0] * self.offset + [1] * (len(self.tokens) - self.offset)
        return {"input_ids": self.tokens, "completion_mask": mask}


def token_ids(tokenizer: Any, text: str) -> list[int]:
    found = tokenizer(text, add_special_tokens=False)["input_ids"]
    if isinstance(found, list) and all(isinstance(token, int) for token in found):
        return found
    raise TypeError(f"expected token ids, got {type(found).__name__}")


def common_prefix[T](left: Sequence[T], right: Sequence[T]) -> int:
    length = 0
    for first, second in zip(left, right, strict=False):
        if first != second:
            break
        length += 1
    return length


def opened_thought(text: str) -> bool:
    return text.rfind(THINK_OPEN) > text.rfind(THINK_CLOSE)


def turn_text(renderer: Renderer, prompt: list[Message], completion: Message, kwargs: dict[str, Any]) -> TurnText:
    context = chat_text(renderer, prompt, True, kwargs)
    full = chat_text(renderer, [*prompt, completion], False, kwargs)
    marked = chat_text(renderer, [*prompt, completion | {"content": ANSWER_MARK}], False, kwargs)
    answer = common_prefix(full, marked)
    learned = full[len(context) : answer] if full[:answer].startswith(context) else ""
    if opened_thought(context + learned):
        learned += CLOSED_THOUGHT
    return TurnText(context, learned + full[answer:])


def encode_text(tokenizer: Any, text: TurnText) -> Encoded:
    head = token_ids(tokenizer, text.context)
    whole = token_ids(tokenizer, text.context + text.completion)
    if whole[: len(head)] == head:
        return Encoded(whole, len(head))
    return Encoded(head + token_ids(tokenizer, text.completion), len(head))


def encode_turn(tokenizer: Any, prompt: list[Message], completion: Message, kwargs: dict[str, Any]) -> Encoded:
    return encode_text(tokenizer, turn_text(tokenizer, prompt, completion, kwargs))


def turn_texts(renderer: Renderer, prompting: Prompting, example: Example, kwargs: dict[str, Any]) -> list[TurnText]:
    return [turn_text(renderer, prompt, completion, kwargs) for prompt, completion in prompting.trained_on(example)]


def encode(tokenizer: Any, prompting: Prompting, example: Example, kwargs: dict[str, Any]) -> list[Encoded]:
    return [encode_text(tokenizer, text) for text in turn_texts(tokenizer, prompting, example, kwargs)]


def encode_all(
    tokenizer: Any, prompting: Prompting, examples: Sequence[Example], kwargs: dict[str, Any]
) -> list[Encoded]:
    return [item for example in examples for item in encode(tokenizer, prompting, example, kwargs)]


def longest(encoded: Sequence[Encoded]) -> int:
    return max((len(item.tokens) for item in encoded), default=0)


def truncated(encoded: Sequence[Encoded], limit: int) -> int:
    return sum(1 for item in encoded if len(item.tokens) > limit)
