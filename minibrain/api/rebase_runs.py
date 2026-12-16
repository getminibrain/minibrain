from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.schemas import TrainingSettings
from minibrain.api.training_plan import refuse, training_plan
from minibrain.api.versions import require_base_present, start_version
from minibrain.artifacts import ArtifactStore
from minibrain.data.splits import DatasetVersionError
from minibrain.ml.methods import label_of
from minibrain.models.hardware import NodeReport
from minibrain.models.placement import pool_options
from minibrain.models.registry import base_readiness, base_template, spec_for
from minibrain.registry.files import MissingArtifactError, ref
from minibrain.registry.models import (
    AuditEvent,
    BaseModel,
    DatasetVersion,
    Model,
    Rebase,
    RebaseModel,
    TeardownKind,
    Version,
    VersionKind,
)
from minibrain.registry.service import ConflictError, get_model
from minibrain.retrieval.reader_process import FILE_SECONDS, ReaderFailed, shared_reader
from minibrain.settings import Settings
from minibrain.tasks.rebase import base_name
from minibrain.tasks.rebasing import carried_settings, continued_refusal, rebuilding, source_of
from minibrain.tasks.service import checked_contract, contract_with_data, model_graders
from minibrain.tasks.training_methods import MethodInputs, kind_for, require_runnable

REFUSALS = (ConflictError, MissingArtifactError, DatasetVersionError)
SERVING_OWNER = "rebase"


@dataclass(frozen=True)
class Planned:
    model: Model
    source: Version | None
    kind: VersionKind | None = None
    dataset_version: DatasetVersion | None = None
    recipe: dict[str, Any] | None = None
    inputs: MethodInputs | None = None
    skip: str | None = None


@dataclass(frozen=True)
class Target:
    key: str
    name: str
    serving: str | None
    template: str | None = None


def require_target(session: Session, settings: Settings, key: str) -> None:
    if base_readiness(session, key) == "missing":
        raise ConflictError(f"{key} is not a base model on this install; download or import it first")
    require_base_present(session, settings, key)
    base = session.get(BaseModel, key)
    teardown = base.teardown if base is not None else None
    if base is not None and teardown is not None and teardown.kind == TeardownKind.DELETE:
        raise ConflictError(f"{base.name} is being deleted; pick another base")


def serving_refusal(session: Session, node: NodeReport, key: str, name: str, local_serving: bool = True) -> str | None:
    options = pool_options(session, node, key, SERVING_OWNER, local_serving)
    if not options or any(option.refused is None and option.fit["level"] != "insufficient" for option in options):
        return None
    blocked = next((option for option in options if option.refused is None), None)
    detail = blocked.fit["basis"] if blocked is not None else options[0].refused
    return f"{name} fits in no pool that serves: {detail}"


def template_problem(settings: Settings, model: BaseModel) -> str | None:
    renderer = base_template(settings, model)
    if renderer is None:
        return f"{model.name} has no chat template to train with."
    try:
        problem = shared_reader().template_problem(
            renderer.template, renderer.tokens, spec_for(settings, model).as_dict()
        )
    except ReaderFailed:
        return f"{model.name}'s chat template could not be rendered within {FILE_SECONDS:g} seconds and 2 GiB"
    if problem is None:
        return None
    return f"{model.name}'s chat template {problem}; minibrain trains only on prompts laid out as they are served."


def template_refusal(session: Session, settings: Settings, key: str) -> str | None:
    base = session.get(BaseModel, key)
    return template_problem(settings, base) if base is not None else None


def target_of(session: Session, settings: Settings, node: NodeReport, key: str) -> Target:
    require_target(session, settings, key)
    name = base_name(session, key)
    refused = serving_refusal(session, node, key, name, settings.local_serving)
    return Target(key, name, refused, template_refusal(session, settings, key))


def first_refusal(session: Session, model: Model, source: Version | None, target: Target) -> str | None:
    teardown = model.teardown
    if teardown is not None and teardown.kind != TeardownKind.UNDEPLOY:
        return f"{model.name} is being deleted."
    if source is None:
        return f"{model.name} has no ready version to rebuild."
    if source.base_model == target.key:
        return f"v{source.number} already runs on {target.name}."
    busy = rebuilding(session, model)
    if busy is not None:
        return f"v{busy.version_number} is still being rebuilt in rebase #{busy.rebase_id}."
    return target.serving


def data_refusal(session: Session, store: ArtifactStore, model: Model, source: Version) -> str | None:
    dataset_version = source.dataset_version
    if dataset_version is None:
        return None
    try:
        ref(session, dataset_version.artifact_id)
        contract = contract_with_data(session, store, model, dataset_version)
        checked_contract(model, contract, breaking=False)
        model_graders(session, model, contract)
    except REFUSALS as error:
        return str(error)
    return None


def trained_plan(
    session: Session, settings: Settings, node: NodeReport, model: Model, source: Version, target: Target
) -> Planned:
    refusal = continued_refusal(source)
    if refusal is not None:
        return Planned(model, source, skip=refusal)
    if source.dataset_version is None:
        return Planned(model, source, skip=f"v{source.number} has no stored dataset version to train from.")
    try:
        body = TrainingSettings.model_validate(carried_settings(source))
    except ValidationError:
        return Planned(model, source, skip=f"v{source.number}'s training settings can't be used again.")
    try:
        planned = training_plan(session, settings, node, model, source.dataset_version, body, target.key)
        require_runnable(planned.inputs)
        refuse(planned.plan)
    except REFUSALS as error:
        return Planned(model, source, skip=str(error))
    if target.template is not None:
        return Planned(model, source, skip=target.template)
    return Planned(
        model,
        source,
        kind=kind_for(planned.inputs.method),
        dataset_version=source.dataset_version,
        recipe=planned.plan.recipe() | planned.inputs.recipe(),
        inputs=planned.inputs,
    )


def plan_model(
    session: Session, settings: Settings, store: ArtifactStore, node: NodeReport, model: Model, target: Target
) -> Planned:
    source = source_of(model)
    refusal = first_refusal(session, model, source, target)
    if refusal is not None or source is None:
        return Planned(model, source, skip=refusal)
    refusal = data_refusal(session, store, model, source)
    if refusal is not None:
        return Planned(model, source, skip=refusal)
    if source.trained:
        return trained_plan(session, settings, node, model, source, target)
    return Planned(model, source, kind=VersionKind.PROMPT, dataset_version=source.dataset_version, recipe={})


def chosen_models(session: Session, names: list[str] | None) -> list[Model]:
    if names is not None:
        return [get_model(session, name) for name in dict.fromkeys(names)]
    return list(session.scalars(select(Model).order_by(Model.name)))


def method_text(planned: Planned) -> str | None:
    if planned.kind is None:
        return None
    if planned.kind == VersionKind.PROMPT:
        return "Instructions only"
    return label_of((planned.recipe or {}).get("method"))


def rebuild(
    session: Session, settings: Settings, store: ArtifactStore, rebase: Rebase, planned: Planned
) -> RebaseModel:
    model, source = planned.model, planned.source
    item = RebaseModel(
        model_id=model.id,
        model_slug=model.slug,
        model_name=model.name,
        from_base=source.base_model if source is not None else model.base_model,
        source_number=source.number if source is not None else None,
    )
    rebase.models.append(item)
    if planned.skip is not None or planned.kind is None or source is None:
        item.skipped = planned.skip or f"{model.name} has nothing to rebuild."
        return item
    version = start_version(
        session,
        settings,
        store,
        model,
        planned.kind,
        planned.dataset_version,
        planned.recipe,
        False,
        None,
        source.number,
        planned.inputs,
        rebase.base_model,
        {"rebase": rebase.id, "base_name": rebase.base_name},
        same_test_as=source,
    )
    version.note = f"Rebuilt on {rebase.base_name} from v{source.number} (rebase #{rebase.id})"
    item.version_id = version.id
    item.version_number = version.number
    return item


def nothing_to_rebuild(plans: list[Planned]) -> str:
    reasons = "; ".join(f"{planned.model.name}: {planned.skip}" for planned in plans)
    return f"Nothing to rebuild. {reasons}" if reasons else "Nothing to rebuild: there are no custom models."


def start(
    session: Session,
    settings: Settings,
    store: ArtifactStore,
    node: NodeReport,
    key: str,
    names: list[str] | None,
    actor: str,
) -> Rebase:
    target = target_of(session, settings, node, key)
    plans = [plan_model(session, settings, store, node, model, target) for model in chosen_models(session, names)]
    if all(planned.skip is not None for planned in plans):
        raise ConflictError(nothing_to_rebuild(plans))
    rebase = Rebase(base_model=target.key, base_name=target.name, created_by=actor)
    session.add(rebase)
    session.flush()
    items = [rebuild(session, settings, store, rebase, planned) for planned in plans]
    facts = {
        "name": f"Rebase #{rebase.id}",
        "base": target.key,
        "base_name": target.name,
        "models": [
            {"model": item.model_slug, "from_version": item.source_number, "version": item.version_number}
            for item in items
            if item.skipped is None
        ],
        "skipped": [{"model": item.model_slug, "reason": item.skipped} for item in items if item.skipped is not None],
    }
    session.add(AuditEvent(actor=actor, action="rebase.start", target=f"rebase:{rebase.id}", detail=facts))
    return rebase
