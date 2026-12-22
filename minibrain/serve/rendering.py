from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from minibrain.serve.controls import Controls, tokenizer_controls

Message = dict[str, Any]
TemplateTools = list[dict[Any, Any] | Callable[..., Any]] | None
SPECIAL_TOKENS = ("bos_token", "eos_token", "unk_token", "pad_token")


class Renderer(Protocol):
    def apply_chat_template(self, conversation: Any, *args: Any, **kwargs: Any) -> Any: ...


def as_text(rendered: object) -> str:
    if not isinstance(rendered, str):
        raise TypeError(f"expected text, got {type(rendered).__name__}")
    return rendered


def renderer_controls(renderer: Renderer) -> Controls:
    return Controls(renderer.controls) if isinstance(renderer, TemplateText) else tokenizer_controls(renderer)


def chat_text(
    renderer: Renderer, messages: list[Message], generation: bool, kwargs: dict[str, Any], tools: TemplateTools = None
) -> str:
    controls = renderer_controls(renderer)
    options = {"tools": controls.value(tools), "tokenize": False, "add_generation_prompt": generation} | kwargs
    return as_text(renderer.apply_chat_template(controls.value(messages), **options))


@dataclass(frozen=True)
class TemplateText:
    template: str
    tokens: dict[str, str] = field(default_factory=dict)
    controls: tuple[str, ...] = ()

    def apply_chat_template(self, conversation: list[Message], **options: Any) -> str:
        from transformers.utils.chat_template_utils import render_jinja_template

        if options.pop("tokenize", False):
            raise ValueError("a chat template on its own renders text, not tokens")
        given: dict[str, Any] = {"conversations": [conversation], "chat_template": self.template}
        values: dict[str, Any] = self.tokens | options | given
        rendered, _ = render_jinja_template(**values)
        return rendered[0]
