import ctypes
import json
import os
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from minibrain.base_models import BaseModelSpec
from minibrain.ml.completion import Completion
from minibrain.models.gpus import CONTEXT_ENV, FRACTION_ENV
from minibrain.models.hardware import DISCRETE_GPUS, FITS_SHARE, NodeReport
from minibrain.models.offload import engine_offload
from minibrain.serve.backend import (
    AdapterNotSupportedError,
    CompletionRequest,
    Event,
    OutputFormatError,
    apart,
    chat_prompt,
    parsed,
    streamed,
)
from minibrain.serve.controls import gguf_controls
from minibrain.serve.rendering import TemplateText
from minibrain.serve.sampling import Sampling
from minibrain.serve.structured import Constraint, choice_grammar
from minibrain.serve.weights import gguf_path

CONTEXT_TOKENS = 4096
ARGUMENTS = {
    "temperature": "temperature",
    "top_p": "top_p",
    "top_k": "top_k",
    "min_p": "min_p",
    "presence_penalty": "presence_penalty",
    "frequency_penalty": "frequency_penalty",
    "repetition_penalty": "repeat_penalty",
    "seed": "seed",
}
EXPERT_TENSORS = r"blk\.{layer}\.ffn_(up|down|gate|gate_up)_(ch|)exps"
LOOKUP_TABLE = "per_layer_token_embd"
PATCHING = threading.Lock()


class TensorOverride(ctypes.Structure):
    _fields_ = [("pattern", ctypes.c_char_p), ("buft", ctypes.c_void_p)]


def granted_share(environ: Mapping[str, str]) -> float:
    try:
        return float(environ[FRACTION_ENV])
    except (KeyError, ValueError):
        return FITS_SHARE


def context_tokens(environ: Mapping[str, str]) -> int:
    found = environ.get(CONTEXT_ENV, "")
    return int(found) if found.isdigit() and int(found) > 0 else CONTEXT_TOKENS


def cpu_tensors(spec: BaseModelSpec, node: NodeReport | None, environ: Mapping[str, str]) -> tuple[str, ...]:
    layout = spec.experts
    if layout is None or node is None or node.accelerator not in DISCRETE_GPUS or not node.gpus:
        return ()
    plan = engine_offload(layout, sum(gpu.memory_bytes for gpu in node.gpus), granted_share(environ))
    experts = tuple(EXPERT_TENSORS.format(layer=layer) for layer in range(layout.first, layout.first + plan.layers))
    return experts + ((LOOKUP_TABLE,) if layout.in_ram else ())


def cpu_buffer_type(library: Any) -> int:
    try:
        function = library._lib.ggml_backend_cpu_buffer_type
    except AttributeError:
        function = library.load_shared_library("ggml-base", library._base_path).ggml_backend_cpu_buffer_type
    function.argtypes = []
    function.restype = ctypes.c_void_p
    return int(function())


def override_table(patterns: tuple[str, ...], buffer: int) -> ctypes.Array[TensorOverride]:
    table = (TensorOverride * (len(patterns) + 1))()
    for index, pattern in enumerate(patterns):
        table[index].pattern = pattern.encode()
        table[index].buft = buffer
    return table


@contextmanager
def tensors_on_cpu(patterns: tuple[str, ...]) -> Iterator[Any]:
    if not patterns:
        yield None
        return
    import llama_cpp.llama_cpp as library

    table = override_table(patterns, cpu_buffer_type(library))
    original = library.llama_model_default_params

    def with_overrides() -> Any:
        params = original()
        params.tensor_buft_overrides = ctypes.addressof(table)
        return params

    with PATCHING:
        library.llama_model_default_params = with_overrides
        try:
            yield table
        finally:
            library.llama_model_default_params = original


def sampling_arguments(sampling: Sampling, stops: tuple[str, ...]) -> dict[str, Any]:
    found = {ARGUMENTS[name]: value for name, value in sampling.given().items() if name in ARGUMENTS}
    return found | {"stop": [*stops, *sampling.stop]}


def grammar(constraint: Constraint | None) -> Any:
    if constraint is None:
        return None
    from llama_cpp import LlamaGrammar

    try:
        if constraint.choices:
            return LlamaGrammar.from_string(choice_grammar(constraint.choices), verbose=False)
        return LlamaGrammar.from_json_schema(json.dumps(constraint.json_schema), verbose=False)
    except Exception as error:
        raise OutputFormatError(f"llama.cpp cannot turn it into a grammar ({error})") from error


class LlamaCppBackend:
    def __init__(self, node: NodeReport | None = None, environ: Mapping[str, str] = os.environ) -> None:
        self.models: dict[str, Any] = {}
        self.tables: dict[str, Any] = {}
        self.controls: dict[str, tuple[str, ...]] = {}
        self.lock = threading.Lock()
        self.node = node
        self.environ = environ

    def load(self, spec: BaseModelSpec) -> None:
        self.runtime(spec)

    def runtime(self, spec: BaseModelSpec) -> Any:
        if spec.key not in self.models:
            from llama_cpp import Llama

            with tensors_on_cpu(cpu_tensors(spec, self.node, self.environ)) as table:
                self.models[spec.key] = Llama(
                    model_path=str(gguf_path(spec)),
                    n_ctx=context_tokens(self.environ),
                    n_gpu_layers=-1,
                    verbose=False,
                )
            self.tables[spec.key] = table
        return self.models[spec.key]

    def render(self, model: Any, request: CompletionRequest) -> str:
        if request.prompt is not None:
            return request.prompt
        template = model.metadata.get("tokenizer.chat_template")
        if not template:
            raise ValueError(f"{request.base.key} has no chat template in its GGUF metadata")
        eos = model.detokenize([model.token_eos()]).decode(errors="ignore")
        bos = model.detokenize([model.token_bos()]).decode(errors="ignore")
        controls = self.model_controls(request.base.key, model, template)
        return chat_prompt(TemplateText(template, {"bos_token": bos, "eos_token": eos}, controls), request)

    def model_controls(self, key: str, model: Any, template: str) -> tuple[str, ...]:
        if key not in self.controls:
            self.controls[key] = gguf_controls(model, template)
        return self.controls[key]

    def complete(self, request: CompletionRequest) -> Completion:
        if request.adapter is not None:
            raise AdapterNotSupportedError("the llama.cpp engine serves GGUF base models without adapters")
        constrained = grammar(request.constraint)
        with self.lock:
            model = self.runtime(request.base)
            started = time.perf_counter()
            result = model.create_completion(
                self.render(model, request),
                max_tokens=request.max_tokens,
                grammar=constrained,
                **sampling_arguments(request.sampling, request.base.stop_tokens),
            )
        choice = result["choices"][0]
        usage = result.get("usage") or {}
        raw = Completion(
            text=str(choice.get("text") or ""),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            stopped=choice.get("finish_reason") == "stop",
            seconds=time.perf_counter() - started,
        )
        return parsed(request, raw)

    def stream(self, request: CompletionRequest) -> Iterator[Event]:
        return apart(self.lock, lambda: self.generated(request))

    def generated(self, request: CompletionRequest) -> Iterator[Event]:
        if request.adapter is not None:
            raise AdapterNotSupportedError("the llama.cpp engine serves GGUF base models without adapters")
        constrained = grammar(request.constraint)
        model = self.runtime(request.base)
        yield from streamed(request, self.raw_stream(model, request, constrained))

    def raw_stream(self, model: Any, request: CompletionRequest, constrained: Any) -> Iterator[str | Completion]:
        prompt = self.render(model, request)
        started = time.perf_counter()
        text, finish, generated = "", None, 0
        for chunk in model.create_completion(
            prompt,
            max_tokens=request.max_tokens,
            grammar=constrained,
            stream=True,
            **sampling_arguments(request.sampling, request.base.stop_tokens),
        ):
            choice = chunk["choices"][0]
            piece = str(choice.get("text") or "")
            finish = choice.get("finish_reason") or finish
            generated += 1 if piece else 0
            text += piece
            if piece:
                yield piece
        yield Completion(
            text=text,
            prompt_tokens=len(model.tokenize(prompt.encode(), special=True)),
            completion_tokens=generated,
            stopped=finish == "stop",
            seconds=time.perf_counter() - started,
        )

    def status(self) -> list[dict[str, Any]]:
        return [{"base_model": key, "device": "llama.cpp", "adapters": []} for key in self.models]
