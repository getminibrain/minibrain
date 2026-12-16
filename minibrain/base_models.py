from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

QWEN_STOP_TOKENS = ("<|im_end|>", "<|endoftext|>")
CONFIG_FILE = "config.json"
TOKENIZER_COMPAT = "tokenizer-compat"
TOKENIZER_JSON = "tokenizer.json"
GGUF_SUFFIX = ".gguf"


def tokenizer_folder(folder: Path) -> Path:
    compat = folder / TOKENIZER_COMPAT
    return compat if (compat / TOKENIZER_JSON).is_file() else folder


class MissingWeightsError(Exception):
    pass


def positive(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


@dataclass(frozen=True)
class ExpertLayout:
    weights: int
    experts: int
    layers: int
    in_ram: int = 0
    first: int = 0

    def offloaded(self, layers: int) -> int:
        return -(-self.experts * layers // self.layers)

    @staticmethod
    def of(files: Iterable[Mapping[str, Any]]) -> "ExpertLayout | None":
        listed = [entry for entry in files if str(entry.get("path", "")).endswith(GGUF_SUFFIX)]
        marked = next((entry["experts"] for entry in listed if isinstance(entry.get("experts"), dict)), None)
        if marked is None:
            return None
        experts, layers = positive(marked.get("bytes")), positive(marked.get("layers"))
        first = positive(marked["first"]) if "first" in marked else 0
        sizes = [positive(entry.get("size")) or 0 for entry in listed]
        if experts is None or layers is None or first is None:
            return None
        in_ram = sum(size for entry, size in zip(listed, sizes, strict=True) if entry.get("in_ram") is True)
        return ExpertLayout(sum(sizes), experts, layers, in_ram, first)


@dataclass(frozen=True)
class BaseModelSpec:
    key: str
    repo: str
    revision: str
    license: str
    template_kwargs: dict[str, Any] = field(default_factory=dict)
    stop_tokens: tuple[str, ...] = QWEN_STOP_TOKENS
    path: str | None = None
    format: str = "safetensors"
    weights_file: str | None = None
    content_hash: str | None = None
    tools: str | None = None
    reasoning: str | None = None
    efforts: tuple[str, ...] | None = None
    guard: str | None = None
    artifact: dict[str, Any] | None = None
    experts: ExpertLayout | None = None

    def present(self) -> Path | None:
        if not self.path:
            return None
        folder = Path(self.path)
        return folder if (folder / (self.weights_file or CONFIG_FILE)).is_file() else None

    def folder(self) -> Path:
        found = self.present()
        if found is None:
            where = f"at {self.path}" if self.path else "on this machine"
            raise MissingWeightsError(
                f"the files of {self.key} are not complete {where}: repair the base model on its page "
                "(Integrity, Download again or Import again), then try again"
            )
        return found

    def as_dict(self) -> dict[str, Any]:
        efforts = list(self.efforts) if self.efforts is not None else None
        return asdict(self) | {"stop_tokens": list(self.stop_tokens), "efforts": efforts}

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "BaseModelSpec":
        return BaseModelSpec(
            key=str(data["key"]),
            repo=str(data["repo"]),
            revision=str(data["revision"]),
            license=str(data["license"]),
            template_kwargs=dict(data.get("template_kwargs") or {}),
            stop_tokens=tuple(data.get("stop_tokens") or QWEN_STOP_TOKENS),
            path=data.get("path"),
            format=str(data.get("format") or "safetensors"),
            weights_file=data.get("weights_file"),
            content_hash=data.get("content_hash"),
            tools=data.get("tools"),
            reasoning=data.get("reasoning"),
            efforts=tuple(data["efforts"]) if data.get("efforts") is not None else None,
            guard=data.get("guard"),
            artifact=dict(data["artifact"]) if data.get("artifact") else None,
            experts=ExpertLayout(**data["experts"]) if data.get("experts") else None,
        )


QWEN3_0_6B = BaseModelSpec(
    key="qwen3-0.6b",
    repo="Qwen/Qwen3-0.6B",
    revision="c1899de289a04d12100db370d81485cdf75e47ca",
    license="Apache-2.0",
    template_kwargs={"enable_thinking": False},
    tools="hermes",
    reasoning="toggle",
)

BASE_MODELS = {spec.key: spec for spec in (QWEN3_0_6B,)}


def trained_spec(base: BaseModelSpec, weights: Path, key: str | None = None) -> BaseModelSpec:
    return replace(
        base,
        key=key or base.key,
        path=str(weights),
        weights_file=None,
        content_hash=None,
        format="safetensors",
        artifact=None,
        experts=None,
    )


DEFAULT_BASE_MODEL = QWEN3_0_6B.key


def base_model(key: str) -> BaseModelSpec:
    spec = BASE_MODELS.get(key)
    if spec is None:
        raise KeyError(f"unknown base model {key}")
    return spec
