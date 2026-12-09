import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from minibrain.registry.models import JobKind

LEASE = timedelta(seconds=60)
BASE_DELAY_SECONDS = 30
MAX_DELAY_SECONDS = 600


@dataclass(frozen=True)
class KindPolicy:
    max_attempts: int
    max_runtime: timedelta
    needs_gpu: bool


POLICIES: dict[str, KindPolicy] = {
    JobKind.TRAIN: KindPolicy(max_attempts=3, max_runtime=timedelta(hours=24), needs_gpu=True),
    JobKind.EVAL: KindPolicy(max_attempts=3, max_runtime=timedelta(hours=4), needs_gpu=True),
    JobKind.JUDGE: KindPolicy(max_attempts=3, max_runtime=timedelta(hours=4), needs_gpu=True),
    JobKind.DOWNLOAD: KindPolicy(max_attempts=3, max_runtime=timedelta(hours=12), needs_gpu=False),
    JobKind.IMPORT: KindPolicy(max_attempts=2, max_runtime=timedelta(hours=6), needs_gpu=False),
    JobKind.CATALOG_SYNC: KindPolicy(max_attempts=2, max_runtime=timedelta(minutes=10), needs_gpu=False),
    JobKind.VERIFY: KindPolicy(max_attempts=2, max_runtime=timedelta(hours=6), needs_gpu=False),
    JobKind.REPAIR: KindPolicy(max_attempts=3, max_runtime=timedelta(hours=12), needs_gpu=False),
    JobKind.EXPORT: KindPolicy(max_attempts=2, max_runtime=timedelta(hours=6), needs_gpu=True),
    JobKind.REFERENCE: KindPolicy(max_attempts=2, max_runtime=timedelta(hours=6), needs_gpu=False),
    JobKind.SQL: KindPolicy(max_attempts=2, max_runtime=timedelta(hours=4), needs_gpu=False),
    JobKind.GENERAL: KindPolicy(max_attempts=3, max_runtime=timedelta(hours=4), needs_gpu=True),
    JobKind.LABEL: KindPolicy(max_attempts=2, max_runtime=timedelta(hours=12), needs_gpu=False),
    JobKind.INDEX_SYNC: KindPolicy(max_attempts=2, max_runtime=timedelta(hours=6), needs_gpu=False),
    JobKind.NAMES_MODEL: KindPolicy(max_attempts=3, max_runtime=timedelta(hours=2), needs_gpu=False),
}


def policy(kind: str) -> KindPolicy:
    return POLICIES[kind]


def backoff(attempt: int, jitter: Callable[[], float] = random.random) -> timedelta:
    ceiling = min(MAX_DELAY_SECONDS, BASE_DELAY_SECONDS * 2 ** max(attempt - 1, 0))
    return timedelta(seconds=ceiling * (0.5 + jitter() / 2))
