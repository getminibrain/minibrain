import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

WORD = re.compile(r"\w+")
FUSION_K = 60
CANDIDATES = 50
BM25_K1 = 1.2
BM25_B = 0.75
STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "me",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "so",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
    ]
)


def terms(text: str) -> list[str]:
    return WORD.findall(text.lower())


def query_terms(text: str) -> list[str]:
    return [term for term in dict.fromkeys(terms(text)) if term not in STOP_WORDS]


@dataclass(frozen=True)
class Access:
    everything: bool = False
    groups: frozenset[str] = frozenset()

    def allows(self, access_groups: Sequence[str]) -> bool:
        return self.everything or not access_groups or not self.groups.isdisjoint(access_groups)

    def narrowed(self, groups: Sequence[str] | None) -> "Access":
        if groups is None:
            return self
        wanted = frozenset(group.strip() for group in groups if group.strip())
        return Access(False, wanted if self.everything else self.groups & wanted)


EVERYTHING = Access(everything=True)


@dataclass(frozen=True)
class Passage:
    chunk: int
    document: int
    title: str
    location: str
    access_groups: tuple[str, ...]
    position: int
    text: str
    page: int | None = None


@dataclass(frozen=True)
class Hit:
    passage: Passage
    score: float
    similarity: float
    lexical: float

    def relevant(self, min_similarity: float) -> bool:
        return self.lexical > 0 or self.similarity >= min_similarity


@dataclass
class Snapshot:
    passages: list[Passage]
    vectors: np.ndarray
    postings: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    lengths: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float32))
    readers: dict[tuple[str, ...], np.ndarray] = field(default_factory=dict)
    sizes: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))

    @staticmethod
    def of(passages: Sequence[Passage], vectors: np.ndarray | Sequence[np.ndarray]) -> "Snapshot":
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lengths = np.zeros(len(passages), dtype=np.float32)
        for index, passage in enumerate(passages):
            counted = Counter(terms(f"{passage.title}\n{passage.text}"))
            lengths[index] = sum(counted.values())
            for term, count in counted.items():
                postings[term].append((index, count))
        grouped: dict[tuple[str, ...], list[int]] = defaultdict(list)
        for index, passage in enumerate(passages):
            grouped[passage.access_groups].append(index)
        readers = {groups: np.array(found, dtype=np.int64) for groups, found in grouped.items()}
        matrix, sizes = stacked(vectors)
        return Snapshot(list(passages), matrix, dict(postings), lengths, readers, sizes)

    def __len__(self) -> int:
        return len(self.passages)

    def allowed(self, access: Access) -> np.ndarray:
        mask = np.zeros(len(self.passages), dtype=bool)
        for groups, indexes in self.readers.items():
            if access.allows(groups):
                mask[indexes] = True
        return mask

    def lexical(self, query: str, mask: np.ndarray) -> np.ndarray:
        scores = np.zeros(len(self.passages), dtype=np.float32)
        total = len(self.passages)
        average = float(self.lengths.mean()) if total else 0.0
        for term in query_terms(query):
            found = self.postings.get(term)
            if not found:
                continue
            idf = math.log(1 + (total - len(found) + 0.5) / (len(found) + 0.5))
            for index, count in found:
                norm = BM25_K1 * (1 - BM25_B + BM25_B * self.lengths[index] / max(average, 1.0))
                scores[index] += idf * count * (BM25_K1 + 1) / (count + norm)
        scores[~mask] = 0
        return scores

    def semantic(self, vector: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        query = vector.astype(np.float32)
        fits = self.sizes == query.size
        if fits.all():
            return self.vectors @ query, fits
        similarities = np.zeros(len(self.passages), dtype=np.float32)
        if fits.any():
            similarities[fits] = self.vectors[fits, : query.size] @ query
        return similarities, fits

    def search(self, vector: np.ndarray, query: str, access: Access, top_k: int) -> list[Hit]:
        if not self.passages or top_k <= 0:
            return []
        mask = self.allowed(access)
        if not mask.any():
            return []
        similarities, fits = self.semantic(vector)
        near = mask & fits
        lexical = self.lexical(query, mask)
        fused: dict[int, float] = defaultdict(float)
        for rank, index in enumerate(ranked(np.where(near, similarities, -np.inf), near)):
            fused[index] += 1 / (FUSION_K + rank + 1)
        for rank, index in enumerate(ranked(lexical, lexical > 0)):
            fused[index] += 1 / (FUSION_K + rank + 1)
        best = 2 / (FUSION_K + 1)
        order = sorted(fused, key=lambda index: (-fused[index], index))[:top_k]
        return [
            Hit(
                self.passages[index],
                round(fused[index] / best, 4),
                round(float(similarities[index]), 4),
                round(float(lexical[index]), 4),
            )
            for index in order
        ]


def stacked(vectors: np.ndarray | Sequence[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    if isinstance(vectors, np.ndarray):
        width = vectors.shape[1] if vectors.ndim == 2 else 0
        return vectors, np.full(len(vectors), width, dtype=np.int64)
    sizes = np.array([vector.size for vector in vectors], dtype=np.int64)
    if not len(vectors):
        return np.zeros((0, 0), dtype=np.float32), sizes
    if (sizes == sizes[0]).all():
        return np.vstack(vectors), sizes
    matrix = np.zeros((len(vectors), int(sizes.max())), dtype=np.float32)
    for row, vector in enumerate(vectors):
        matrix[row, : vector.size] = vector
    return matrix, sizes


def ranked(scores: np.ndarray, keep: np.ndarray) -> list[int]:
    found = np.flatnonzero(keep)
    if found.size == 0:
        return []
    count = min(CANDIDATES, found.size)
    chosen = found[np.argpartition(-scores[found], count - 1)[:count]]
    return [int(index) for index in sorted(chosen, key=lambda index: (-scores[index], index))]
