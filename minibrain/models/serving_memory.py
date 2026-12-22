import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache, partial

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.data.golden import golden_location
from minibrain.data.golden_rows import read_golden
from minibrain.data.splits import DatasetVersionError, read_split
from minibrain.ml.planner import Base, kv_bytes_per_token
from minibrain.models.deployments import owner_row, pools_of
from minibrain.models.full_versions import base_key_of
from minibrain.models.gpus import (
    ALWAYS_ON,
    CLASS_RANK,
    FIXED,
    GPU_CLASSES,
    ON_DEMAND,
    WHOLE,
    EngineSize,
    GpuClass,
    adapter_slots_bytes,
)
from minibrain.models.hardware import ENGINE_BUFFERS, GIB, engine_overhead, needed_bytes
from minibrain.models.on_demand import is_loading, last_request_of
from minibrain.models.placement import key_of, weights_of
from minibrain.models.tokens import counter_for
from minibrain.models.train_facts import base_facts, catalogue_base
from minibrain.registry.files import dataset_version_location, store_for
from minibrain.registry.models import BaseModel, CatalogModel, CatalogVariant, Deployment, Version
from minibrain.registry.service import NotFoundError
from minibrain.settings import Settings
from minibrain.tasks.examples import Example

SHARE_FLOOR = 2 * GIB
KV_ELEMENT = 2
WIDE_PRECISIONS = frozenset({"fp32", "float32"})
UNKNOWN_CONTEXT = 8192
TRIAL_TOKENS = 8192
LONGEST_STEP = 256
MEASURED_ROWS = 2000
TYPICAL_SHARE = 0.5
HIGH_SHARE = 0.95


@dataclass(frozen=True)
class ModelMemory:
    weights: int
    kv_per_token: int
    context: int | None
    adapters: int = 0

    @property
    def serving(self) -> int:
        engine = self.weights + self.adapters + engine_overhead(self.weights) + ENGINE_BUFFERS
        return max(needed_bytes(self.weights), engine)

    @property
    def longest_default(self) -> int:
        return self.context or UNKNOWN_CONTEXT

    def longest_of(self, asked: int | None) -> int:
        return min(asked or self.longest_default, self.longest_default)

    def share_for(self, longest: int) -> int:
        return max(SHARE_FLOOR, self.serving + self.kv_per_token * longest)

    def longest_in(self, memory: int) -> int:
        if self.kv_per_token <= 0:
            return self.longest_default
        fits = max(0, memory - self.serving) // self.kv_per_token
        return min(self.longest_default, fits // LONGEST_STEP * LONGEST_STEP)

    def requests_in(self, memory: int, tokens: int) -> int:
        each = self.kv_per_token * max(1, tokens)
        return max(0, memory - self.serving) // each if each > 0 else 0


def kv_element(session: Session, key: str) -> int:
    base = session.get(BaseModel, key)
    variant = base.variant if base is not None else None
    if variant is None:
        query = select(CatalogVariant).where(CatalogVariant.catalog_id == key).order_by(CatalogVariant.position)
        variant = session.scalar(query.limit(1))
    precision = variant.precision.lower() if variant is not None else ""
    return 4 if precision in WIDE_PRECISIONS else KV_ELEMENT


def model_memory(session: Session, settings: Settings, engine: str) -> ModelMemory:
    key = base_key_of(session, engine)
    weights = weights_of(session, engine)[0]
    try:
        base = base_facts(session, settings, key)
    except NotFoundError:
        entry = session.get(CatalogModel, key)
        if entry is not None and entry.variants:
            base = catalogue_base(entry, entry.variants[0])
        else:
            base = Base.of(key, None, weights, None, None)
    adapters = adapter_slots_bytes(base.shape)
    return ModelMemory(weights, kv_bytes_per_token(base.shape, kv_element(session, key)), base.context, adapters)


def class_of(row: Deployment) -> GpuClass:
    return GPU_CLASSES.get(row.gpu_class, ALWAYS_ON)


def strongest(rows: list[Deployment]) -> Deployment | None:
    return max(rows, key=lambda row: (CLASS_RANK[class_of(row)], -row.id), default=None)


def gb_bytes(value: float | None) -> int:
    return int(value * GIB) if value else 0


def engine_size(rows: list[Deployment], memory: Callable[[], ModelMemory], sharing: bool) -> EngineSize:
    setter = strongest(rows)
    gpu_class = class_of(setter) if setter is not None else ON_DEMAND
    if gpu_class == FIXED and not sharing:
        gpu_class = ALWAYS_ON
    if gpu_class == ALWAYS_ON:
        return WHOLE
    if not sharing:
        return EngineSize(ON_DEMAND, True)
    found = memory()
    asked = [found.longest_of(row.longest_request) for row in rows]
    longest = max(asked) if asked else min(found.longest_default, TRIAL_TOKENS)
    least = found.share_for(longest)
    if gpu_class == FIXED:
        reserved = [gb_bytes(row.memory_gb) for row in rows if class_of(row) == FIXED]
        return EngineSize(FIXED, False, max([least, *reserved]), longest)
    return EngineSize(ON_DEMAND, False, least, longest)


def deployments_by_engine(session: Session) -> dict[tuple[str, str], list[Deployment]]:
    found: dict[tuple[str, str], list[Deployment]] = {}
    for row in session.scalars(select(Deployment).order_by(Deployment.id)):
        for pool in sorted(pools_of(row)):
            found.setdefault((pool, key_of(row)), []).append(row)
    return found


def engines_in(session: Session, pool: str) -> dict[str, list[Deployment]]:
    return {key: rows for (where, key), rows in deployments_by_engine(session).items() if where == pool}


@dataclass(frozen=True)
class Typical:
    median: int
    high: int
    rows: int
    source: str


def example_text(instructions: str, example: Example) -> str:
    return "\n".join([instructions, *(turn.content for turn in example.turns), example.expected])


def percentile(ordered: list[int], share: float) -> int:
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def typical_of(counts: Iterable[int], source: str) -> Typical | None:
    ordered = sorted(counts)
    if not ordered:
        return None
    return Typical(percentile(ordered, TYPICAL_SHARE), percentile(ordered, HIGH_SHARE), len(ordered), source)


@lru_cache(maxsize=32)
def measured_lengths(location: str, golden: bool, instructions: str, counter: Callable[[str], int]) -> tuple[int, ...]:
    examples = read_golden(location) if golden else tuple(read_split(location, "train"))
    return tuple(counter(example_text(instructions, example)) for example in examples[:MEASURED_ROWS])


def data_source(session: Session, settings: Settings, version: Version) -> tuple[str, bool, str] | None:
    store = store_for(settings)
    found = version.dataset_version
    if found is not None and found.counts:
        name = found.dataset.name if found.dataset is not None else "its dataset"
        label = f"{name} v{found.number}" if found.number else name
        return dataset_version_location(session, store, found), False, label
    if version.golden_set is not None:
        return golden_location(session, store, version.golden_set), True, f"test examples v{version.golden_set.number}"
    return None


def typical_request(session: Session, settings: Settings, version: Version | None, base_key: str) -> Typical | None:
    if version is None:
        return None
    base = session.get(BaseModel, base_key)
    if base is None:
        return None
    loaded = counter_for(settings, base)
    if loaded.counter is None:
        return None
    try:
        source = data_source(session, settings, version)
        if source is None:
            return None
        location, golden, label = source
        counts = measured_lengths(location, golden, version.instructions or "", loaded.counter)
    except (DatasetVersionError, OSError, ValueError):
        return None
    return typical_of(counts, label)


class Sizes:
    def __init__(self, session: Session, settings: Settings, sharing: bool, pool: str) -> None:
        self.session = session
        self.settings = settings
        self.sharing = sharing
        self.rows = engines_in(session, pool)
        self.found: dict[str, EngineSize] = {}

    def of(self, key: str) -> EngineSize:
        if key not in self.found:
            memory = partial(model_memory, self.session, self.settings, key)
            self.found[key] = engine_size(self.rows.get(key, []), memory, self.sharing)
        return self.found[key]

    def used(self, key: str) -> float:
        rows = self.rows.get(key, [])
        return max((last_request_of(row).timestamp() for row in rows), default=0.0)

    def unloadable(self, key: str) -> bool:
        rows = self.rows.get(key, [])
        return bool(rows) and not any(is_loading(row) for row in rows)

    def setter(self, key: str) -> Deployment | None:
        return strongest(self.rows.get(key, []))

    def label(self, key: str) -> str:
        rows = self.rows.get(key, [])
        return owner_row(rows[0]).name if rows else key
