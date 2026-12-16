from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from minibrain.artifacts import ArtifactStore
from minibrain.data.dataset_versions import awaits_answers
from minibrain.data.golden import golden_location, version_splits
from minibrain.data.golden_rows import golden_inputs, normalized, read_golden
from minibrain.data.splits import DatasetVersionError, read_split
from minibrain.models.deployments import live_version
from minibrain.presets import Preset, own_instructions, preset
from minibrain.registry.files import dataset_version_location
from minibrain.registry.models import (
    TRAINED_KINDS,
    DatasetVersion,
    GoldenSet,
    JudgeScore,
    Model,
    Version,
    VersionKind,
    VersionStatus,
)
from minibrain.registry.service import ConflictError
from minibrain.sql.runs import version_runs
from minibrain.tasks.contracts import (
    FREE_TEXT,
    MAX_LABELS,
    Contract,
    ContractError,
    breaking_changes,
    described,
    label_set,
    with_labels,
)
from minibrain.tasks.examples import Example, as_record
from minibrain.tasks.general_runs import facts
from minibrain.tasks.graders import (
    EXECUTION,
    Grader,
    GraderError,
    build,
    check_configs,
    grade,
    main_metric,
    metric_values,
    metrics_of,
)
from minibrain.tasks.judge import judge_of
from minibrain.tasks.judges import JUDGE, judge_choice, pinned_judge
from minibrain.tasks.promotion import Decision, Live, Rule, decide
from minibrain.tasks.prompting import Prompting
from minibrain.tasks.sources import sources_of

Retrieved = Mapping[str, Sequence[Sequence[dict[str, Any]]]]


class BreakingChangeError(ConflictError):
    pass


def preset_of(model: Model) -> Preset:
    return preset(model.preset)


def contract_of(model: Model) -> Contract:
    return Contract.from_dict(model.contract) if model.contract else FREE_TEXT


def version_contract(version: Version) -> Contract:
    return Contract.from_dict(version.contract) if version.contract else FREE_TEXT


def rule_of(model: Model) -> Rule:
    return Rule.from_dict(model.promotion)


def version_metric(version: Version) -> str | None:
    return main_metric(version.graders)


def held_out(version: Version) -> dict[str, float] | None:
    split = (version.metrics or {}).get("eval")
    return metric_values(split) if split and split.get("scores") else None


def held_out_score(version: Version) -> float | None:
    metric = version_metric(version)
    values = held_out(version)
    return None if metric is None or values is None else values.get(metric)


def decision(model: Model, version: Version) -> Decision:
    live = live_version(model)
    same_rows = live is not None and live.golden_set_id == version.golden_set_id
    against = None if live is None or live.id == version.id else Live(live.number, held_out(live), same_rows)
    rule = rule_of(model)
    session = object_session(version)
    general = facts(session, version).general() if session is not None and rule.general_drop is not None else None
    known = graded_metrics(session, model) if session is not None and rule.thresholds else None
    return decide(rule, held_out(version), version_metric(version), against, general, known)


def graded_metrics(session: Session, model: Model) -> list[str]:
    return metrics_of(shown_graders(session, model))


def went_live(model: Model) -> bool:
    return model.first_live_at is not None


def latest_version_of(model: Model) -> Version | None:
    return max(model.versions, key=lambda item: item.number, default=None)


def data_labels(session: Session, store: ArtifactStore, dataset_version: DatasetVersion) -> list[str]:
    if dataset_version.labels:
        return list(dataset_version.labels)
    try:
        location = dataset_version_location(session, store, dataset_version)
        examples = [example for name in ("golden", "eval", "shots", "train") for example in read_split(location, name)]
    except DatasetVersionError:
        return []
    found = sorted({example.expected for example in examples})
    return found if len(found) <= MAX_LABELS else []


def contract_with_data(
    session: Session, store: ArtifactStore, model: Model, dataset_version: DatasetVersion | None
) -> Contract:
    current = contract_of(model)
    if not preset_of(model).labels_from_data:
        return current
    if dataset_version is None:
        if current.labels is None:
            raise ConflictError(f"{model.name} needs at least two labels: type them, or pick a dataset")
        return current
    labels = data_labels(session, store, dataset_version)
    if not labels and current.labels is not None and awaits_answers(dataset_version.dataset):
        return current
    if len(labels) < 2:
        raise ConflictError(
            f"{model.name} classifies into labels found in its data, and this dataset version has "
            f"{'one label' if len(labels) == 1 else 'no label set'}; it needs at least two, at most {MAX_LABELS}"
        )
    try:
        return with_labels(current, labels) if current.labels else label_set(labels)
    except ContractError as error:
        raise ConflictError(f"{error}: add labels or pick a dataset with at least two") from error


def checked_contract(model: Model, contract: Contract, breaking: bool) -> int:
    previous = latest_version_of(model)
    if previous is None:
        return 1
    if version_contract(previous) == contract:
        return previous.contract_number
    found = breaking_changes(version_contract(previous), contract)
    if found and went_live(model) and not breaking and not model.breaking_confirmed:
        raise BreakingChangeError(
            f"This changes the answers apps rely on: {described(found)}. Confirm it as a breaking change to go on."
        )
    return previous.contract_number + 1


def checked_graders(configs: Sequence[dict[str, Any]], contract: Contract) -> list[dict[str, Any]]:
    try:
        check_configs(configs, contract)
    except GraderError as error:
        raise ConflictError(str(error)) from error
    return [dict(config) for config in configs]


def pinned_database(config: dict[str, Any], model: Model) -> dict[str, Any]:
    if config.get("name") != EXECUTION or not model.database:
        return config
    ref = {key: model.database[key] for key in ("connection", "demo") if model.database.get(key) is not None}
    return config | {"database": ref}


def configured_graders(session: Session, model: Model, contract: Contract) -> list[dict[str, Any]]:
    choice = judge_choice(session, model)
    configs = model.graders or preset_of(model).default_graders(contract, judged=choice.configured)
    return [pinned_database(pinned_judge(session, config, choice), model) for config in configs]


def told(config: dict[str, Any], instructions: str) -> dict[str, Any]:
    return config | {"instructions": instructions} if config.get("name") == JUDGE and instructions else config


def model_graders(session: Session, model: Model, contract: Contract) -> list[dict[str, Any]]:
    return checked_graders(configured_graders(session, model, contract), contract)


def shown_graders(session: Session, model: Model) -> list[dict[str, Any]]:
    try:
        return configured_graders(session, model, contract_of(model))
    except ConflictError:
        return [dict(config) for config in model.graders]


def database_of(model: Model) -> dict[str, Any] | None:
    return model.database if preset_of(model).database else None


def default_instructions(model: Model, contract: Contract, trained: bool = False) -> str:
    return preset_of(model).instructions(contract, trained=trained, database=database_of(model))


def instructions_for(model: Model, contract: Contract, kind: VersionKind) -> str:
    database = database_of(model)
    if model.instructions:
        return own_instructions(model.instructions, contract, database)
    return preset_of(model).instructions(contract, trained=kind in TRAINED_KINDS, database=database)


def shots_of(
    session: Session, store: ArtifactStore, dataset_version: DatasetVersion | None, unseen: frozenset[str] = frozenset()
) -> list[dict[str, Any]]:
    if dataset_version is None or not dataset_version.counts:
        return []
    shots = read_split(dataset_version_location(session, store, dataset_version), "shots")
    return [as_record(shot) for shot in shots if normalized(shot.input) not in unseen]


def upcoming_version_number(model: Model) -> int:
    highest = max((version.number for version in model.versions), default=-1)
    return max(highest, model.last_version) + 1


def next_version_number(model: Model) -> int:
    model.last_version = upcoming_version_number(model)
    return model.last_version


def new_version(
    session: Session,
    store: ArtifactStore,
    model: Model,
    kind: VersionKind,
    dataset_version: DatasetVersion | None,
    recipe: dict[str, Any] | None = None,
    breaking: bool = False,
    base_model: str | None = None,
    golden: GoldenSet | None = None,
) -> Version:
    contract = contract_with_data(session, store, model, dataset_version)
    number = checked_contract(model, contract, breaking)
    instructions = instructions_for(model, contract, kind)
    graders = [told(config, instructions) for config in model_graders(session, model, contract)]
    model.contract = contract.as_dict()
    model.breaking_confirmed = False
    scored = (dataset_version is not None and bool(dataset_version.counts)) or golden is not None
    shown = kind not in TRAINED_KINDS and preset_of(model).shots
    unseen = golden_inputs(read_golden(golden_location(session, store, golden))) if golden and shown else frozenset()
    version = Version(
        model=model,
        dataset_version=dataset_version,
        number=next_version_number(model),
        kind=kind,
        status=VersionStatus.TRAINING if kind in TRAINED_KINDS else VersionStatus.EVALUATING,
        recipe=dict(recipe or {}),
        contract=contract.as_dict(),
        contract_number=number,
        instructions=instructions,
        shots=shots_of(session, store, dataset_version, unseen) if shown else [],
        graders=graders,
        base_model=base_model or model.base_model,
        golden_set=golden,
    )
    if kind == VersionKind.PROMPT and not scored:
        version.status = VersionStatus.READY
    session.add(version)
    session.flush()
    return version


def prompting_of(version: Version) -> Prompting:
    return Prompting.from_dict(
        {
            "instructions": version.instructions,
            "contract": version.contract,
            "shots": version.shots,
            "trained": version.trained,
        }
    )


def judge_scores(session: Session, keys: Sequence[str]) -> dict[str, float]:
    if not keys:
        return {}
    found = session.scalars(select(JudgeScore).where(JudgeScore.key.in_(list(keys))))
    return {row.key: row.score for row in found}


def graders_of(
    version: Version, found: Mapping[str, float] | None = None, runs: Mapping[str, Mapping[str, Any]] | None = None
) -> list[Grader]:
    contract = version_contract(version)
    return [build(config, contract, found, runs) for config in version.graders]


def needs_runs(version: Version) -> bool:
    return any(config.get("name") == EXECUTION for config in version.graders)


def runs_of(session: Session, version: Version) -> dict[str, dict[str, Any]]:
    return version_runs(session, version.id) if needs_runs(version) else {}


def grounded(examples: dict[str, list[Example]], sources: Retrieved | None) -> dict[str, list[Example]]:
    if not sources:
        return examples
    found: dict[str, list[Example]] = {}
    for name, rows in examples.items():
        given = sources.get(name)
        if given is None or len(given) != len(rows):
            found[name] = rows
            continue
        found[name] = [
            example if example.sources else replace(example, sources=sources_of(records))
            for example, records in zip(rows, given, strict=True)
        ]
    return found


def scored_examples(
    session: Session, store: ArtifactStore, version: Version, sources: Retrieved | None = None
) -> dict[str, list[Example]]:
    return grounded(version_splits(session, store, version), sources)


def judge_keys(version: Version, examples: dict[str, list[Example]], answers: Mapping[str, Sequence[str]]) -> list[str]:
    judge = judge_of(graders_of(version))
    if judge is None:
        return []
    return [
        judge.key(answer, example)
        for name, rows in examples.items()
        for example, answer in zip(rows, answers.get(name, []), strict=True)
    ]


def graded(
    session: Session,
    store: ArtifactStore,
    version: Version,
    answers: Mapping[str, Sequence[str]],
    sources: Retrieved | None = None,
) -> dict[str, Any]:
    examples = scored_examples(session, store, version, sources)
    found = judge_scores(session, judge_keys(version, examples, answers))
    graders = graders_of(version, found, runs_of(session, version))
    contract = version_contract(version)
    return {name: grade(graders, contract, rows, list(answers.get(name, []))) for name, rows in examples.items()}
