from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.ml.planner import gigabytes
from minibrain.models.deployments import owner_row, pools_of
from minibrain.models.gpus import (
    ALWAYS_ON,
    CLASS_LABELS,
    CLASS_RANK,
    FIXED,
    ON_DEMAND,
    GpuClass,
    engine_gpus,
    shared,
)
from minibrain.models.hardware import NodeReport, usable
from minibrain.models.placement import engine_hosts, key_of, weights_of
from minibrain.models.ram import engine_ram, ram_budget
from minibrain.models.serving_memory import class_of, gb_bytes, model_memory, strongest
from minibrain.registry.compute import node_id
from minibrain.registry.models import Deployment, Node
from minibrain.settings import Settings

FIXED_OFF = (
    "Fixed needs GPU sharing, which is off: an Admin turns it on under Settings, Compute, GPUs. Always on and On "
    "demand take whole GPUs until then."
)
ADMISSION_TAIL = "Pick On demand, fewer replicas or another pool."


@dataclass(frozen=True)
class Claim:
    key: str
    name: str
    gpu_class: GpuClass
    copies: int
    bytes: int = 0


@dataclass
class Slot:
    machine: str
    device: int | None
    capacity: int
    left: int
    holders: list[str] = field(default_factory=list)
    whole: bool = False
    keys: set[str] = field(default_factory=set)

    @property
    def where(self) -> str:
        return f"GPU {self.device} of {self.machine}" if self.device is not None else self.machine


@dataclass(frozen=True)
class Inventory:
    reports: dict[str, NodeReport]
    slots: list[Slot]

    @property
    def gpus(self) -> bool:
        return any(slot.device is not None for slot in self.slots)


def inventory(session: Session, pool: str) -> Inventory:
    reports: dict[str, NodeReport] = {}
    slots: list[Slot] = []
    for host in sorted(engine_hosts(session, pool)):
        node = session.get(Node, node_id(pool, host))
        if node is None or not node.hardware:
            continue
        report = NodeReport.from_dict(node.hardware | {"host": host})
        reports[host] = report
        if shared(report):
            slots += [
                Slot(host, index, usable(gpu.memory_bytes), usable(gpu.memory_bytes))
                for index, gpu in enumerate(report.gpus)
            ]
        elif ram_budget(report) > 0:
            slots.append(Slot(host, None, ram_budget(report), ram_budget(report)))
    return Inventory(reports, slots)


def claim_of(session: Session, settings: Settings, key: str, rows: list[Deployment], sharing: bool) -> Claim | None:
    setter = strongest(rows)
    if setter is None:
        return None
    gpu_class = class_of(setter)
    if gpu_class == FIXED and not sharing:
        gpu_class = ALWAYS_ON
    if gpu_class == ON_DEMAND:
        return None
    copies = max(row.replicas for row in rows)
    name = owner_row(setter).name
    if gpu_class == ALWAYS_ON:
        return Claim(key, name, ALWAYS_ON, copies)
    memory = model_memory(session, settings, key)
    longest = max(memory.longest_of(row.longest_request) for row in rows)
    reserved = max(gb_bytes(row.memory_gb) for row in rows if class_of(row) == FIXED)
    return Claim(key, name, FIXED, copies, max(memory.share_for(longest), reserved))


def merged(first: Claim, second: Claim) -> Claim:
    strong = first if CLASS_RANK[first.gpu_class] >= CLASS_RANK[second.gpu_class] else second
    copies = max(first.copies, second.copies)
    return Claim(strong.key, strong.name, strong.gpu_class, copies, max(first.bytes, second.bytes))


def pool_claims(
    session: Session, settings: Settings, pool: str, sharing: bool, owner: Deployment | None, candidate: Claim | None
) -> list[Claim]:
    grouped: dict[str, list[Deployment]] = {}
    with session.no_autoflush:
        for row in session.scalars(select(Deployment).order_by(Deployment.id)):
            if row is owner or pool not in pools_of(row):
                continue
            grouped.setdefault(key_of(row), []).append(row)
        found = {key: claim_of(session, settings, key, rows, sharing) for key, rows in grouped.items()}
    claims = {key: claim for key, claim in found.items() if claim is not None}
    if candidate is not None:
        known = claims.get(candidate.key)
        claims[candidate.key] = merged(known, candidate) if known is not None else candidate
    return list(claims.values())


def candidate_claim(
    session: Session,
    settings: Settings,
    key: str,
    name: str,
    gpu_class: GpuClass,
    copies: int,
    memory_gb: float | None = None,
    longest: int | None = None,
) -> Claim | None:
    if gpu_class == ON_DEMAND:
        return None
    if gpu_class == ALWAYS_ON:
        return Claim(key, name, ALWAYS_ON, copies)
    memory = model_memory(session, settings, key)
    least = memory.share_for(memory.longest_of(longest))
    return Claim(key, name, FIXED, copies, max(least, gb_bytes(memory_gb)))


def whole_need(session: Session, claim: Claim, report: NodeReport) -> int:
    if not shared(report):
        return engine_ram(session, claim.key, report)
    return engine_gpus(report, weights_of(session, claim.key)[0])


def place_whole(session: Session, claim: Claim, stock: Inventory) -> bool:
    by_machine: dict[str, list[Slot]] = {}
    for slot in stock.slots:
        by_machine.setdefault(slot.machine, []).append(slot)
    for machine, slots in by_machine.items():
        report = stock.reports[machine]
        need = whole_need(session, claim, report)
        if not shared(report):
            slot = slots[0]
            if claim.key in slot.keys:
                continue
            if slot.left >= need:
                slot.left -= need
                slot.holders.append(f"{CLASS_LABELS[ALWAYS_ON]} {claim.name} {gigabytes(need)}")
                slot.keys.add(claim.key)
                return True
            continue
        free = [slot for slot in slots if not slot.holders]
        if len(free) >= need:
            for slot in free[:need]:
                slot.left, slot.whole = 0, True
                slot.holders.append(f"{CLASS_LABELS[ALWAYS_ON]} {claim.name}")
                slot.keys.add(claim.key)
            return True
    return False


def place_share(claim: Claim, stock: Inventory) -> bool:
    fitting = [
        slot for slot in stock.slots if not slot.whole and slot.left >= claim.bytes and claim.key not in slot.keys
    ]
    if not fitting:
        return False
    slot = min(fitting, key=lambda found: found.left)
    slot.left -= claim.bytes
    slot.holders.append(f"{CLASS_LABELS[FIXED]} {claim.name} {gigabytes(claim.bytes)}")
    slot.keys.add(claim.key)
    return True


def held_text(stock: Inventory) -> str:
    taken = [f"{slot.where} holds {', '.join(slot.holders)}" for slot in stock.slots if slot.holders]
    return "; ".join(taken) if taken else "nothing else reserves it"


def refusal_of(
    claims: list[Claim], stock: Inventory, session: Session, wanted: str, last: str | None = None
) -> str | None:
    ordered = sorted(
        claims, key=lambda claim: (claim.key == last, claim.gpu_class != ALWAYS_ON, -claim.bytes, claim.key)
    )
    for claim in ordered:
        for _ in range(claim.copies):
            placed = place_whole(session, claim, stock) if claim.gpu_class == ALWAYS_ON else place_share(claim, stock)
            if not placed:
                return f"{wanted}: {held_text(stock)}"
    return None


def admission(
    session: Session, settings: Settings, pool: str, claim: Claim | None, owner: Deployment | None, sharing: bool
) -> str | None:
    if claim is None:
        return None
    if claim.gpu_class == FIXED and not sharing:
        return FIXED_OFF
    stock = inventory(session, pool)
    if not stock.slots:
        return None
    claims = pool_claims(session, settings, pool, sharing, owner, claim)
    wanted = f"Pool {pool} has no room left to reserve for {claim.name} as {CLASS_LABELS[claim.gpu_class]}"
    found = refusal_of(claims, stock, session, wanted, claim.key)
    return f"{found}. {ADMISSION_TAIL}" if found is not None else None


def default_class(
    session: Session, settings: Settings, pool: str, key: str, name: str, copies: int, owner: Deployment | None
) -> tuple[GpuClass, str]:
    refused = admission(session, settings, pool, Claim(key, name, ALWAYS_ON, copies), owner, True)
    if refused is None:
        return ALWAYS_ON, f"Pool {pool} has a free GPU for it."
    return ON_DEMAND, refused.removesuffix(f" {ADMISSION_TAIL}")
