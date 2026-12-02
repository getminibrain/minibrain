import math
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.schemas import VersionCreate
from minibrain.api.training_plan import refuse, require_trainable, training_plan
from minibrain.api.versions import job_pool, require_base_present, start_version
from minibrain.artifacts import ArtifactStore
from minibrain.data.dataset_versions import too_few_rows, training_dataset_version
from minibrain.jobs.queue import enqueue
from minibrain.jobs.specs import eval_params
from minibrain.model_file.export import RECIPE_KEYS, SFT, asked_recipe
from minibrain.model_file.spec import RecipeSpec, written
from minibrain.models.hardware import NodeReport
from minibrain.models.registry import base_readiness
from minibrain.registry.models import DatasetVersion, Job, JobKind, Model, Version, VersionKind, VersionStatus
from minibrain.registry.service import ConflictError, get_version
from minibrain.settings import Settings
from minibrain.tasks.contracts import Contract
from minibrain.tasks.graders import main_metric
from minibrain.tasks.promotion import Rule, Threshold, decide
from minibrain.tasks.service import (
    contract_of,
    held_out,
    instructions_for,
    rule_of,
    shown_graders,
    version_contract,
    version_metric,
)
from minibrain.tasks.training_methods import kind_for, require_runnable
from minibrain.teardown import require_idle

Phase = Literal["waiting", "scoring", "training", "met", "missed", "no_target", "failed"]
TERMINAL: tuple[Phase, ...] = ("met", "missed", "no_target", "failed")
BUSY = (VersionStatus.TRAINING, VersionStatus.EVALUATING)
GONE = (VersionStatus.FAILED, VersionStatus.DELETING)


class RunRequest(BaseModel):
    recipe: RecipeSpec | None = Field(default=None, description="Training settings for a run the target needs.")
    dataset_version_id: int | None = Field(
        default=None, description="The dataset version this run follows, from the step before; left out, the newest."
    )
    baseline: int | None = Field(default=None, description="The prompt-only version this run follows, if any yet.")
    trained: int | None = Field(default=None, description="The trained version this run follows, if any yet.")


class RunStep(BaseModel):
    phase: Phase
    done: bool
    message: str
    dataset_version_id: int | None = None
    baseline: int | None = None
    trained: int | None = None
    version: int | None = Field(default=None, description="The version this step is about.")
    metric: str | None = None
    score: float | None = None
    target: str | None = Field(default=None, description="The target as written, such as label_accuracy >= 0.85.")
    job: int | None = None
    started: bool = Field(default=False, description="Whether this step started a version.")


def same(left: Any, right: Any) -> bool:
    if isinstance(left, int | float) and isinstance(right, int | float) and not isinstance(left, bool):
        return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-12)
    return left == right


def recipe_matches(wanted: RecipeSpec | None, used: dict[str, Any]) -> bool:
    asked = (wanted or RecipeSpec()).model_dump(exclude_none=True)
    if (used.get("method") or SFT) != asked.get("method", SFT):
        return False
    given = {key: value for key, value in asked.items() if key in RECIPE_KEYS}
    if any(not same(used.get(key), value) for key, value in given.items()):
        return False
    return (set(used.get("overrides") or []) & RECIPE_KEYS) <= set(given)


def fits(model: Model, version: Version, dataset_version: DatasetVersion, contract: Contract) -> bool:
    return (
        version.status not in GONE
        and version.dataset_version_id == dataset_version.id
        and version_contract(version) == contract
        and version.instructions == instructions_for(model, contract, VersionKind(version.kind))
    )


def matching_baseline(model: Model, dataset_version: DatasetVersion) -> Version | None:
    contract = contract_of(model)
    found = [
        version
        for version in model.versions
        if version.kind == VersionKind.PROMPT and fits(model, version, dataset_version, contract)
    ]
    return max(found, key=lambda version: version.number, default=None)


def matching_trained(
    session: Session, model: Model, dataset_version: DatasetVersion, recipe: RecipeSpec | None
) -> Version | None:
    contract = contract_of(model)
    found = [
        version
        for version in model.versions
        if version.trained
        and fits(model, version, dataset_version, contract)
        and recipe_matches(recipe, asked_recipe(session, version))
    ]
    return max(found, key=lambda version: version.number, default=None)


def chosen_data(session: Session, settings: Settings, model: Model, given: int | None) -> DatasetVersion:
    if given is None:
        return training_dataset_version(session, settings, model)
    found = session.get(DatasetVersion, given)
    if found is None or model.dataset_id is None or found.dataset_id != model.dataset_id:
        raise ConflictError(f"dataset version {given} is not a version of {model.name}'s data")
    return found


def newest_job(session: Session, version: Version) -> Job | None:
    query = select(Job).where(Job.version_id == version.id).order_by(Job.id.desc()).limit(1)
    return session.scalar(query)


def target_rule(model: Model) -> Rule:
    rule = rule_of(model)
    return Rule(rule.thresholds, beats_live=False, target=rule.target)


def sets_target(rule: Rule) -> bool:
    return bool(rule.thresholds) or rule.target is not None


def watched_metric(rule: Rule, version: Version) -> str | None:
    first: Threshold | None = rule.thresholds[0] if rule.thresholds and rule.target is None else None
    return first.metric if first is not None else version_metric(version)


class Stepper:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        store: ArtifactStore,
        node: NodeReport,
        model: Model,
        request: RunRequest,
    ) -> None:
        self.session = session
        self.settings = settings
        self.store = store
        self.node = node
        self.model = model
        self.request = request
        self.rule = target_rule(model)
        self.main = main_metric(shown_graders(session, model))
        self.data: DatasetVersion | None = None
        self.baseline: Version | None = None
        self.trained: Version | None = None
        self.started = False

    def step(self, phase: Phase, message: str, version: Version | None = None) -> RunStep:
        metric = watched_metric(self.rule, version) if version is not None else None
        scores = held_out(version) if version is not None else None
        job = newest_job(self.session, version) if version is not None else None
        return RunStep(
            phase=phase,
            done=phase in TERMINAL,
            message=message,
            dataset_version_id=self.data.id if self.data is not None else None,
            baseline=self.baseline.number if self.baseline is not None else None,
            trained=self.trained.number if self.trained is not None else None,
            version=version.number if version is not None else None,
            metric=metric,
            score=(scores or {}).get(metric) if metric is not None else None,
            target=written(self.rule, self.main),
            job=job.id if job is not None else None,
            started=self.started,
        )

    def followed(self, number: int | None) -> Version | None:
        return get_version(self.model, number) if number is not None else None

    def noted(self, version: Version, note: str) -> Version:
        version.note = note
        self.started = True
        self.session.commit()
        return version

    def new_baseline(self, data: DatasetVersion) -> Version:
        require_base_present(self.session, self.settings, self.model.base_model)
        version = start_version(self.session, self.settings, self.store, self.model, VersionKind.PROMPT, data)
        return self.noted(version, "minibrain run: the baseline, prompt-only on this data")

    def new_trained(self, data: DatasetVersion, baseline: Version) -> Version:
        settings = (self.request.recipe or RecipeSpec()).model_dump(exclude_none=True)
        body = VersionCreate.model_validate({"kind": "lora", **settings})
        require_base_present(self.session, self.settings, self.model.base_model)
        require_trainable(self.session, self.settings, self.model)
        planned = training_plan(self.session, self.settings, self.node, self.model, data, body)
        require_runnable(planned.inputs)
        refuse(planned.plan)
        recipe = planned.plan.recipe() | planned.inputs.recipe()
        pool = job_pool(body, planned.plan)
        kind = kind_for(body.method)
        version = start_version(
            self.session, self.settings, self.store, self.model, kind, data, recipe, False, pool, None, planned.inputs
        )
        return self.noted(
            version, f"minibrain run: v{baseline.number} missed the target {written(self.rule, self.main)}"
        )

    def unscored(self, version: Version) -> RunStep:
        data = version.dataset_version
        if data is not None and too_few_rows(data):
            return self.step("failed", too_few_rows(data) or "", version)
        readiness = base_readiness(self.session, version.base_model)
        if readiness == "missing":
            return self.step("failed", f"the base model {version.base_model} is not on this install", version)
        if readiness == "pending":
            return self.step("waiting", f"waiting for the base model {version.base_model}", version)
        version.status = VersionStatus.EVALUATING
        params = eval_params(self.session, self.settings, version)
        enqueue(self.session, JobKind.EVAL, params, self.model.id, version.id, f"eval:{version.id}")
        self.session.commit()
        return self.step("scoring", f"scoring v{version.number}", version)

    def settled(self, version: Version, phase: Phase) -> RunStep | None:
        if version.status == VersionStatus.TRAINING:
            return self.step(phase, f"training v{version.number}", version)
        if version.status == VersionStatus.EVALUATING:
            return self.step("scoring", f"scoring v{version.number}", version)
        if version.status in GONE:
            job = newest_job(self.session, version)
            reason = job.error if job is not None and job.error else f"v{version.number} {version.status}"
            return self.step("failed", reason, version)
        if held_out(version) is None:
            return self.unscored(version)
        return None

    def verdict(self, version: Version) -> tuple[bool, str]:
        found = decide(self.rule, held_out(version), version_metric(version), None)
        checks = "; ".join(check.detail for check in found.checks)
        return found.passed, checks

    def run(self) -> RunStep:
        require_idle(self.model.teardown, self.model.name)
        data = chosen_data(self.session, self.settings, self.model, self.request.dataset_version_id)
        self.data = data
        reason = too_few_rows(data)
        if reason is not None:
            return self.step("failed", reason)
        try:
            self.baseline = self.followed(self.request.baseline) or matching_baseline(self.model, data)
            if self.baseline is None:
                self.baseline = self.new_baseline(data)
        except ConflictError as error:
            self.session.rollback()
            return self.step("failed", str(error))
        waiting = self.settled(self.baseline, "scoring")
        if waiting is not None:
            return waiting
        if not sets_target(self.rule):
            return self.step("no_target", f"v{self.baseline.number} is scored; the file sets no target", self.baseline)
        passed, checks = self.verdict(self.baseline)
        if passed:
            return self.step("met", f"v{self.baseline.number} meets the target: {checks}", self.baseline)
        try:
            self.trained = self.followed(self.request.trained) or matching_trained(
                self.session, self.model, data, self.request.recipe
            )
            if self.trained is None:
                self.trained = self.new_trained(data, self.baseline)
        except ConflictError as error:
            self.session.rollback()
            return self.step("failed", f"v{self.baseline.number} missed the target and training cannot start: {error}")
        waiting = self.settled(self.trained, "training")
        if waiting is not None:
            return waiting
        passed, checks = self.verdict(self.trained)
        phase: Phase = "met" if passed else "missed"
        verb = "meets" if passed else "misses"
        return self.step(phase, f"v{self.trained.number} {verb} the target: {checks}", self.trained)


def advance(
    session: Session, settings: Settings, store: ArtifactStore, node: NodeReport, model: Model, request: RunRequest
) -> RunStep:
    found = Stepper(session, settings, store, node, model, request).run()
    session.commit()
    return found
