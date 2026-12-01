import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

BATCH_SIZE = 16
DEFAULT_EMBEDDER = "granite-embedding-30m-english"
UNKNOWN_SIMILARITY = 0.6


@dataclass(frozen=True)
class Recipe:
    min_similarity: float
    max_tokens: int = 512


RECIPES = {
    "ibm-granite/granite-embedding-30m-english": Recipe(min_similarity=0.6),
    "ibm-granite/granite-embedding-107m-multilingual": Recipe(min_similarity=0.6),
    "ibm-granite/granite-embedding-97m-multilingual-r2": Recipe(min_similarity=0.8),
    "ibm-granite/granite-embedding-311m-multilingual-r2": Recipe(min_similarity=0.82),
}


def recipe_of(repo: str | None) -> Recipe | None:
    return RECIPES.get(repo or "")


def is_embedder(repo: str | None) -> bool:
    return recipe_of(repo) is not None


@dataclass(frozen=True)
class EmbedderSpec:
    key: str
    repo: str
    folder: str
    content_hash: str | None

    @property
    def identity(self) -> str:
        return f"{self.key}:{self.content_hash or self.repo}"


class Embedder(Protocol):
    def documents(self, texts: Sequence[str]) -> np.ndarray: ...

    def queries(self, texts: Sequence[str]) -> np.ndarray: ...


def normalized(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return (vectors / np.maximum(norms, 1e-12)).astype(np.float32)


class TransformersEmbedder:
    def __init__(self, spec: EmbedderSpec) -> None:
        import torch
        from transformers import AutoModel, AutoTokenizer

        found = recipe_of(spec.repo)
        if found is None:
            raise ValueError(f"{spec.key} is not an embedding model minibrain knows how to run")
        self.recipe = found
        self.torch = torch
        self.tokenizer: Any = AutoTokenizer.from_pretrained(spec.folder, local_files_only=True)
        self.model: Any = AutoModel.from_pretrained(spec.folder, local_files_only=True)
        self.model.eval()
        self.lock = threading.Lock()

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        found: list[np.ndarray] = []
        with self.lock, self.torch.inference_mode():
            for start in range(0, len(texts), BATCH_SIZE):
                batch = list(texts[start : start + BATCH_SIZE])
                encoded = self.tokenizer(
                    batch, padding=True, truncation=True, max_length=self.recipe.max_tokens, return_tensors="pt"
                )
                hidden = self.model(**encoded).last_hidden_state
                found.append(hidden[:, 0].float().numpy())
        if not found:
            return np.zeros((0, 0), dtype=np.float32)
        return normalized(np.concatenate(found))

    def documents(self, texts: Sequence[str]) -> np.ndarray:
        return self.encode(texts)

    def queries(self, texts: Sequence[str]) -> np.ndarray:
        return self.encode(texts)


Factory = Callable[[EmbedderSpec], Embedder]


def load(spec: EmbedderSpec) -> Embedder:
    return TransformersEmbedder(spec)


class Embedders:
    def __init__(self, factory: Factory = load, keep: int = 2) -> None:
        self.factory = factory
        self.keep = keep
        self.loaded: dict[str, Embedder] = {}
        self.lock = threading.Lock()

    def get(self, spec: EmbedderSpec) -> Embedder:
        with self.lock:
            found = self.loaded.pop(spec.identity, None)
            if found is None:
                found = self.factory(spec)
            self.loaded[spec.identity] = found
            while len(self.loaded) > self.keep:
                self.loaded.pop(next(iter(self.loaded)))
            return found


SHARED = Embedders()


def shared() -> Embedders:
    return SHARED


@contextmanager
def using(factory: Factory) -> Iterator[Embedders]:
    before = SHARED.factory
    SHARED.factory = factory
    SHARED.loaded.clear()
    try:
        yield SHARED
    finally:
        SHARED.factory = before
        SHARED.loaded.clear()
