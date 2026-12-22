import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from transformers import PreTrainedTokenizerFast

from minibrain.base_models import QWEN_STOP_TOKENS, BaseModelSpec
from minibrain.gateway.chat import plan
from minibrain.gateway.config import Route
from minibrain.gateway.schema import ChatCompletionRequest
from minibrain.ml.evaluate import Evaluation
from minibrain.ml.examples import encode, token_ids, turn_text, turn_texts
from minibrain.ml.runtime import Runtime
from minibrain.models.template_parity import SAMPLES, parity_problem
from minibrain.serve.backend import CompletionRequest, TransformersBackend
from minibrain.serve.controls import GGUF_CONTROL
from minibrain.serve.dialects import TOGGLES, answer_text, detect_reasoning, detect_tools, template_messages
from minibrain.serve.llamacpp_backend import LlamaCppBackend
from minibrain.serve.mlx_backend import MlxRuntime
from minibrain.serve.rendering import TemplateText, chat_text
from minibrain.serve.sglang_backend import SglangBackend
from minibrain.serve.vllm_backend import VllmBackend
from minibrain.tasks.contracts import FREE_TEXT, label_set
from minibrain.tasks.examples import ASSISTANT, USER, Example, Turn, single
from minibrain.tasks.prompting import Prompting
from tests.tiny_model import tiny_tokenizer

FIXTURES = Path(__file__).parent / "fixtures" / "templates"
CATALOG = Path(__file__).resolve().parent.parent / "minibrain" / "catalog" / "catalog.json"
INDEX: dict[str, dict[str, Any]] = json.loads((FIXTURES / "bases.json").read_text())
GATED = {
    "gemma-3-1b-it",
    "gemma-2-2b-it",
    "gemma-2-9b-it",
    "gemma-2-27b-it",
    "llama-3.2-1b-instruct",
    "llama-3.2-3b-instruct",
    "llama-3.1-8b-instruct",
    "llama-3.3-70b-instruct",
}
NOT_CHAT = ("Safety", "Embedding")
TOOLS = [
    {
        "type": "function",
        "function": {"name": "find_order", "description": "Find an order.", "parameters": {"type": "object"}},
    }
]
CALL = {"id": "A12call00", "type": "function", "function": {"name": "find_order", "arguments": '{"order": "A-12"}'}}


@dataclass(frozen=True)
class Case:
    name: str
    prompting: Prompting
    example: Example


CASES = (
    Case("instructions", Prompting("Answer in one word.", FREE_TEXT, trained=True), single("Where is it?", "Shipped")),
    Case(
        "labels",
        Prompting("Sort the ticket.", label_set(["billing", "bug"]), trained=True),
        single("I was charged twice", "billing"),
    ),
    Case(
        "json",
        Prompting("Extract the order.", FREE_TEXT, trained=True),
        single("Order A-12 is late", '{"order": "A-12", "late": true}'),
    ),
    Case(
        "few-shot",
        Prompting("Sort the ticket.", FREE_TEXT, (single("The app crashes", "bug"),)),
        single("Refund me", "billing"),
    ),
    Case(
        "turns",
        Prompting("", FREE_TEXT, trained=True),
        Example((Turn(USER, "Hi"), Turn(ASSISTANT, "Hello, how can I help?"), Turn(USER, "My order")), "On it"),
    ),
)


def catalogue() -> dict[str, dict[str, Any]]:
    return {entry["id"]: entry for entry in json.loads(CATALOG.read_text())["entries"]}


def template_of(key: str) -> str:
    return (FIXTURES / f"{INDEX[key]['template']}.jinja").read_text()


def tokens_of(key: str) -> dict[str, str]:
    return dict(INDEX[key]["tokens"])


def spec_of(key: str) -> BaseModelSpec:
    entry, template = catalogue()[key], template_of(key)
    return BaseModelSpec(
        key=key,
        repo=entry["repo"],
        revision="",
        license=entry["license"],
        template_kwargs=dict(entry.get("template_kwargs") or {}),
        stop_tokens=tuple(entry.get("stop_tokens") or ()) or QWEN_STOP_TOKENS,
        tools=detect_tools(template),
        reasoning=detect_reasoning(template),
    )


def tokenizer_of(key: str) -> PreTrainedTokenizerFast:
    tokenizer = tiny_tokenizer()
    tokenizer.add_special_tokens(cast(Any, tokens_of(key)))
    tokenizer.chat_template = template_of(key)
    return tokenizer


def route_of(key: str, prompting: Prompting) -> Route:
    return Route("triage", "triage", 1, key, "triage", 2, "lora", key, None, prompting.as_dict())


def requested(spec: BaseModelSpec, prompting: Prompting, conversation: list[dict[str, Any]], **extra: Any) -> Any:
    body = ChatCompletionRequest(model="triage", messages=cast(Any, conversation), **extra)
    return plan(body, route_of(spec.key, prompting), spec).request


def conversations(example: Example) -> list[tuple[list[dict[str, Any]], str]]:
    messages = example.conversation()
    return [
        (messages[:index], message["content"])
        for index, message in enumerate(messages)
        if index and message["role"] == ASSISTANT
    ]


class Recording:
    def __init__(self, tokenizer: PreTrainedTokenizerFast) -> None:
        self.tokenizer = tokenizer

    def apply_chat_template(self, conversation: Any, **options: Any) -> Any:
        return self.tokenizer.apply_chat_template(conversation, **options)

    def encode(self, text: str, add_special_tokens: bool) -> list[int]:
        return token_ids(self.tokenizer, text) if not add_special_tokens else []


class GgufVocabulary:
    def __init__(self, entries: list[tuple[str, int]]) -> None:
        self.entries = entries

    def n_vocab(self) -> int:
        return len(self.entries)

    def token_get_attr(self, token: int) -> int:
        return self.entries[token][1]

    def token_get_text(self, token: int) -> str:
        return self.entries[token][0]


class GgufModel:
    def __init__(self, template: str, tokens: dict[str, str], entries: list[tuple[str, int]] | None = None) -> None:
        self.metadata = {"tokenizer.chat_template": template}
        self.names = {0: tokens.get("bos_token", ""), 1: tokens.get("eos_token", "")}
        self._model = GgufVocabulary(entries or [(self.names[0], GGUF_CONTROL), (self.names[1], GGUF_CONTROL)])

    def token_bos(self) -> int:
        return 0

    def token_eos(self) -> int:
        return 1

    def detokenize(self, tokens: list[int]) -> bytes:
        return self.names[tokens[0]].encode()


def no_files(artifact: dict[str, Any]) -> Path:
    return Path()


def transformers_prompt(tokenizer: PreTrainedTokenizerFast, request: CompletionRequest) -> str:
    backend = TransformersBackend(no_files)
    return backend.prompt(cast(Any, SimpleNamespace(tokenizer=tokenizer)), request)


def mlx_tokens(tokenizer: PreTrainedTokenizerFast, request: CompletionRequest) -> list[int]:
    runtime = object.__new__(MlxRuntime)
    runtime.tokenizer = Recording(tokenizer)
    return runtime.render(request)


def llamacpp_prompt(key: str, request: CompletionRequest) -> str:
    return LlamaCppBackend().render(GgufModel(template_of(key), tokens_of(key)), request)


def server_prompt(tokenizer: PreTrainedTokenizerFast, body: dict[str, Any]) -> str:
    messages = template_messages(body["messages"])
    return chat_text(tokenizer, messages, True, body["chat_template_kwargs"], body.get("tools"))


def served(key: str, tokenizer: PreTrainedTokenizerFast, request: CompletionRequest) -> dict[str, str]:
    return {
        "transformers": transformers_prompt(tokenizer, request),
        "llama.cpp": llamacpp_prompt(key, request),
        "sglang": server_prompt(tokenizer, SglangBackend(no_files).body(request)),
        "vllm": server_prompt(tokenizer, VllmBackend(no_files).body(request)),
    }


def evaluation_prompt(tokenizer: PreTrainedTokenizerFast, spec: BaseModelSpec, case: Case) -> str:
    runtime = object.__new__(Runtime)
    runtime.tokenizer, runtime.spec = tokenizer, spec
    evaluation = object.__new__(Evaluation)
    evaluation.runtime, evaluation.prompting = runtime, case.prompting
    return evaluation.prompts([case.example])[0]


def read_back(spec: BaseModelSpec, key: str, completion: str) -> str:
    stops = [stop for stop in (*spec.stop_tokens, tokens_of(key).get("eos_token")) if stop and stop in completion]
    generated = completion[: min(completion.index(stop) for stop in stops)] if stops else completion
    return answer_text(spec, generated).strip()


def chat_bases() -> list[str]:
    return [key for key, entry in catalogue().items() if not set(NOT_CHAT) & set(entry.get("capabilities") or ())]


def test_every_chat_base_in_the_catalogue_has_its_template_here_or_is_gated() -> None:
    assert set(chat_bases()) == set(INDEX) | GATED
    assert not set(INDEX) & GATED
    assert all((FIXTURES / f"{found['template']}.jinja").is_file() for found in INDEX.values())


@pytest.mark.parametrize("key", sorted(INDEX))
def test_training_lays_out_the_prompt_every_engine_serves(key: str) -> None:
    spec, tokenizer = spec_of(key), tokenizer_of(key)
    kwargs = spec.template_kwargs
    for case in CASES:
        texts = turn_texts(tokenizer, case.prompting, case.example, kwargs)
        encoded = encode(tokenizer, case.prompting, case.example, kwargs)
        for text, item, (conversation, answer) in zip(texts, encoded, conversations(case.example), strict=True):
            request = requested(spec, case.prompting, conversation)
            for engine, prompt in served(key, tokenizer, request).items():
                assert prompt == text.context, f"{key} {case.name}: {engine} serves another prompt than training"
            assert mlx_tokens(tokenizer, request) == item.tokens[: item.offset], f"{key} {case.name}: mlx"
            assert token_ids(tokenizer, text.context) == item.tokens[: item.offset]
            assert read_back(spec, key, text.completion) == answer, f"{key} {case.name}: serving reads another answer"
        assert evaluation_prompt(tokenizer, spec, case) == texts[-1].context, f"{key} {case.name}: evaluation"


@pytest.mark.parametrize("key", sorted(INDEX))
def test_reasoning_off_and_unused_tools_serve_the_trained_prompt(key: str) -> None:
    spec, tokenizer = spec_of(key), tokenizer_of(key)
    case = CASES[0]
    [text] = turn_texts(tokenizer, case.prompting, case.example, spec.template_kwargs)
    conversation = case.example.messages()
    if spec.reasoning in TOGGLES and spec.template_kwargs.get("enable_thinking") is False:
        request = requested(spec, case.prompting, conversation, reasoning_effort="none")
        assert transformers_prompt(tokenizer, request) == text.context
    if spec.tools is not None:
        request = requested(spec, case.prompting, conversation, tools=TOOLS, tool_choice="none")
        assert set(served(key, tokenizer, request).values()) == {text.context}


@pytest.mark.parametrize("key", sorted(key for key in INDEX if spec_of(key).tools is not None))
def test_every_engine_renders_a_conversation_with_tool_calls_alike(key: str) -> None:
    spec, tokenizer = spec_of(key), tokenizer_of(key)
    prompting = Prompting("Help with orders.", FREE_TEXT, trained=True)
    conversation = [
        {"role": USER, "content": "Where is A-12?"},
        {"role": ASSISTANT, "content": None, "tool_calls": [CALL]},
        {"role": "tool", "tool_call_id": "A12call00", "content": '{"status": "shipped"}'},
    ]
    request = requested(spec, prompting, conversation, tools=TOOLS)
    prompts = served(key, tokenizer, request)
    assert len(set(prompts.values())) == 1, f"{key}: engines render tool calls differently"
    assert mlx_tokens(tokenizer, request) == token_ids(tokenizer, prompts["transformers"])


def test_gemma_4_trains_behind_the_empty_thought_it_is_served_with() -> None:
    tokenizer = tokenizer_of("gemma-4-31b-it")
    prompt = [{"role": "system", "content": "Be brief."}, {"role": USER, "content": "Hi"}]
    text = turn_text(tokenizer, prompt, {"role": ASSISTANT, "content": "Hello"}, {})
    assert text.context.endswith("<|turn>model\n<|channel>thought\n<channel|>")
    assert text.completion.startswith("Hello")
    full = chat_text(tokenizer, [*prompt, {"role": ASSISTANT, "content": "Hello"}], False, {})
    assert "<|channel>thought" not in full


def test_a_prompt_that_opens_a_thought_trains_closing_it_before_the_answer() -> None:
    key = "deepseek-r1-distill-qwen-7b"
    tokenizer, spec = tokenizer_of(key), spec_of(key)
    prompt = [{"role": USER, "content": "Hi"}]
    text = turn_text(tokenizer, prompt, {"role": ASSISTANT, "content": "Hello"}, spec.template_kwargs)
    assert text.context.endswith("<think>\n")
    assert text.completion.startswith("</think>\n\nHello")
    assert read_back(spec, key, text.completion) == "Hello"


def test_mistral_trains_with_the_instructions_it_is_served_with() -> None:
    tokenizer = tokenizer_of("mistral-7b-instruct-v0.3")
    prompt = [{"role": "system", "content": "Answer in one word."}, {"role": USER, "content": "Where is it?"}]
    text = turn_text(tokenizer, prompt, {"role": ASSISTANT, "content": "Shipped"}, {})
    full = chat_text(tokenizer, [*prompt, {"role": ASSISTANT, "content": "Shipped"}], False, {})
    assert "Answer in one word." in text.context and "Answer in one word." not in full
    assert text.completion.startswith("Shipped")


@pytest.mark.parametrize("key", sorted(INDEX))
def test_every_template_here_passes_the_check_a_rebase_runs(key: str) -> None:
    assert parity_problem(TemplateText(template_of(key), tokens_of(key)), spec_of(key)) is None


def test_the_rebase_check_names_a_template_that_fails_or_drops_the_answer() -> None:
    spec = spec_of("qwen3-0.6b")
    turns = "{% for m in messages %}[{{ m.role }}]{{ m.content }}{% endfor %}"
    plain = turns + "{% if add_generation_prompt %}[assistant]{% endif %}"
    assert parity_problem(TemplateText(plain), spec) is None
    no_system = "{% if messages[0].role == 'system' %}{{ raise_exception('System role not supported') }}{% endif %}"
    found = parity_problem(TemplateText(no_system + plain), spec)
    assert found == f"fails on a conversation with {SAMPLES[0].what}: System role not supported"
    silent = plain.replace("{{ m.content }}", "{% if m.role != 'assistant' %}{{ m.content }}{% endif %}")
    found = parity_problem(TemplateText(silent), spec)
    assert found == f"leaves the answer out of the training text of a conversation with {SAMPLES[0].what}"
