import re
from collections import defaultdict
from collections.abc import Sequence

import numpy as np

SHINGLE = 5
PERMUTATIONS = 128
BAND_ROWS = (1, 2, 4, 8, 16, 32)
RECALL = 0.85
PRIME = np.uint64((1 << 61) - 1)
LOW_BITS = np.uint64((1 << 32) - 1)
BASE = np.uint64(1_000_003)
SEED = 7
CHUNK = 20_000
MOST_CHARS = 4_000
MOST_CANDIDATES = 20
BUCKET_ROWS = 64
ESTIMATE_SLACK = 0.15
DEFAULT_THRESHOLD = 0.9

rng = np.random.default_rng(SEED)
FACTORS = rng.integers(1, (1 << 61) - 1, size=PERMUTATIONS, dtype=np.uint64)
OFFSETS = rng.integers(0, (1 << 61) - 1, size=PERMUTATIONS, dtype=np.uint64)
POWERS = np.array([int(BASE) ** power % (1 << 64) for power in range(SHINGLE - 1, -1, -1)], dtype=np.uint64)


def normalized(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def shingles(text: str) -> np.ndarray:
    codes = np.frombuffer(text.encode("utf-32-le"), dtype="<u4").astype(np.uint64)
    if len(codes) <= SHINGLE:
        return np.array([int((codes * POWERS[-len(codes) :]).sum())], dtype=np.uint64) & LOW_BITS
    windows = np.lib.stride_tricks.sliding_window_view(codes, SHINGLE)
    return np.unique((windows * POWERS).sum(axis=1) & LOW_BITS)


def signatures(hashed: Sequence[np.ndarray]) -> np.ndarray:
    found = np.full((len(hashed), PERMUTATIONS), np.iinfo(np.uint64).max, dtype=np.uint64)
    flat = np.concatenate(hashed) if hashed else np.zeros(0, dtype=np.uint64)
    owners = np.repeat(np.arange(len(hashed)), [len(item) for item in hashed])
    for begin in range(0, len(flat), CHUNK):
        part, parts_of = flat[begin : begin + CHUNK], owners[begin : begin + CHUNK]
        permuted = ((part[:, None] * FACTORS + OFFSETS) % PRIME) & LOW_BITS
        firsts, starts = np.unique(parts_of, return_index=True)
        found[firsts] = np.minimum(found[firsts], np.minimum.reduceat(permuted, starts, axis=0))
    return found


def band_rows(threshold: float) -> int:
    fitting = [rows for rows in BAND_ROWS if (rows / PERMUTATIONS) ** (1 / rows) <= threshold * RECALL]
    return max(fitting) if fitting else BAND_ROWS[0]


def jaccard(left: np.ndarray, right: np.ndarray) -> float:
    shared = len(np.intersect1d(left, right, assume_unique=True))
    return shared / (len(left) + len(right) - shared)


def likely(signed: np.ndarray, row: np.ndarray, candidates: list[int], threshold: float) -> list[int]:
    if not candidates:
        return []
    estimates = (signed[candidates] == row).mean(axis=1)
    order = np.argsort(-estimates, kind="stable")
    return [candidates[at] for at in order if estimates[at] >= threshold - ESTIMATE_SLACK]


def repeats(texts: Sequence[str], threshold: float = DEFAULT_THRESHOLD) -> list[int | None]:
    normal = [normalized(text) for text in texts]
    present = [index for index, text in enumerate(normal) if text]
    found: list[int | None] = [None] * len(texts)
    if not present:
        return found
    hashed = [shingles(normal[index][:MOST_CHARS]) for index in present]
    signed = signatures(hashed)
    rows = band_rows(threshold)
    buckets: list[dict[bytes, list[int]]] = [defaultdict(list) for _ in range(PERMUTATIONS // rows)]
    for position, index in enumerate(present):
        row = signed[position]
        keys = [row[band * rows : (band + 1) * rows].tobytes() for band in range(len(buckets))]
        candidates = list(dict.fromkeys(other for band, key in enumerate(keys) for other in buckets[band].get(key, ())))
        shortlist = likely(signed, row, candidates, threshold)[:MOST_CANDIDATES]
        match = next((other for other in shortlist if jaccard(hashed[position], hashed[other]) >= threshold), None)
        if match is not None:
            found[index] = present[match]
            continue
        for band, key in enumerate(keys):
            bucket = buckets[band][key]
            if len(bucket) < BUCKET_ROWS:
                bucket.append(position)
    return found
