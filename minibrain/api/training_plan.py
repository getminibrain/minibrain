from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.access import viewer
from minibrain.api.deps import GpusDep, LocalNodeDep, SessionDep, SettingsDep
from minibrain.api.schemas import (
    ClosedPoolInfo,
    LiveEngineInfo,
    LiveModelsInfo,
    MachinePlanInfo,
    MethodFacts,
    PreferencePairs,
    QueuedJobInfo,
    ServedModel,
    StartOption,
    TrainFitInfo,
    TrainingDefaults,
    TrainingOptionInfo,
    TrainingPlanInfo,
    TrainingPlanQuery,
    TrainingQueueInfo,
    TrainingSettings,
)
from minibrain.api.served import served_models
from minibrain.data.dataset_versions import chosen_dataset_version, require_splits
from minibrain.data.preferences import pairs_refusal, preference_pairs, reviewed_feedback
from minibrain.ml.methods import DPO, GRPO, GRPO_GENERATIONS, LEARNING_RATES, MIN_PAIRS, label_of
from minibrain.ml.planner import (
    HEADROOM,
    REFERENCE_SEQ,
    Base,
    Machine,
    Option,
    Plan,
    PlanError,
    Settings,
    gigabytes,
    loss_rows,
    plan,
    reference_minimum,
    validate,
)
from minibrain.models.gpu_book import EngineRoom, GpuBook, training_least
from minibrain.models.hardware import NodeReport
from minibrain.models.train_facts import base_facts, catalogue_base, longest_example, trainer_machines
from minibrain.registry.compute import Pool, node_id, pool_label, pools
from minibrain.registry.files import dataset_version_location, store_for
from minibrain.registry.models import (
    QUEUED_OR_RUNNING,
    CatalogModel,
    CatalogVariant,
    DatasetVersion,
    Job,
    JobKind,
    JobStatus,
    Model,
    Version,
)
from minibrain.registry.pool_settings import ANY, TRAINING, all_descriptions, all_workloads, refusal, require
from minibrain.registry.service import ConflictError, get_model
from minibrain.settings import Settings as InstallSettings
from minibrain.tasks.rebase import serve_only
from minibrain.tasks.training_methods import MethodInputs, method_inputs

router = APIRouter(prefix="/api")
PlanLevel = Literal["fits", "insufficient", "unknown"]
Beside = Literal["fits", "replans", "waits"]
Served = dict[tuple[str, str], list[ServedModel]]
QUEUE_SHOWN = 10
HELD_OUT_SPLIT = "eval"


def planner_settings(body: TrainingSettings, inputs: MethodInputs | None = None) -> Settings:
    defaults = Settings.defaults_for(body.method)
    return Settings(
        method=body.method,
        generations=body.generations or GRPO_GENERATIONS,
        judge_params=inputs.judge_params if inputs is not None else 0.0,
        strategy=body.strategy,
        checkpointing=body.checkpointing,
        micro_batch=body.micro_batch,
        seq_len=body.seq_len,
        rank=body.rank or defaults.rank,
        learning_rate=body.learning_rate or LEARNING_RATES[body.method],
        warmup=defaults.warmup if body.warmup is None else body.warmup,
        scheduler=body.scheduler or defaults.scheduler,
        dropout=defaults.dropout if body.dropout is None else body.dropout,
        weight_decay=defaults.weight_decay if body.weight_decay is None else body.weight_decay,
        epochs=body.epochs or defaults.epochs,
        max_rows=body.max_rows or defaults.max_rows,
        alpha=body.alpha,
        grad_accum=body.grad_accum,
        eval_every=body.eval_every,
        seed=defaults.seed if body.seed is None else body.seed,
        general_share=defaults.general_share if body.general_share is None else body.general_share,
    )


def model_base(session: Session, settings: InstallSettings, model: Model, base: str | None = None) -> Base:
    return base_facts(session, settings, base or model.base_model)


def require_trainable(session: Session, settings: InstallSettings, model: Model, base: str | None = None) -> None:
    limit = serve_only(session, settings, base or model.base_model)
    if limit is not None:
        raise ConflictError(limit.reason)
    try:
        validate(model_base(session, settings, model, base), Settings())
    except PlanError as error:
        raise ConflictError(str(error)) from error


@dataclass(frozen=True)
class TrainingPlan:
    plan: Plan
    longest: int
    inputs: MethodInputs


def training_rows(
    session: Session, settings: InstallSettings, dataset_version: DatasetVersion, chosen: Settings, inputs: MethodInputs
) -> tuple[int, int]:
    if inputs.method == DPO:
        return inputs.pair_rows
    location = dataset_version_location(session, store_for(settings), dataset_version)
    return longest_example(location, chosen.max_rows)


def training_plan(
    session: Session,
    settings: InstallSettings,
    node: NodeReport,
    model: Model,
    dataset_version: DatasetVersion,
    body: TrainingSettings,
    base: str | None = None,
) -> TrainingPlan:
    require_splits(dataset_version)
    require_trainable(session, settings, model, base)
    max_rows = body.max_rows or Settings().max_rows
    inputs = method_inputs(session, settings, model, body.method, body.start_version, max_rows)
    chosen = planner_settings(body, inputs)
    rows, longest = training_rows(session, settings, dataset_version, chosen, inputs)
    if body.pool is not None:
        require(session, body.pool, TRAINING)
    machines = trainer_machines(training_pools(session, pools(session, node)))
    try:
        found = plan(
            model_base(session, settings, model, base), machines, chosen, longest, rows, body.machine, body.pool
        )
        return TrainingPlan(found, longest, inputs)
    except PlanError as error:
        raise ConflictError(str(error)) from error


def training_pools(session: Session, found: list[Pool]) -> list[Pool]:
    uses = all_workloads(session)
    return [pool for pool in found if TRAINING in uses.get(pool.name, ANY)]


def closed_pools(session: Session, node: NodeReport) -> list[ClosedPoolInfo]:
    uses = all_workloads(session)
    found = pools(session, node)
    trainers = {machine.pool for machine in trainer_machines(found)}
    return [
        ClosedPoolInfo(
            name=pool.name,
            label=pool.label,
            description=pool.description,
            reason=refusal(pool.name, TRAINING, uses[pool.name]),
        )
        for pool in found
        if pool.name in trainers and TRAINING not in uses.get(pool.name, ANY)
    ]


def refuse(found: Plan) -> None:
    if found.refusal:
        raise ConflictError(found.refusal)


def option_info(option: Option) -> TrainingOptionInfo:
    return TrainingOptionInfo(
        strategy=option.strategy,
        label=option.label,
        checkpointing=option.checkpointing,
        micro_batch=option.micro_batch,
        grad_accum=option.grad_accum,
        device=option.device,
        precision=option.precision,
        optimizer=option.optimizer,
        peak_bytes=option.peak_bytes,
        available_bytes=option.available_bytes,
        fits=option.fits,
        supported=option.supported,
        reason=option.reason,
        parts=option.parts,
        devices=option.devices,
    )


def plan_level(found: Plan) -> PlanLevel:
    if found.refusal:
        return "insufficient"
    return "fits" if found.chosen is not None else "unknown"


def defaults_of(found: Plan) -> TrainingDefaults:
    settings = found.settings
    chosen = found.chosen
    return TrainingDefaults(
        strategy=chosen.strategy if chosen else None,
        checkpointing=chosen.checkpointing if chosen else None,
        micro_batch=chosen.micro_batch if chosen else None,
        seq_len=found.seq_len,
        rank=settings.rank,
        learning_rate=settings.learning_rate,
        warmup=settings.warmup,
        scheduler=settings.scheduler,
        dropout=settings.dropout,
        weight_decay=settings.weight_decay,
        epochs=settings.epochs,
        max_rows=settings.max_rows,
        alpha=settings.lora_alpha,
        grad_accum=chosen.grad_accum if chosen else None,
        eval_every=settings.eval_every,
        seed=settings.seed,
        general_share=settings.general_share,
    )


@dataclass(frozen=True)
class EngineHolds:
    book: GpuBook
    reports: dict[str, NodeReport]
    served: Served


def engine_holds(session: Session, book: GpuBook, node: NodeReport) -> EngineHolds:
    found = training_pools(session, pools(session, node))
    reports = {item.id: item.report for pool in found for item in pool.nodes}
    return EngineHolds(book, reports, served_models(session))


def beside(room: EngineRoom, chosen: Option) -> Beside:
    if room.waits:
        return "waits"
    return "fits" if chosen.peak_bytes <= int(room.room * HEADROOM) else "replans"


def room_beside(found: Plan, machine: Machine, holds: EngineHolds) -> EngineRoom | None:
    place = node_id(machine.pool, machine.host)
    report = holds.reports.get(place)
    if report is None:
        return None
    need = training_least(found.base, found.settings, found.seq_len, report)
    return None if need is None else holds.book.engine_room(report, place, need)


def live_models(found: Plan, holds: EngineHolds) -> LiveModelsInfo | None:
    machine, chosen = found.machine, found.chosen
    if machine is None or chosen is None:
        return None
    room = room_beside(found, machine, holds)
    if room is None:
        return None
    engines = [
        LiveEngineInfo(engine=key, held_bytes=held, serves=holds.served.get((machine.pool, key), []))
        for key, held in room.held.items()
    ]
    return LiveModelsInfo(
        held_bytes=sum(room.held.values()), room_bytes=room.room, beside=beside(room, chosen), engines=engines
    )


def unreported(machine: Machine) -> str:
    return f"{machine.place} has not reported its {machine.memory_label} yet."


def machine_info(
    found: Plan, picked: Machine | None, held_out: int, described: dict[str, str], holds: EngineHolds
) -> MachinePlanInfo | None:
    machine = found.machine
    if machine is None:
        return None
    reason = None if found.chosen else found.refusal or unreported(machine)
    return MachinePlanInfo(
        name=machine.name,
        pool=machine.pool,
        pool_label=pool_label(machine.pool),
        pool_description=described.get(machine.pool),
        kind=machine.kind,
        memory_label=machine.memory_label,
        available_bytes=machine.available_bytes,
        fits=found.chosen is not None,
        chosen=option_info(found.chosen) if found.chosen else None,
        smallest=option_info(found.smallest) if found.smallest else None,
        reason=reason,
        minutes=found.minutes(held_out),
        steps=found.steps,
        picked=picked is not None and machine.name == picked.name,
        live_models=live_models(found, holds),
    )


def queue_info(session: Session) -> TrainingQueueInfo:
    active = list(
        session.scalars(
            select(Job).where(Job.kind == JobKind.TRAIN, Job.status.in_(QUEUED_OR_RUNNING)).order_by(Job.id)
        )
    )
    return TrainingQueueInfo(
        ahead=len(active),
        running=sum(1 for job in active if job.status == JobStatus.RUNNING),
        jobs=[
            QueuedJobInfo(
                job_id=job.id,
                model=job.model_slug,
                model_name=job.model_name,
                version=job.version_number,
                status=job.status,
                progress=job.progress,
            )
            for job in active[:QUEUE_SHOWN]
        ],
    )


def held_out_rows(dataset_version: DatasetVersion) -> int:
    return int((dataset_version.counts or {}).get(HELD_OUT_SPLIT, 0))


def start_option(version: Version) -> StartOption:
    return StartOption(number=version.number, method=version.method or "sft", label=label_of(version.method))


def method_facts(inputs: MethodInputs, generations: int) -> MethodFacts | None:
    if inputs.method not in (DPO, GRPO):
        return None
    starts = [start_option(version) for version in inputs.starts]
    start = inputs.start.number if inputs.start is not None else None
    if inputs.method == DPO:
        return MethodFacts(
            pairs=len(inputs.pairs), min_pairs=MIN_PAIRS, starts=starts, start_version=start, refusal=inputs.refusal
        )
    return MethodFacts(
        rewards=inputs.rewards,
        generations=generations,
        completion_tokens=inputs.completion_tokens,
        judge=inputs.judge,
        starts=starts,
        start_version=start,
        refusal=inputs.refusal,
    )


def plan_info(
    found: Plan,
    default: Plan,
    longest: int,
    held_out: int,
    queue: TrainingQueueInfo,
    closed: list[ClosedPoolInfo],
    described: dict[str, str],
    inputs: MethodInputs,
    holds: EngineHolds,
) -> TrainingPlanInfo:
    machines = [machine_info(item, found.machine, held_out, described, holds) for item in found.machines]
    return TrainingPlanInfo(
        level=plan_level(found),
        basis=found.basis,
        note=found.note,
        machine=found.machine.name if found.machine else None,
        memory_label=found.machine.memory_label if found.machine else None,
        chosen=option_info(found.chosen) if found.chosen else None,
        options=[option_info(option) for option in found.options],
        rows=found.rows,
        general_rows=found.general,
        seq_len=found.seq_len,
        longest_tokens=longest,
        context=found.base.context,
        overrides=found.settings.overrides(),
        defaults=defaults_of(default),
        minutes=found.minutes(held_out),
        steps=found.steps,
        warmup_steps=found.warmup_steps,
        grad_accum=found.chosen.grad_accum if found.chosen else None,
        held_out_rows=held_out,
        loss_rows=loss_rows(held_out),
        machines=[item for item in machines if item is not None],
        closed_pools=closed,
        queue=queue,
        method=inputs.method,
        method_facts=method_facts(inputs, found.settings.generations),
    )


@router.get("/models/{name}/training-plan", dependencies=[Depends(viewer)], summary="Plan a training run")
def get_training_plan(
    name: str,
    query: Annotated[TrainingPlanQuery, Query()],
    session: SessionDep,
    settings: SettingsDep,
    node: LocalNodeDep,
    gpus: GpusDep,
) -> TrainingPlanInfo:
    model = get_model(session, name)
    dataset_version = chosen_dataset_version(session, model, query.dataset_version_id)
    planned = training_plan(session, settings, node, model, dataset_version, query)
    found = planned.plan
    default = found
    if found.settings.overrides():
        plain = TrainingSettings(
            method=query.method,
            start_version=query.start_version,
            generations=query.generations,
            machine=query.machine,
            pool=query.pool,
        )
        default = training_plan(session, settings, node, model, dataset_version, plain).plan
    held_out = held_out_rows(dataset_version)
    closed = closed_pools(session, node)
    queue = queue_info(session)
    holds = engine_holds(session, gpus, node)
    described = all_descriptions(session)
    return plan_info(found, default, planned.longest, held_out, queue, closed, described, planned.inputs, holds)


@router.get(
    "/models/{name}/feedback/pairs",
    dependencies=[Depends(viewer)],
    summary="Count the preference pairs a DPO run trains on",
    description=(
        "A pair is accepted feedback whose right answer differs from the model's answer: the right answer is "
        "preferred over the model's. Test examples are left out, since they stay unseen for scoring."
    ),
)
def preference_pair_count(name: str, session: SessionDep) -> PreferencePairs:
    model = get_model(session, name)
    found = len(preference_pairs(session, model))
    return PreferencePairs(
        pairs=found,
        min_pairs=MIN_PAIRS,
        feedback=len(reviewed_feedback(session, model)),
        refusal=pairs_refusal(model, found),
    )


def train_fit(entry: CatalogModel, variant: CatalogVariant, machines: list[Machine]) -> TrainFitInfo:
    return base_train_fit(catalogue_base(entry, variant), machines)


def train_need(least: Option, where: str = "") -> str:
    return (
        f"Needs about {gigabytes(least.peak_bytes)}{' on each GPU' if least.devices > 1 else ''} to train with "
        f"{least.label}{where}, "
        f"one {REFERENCE_SEQ}-token row at a time."
    )


def reference_train_fit(base: Base) -> TrainFitInfo:
    least = reference_minimum(base)
    return TrainFitInfo(
        level="unknown",
        needed_bytes=least.peak_bytes,
        strategy=least.strategy,
        reference=True,
        available_bytes=None,
        label=None,
        basis=(
            f"{train_need(least, ' on an NVIDIA GPU')} No machine that trains in this pool has reported its memory yet."
        ),
    )


def base_train_fit(base: Base, machines: list[Machine]) -> TrainFitInfo:
    if base.quantized:
        return TrainFitInfo(
            level="unsupported",
            needed_bytes=None,
            strategy=None,
            reference=False,
            available_bytes=None,
            label=None,
            basis=f"{base.quantized.upper()} weights can be served but not fine-tuned.",
        )
    known = [machine for machine in machines if machine.available_bytes]
    found = plan(base, known, Settings(), REFERENCE_SEQ, Settings().max_rows)
    least = found.smallest
    if least is None:
        return reference_train_fit(base)
    if found.chosen is None:
        return TrainFitInfo(
            level="insufficient",
            needed_bytes=least.peak_bytes,
            strategy=least.strategy,
            reference=False,
            available_bytes=least.available_bytes,
            label=None,
            basis=found.basis,
            gpus=least.devices,
        )
    return TrainFitInfo(
        level="fits",
        needed_bytes=least.peak_bytes,
        strategy=least.strategy,
        reference=False,
        available_bytes=found.chosen.available_bytes,
        label=found.chosen.label,
        basis=f"{train_need(least)} {found.machine.place if found.machine else 'This pool'} trains it: {found.basis}.",
        gpus=least.devices,
    )
