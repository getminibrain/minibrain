import math
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from minibrain.ml.methods import (
    DPO,
    FULL,
    GENERATION_CHOICES,
    GRPO,
    GRPO_GENERATIONS,
    LEARNING_RATES,
    METHODS,
    SFT,
    SUPERVISED,
    label_of,
)
from minibrain.tasks.general_mix import DEFAULT_SHARE, MIX, general_rows

GIB = 1024**3
HEADROOM = 0.85
TIGHT_SHARE = 0.9
EFFECTIVE_BATCH = 16
MICRO_BATCHES = (8, 4, 2, 1)
MPS_MICRO_BATCHES = (1,)
LORA_DROPOUT = 0.05
PROMPT_TOKENS = 48
CHARS_PER_TOKEN = 4
SEQ_STEP = 16
MIN_SEQ = 32
REFERENCE_SEQ = 512
MAX_RANK = 64
DEFAULT_SEED = 7
PINNED = ("strategy", "checkpointing", "micro_batch")
EVAL_ROWS = 64
EVAL_SHARE = 0.1
SETUP_MINUTES = 2.0
WORK_MINUTES = 5.5e-4
EVAL_MINUTES = 4e-4

LORA = "lora"
QLORA = "qlora"
STRATEGIES = (LORA, QLORA)
ALL_STRATEGIES = (LORA, QLORA, FULL)
QUANTIZER = "bitsandbytes"
SHARDED_BETA = "training on several GPUs is in beta and can need more memory than planned"
QLORA_EXTRA = "minibrain[qlora]"
GPU_KINDS = ("cuda", "rocm", "xpu")
SHARDED_KINDS = ("cuda",)
SHARDED_SIZES = (2, 4, 8)
SHARDED_STRATEGIES = (LORA, FULL)
SHARDED_METHODS = (SFT, FULL, DPO)
SHARDING_BUFFERS = int(1.0 * GIB)
GATHERED_LAYERS = 4
MASTER_BYTES = 4
SHARDED_SPEED = 0.85
DEVICES = {"cuda": "cuda", "rocm": "cuda", "xpu": "xpu", "mps": "mps", "cpu": "cpu"}
MEMORY_LABELS = {
    "cuda": "GPU memory",
    "rocm": "GPU memory",
    "xpu": "GPU memory",
    "mps": "GPU-usable unified memory",
    "cpu": "RAM",
}

HALF = "fp16"
WHOLE = "fp32"
NF4_BYTES = 0.516
LOGIT_BYTES = 12
SHARDED_PARTS = ("weights", "adapter", "gradients", "optimizer", "reference")
FIXED_OVERHEAD = {"cuda": 1.0 * GIB, "xpu": 1.0 * GIB, "mps": 0.5 * GIB, "cpu": 1.0 * GIB}
FRAGMENTATION = 1.1
VOCABULARY_TILE = 8192
TILE_BYTES = 34
SCORED_TOKENS = 4096
MAC_OVERHEAD = int(1.75 * GIB)
MAC_POOL_BYTES = 16
MAC_STORED_MARGIN = 1.25
FILE_BYTES = 2

DEVICE_SPEED = {"cuda": 1.0, "xpu": 0.5, "mps": 0.15, "cpu": 0.05}
STRATEGY_SPEED = {LORA: 1.0, QLORA: 0.7, FULL: 0.75}
METHOD_WORK = {SFT: 1.0, FULL: 1.3, DPO: 3.0}
GRPO_WORK_PER_ANSWER = 3.0
PLANNING_INPUTS = ("method", "judge_params")
CHECKPOINT_SPEED = 0.75
BATCH_SPEED = {1: 0.55, 2: 0.75, 4: 0.9, 8: 1.0}


class PlanError(ValueError):
    pass


@dataclass(frozen=True)
class Shape:
    hidden: int
    layers: int
    vocab: int
    heads: int
    kv_heads: int
    head_dim: int
    intermediate: int
    tied: bool = False
    encoders: bool = False

    @property
    def q_dim(self) -> int:
        return self.heads * self.head_dim

    @property
    def kv_dim(self) -> int:
        return self.kv_heads * self.head_dim

    @property
    def embedding_params(self) -> int:
        return self.vocab * self.hidden * (1 if self.tied else 2)

    @property
    def dense_params(self) -> int:
        attention = 2 * self.hidden * self.q_dim + 2 * self.hidden * self.kv_dim
        return self.embedding_params + self.layers * (attention + 3 * self.hidden * self.intermediate)

    @staticmethod
    def from_dict(data: dict[str, Any] | None) -> "Shape | None":
        if not data:
            return None
        try:
            return Shape(
                hidden=int(data["hidden"]),
                layers=int(data["layers"]),
                vocab=int(data["vocab"]),
                heads=int(data["heads"]),
                kv_heads=int(data["kv_heads"]),
                head_dim=int(data["head_dim"]),
                intermediate=int(data["intermediate"]),
                tied=bool(data.get("tied", False)),
                encoders=bool(data.get("encoders", False)),
            )
        except (KeyError, TypeError, ValueError):
            return None

    @staticmethod
    def guess(params: float) -> "Shape":
        billions = max(params / 1e9, 0.05)
        width = 40_000 * billions**0.62
        layers = max(12, min(96, round(28 * billions**0.18)))
        hidden = max(512, round(width / layers / 128) * 128)
        heads = max(1, hidden // 128)
        return Shape(hidden, layers, 152_064, heads, max(1, heads // 4), 128, round(hidden * 3.5), False)


@dataclass(frozen=True)
class Base:
    name: str
    params: float
    context: int | None
    shape: Shape
    moe: bool = False
    quantized: str | None = None

    @staticmethod
    def of(
        name: str,
        params_b: float | None,
        weights_bytes: int | None,
        context: int | None,
        shape: dict[str, Any] | None,
        moe: bool = False,
        quantized: str | None = None,
    ) -> "Base":
        listed = (params_b or 0.0) * 1e9 or (weights_bytes or 0) / 2
        found = Shape.from_dict(shape)
        params = found.dense_params if found is not None and not moe and not found.encoders else listed
        return Base(name, params, context, found or Shape.guess(listed), moe, quantized)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "params": self.params,
            "context": self.context,
            "shape": asdict(self.shape),
            "moe": self.moe,
            "quantized": self.quantized,
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Base":
        params = float(data["params"])
        shape = Shape.from_dict(data.get("shape")) or Shape.guess(params)
        return Base(str(data["name"]), params, data.get("context"), shape, bool(data.get("moe")), data.get("quantized"))


@dataclass(frozen=True)
class Machine:
    name: str
    kind: str
    gpu_bytes: int | None
    ram_bytes: int | None
    libraries: frozenset[str] = field(default_factory=frozenset)
    pool: str = ""
    host: str = ""
    gpus: int = 1

    @property
    def device(self) -> str:
        return DEVICES.get(self.kind, "cpu")

    @property
    def memory_label(self) -> str:
        return MEMORY_LABELS.get(self.kind, "memory")

    @property
    def place(self) -> str:
        return f"{self.name} in pool {self.pool}" if self.pool else self.name

    @property
    def available_bytes(self) -> int | None:
        return self.ram_bytes if self.device == "cpu" else self.gpu_bytes

    @property
    def quantizes(self) -> bool:
        return self.kind in GPU_KINDS and QUANTIZER in self.libraries

    @property
    def micro_batches(self) -> tuple[int, ...]:
        return MPS_MICRO_BATCHES if self.device == "mps" else MICRO_BATCHES

    @property
    def shard_sizes(self) -> tuple[int, ...]:
        if self.kind not in SHARDED_KINDS:
            return ()
        return tuple(size for size in SHARDED_SIZES if size <= self.gpus)

    @staticmethod
    def from_report(report: Any, pool: str = "") -> "Machine":
        gpus = [int(gpu.memory_bytes) for gpu in report.gpus]
        memory = max(gpus) if gpus else report.usable_bytes
        name = report.accelerator_name or report.host
        libraries = frozenset(report.versions)
        count = len(gpus) if report.accelerator in SHARDED_KINDS and gpus else 1
        return Machine(name, report.accelerator, memory, report.ram_bytes, libraries, pool, report.host, count)


@dataclass(frozen=True)
class Settings:
    strategy: str | None = None
    checkpointing: bool | None = None
    micro_batch: int | None = None
    seq_len: int | None = None
    rank: int = 16
    learning_rate: float = 2e-4
    warmup: float = 0.05
    scheduler: str = "cosine"
    dropout: float = LORA_DROPOUT
    weight_decay: float = 0.0
    epochs: float = 1.0
    max_rows: int = 3000
    alpha: int | None = None
    grad_accum: int | None = None
    eval_every: int | None = None
    seed: int = DEFAULT_SEED
    general_share: float = DEFAULT_SHARE
    method: str = SFT
    generations: int = GRPO_GENERATIONS
    judge_params: float = 0.0

    @staticmethod
    def defaults_for(method: str) -> "Settings":
        return Settings(method=method, learning_rate=LEARNING_RATES.get(method, LEARNING_RATES[SFT]))

    def overrides(self) -> list[str]:
        defaults = Settings.defaults_for(self.method)
        return [
            name
            for name, value in asdict(self).items()
            if name not in PLANNING_INPUTS and value != getattr(defaults, name)
        ]

    @property
    def lora_alpha(self) -> int:
        return self.alpha if self.alpha is not None else 2 * self.rank


@dataclass(frozen=True)
class Option:
    strategy: str
    checkpointing: bool
    micro_batch: int
    grad_accum: int
    device: str
    precision: str
    optimizer: str
    peak_bytes: int
    parts: dict[str, int]
    available_bytes: int | None
    supported: bool = True
    reason: str | None = None
    devices: int = 1

    @property
    def usable_bytes(self) -> int | None:
        return None if self.available_bytes is None else int(self.available_bytes * HEADROOM)

    @property
    def roomy(self) -> bool:
        usable = self.usable_bytes
        return usable is None or self.peak_bytes <= usable

    @property
    def fits(self) -> bool:
        return self.supported and self.roomy

    @property
    def speed(self) -> float:
        device = DEVICE_SPEED.get(self.device, 0.05)
        batch = BATCH_SPEED.get(self.micro_batch, 1.0)
        checkpoint = CHECKPOINT_SPEED if self.checkpointing else 1.0
        sharded = self.devices * SHARDED_SPEED if self.devices > 1 else 1.0
        return device * STRATEGY_SPEED[self.strategy] * checkpoint * batch * sharded

    @property
    def label(self) -> str:
        checkpointing = " with checkpointing" if self.checkpointing else ""
        across = f" across {self.devices} GPUs" if self.devices > 1 else ""
        return f"{strategy_name(self.strategy, self.precision)}{checkpointing}{across}"


def strategy_name(strategy: str, precision: str) -> str:
    if strategy == QLORA:
        return "QLoRA 4-bit"
    if strategy == FULL:
        return f"Full weights {precision}"
    return f"LoRA {precision}"


@dataclass(frozen=True)
class Plan:
    base: Base
    machine: Machine | None
    settings: Settings
    seq_len: int
    rows: int
    chosen: Option | None
    options: list[Option]
    refusal: str | None = None
    note: str | None = None
    smallest: Option | None = None
    machines: list["Plan"] = field(default_factory=list)
    general: int = 0

    @property
    def steps(self) -> int | None:
        chosen = self.chosen
        if chosen is None:
            return None
        return train_steps(self.rows, self.settings.epochs, chosen.micro_batch * chosen.devices, chosen.grad_accum)

    @property
    def warmup_steps(self) -> int | None:
        steps = self.steps
        return None if steps is None else warmup_steps(self.settings.warmup, steps)

    def minutes(self, held_out_rows: int) -> float | None:
        if self.chosen is None:
            return None
        settings = self.settings
        return train_minutes(
            self.base,
            self.chosen,
            self.rows,
            settings.epochs,
            settings.rank,
            self.seq_len,
            held_out_rows,
            settings.eval_every,
            settings,
        )

    @property
    def basis(self) -> str:
        if self.refusal:
            return self.refusal
        chosen = self.chosen
        if chosen is None or chosen.available_bytes is None or self.machine is None:
            return "No machine that trains has reported its memory yet; the worker that takes the job plans on its own."
        each = f" on each GPU · {SHARDED_BETA}" if chosen.devices > 1 else ""
        return f"{chosen.label} · fits in {gigabytes(chosen.peak_bytes)} of {gigabytes(chosen.available_bytes)}{each}"

    def recipe(self) -> dict[str, Any]:
        settings = self.settings
        chosen = self.chosen
        found: dict[str, Any] = {
            "max_rows": settings.max_rows,
            "epochs": settings.epochs,
            "rank": settings.rank,
            "alpha": settings.lora_alpha,
            "learning_rate": settings.learning_rate,
            "warmup": settings.warmup,
            "scheduler": settings.scheduler,
            "dropout": settings.dropout,
            "weight_decay": settings.weight_decay,
            "seq_len": self.seq_len,
            "seed": settings.seed,
            "overrides": settings.overrides(),
            "method": settings.method,
        }
        if settings.eval_every is not None:
            found["eval_every"] = settings.eval_every
        if settings.method == GRPO:
            found["generations"] = settings.generations
        if settings.method in SUPERVISED:
            found["general_share"] = settings.general_share
        if self.general:
            found["general_mix"] = MIX.record(self.general, settings.general_share)
        if chosen is None:
            return found
        return found | {
            "strategy": chosen.strategy,
            "checkpointing": chosen.checkpointing,
            "micro_batch": chosen.micro_batch,
            "grad_accum": chosen.grad_accum,
            "device": chosen.device,
            "precision": chosen.precision,
            "optimizer": chosen.optimizer,
            "devices": chosen.devices,
            "plan": {
                "machine": self.machine.name if self.machine else None,
                "pool": self.machine.pool if self.machine else None,
                "peak_bytes": chosen.peak_bytes,
                "available_bytes": chosen.available_bytes,
                "label": chosen.label,
                "devices": chosen.devices,
            },
        }


def gigabytes(value: float) -> str:
    amount = value / GIB
    return f"{amount:.0f} GB" if amount >= 10 else f"{amount:.1f} GB"


def round_seq(tokens: int) -> int:
    return max(MIN_SEQ, SEQ_STEP * math.ceil(tokens / SEQ_STEP))


def estimated_tokens(characters: int) -> int:
    return math.ceil(characters / CHARS_PER_TOKEN) + PROMPT_TOKENS


def gathered_bytes(base: Base, element: int) -> int:
    layer = int(base.params / max(base.shape.layers, 1) * element)
    head = base.shape.vocab * base.shape.hidden * element
    return GATHERED_LAYERS * layer + 2 * head + SHARDING_BUFFERS


def sharded(parts: dict[str, int], devices: int, gathered: int) -> dict[str, int]:
    if devices <= 1:
        return parts
    split = {name: -(-amount // devices) if name in SHARDED_PARTS else amount for name, amount in parts.items()}
    return split | {"sharding": gathered}


def grad_accum_for(micro_batch: int) -> int:
    return max(1, round(EFFECTIVE_BATCH / micro_batch))


def train_steps(rows: int, epochs: float, micro_batch: int, grad_accum: int) -> int:
    return max(1, math.ceil(rows * epochs / (micro_batch * grad_accum)))


def warmup_steps(ratio: float, steps: int) -> int:
    return max(1, math.floor(ratio * steps + 0.5)) if ratio > 0 else 0


def scheduler_type(scheduler: str, warmup: int) -> str:
    return "constant_with_warmup" if scheduler == "constant" and warmup > 0 else scheduler


def loss_rows(held_out_rows: int) -> int:
    return min(held_out_rows, EVAL_ROWS)


def eval_checks(steps: int, eval_every: int | None) -> int:
    if eval_every is not None:
        return (steps - 1) // eval_every + 1
    return max(1, steps // math.ceil(steps * EVAL_SHARE))


def method_work(settings: "Settings | None") -> float:
    if settings is None:
        return 1.0
    if settings.method == GRPO:
        return settings.generations * GRPO_WORK_PER_ANSWER
    return METHOD_WORK.get(settings.method, 1.0)


def train_minutes(
    base: Base,
    option: Option,
    rows: int,
    epochs: float,
    rank: int,
    seq: int,
    held_out_rows: int,
    eval_every: int | None = None,
    settings: "Settings | None" = None,
) -> float:
    billions = base.params / 1e9
    adapter = 1.0 if option.strategy == FULL else 1 + rank / 32
    work = rows * epochs * billions * (seq / REFERENCE_SEQ) * adapter * WORK_MINUTES * method_work(settings)
    scored = loss_rows(held_out_rows)
    if scored <= 0:
        return SETUP_MINUTES + work / option.speed
    device = DEVICE_SPEED.get(option.device, 0.05)
    checks = eval_checks(train_steps(rows, epochs, option.micro_batch, option.grad_accum), eval_every)
    return SETUP_MINUTES + work / option.speed + checks * scored * billions * EVAL_MINUTES / device


def lora_params(shape: Shape, rank: int) -> int:
    per_layer = 7 * shape.hidden + 2 * shape.q_dim + 2 * shape.kv_dim + 3 * shape.intermediate
    return rank * shape.layers * per_layer


def precision_of(machine: Machine) -> str:
    return "bf16" if machine.kind in GPU_KINDS else WHOLE


def precisions_of(base: Base, machine: Machine, settings: "Settings") -> tuple[str, ...]:
    supervised = settings.method == SFT and settings.strategy != QLORA
    halves = machine.device == "mps" and supervised and not base.shape.encoders
    return (WHOLE, HALF) if halves else (precision_of(machine),)


def optimizer_of(machine: Machine, devices: int = 1) -> str:
    if devices > 1 or not machine.quantizes:
        return "adamw_torch"
    return "paged_adamw_8bit" if machine.kind == "cuda" else "adamw_8bit"


def weights_bytes(base: Base, strategy: str, element: int) -> int:
    if strategy in (LORA, FULL):
        return int(base.params * element)
    embeddings = min(base.shape.embedding_params, base.params)
    return int((base.params - embeddings) * NF4_BYTES + embeddings * 2)


def adapter_bytes(base: Base, strategy: str, rank: int, optimizer: str) -> int:
    count = lora_params(base.shape, rank)
    states = 2 if "8bit" in optimizer else (4 if strategy == QLORA else 8)
    weights_and_grads = 4 if strategy == QLORA else 8
    return count * (weights_and_grads + states)


def full_update_bytes(base: Base, optimizer: str, element: int) -> dict[str, int]:
    states = 2 if "8bit" in optimizer else 2 * element
    return {"gradients": int(base.params * element), "optimizer": int(base.params * states)}


def master_bytes(base: Base) -> dict[str, int]:
    every = int(base.params * MASTER_BYTES)
    return {"weights": every, "gradients": every, "optimizer": 2 * every}


def kv_bytes_per_token(shape: Shape, element: int) -> int:
    return shape.layers * 2 * shape.kv_dim * element


def generation_bytes(base: Base, seq: int, element: int) -> int:
    cache = EFFECTIVE_BATCH * seq * kv_bytes_per_token(base.shape, element)
    return int((cache + EFFECTIVE_BATCH * base.shape.vocab * 4) * FRAGMENTATION)


def trainable_parts(base: Base, strategy: str, settings: "Settings", optimizer: str, element: int) -> dict[str, int]:
    if strategy == FULL:
        return full_update_bytes(base, optimizer, element)
    parts = {"adapter": adapter_bytes(base, strategy, settings.rank, optimizer)}
    if settings.method == DPO:
        parts["reference"] = lora_params(base.shape, settings.rank) * 4
    return parts


def method_parts(base: Base, settings: "Settings", seq: int, element: int) -> dict[str, int]:
    if settings.method != GRPO:
        return {}
    parts = {"generation": generation_bytes(base, seq, element)}
    if settings.judge_params > 0:
        parts["judge"] = int(settings.judge_params * element)
    return parts


def sequences_per_row(settings: "Settings") -> int:
    return 2 if settings.method == DPO else 1


def activation_bytes(
    base: Base, machine: Machine, checkpointing: bool, tokens: int, seq: int, element: int, adapter: int
) -> int:
    shape = base.shape
    frozen = 4 * shape.hidden + 4 * shape.q_dim + 3 * shape.kv_dim + 4 * shape.intermediate
    trained = int(1.5 * (5 * shape.hidden + shape.q_dim + shape.intermediate))
    scores = 0 if machine.device == "cuda" else shape.heads * seq * adapter
    per_layer = frozen * element + trained * adapter + scores
    stored = shape.layers * shape.hidden * element + per_layer if checkpointing else shape.layers * per_layer
    return tokens * stored


def supervised_lora_on_a_mac(machine: Machine, strategy: str, settings: "Settings") -> bool:
    return machine.device == "mps" and strategy == LORA and settings.method == SFT


def mac_parts(base: Base, parts: dict[str, int], checkpointing: bool, tokens: int, seq: int) -> dict[str, int]:
    shape = base.shape
    found = parts | {
        "activations": int(parts["activations"] * (1.0 if checkpointing else MAC_STORED_MARGIN)),
        "logits": int(min(tokens, SCORED_TOKENS) * min(shape.vocab, VOCABULARY_TILE) * TILE_BYTES * FRAGMENTATION),
        "pool": tokens * seq * shape.heads * MAC_POOL_BYTES,
        "overhead": MAC_OVERHEAD,
    }
    loading = parts["weights"] + int(base.params * FILE_BYTES) + MAC_OVERHEAD
    return found | {"loading": max(0, loading - sum(found.values()))}


def support(machine: Machine, strategy: str) -> tuple[bool, str | None]:
    if strategy != QLORA or machine.quantizes:
        return True, None
    if machine.kind in GPU_KINDS:
        return False, f"QLoRA needs bitsandbytes on the worker ({QLORA_EXTRA})"
    return False, "QLoRA needs an NVIDIA GPU"


def estimate(
    base: Base,
    machine: Machine,
    strategy: str,
    checkpointing: bool,
    micro_batch: int,
    seq: int,
    rank: int,
    settings: "Settings | None" = None,
    devices: int = 1,
    precision: str | None = None,
) -> Option:
    chosen = replace(settings, rank=rank) if settings is not None else Settings(rank=rank)
    precision = precision or precision_of(machine)
    element = 4 if precision == WHOLE else 2
    adapter = 4 if precision == HALF else element
    optimizer = optimizer_of(machine, devices)
    tokens = micro_batch * seq * sequences_per_row(chosen)
    dequantize = base.shape.hidden * max(base.shape.intermediate, base.shape.q_dim) * 2 if strategy == QLORA else 0
    dynamic = activation_bytes(base, machine, checkpointing, tokens, seq, element, adapter) + dequantize
    parts = {"weights": weights_bytes(base, strategy, element)}
    parts.update(trainable_parts(base, strategy, chosen, optimizer, element))
    if strategy == FULL and devices > 1:
        parts.update(master_bytes(base))
    parts["activations"] = int(dynamic * FRAGMENTATION)
    parts["logits"] = int(tokens * base.shape.vocab * LOGIT_BYTES * FRAGMENTATION)
    parts.update(method_parts(base, chosen, seq, element))
    parts["overhead"] = int(FIXED_OVERHEAD.get(machine.device, GIB))
    if supervised_lora_on_a_mac(machine, strategy, chosen):
        parts = mac_parts(base, parts, checkpointing, tokens, seq)
    parts = sharded(parts, devices, gathered_bytes(base, element))
    supported, reason = support(machine, strategy)
    return Option(
        strategy=strategy,
        checkpointing=checkpointing,
        micro_batch=micro_batch,
        grad_accum=grad_accum_for(micro_batch * devices),
        device=machine.device,
        precision=precision,
        optimizer=optimizer,
        peak_bytes=sum(parts.values()),
        parts=parts,
        available_bytes=machine.available_bytes,
        supported=supported,
        reason=reason,
        devices=devices,
    )


def seq_len_for(base: Base, settings: Settings, longest_tokens: int) -> int:
    if settings.seq_len is not None:
        if base.context and settings.seq_len > base.context:
            raise PlanError(f"Sequence length {settings.seq_len:,} is past {base.name}'s context of {base.context:,}")
        return settings.seq_len
    fitted = round_seq(longest_tokens)
    return min(fitted, base.context) if base.context else fitted


def settings_of(recipe: dict[str, Any], keep: tuple[str, ...]) -> Settings:
    overrides = set(recipe.get("overrides") or [])
    pinned = {name: recipe.get(name) for name in PINNED if name in keep or name in overrides}
    return Settings(
        strategy=pinned.get("strategy"),
        checkpointing=pinned.get("checkpointing"),
        micro_batch=pinned.get("micro_batch"),
        seq_len=int(recipe["seq_len"]) if "seq_len" in overrides else None,
        rank=int(recipe["rank"]),
        learning_rate=float(recipe["learning_rate"]),
        warmup=float(recipe.get("warmup", Settings.warmup)),
        scheduler=str(recipe.get("scheduler", Settings.scheduler)),
        dropout=float(recipe.get("dropout", Settings.dropout)),
        weight_decay=float(recipe.get("weight_decay", Settings.weight_decay)),
        epochs=float(recipe["epochs"]),
        max_rows=int(recipe["max_rows"]),
        alpha=int(recipe["alpha"]) if "alpha" in overrides else None,
        grad_accum=int(recipe["grad_accum"]) if "grad_accum" in overrides else None,
        eval_every=int(recipe["eval_every"]) if recipe.get("eval_every") else None,
        seed=int(recipe.get("seed", DEFAULT_SEED)),
        general_share=float(recipe.get("general_share") or 0.0),
        method=str(recipe.get("method") or SFT),
        generations=int(recipe.get("generations") or GRPO_GENERATIONS),
        judge_params=float(recipe.get("judge_params") or 0.0),
    )


def strategies_for(settings: Settings) -> list[str]:
    if settings.strategy:
        return [settings.strategy]
    return [FULL] if settings.method == FULL else list(STRATEGIES)


def shard_sizes(machine: Machine, settings: Settings) -> tuple[int, ...]:
    return (1, *machine.shard_sizes) if settings.method in SHARDED_METHODS else (1,)


def micro_batches_for(settings: Settings, allowed: list[int], devices: int) -> list[int]:
    if settings.micro_batch:
        return [settings.micro_batch]
    return [size for size in allowed if size * devices <= EFFECTIVE_BATCH] or [1]


def candidates(
    base: Base, machine: Machine, settings: Settings, seq: int, rows: int, precision: str | None = None
) -> list[Option]:
    strategies = strategies_for(settings)
    checkpoints = [settings.checkpointing] if settings.checkpointing is not None else [False, True]
    allowed = [size for size in machine.micro_batches if size <= max(rows, 1)] or [1]
    found = [
        estimate(base, machine, strategy, checkpointing, batch, seq, settings.rank, settings, devices, precision)
        for devices in shard_sizes(machine, settings)
        for strategy in strategies
        if devices == 1 or strategy in SHARDED_STRATEGIES
        for checkpointing in checkpoints
        for batch in micro_batches_for(settings, allowed, devices)
    ]
    if settings.grad_accum is None:
        return found
    return [replace(option, grad_accum=settings.grad_accum) for option in found]


@dataclass(frozen=True)
class Need:
    devices: int
    peak: int


def options_for(base: Base, machine: Machine, settings: Settings, seq: int, rows: int) -> list[Option]:
    found: list[Option] = []
    for precision in precisions_of(base, machine, settings):
        found = candidates(base, machine, settings, seq, rows, precision)
        if machine.available_bytes and best(found) is not None:
            return found
    return found


def smallest_need(base: Base, machine: Machine, settings: Settings, seq: int) -> Need | None:
    found = smallest_of(options_for(base, machine, settings, seq, 1))
    return None if found is None else Need(found.devices, found.peak_bytes)


def smallest_peak(base: Base, machine: Machine, settings: Settings, seq: int) -> int | None:
    found = smallest_need(base, machine, settings, seq)
    return None if found is None else found.peak


def fastest(options: list[Option]) -> Option | None:
    return max(options, key=lambda option: (option.speed, -option.peak_bytes), default=None)


def fewest_devices(options: list[Option]) -> list[Option]:
    least = min((option.devices for option in options), default=1)
    return [option for option in options if option.devices == least]


def best(options: list[Option]) -> Option | None:
    return fastest(fewest_devices([option for option in options if option.fits]))


def shown(options: list[Option], devices: int = 1) -> list[Option]:
    found: list[Option] = []
    for strategy in ALL_STRATEGIES:
        for checkpointing in (False, True):
            group = [
                o
                for o in options
                if o.strategy == strategy and o.checkpointing == checkpointing and o.devices == devices
            ]
            if group:
                found.append(best(group) or min(group, key=lambda option: option.peak_bytes))
    return found


def missed(options: list[Option], chosen: Option | None) -> str | None:
    wanted = fastest(fewest_devices([option for option in options if option.roomy]))
    if wanted is None or wanted.supported or (chosen is not None and chosen.speed >= wanted.speed):
        return None
    return f"{wanted.label} would fit in {gigabytes(wanted.peak_bytes)}, but {wanted.reason}."


def refusal(base: Base, machine: Machine, options: list[Option], settings: Settings, seq: int) -> str:
    supported = [option for option in options if option.supported]
    note = missed(options, None)
    if not supported:
        return f"{base.name} cannot train on {machine.place}: {note or 'no strategy runs there.'}"
    smallest = min(supported, key=lambda option: (option.peak_bytes, option.devices))
    available = machine.available_bytes or 0
    rows = "1 row" if smallest.micro_batch == 1 else f"{smallest.micro_batch} rows"
    each = f" on each of {smallest.devices} GPUs" if smallest.devices > 1 else ""
    per_gpu = f" on each of its {machine.gpus} GPUs" if machine.gpus > 1 else ""
    fix = "Use a smaller base, shorter examples, or a machine with more memory."
    if settings.overrides():
        fix = "Change the settings back to the defaults, or use a smaller base or a machine with more memory."
    if settings.method == FULL:
        fix = (
            "Train with LoRA instead (Supervised fine-tuning), which keeps the base frozen, or use a smaller base "
            "or a machine with more memory."
        )
    method = "" if settings.method == SFT else f" with {label_of(settings.method)}"
    return (
        f"{base.name} does not fit for training{method} on {machine.place}: the smallest plan, {smallest.label} at "
        f"{rows} of {seq:,} tokens, needs about {gigabytes(smallest.peak_bytes)}{each}, and {machine.name} has "
        f"{gigabytes(available)} of {machine.memory_label}{per_gpu} ({gigabytes(available * HEADROOM)} after "
        f"{round((1 - HEADROOM) * 100)}% headroom).{split_text(supported, smallest)} {f'{note} ' if note else ''}{fix}"
    )


def split_text(supported: list[Option], smallest: Option) -> str:
    if smallest.devices > 1:
        return ""
    split = [option for option in supported if option.devices > 1]
    found = min(split, key=lambda option: (option.peak_bytes, option.devices), default=None)
    if found is None:
        return ""
    return f" Split over {found.devices} GPUs, it needs about {gigabytes(found.peak_bytes)} on each."


def smallest_of(options: list[Option]) -> Option | None:
    supported = [option for option in options if option.supported]
    workable = fewest_devices([option for option in supported if option.fits]) or supported
    return min(workable, key=lambda option: (option.peak_bytes, option.devices), default=None)


def plan_machine(base: Base, machine: Machine, settings: Settings, seq: int, rows: int) -> Plan:
    options = options_for(base, machine, settings, seq, rows)
    chosen = best(options)
    small = smallest_of(options)
    if chosen is None:
        reason = refusal(base, machine, options, settings, seq)
        return Plan(base, machine, settings, seq, rows, None, shown(options), reason, smallest=small)
    note = " ".join(found for found in (missed(options, chosen), full_note(base, chosen)) if found) or None
    listed = shown(options, chosen.devices)
    return Plan(base, machine, settings, seq, rows, chosen, listed, None, note, smallest=small)


def full_note(base: Base, chosen: Option) -> str | None:
    if chosen.strategy != FULL:
        return None
    usable = chosen.usable_bytes
    disk = gigabytes(base.params * (2 if chosen.precision != WHOLE else 4))
    note = (
        f"Full fine-tuning writes a new copy of every weight ({disk}) for this version, served on its own rather "
        "than as an adapter beside the other versions."
    )
    if usable is not None and chosen.peak_bytes > usable * TIGHT_SHARE:
        note += (
            f" It needs {gigabytes(chosen.peak_bytes)} of the {gigabytes(usable)} usable, so longer examples or "
            "another job on the machine can push it over."
        )
    return note


def validate(base: Base, settings: Settings) -> None:
    if base.quantized:
        raise PlanError(
            f"{base.name} has {base.quantized.upper()} weights, which can be served but not fine-tuned; "
            "train on its full-precision format"
        )
    if settings.method not in METHODS:
        raise PlanError(f"Unknown method {settings.method}; use one of {', '.join(METHODS)}")
    if settings.rank > MAX_RANK:
        raise PlanError(f"LoRA rank {settings.rank} is above {MAX_RANK}, the largest rank the serving engines load")
    if settings.strategy is not None and settings.strategy not in ALL_STRATEGIES:
        raise PlanError(f"Unknown strategy {settings.strategy}; use one of {', '.join(ALL_STRATEGIES)}")
    if settings.method == FULL and settings.strategy not in (None, FULL):
        raise PlanError("Full fine-tuning trains every weight, so it takes no LoRA or QLoRA strategy")
    if settings.method != FULL and settings.strategy == FULL:
        raise PlanError(f"{label_of(settings.method)} trains an adapter; pick Full fine-tuning to train every weight")
    if settings.method == GRPO and settings.generations not in GENERATION_CHOICES:
        choices = ", ".join(str(choice) for choice in GENERATION_CHOICES)
        raise PlanError(f"Reinforcement fine-tuning samples {choices} answers per prompt, not {settings.generations}")


def mix_rows_for(settings: Settings, task_rows: int) -> int:
    return general_rows(task_rows, settings.general_share) if settings.method in SUPERVISED else 0


def plan_of(base: Base, machine: Machine, settings: Settings, seq: int, rows: int) -> Plan:
    if not machine.available_bytes:
        return Plan(base, machine, settings, seq, rows, None, [])
    return plan_machine(base, machine, settings, seq, rows)


def fastest_plan(plans: list[Plan]) -> Plan | None:
    known = [found for found in plans if found.machine is not None and found.machine.available_bytes]
    if not known:
        return None
    fitting = [found for found in known if found.chosen is not None]
    if fitting:
        return max(fitting, key=lambda found: (-found.chosen.devices, found.chosen.speed) if found.chosen else (0, 0.0))
    return max(known, key=lambda found: found.machine.available_bytes or 0 if found.machine else 0)


def plan(
    base: Base,
    machines: list[Machine],
    settings: Settings,
    longest_tokens: int,
    rows: int | None = None,
    machine: str | None = None,
    pool: str | None = None,
) -> Plan:
    validate(base, settings)
    seq = seq_len_for(base, settings, longest_tokens)
    task = min(rows if rows is not None else settings.max_rows, settings.max_rows)
    general = mix_rows_for(settings, task)
    count = task + general
    plans = [replace(plan_of(base, item, settings, seq, count), general=general) for item in machines]
    allowed = [found for found in plans if pool is None or (found.machine is not None and found.machine.pool == pool)]
    if pool is not None and not allowed:
        raise PlanError(f"No training machine in the {pool} pool")
    if machine is not None:
        pinned = next((found for found in allowed if found.machine is not None and found.machine.name == machine), None)
        if pinned is None:
            raise PlanError(f"No training machine called {machine}{f' in the {pool} pool' if pool else ''}")
        return replace(pinned, machines=plans)
    found = fastest_plan(allowed)
    if found is None:
        return Plan(base, None, settings, seq, count, None, [], machines=plans, general=general)
    return replace(found, machines=plans)


REFERENCE_MACHINE = Machine("An NVIDIA GPU", "cuda", None, None, frozenset({QUANTIZER}))


def reference_minimum(base: Base) -> Option:
    return estimate(base, REFERENCE_MACHINE, QLORA, True, 1, REFERENCE_SEQ, Settings().rank)


@dataclass(frozen=True)
class MergeFit:
    machine: Machine
    needed_bytes: int
    precision: str

    @property
    def fits(self) -> bool | None:
        available = self.machine.available_bytes
        return None if not available else self.needed_bytes <= available * HEADROOM


def merge_bytes(base: Base, machine: Machine) -> int:
    element = 2 if precision_of(machine) == "bf16" else 4
    return int(base.params * element * FRAGMENTATION + FIXED_OVERHEAD.get(machine.device, GIB))


def merge_fits(base: Base, machines: list[Machine]) -> list[MergeFit]:
    return [MergeFit(machine, merge_bytes(base, machine), precision_of(machine)) for machine in machines]


def merge_refusal(base: Base, fits: list[MergeFit]) -> str | None:
    if not fits or any(fit.fits is not False for fit in fits):
        return None
    largest = max(fits, key=lambda fit: fit.machine.available_bytes or 0)
    machine = largest.machine
    return (
        f"Merging {base.name} needs about {gigabytes(largest.needed_bytes)} of {machine.memory_label} to hold it in "
        f"{largest.precision}; the largest machine, {machine.place}, has {gigabytes(machine.available_bytes or 0)}. "
        "Join a machine with more memory to export it."
    )


def merge_pool(fits: list[MergeFit], preferred: str | None) -> str | None:
    fitting = [fit for fit in fits if fit.fits]
    if any(fit.machine.pool == preferred for fit in fitting):
        return preferred
    if not fitting:
        return None
    return max(fitting, key=lambda fit: fit.machine.available_bytes or 0).machine.pool or None
