from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.data import feedback as store
from minibrain.data.cleanup import CLEANUP_KEYS
from minibrain.data.mapping import legacy_template, read_map
from minibrain.model_file.spec import (
    DatabaseSpec,
    ExampleSpec,
    GraderSpec,
    ModelFileSpec,
    RecipeSpec,
    SourceSpec,
    StepsSpec,
    TargetSpec,
    TurnSpec,
)
from minibrain.presets import preset
from minibrain.registry.models import STOPPED_VERSIONS, Connection, Dataset, Job, JobKind, Model, Version
from minibrain.registry.service import ConflictError, slugify
from minibrain.sql.databases import DatabaseRef
from minibrain.tags import is_system
from minibrain.tasks.contracts import JSON
from minibrain.tasks.promotion import Rule
from minibrain.tasks.service import contract_of, rule_of

RECIPE_KEYS = frozenset(RecipeSpec.model_fields) - {"start_version", "machine", "pool", "method"}
SFT = "sft"
TEMPLATE_FIELDS = {"input_column": "input", "label_column": "label", "messages": "messages"}
TEMPLATE_FIELDS |= {"user": "user", "assistant": "assistant"}


def source_of(dataset: Dataset | None) -> tuple[SourceSpec, StepsSpec | None]:
    if dataset is None:
        raise ConflictError("the model has no data yet, and a model file needs its source: pick a dataset first")
    mapping = read_map(dataset.template)
    template = legacy_template(mapping)
    if mapping is None or template is None:
        return SourceSpec(dataset=dataset.slug, sql=dataset.sql), None
    columns = {TEMPLATE_FIELDS[key]: value for key, value in template.items() if key in TEMPLATE_FIELDS}
    tables = [source.table_name for source in dataset.sources]
    skip_empty = mapping.skip_empty and mapping.messages is None
    source = SourceSpec.model_validate({"dataset": dataset.slug, "tables": tables, "skip_empty": skip_empty, **columns})
    cleanup = {key: mapping.cleanup[key] for key in CLEANUP_KEYS if key in mapping.cleanup}
    return source, StepsSpec.model_validate(cleanup) if cleanup else None


def asked_recipe(session: Session, version: Version) -> dict[str, Any]:
    query = select(Job.params).where(Job.version_id == version.id, Job.kind == JobKind.TRAIN).order_by(Job.id)
    params = session.scalar(query.limit(1)) or {}
    recipe = params.get("recipe")
    return recipe if isinstance(recipe, dict) else dict(version.recipe or {})


def recipe_of(session: Session, model: Model) -> RecipeSpec | None:
    trained = [item for item in model.versions if item.trained and item.status not in STOPPED_VERSIONS]
    newest: Version | None = max(trained, key=lambda item: item.number, default=None)
    if newest is None:
        return None
    recipe = asked_recipe(session, newest)
    chosen = {key: recipe[key] for key in recipe.get("overrides") or [] if key in RECIPE_KEYS and key in recipe}
    method = recipe.get("method") or SFT
    found = chosen | ({"method": method} if method != SFT else {})
    return RecipeSpec.model_validate(found) if found else None


def target_of(rule: Rule) -> TargetSpec | None:
    found: dict[str, Any] = {}
    if rule.target is not None:
        found["min_score"] = rule.target
        if not rule.requires_target:
            found["required"] = False
    if rule.thresholds:
        found["thresholds"] = [threshold.text() for threshold in rule.thresholds]
    if not rule.beats_live:
        found["beats_live"] = False
    if rule.general_drop is not None:
        found["general_drop"] = rule.general_drop
    return TargetSpec.model_validate(found) if found else None


def examples_of(session: Session, model: Model) -> list[ExampleSpec]:
    found: list[ExampleSpec] = []
    for item in reversed(store.saved_examples(session, model)):
        example = store.example_of(item)
        if example is None:
            continue
        if len(example.turns) == 1:
            found.append(ExampleSpec(input=example.turns[0].content, expected=example.expected))
        else:
            turns = [TurnSpec.model_validate({"role": turn.role, "content": turn.content}) for turn in example.turns]
            found.append(ExampleSpec(messages=turns, expected=example.expected))
    return found


def database_of(session: Session, model: Model) -> DatabaseSpec | None:
    if not preset(model.preset).database:
        return None
    ref = DatabaseRef.from_dict(model.database)
    if ref is None:
        raise ConflictError(
            f"{model.name} has no database to query yet: pick one under Evaluation, How it's scored, Answers"
        )
    if ref.demo is not None:
        return DatabaseSpec(demo=ref.demo)
    connection = session.get(Connection, ref.connection)
    if connection is None:
        raise ConflictError(
            f"the connection {model.name} queries is gone: pick its database again under Evaluation, How it's "
            "scored, Answers"
        )
    return DatabaseSpec(connection=connection.name)


def model_file(session: Session, model: Model, with_examples: bool = True) -> ModelFileSpec:
    contract = contract_of(model)
    labels = list(contract.labels) if contract.labels is not None else None
    schema = contract.schema if contract.kind == JSON and labels is None else None
    source, steps = source_of(model.dataset)
    examples = examples_of(session, model) if with_examples else []
    return ModelFileSpec.model_validate(
        {
            "name": model.name,
            "api_name": model.slug if model.slug != slugify(model.name) else None,
            "description": model.description or "",
            "tags": [tag for tag in model.tags or [] if not is_system(tag)],
            "task": model.preset,
            "base": model.base_model,
            "labels": labels,
            "schema": schema,
            "database": database_of(session, model),
            "instructions": model.instructions,
            "source": source,
            "steps": steps,
            "graders": [GraderSpec.model_validate(item) for item in model.graders] or None,
            "judge": model.judge_model,
            "recipe": recipe_of(session, model),
            "target": target_of(rule_of(model)),
            "test_examples": examples or None,
        }
    )
