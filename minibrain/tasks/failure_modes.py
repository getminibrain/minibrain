import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
JOIN = 0.3
MIN_SIZE = 2
REASON_WEIGHT = 2.0
NAME_WORDS = 3
FALLBACK_NAME = "Low scores"
STOP_WORDS = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "also",
        "am",
        "an",
        "and",
        "any",
        "are",
        "aren't",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "can't",
        "cannot",
        "could",
        "couldn't",
        "did",
        "didn't",
        "do",
        "does",
        "doesn't",
        "doing",
        "don't",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "get",
        "got",
        "had",
        "hadn't",
        "has",
        "hasn't",
        "have",
        "haven't",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "isn't",
        "it",
        "it's",
        "its",
        "itself",
        "just",
        "let",
        "me",
        "more",
        "most",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "please",
        "same",
        "she",
        "should",
        "shouldn't",
        "so",
        "some",
        "such",
        "than",
        "that",
        "that's",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "there's",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "wasn't",
        "we",
        "were",
        "weren't",
        "what",
        "what's",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "won't",
        "would",
        "wouldn't",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
        "answer",
        "answers",
        "question",
        "asked",
        "asks",
        "user",
        "model",
        "response",
        "reply",
        "says",
        "said",
        "one",
        "two",
    ]
)

Vector = dict[str, float]


@dataclass(frozen=True)
class Low:
    id: int
    input: str
    reason: str


def terms(text: str) -> list[str]:
    return [word for word in WORD.findall(text.lower()) if len(word) > 2 and word not in STOP_WORDS]


def counts(item: Low) -> Counter[str]:
    found: Counter[str] = Counter(terms(item.input))
    for term, count in Counter(terms(item.reason)).items():
        found[term] += count * REASON_WEIGHT
    return found


def idf(documents: Sequence[Counter[str]]) -> dict[str, float]:
    seen: Counter[str] = Counter(term for document in documents for term in document)
    total = len(documents)
    return {term: math.log((1 + total) / (1 + found)) + 1 for term, found in seen.items()}


def normalized(vector: Vector) -> Vector:
    length = math.sqrt(sum(value * value for value in vector.values()))
    return {term: value / length for term, value in vector.items()} if length else {}


def vectors(items: Sequence[Low]) -> list[Vector]:
    documents = [counts(item) for item in items]
    weights = idf(documents)
    return [normalized({term: count * weights[term] for term, count in document.items()}) for document in documents]


def cosine(left: Vector, right: Vector) -> float:
    small, large = (left, right) if len(left) <= len(right) else (right, left)
    return sum(value * large.get(term, 0.0) for term, value in small.items())


def centroid(members: Sequence[Vector]) -> Vector:
    summed: dict[str, float] = {}
    for vector in members:
        for term, value in vector.items():
            summed[term] = summed.get(term, 0.0) + value
    return normalized(summed)


def nearest(vector: Vector, centroids: Sequence[Vector], threshold: float) -> int | None:
    best, chosen = threshold, None
    for index, center in enumerate(centroids):
        similarity = cosine(vector, center)
        if similarity >= best and (chosen is None or similarity > best):
            best, chosen = similarity, index
    return chosen


def leader_groups(found: Sequence[Vector], threshold: float) -> list[list[int]]:
    groups: list[list[int]] = []
    centroids: list[Vector] = []
    for index, vector in enumerate(found):
        chosen = nearest(vector, centroids, threshold) if vector else None
        if chosen is None:
            groups.append([index])
            centroids.append(vector)
            continue
        groups[chosen].append(index)
        centroids[chosen] = centroid([found[member] for member in groups[chosen]])
    return groups


def refined(found: Sequence[Vector], groups: list[list[int]], threshold: float) -> list[list[int]]:
    centroids = [centroid([found[member] for member in group]) for group in groups]
    home = {member: position for position, group in enumerate(groups) for member in group}
    regrouped: list[list[int]] = [[] for _ in groups]
    for index, vector in enumerate(found):
        chosen = nearest(vector, centroids, threshold) if vector else None
        regrouped[home[index] if chosen is None else chosen].append(index)
    return [group for group in regrouped if group]


def cluster(items: Sequence[Low], threshold: float = JOIN, min_size: int = MIN_SIZE) -> list[list[int]]:
    ordered = sorted(items, key=lambda item: item.id)
    found = vectors(ordered)
    groups = refined(found, leader_groups(found, threshold), threshold)
    kept = [sorted(ordered[index].id for index in group) for group in groups if len(group) >= min_size]
    return sorted(kept, key=lambda group: (-len(group), group[0]))


def common_words(items: Sequence[Low], limit: int = NAME_WORDS) -> list[str]:
    documents = [counts(item) for item in items]
    spread: Counter[str] = Counter(term for document in documents for term in document)
    weight: Counter[str] = Counter()
    for document in documents:
        weight.update(document)
    ranked = sorted(spread, key=lambda term: (-spread[term], -weight[term], term))
    return ranked[:limit]


def words_name(words: Sequence[str]) -> str:
    return " · ".join(words) if words else FALLBACK_NAME
