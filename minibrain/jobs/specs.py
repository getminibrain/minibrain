from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from minibrain.ml.methods import DPO, GRPO
from minibrain.models.registry import resolve_spec
from minibrain.models.train_facts import base_facts
from minibrain.models.usage import touch
from minibrain.presets import preset
from minibrain.recipes import DEFAULT_RECIPE
from minibrain.registry.files import MissingArtifactError, ref
from minibrain.registry.models import GoldenSet, Version
from minibrain.retrieval.scoring import eval_sources
from minibrain.settings import Settings
from minibrain.tasks.general_ability import suite_digest
from minibrain.tasks.graders import EXECUTION, Judge
from minibrain.tasks.judge import Item
from minibrain.tasks.service import prompting_of

if TYPE_CHECKING:
    from minibrain.tasks.training_methods import MethodInputs


def dataset_version_ref(session: Session, version: Version) -> dict[str, Any]:
    if version.dataset_version is None:
        raise MissingArtifactError(f"{version.model.slug}@{version.number} has no dataset version")
    dataset_version = ref(session, version.dataset_version.artifact_id)
    if dataset_version is None:
        raise MissingArtifactError(f"dataset version {version.dataset_version.hash[:12]} has no artifact")
    return dataset_version


def scored_data_ref(session: Session, version: Version) -> dict[str, Any] | None:
    found = version.dataset_version
    if found is None or not found.counts:
        return None
    return dataset_version_ref(session, version)


def golden_set_ref(session: Session, golden: GoldenSet | None) -> dict[str, Any] | None:
    return ref(session, golden.artifact_id) if golden is not None else None


def base_spec(session: Session, settings: Settings, version: Version) -> dict[str, Any]:
    touch(session, version.base_model)
    return resolve_spec(session, settings, version.base_model).as_dict()


def method_params(session: Session, settings: Settings, version: Version, inputs: "MethodInputs") -> dict[str, Any]:
    found: dict[str, Any] = {}
    if inputs.method == DPO:
        found["pairs"] = [pair.as_dict() for pair in inputs.pairs]
    if inputs.method == GRPO:
        found["graders"] = [config for config in version.graders if config.get("name") != EXECUTION]
        if inputs.judge is not None:
            touch(session, inputs.judge)
            found["judge_spec"] = resolve_spec(session, settings, inputs.judge).as_dict()
    if inputs.start is not None:
        found["start_adapter"] = ref(session, inputs.start.adapter_artifact_id)
    return found


def train_params(
    session: Session, settings: Settings, version: Version, inputs: "MethodInputs | None" = None
) -> dict[str, Any]:
    params = {
        "slug": version.model.slug,
        "number": version.number,
        "base_model": version.base_model,
        "base_spec": base_spec(session, settings, version),
        "dataset_version": dataset_version_ref(session, version),
        "recipe": DEFAULT_RECIPE | dict(version.recipe),
        "plan_base": base_facts(session, settings, version.base_model).as_dict(),
        "prompting": prompting_of(version).as_dict(),
    }
    return params | (method_params(session, settings, version, inputs) if inputs is not None else {})


def eval_params(session: Session, settings: Settings, version: Version) -> dict[str, Any]:
    return scoring_params(session, settings, version, version.golden_set)


def scoring_params(session: Session, settings: Settings, version: Version, golden: GoldenSet | None) -> dict[str, Any]:
    sources = eval_sources(session, settings, version, golden)
    return {
        **({"sources": sources} if sources is not None else {}),
        "slug": version.model.slug,
        "number": version.number,
        "base_model": version.base_model,
        "base_spec": base_spec(session, settings, version),
        "version_kind": version.kind,
        "dataset_version": scored_data_ref(session, version),
        "golden_set": golden_set_ref(session, golden),
        "adapter": ref(session, version.adapter_artifact_id),
        "prompting": prompting_of(version).as_dict(),
        "answer_tokens": preset(version.model.preset).answer_tokens,
    }


def judge_params(
    session: Session, settings: Settings, version: Version, judge: Judge, items: list[Item]
) -> dict[str, Any]:
    touch(session, judge.model)
    return {
        "slug": version.model.slug,
        "number": version.number,
        "base_model": judge.model,
        "base_spec": resolve_spec(session, settings, judge.model).as_dict(),
        "rubric": judge.rubric,
        "judge": judge.model,
        "judge_version": judge.model_version,
        "instructions": judge.instructions,
        "items": [item.as_dict() for item in items],
    }


def general_params(session: Session, settings: Settings, version: Version) -> dict[str, Any]:
    return {
        "slug": version.model.slug,
        "number": version.number,
        "base_model": version.base_model,
        "base_spec": base_spec(session, settings, version),
        "version_kind": version.kind,
        "adapter": ref(session, version.adapter_artifact_id),
        "suite": suite_digest(),
    }
