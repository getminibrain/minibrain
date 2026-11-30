from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from minibrain.data.preferences import Pair, pairs_digest, pairs_refusal, preference_pairs
from minibrain.ml.methods import DPO, FULL, GRPO, GRPO_COMPLETION_TOKENS, STARTS_FROM_VERSION, label_of
from minibrain.ml.planner import estimated_tokens
from minibrain.models.train_facts import base_facts
from minibrain.presets import preset
from minibrain.registry.models import Model, Version, VersionKind, VersionStatus
from minibrain.registry.service import ConflictError
from minibrain.settings import Settings
from minibrain.tasks.graders import BY_NAME, EXECUTION
from minibrain.tasks.judges import JUDGE
from minibrain.tasks.service import configured_graders, contract_of


@dataclass(frozen=True)
class MethodInputs:
    method: str
    pairs: list[Pair] = field(default_factory=list)
    rewards: list[str] = field(default_factory=list)
    judge: str | None = None
    judge_params: float = 0.0
    start: Version | None = None
    starts: list[Version] = field(default_factory=list)
    completion_tokens: int | None = None
    refusal: str | None = None

    @property
    def pair_rows(self) -> tuple[int, int]:
        longest = max((pair_tokens(pair) for pair in self.pairs), default=0)
        return len(self.pairs), longest

    def recipe(self) -> dict[str, Any]:
        found: dict[str, Any] = {"method": self.method}
        if self.method == DPO:
            found |= {"pairs": len(self.pairs), "pairs_sha256": pairs_digest(self.pairs)}
        if self.method == GRPO:
            found |= {"rewards": list(self.rewards), "completion_tokens": self.completion_tokens}
            if self.judge is not None:
                found |= {"judge": self.judge, "judge_params": self.judge_params}
        if self.start is not None:
            found |= {"start_version": self.start.number, "start_method": self.start.method}
        return found


def pair_tokens(pair: Pair) -> int:
    prompt = sum(len(turn.content) for turn in pair.example.turns)
    return estimated_tokens(prompt + max(len(pair.chosen), len(pair.rejected)))


def start_choices(model: Model) -> list[Version]:
    found = [
        version
        for version in model.versions
        if version.kind == VersionKind.LORA
        and version.status == VersionStatus.READY
        and version.adapter_artifact_id is not None
        and version.base_model == model.base_model
    ]
    return sorted(found, key=lambda version: version.number, reverse=True)


def chosen_start(model: Model, method: str, number: int | None) -> Version | None:
    if number is None:
        return None
    if method not in STARTS_FROM_VERSION:
        raise ConflictError(f"{label_of(method)} starts from the base; only DPO and GRPO continue a version")
    found = next((version for version in model.versions if version.number == number), None)
    if found is None:
        raise ConflictError(f"{model.slug} has no version {number}")
    if found not in start_choices(model):
        raise ConflictError(
            f"v{number} cannot be continued: a run continues a ready LoRA version on {model.base_model}, "
            "and full fine-tuned or prompt-only versions have no adapter to continue"
        )
    return found


def reward_graders(session: Session, model: Model) -> list[dict[str, Any]]:
    configs = configured_graders(session, model, contract_of(model))
    return [config for config in configs if config.get("name") != EXECUTION]


def judge_of(configs: list[dict[str, Any]]) -> str | None:
    found = next((config for config in configs if config.get("name") == JUDGE), None)
    return str(found["model"]) if found is not None and found.get("model") else None


def reward_names(configs: list[dict[str, Any]]) -> list[str]:
    return [BY_NAME[str(config["name"])].label for config in configs if str(config.get("name")) in BY_NAME]


def grpo_inputs(session: Session, settings: Settings, model: Model, start: Version | None) -> MethodInputs:
    configs = reward_graders(session, model)
    judge = judge_of(configs)
    params = base_facts(session, settings, judge).params if judge is not None else 0.0
    tokens = min(preset(model.preset).answer_tokens, GRPO_COMPLETION_TOKENS)
    return MethodInputs(
        GRPO,
        rewards=reward_names(configs),
        judge=judge,
        judge_params=params,
        start=start,
        starts=start_choices(model),
        completion_tokens=tokens,
    )


def dpo_inputs(session: Session, model: Model, start: Version | None, max_rows: int) -> MethodInputs:
    pairs = preference_pairs(session, model)[-max_rows:]
    refusal = pairs_refusal(model, len(pairs))
    return MethodInputs(DPO, pairs=pairs, start=start, starts=start_choices(model), refusal=refusal)


def method_inputs(
    session: Session, settings: Settings, model: Model, method: str, start_number: int | None, max_rows: int
) -> MethodInputs:
    start = chosen_start(model, method, start_number)
    if method == DPO:
        return dpo_inputs(session, model, start, max_rows)
    if method == GRPO:
        return grpo_inputs(session, settings, model, start)
    return MethodInputs(method)


def require_runnable(found: MethodInputs) -> None:
    if found.refusal is not None:
        raise ConflictError(found.refusal)


def kind_for(method: str) -> VersionKind:
    return VersionKind.FULL if method == FULL else VersionKind.LORA
