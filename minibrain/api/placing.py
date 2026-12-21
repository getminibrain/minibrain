from typing import Any

from sqlalchemy.orm import Session

from minibrain.api.schemas import GpuAsk
from minibrain.auth.identity import current_actor
from minibrain.ml.planner import gigabytes
from minibrain.models.deployments import (
    current_pool,
    deployment_for,
    owner_key,
    pin,
    pinned_pool,
    place,
    served_base,
)
from minibrain.models.gpu_admission import admission, candidate_claim, default_class, inventory
from minibrain.models.gpus import ALWAYS_ON, FIXED, GPU_CLASSES, GpuClass
from minibrain.models.hardware import NodeReport
from minibrain.models.on_demand import replaced
from minibrain.models.placement import AUTO, Asked, GpuAsked, PlacementError, replica_count, resolve_pool
from minibrain.models.serving_memory import ModelMemory, class_of, gb_bytes, model_memory
from minibrain.policy import load as load_policy
from minibrain.registry.models import AuditEvent, BaseModel, Deployment, Model
from minibrain.settings import Settings


def gpu_asked(body: GpuAsk | None) -> GpuAsked:
    if body is None:
        return GpuAsked()
    given = body.model_fields_set
    memory, longest = "memory_gb" in given, "longest_request" in given
    return GpuAsked(body.gpu_class, body.memory_gb, body.longest_request, memory, longest)


def changes(before: str | None, pool: str, replicas: int, had: int) -> dict[str, Any] | None:
    if before == pool and had == replicas:
        return None
    facts: dict[str, Any] = {"pool": pool, "replicas": replicas}
    return facts | ({"from_pool": before} if before is not None and before != pool else {})


def chosen_replicas(
    session: Session, pool: str, key: str, name: str, found: Deployment, asked: Asked, before: str | None
) -> int:
    kept = found.replicas if before is not None else 1
    if asked.replicas is None and before == pool:
        return kept
    return replica_count(session, pool, key, name, asked.replicas, kept)


def placed(
    session: Session, row: Model | BaseModel, local: NodeReport, asked: Asked
) -> tuple[Deployment, str | None, str, int]:
    before = current_pool(row)
    stays = asked.pool == AUTO and before is not None and pinned_pool(session, row) is None
    found = deployment_for(row)
    key = served_base(row)
    wanted = None if stays else asked.pool
    pool = resolve_pool(session, local, key, owner_key(row), row.name, wanted, before, asked.local_serving)
    if asked.pool is not None or before is None:
        pin(session, row, asked.pool not in (None, AUTO))
    return found, before, pool, chosen_replicas(session, pool, key, row.name, found, asked, before)


def minimum_text(name: str, least: int, longest: int) -> str:
    return (
        f"Fixed needs at least {gigabytes(least)} for {name}: the weights, the engine's own memory and one request of "
        f"{longest:,} tokens"
    )


def too_large_text(name: str, need: int, pool: str, largest: int, memory: ModelMemory) -> str:
    fits = memory.longest_in(largest)
    tail = f" Requests of up to {fits:,} tokens fit there." if fits >= 512 else ""
    return f"{name} needs {gigabytes(need)} on one GPU and the largest in pool {pool} has {gigabytes(largest)}.{tail}"


def largest_slot(session: Session, pool: str) -> int | None:
    stock = inventory(session, pool)
    return max((slot.capacity for slot in stock.slots), default=None)


def gpu_class_of(
    session: Session,
    settings: Settings,
    row: Model | BaseModel,
    found: Deployment,
    pool: str,
    replicas: int,
    ask: GpuAsked,
    existing: bool,
) -> GpuClass:
    if ask.gpu_class is not None:
        return GPU_CLASSES.get(ask.gpu_class, ALWAYS_ON)
    if existing:
        return class_of(found)
    return default_class(session, settings, pool, served_base(row), row.name, replicas, found)[0]


def set_gpu(
    session: Session,
    settings: Settings,
    row: Model | BaseModel,
    found: Deployment,
    pool: str,
    replicas: int,
    ask: GpuAsked,
    existing: bool,
) -> dict[str, Any]:
    key = served_base(row)
    gpu_class = gpu_class_of(session, settings, row, found, pool, replicas, ask, existing)
    memory = model_memory(session, settings, key)
    longest = ask.longest_request if ask.longest_given else found.longest_request
    if longest is not None and longest > memory.longest_default:
        raise PlacementError(f"{row.name} takes at most {memory.longest_default:,} tokens, its context")
    memory_gb = ask.memory_gb if ask.memory_given else found.memory_gb
    least = memory.share_for(memory.longest_of(longest))
    if gpu_class == FIXED and memory_gb is not None and gb_bytes(memory_gb) < least:
        raise PlacementError(minimum_text(row.name, least, memory.longest_of(longest)))
    sharing = bool(load_policy(session)["gpu_sharing"])
    largest = largest_slot(session, pool)
    need = max(least, gb_bytes(memory_gb)) if gpu_class == FIXED else least
    if sharing and gpu_class != ALWAYS_ON and largest is not None and need > largest:
        raise PlacementError(too_large_text(row.name, need, pool, largest, memory))
    claim = candidate_claim(session, settings, key, row.name, gpu_class, replicas, memory_gb, longest)
    refused = admission(session, settings, pool, claim, found, sharing)
    if refused is not None:
        raise PlacementError(refused)
    before = (found.gpu_class, found.memory_gb, found.longest_request)
    found.gpu_class, found.memory_gb, found.longest_request = gpu_class, memory_gb, longest
    after = (gpu_class, memory_gb, longest)
    return {} if before == after else {"gpu_class": gpu_class, "memory_gb": memory_gb, "longest_request": longest}


def place_custom(
    session: Session, model: Model, local: NodeReport, asked: Asked, settings: Settings
) -> dict[str, Any] | None:
    found, before, pool, replicas = placed(session, model, local, asked)
    facts = changes(before, pool, replicas, found.replicas)
    gpu = set_gpu(session, settings, model, found, pool, replicas, asked.gpu, before is not None)
    place(found, before, pool, replicas)
    replaced(found)
    return (facts or {"pool": pool, "replicas": replicas}) | gpu if facts is not None or gpu else None


def audit_deploy(session: Session, model: Model, facts: dict[str, Any]) -> None:
    detail = {"name": model.name, "version": model.current_version} | facts
    session.add(AuditEvent(actor=current_actor(), action="model.deploy", target=model.slug, detail=detail))


def place_base(session: Session, base: BaseModel, local: NodeReport, asked: Asked, settings: Settings) -> None:
    found, before, pool, replicas = placed(session, base, local, asked)
    facts = changes(before, pool, replicas, found.replicas)
    gpu = set_gpu(session, settings, base, found, pool, replicas, asked.gpu, before is not None)
    if facts is not None or gpu:
        detail = {"name": base.name} | (facts or {"pool": pool, "replicas": replicas}) | gpu
        session.add(AuditEvent(actor=current_actor(), action="model.deploy", target=base.id, detail=detail))
    place(found, before, pool, replicas)
    replaced(found)
