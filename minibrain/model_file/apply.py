from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.api.data import create_dataset, update_dataset_mapping
from minibrain.api.models import (
    build_dataset_version,
    configured,
    rescore_versions,
    update_contract,
    update_custom,
    update_database,
    update_graders,
    update_judge,
    update_mapping,
    update_promotion,
)
from minibrain.api.schemas import (
    Cleanup,
    ContractInfo,
    ContractUpdate,
    DatasetCreate,
    GraderConfig,
    GradersUpdate,
    JudgeUpdate,
    MappingUpdate,
    ModelCreate,
    ModelUpdate,
    PromotionInfo,
    SqlDatabaseChoice,
)
from minibrain.api.versions import save_instructions, start_version
from minibrain.artifacts import ArtifactStore
from minibrain.auth.identity import current_actor
from minibrain.base_models import DEFAULT_BASE_MODEL
from minibrain.connections.spec import DATABASES
from minibrain.connections.store import list_connections
from minibrain.data import feedback as store
from minibrain.data.dataset_versions import training_dataset_version
from minibrain.data.feedback import SavedExample
from minibrain.jobs.queue import SqlJobQueue
from minibrain.model_file.export import examples_of, source_of
from minibrain.model_file.spec import DatabaseSpec, ModelFileSpec, StepsSpec, nested, written
from minibrain.presets import preset
from minibrain.registry.models import Connection, Dataset, Model, Source, VersionKind
from minibrain.registry.service import ConflictError, latest_dataset_version
from minibrain.settings import Settings
from minibrain.sql.databases import DatabaseRef
from minibrain.tags import is_system
from minibrain.tasks.contracts import FREE_TEXT, Contract, ContractError, json_contract, label_set
from minibrain.tasks.examples import Turn
from minibrain.tasks.graders import main_metric
from minibrain.tasks.promotion import Rule, RuleError, check_metrics
from minibrain.tasks.service import contract_of, graded_metrics, shown_graders
from minibrain.teardown import require_idle


@dataclass
class Applied:
    model: Model
    created: bool
    changes: list[str] = field(default_factory=list)


def wanted_contract(wanted: ModelFileSpec) -> Contract | None:
    try:
        if wanted.labels is not None:
            return label_set(wanted.labels)
        if wanted.json_schema is not None:
            return json_contract(wanted.json_schema)
    except ContractError as error:
        raise ConflictError(str(error)) from error
    chosen = preset(wanted.task)
    return FREE_TEXT if chosen.free_text or wanted.task == "custom" else None


def contract_info(contract: Contract) -> ContractInfo:
    if contract.labels is not None:
        return ContractInfo(kind="json", labels=list(contract.labels))
    if contract.kind == FREE_TEXT.kind:
        return ContractInfo(kind="text")
    return ContractInfo(kind="json", json_schema=contract.schema)


def connection_named(session: Session, name: str) -> Connection:
    connections = list_connections(session)
    found = next((item for item in connections if item.name == name), None)
    if found is not None:
        return found
    named = [item.name for item in connections if item.kind in DATABASES]
    known = f"the database connections are {', '.join(named)}" if named else "this install has no database connection"
    raise ConflictError(f"database: no connection called {name}; {known}")


def database_choice(session: Session, wanted: DatabaseSpec | None) -> SqlDatabaseChoice | None:
    if wanted is None:
        return None
    if wanted.demo is not None:
        return SqlDatabaseChoice(demo=wanted.demo)
    return SqlDatabaseChoice(connection_id=connection_named(session, wanted.connection or "").id)


def choice_ref(choice: SqlDatabaseChoice) -> DatabaseRef:
    return DatabaseRef(connection=choice.connection_id, demo=choice.demo)


def graders_of(wanted: ModelFileSpec) -> list[GraderConfig]:
    return [GraderConfig.model_validate(item.model_dump(exclude_none=True)) for item in wanted.graders or []]


def mapping_of(session: Session, wanted: ModelFileSpec) -> MappingUpdate | None:
    source = wanted.source
    if source.sql is not None:
        return MappingUpdate(sql=source.sql)
    template = source.template()
    if source.tables is None or template is None:
        return None
    found = {
        item.table_name: item for item in session.scalars(select(Source).where(Source.table_name.in_(source.tables)))
    }
    missing = [table for table in source.tables if table not in found]
    if missing:
        raise ConflictError(f"no source has the table name {', '.join(missing)}; add the data first")
    cleanup = Cleanup.model_validate(nested(wanted.steps)) if wanted.steps is not None else None
    return MappingUpdate(
        source_ids=[found[table].id for table in source.tables],
        template=template,
        skip_empty=source.skip_empty,
        cleanup=cleanup,
    )


def comparable(source: dict[str, Any], steps: StepsSpec | None) -> dict[str, Any]:
    found = {key: value for key, value in source.items() if key != "dataset"}
    if isinstance(found.get("sql"), str):
        found["sql"] = found["sql"].strip()
    if isinstance(found.get("tables"), list):
        found["tables"] = sorted(found["tables"])
    return found | {"steps": nested(steps) if steps is not None else {}}


def mapping_differs(dataset: Dataset, wanted: ModelFileSpec) -> bool:
    current, steps = source_of(dataset)
    return comparable(nested(current), steps) != comparable(nested(wanted.source), wanted.steps)


def dataset_named(session: Session, slug: str) -> Dataset | None:
    return session.scalar(select(Dataset).where(Dataset.slug == slug))


def ensured_dataset(session: Session, settings: Settings, store_: ArtifactStore, wanted: ModelFileSpec) -> Dataset:
    mapping = mapping_of(session, wanted)
    found = dataset_named(session, wanted.dataset_slug)
    if found is not None:
        if mapping is not None and mapping_differs(found, wanted):
            update_dataset_mapping(found.slug, mapping, session, settings, store_)
        return found
    if mapping is None:
        raise ConflictError(f"no dataset called {wanted.dataset_slug}: give the rows as sql or as tables with columns")
    body = DatasetCreate(
        name=wanted.source.dataset or wanted.name,
        sql=mapping.sql,
        source_ids=mapping.source_ids,
        template=mapping.template,
        skip_empty=mapping.skip_empty,
        cleanup=mapping.cleanup,
    )
    created = create_dataset(body, session, settings, store_)
    made = dataset_named(session, created.slug)
    if made is None:
        raise ConflictError(f"the dataset {created.slug} was not saved")
    return made


def target_rule(session: Session, model: Model, wanted: ModelFileSpec) -> Rule:
    if wanted.target is None:
        return preset(model.preset).promotion
    try:
        rule = wanted.target.rule(main_metric(shown_graders(session, model)))
        check_metrics(rule, graded_metrics(session, model))
    except RuleError as error:
        raise ConflictError(f"target: {error}") from error
    return rule


def apply_target(session: Session, settings: Settings, model: Model, wanted: ModelFileSpec, changes: list[str]) -> None:
    rule = target_rule(session, model, wanted)
    if rule.as_dict() == Rule.from_dict(model.promotion).as_dict():
        return
    update_promotion(model.slug, PromotionInfo.model_validate(rule.as_dict()), session, settings)
    shown = written(rule, main_metric(shown_graders(session, model))) or "none"
    changes.append(f"target: {shown}")


def example_key(turns: list[dict[str, str]], expected: str) -> tuple[tuple[tuple[str, str], ...], str]:
    return tuple((turn["role"], turn["content"].strip()) for turn in turns), expected.strip()


def apply_examples(session: Session, model: Model, wanted: ModelFileSpec, changes: list[str]) -> None:
    if wanted.test_examples is None:
        return
    current = {item.key(): item for item in examples_of(session, model)}
    asked = {item.key(): item for item in wanted.test_examples}
    actor = current_actor()
    added = [item for key, item in asked.items() if key not in current]
    for item in added:
        turns = tuple(Turn(turn["role"], turn["content"]) for turn in item.turns())
        store.save_example(session, model, SavedExample(turns=turns, expected=item.expected), actor)
    removed = 0
    for saved in store.saved_examples(session, model):
        example = store.example_of(saved)
        key = example_key([turn.as_message() for turn in example.turns], example.expected) if example else None
        if key is not None and key not in asked:
            store.remove_example(session, saved, actor)
            removed += 1
    if added or removed:
        session.commit()
        changes.append(f"test examples: {len(added)} added, {removed} removed")


def created_model(
    session: Session, settings: Settings, store_: ArtifactStore, wanted: ModelFileSpec, changes: list[str]
) -> Model:
    dataset = ensured_dataset(session, settings, store_, wanted)
    contract = wanted_contract(wanted)
    body = ModelCreate(
        name=wanted.name,
        description=wanted.description,
        tags=wanted.tags,
        base_model=wanted.base,
        preset=wanted.task,
        labels=wanted.labels or [],
        contract=contract_info(contract) if contract is not None and wanted.labels is None else None,
        instructions=wanted.instructions,
        graders=graders_of(wanted) or None,
        dataset=dataset.slug,
        database=database_choice(session, wanted.database),
        api_name=wanted.address,
    )
    model = configured(session, settings, store_, body, wanted.base or DEFAULT_BASE_MODEL, first=False)
    target_rule(session, model, wanted)
    session.commit()
    queried = f", querying {model.database['name']}" if model.database else ""
    changes.append(f"created {model.slug} on {model.base_model} with the dataset {dataset.slug}{queried}")
    if wanted.judge is not None:
        update_judge(model.slug, JudgeUpdate(model=wanted.judge), session, settings)
    apply_examples(session, model, wanted, changes)
    start_version(
        session, settings, store_, model, VersionKind.PROMPT, training_dataset_version(session, settings, model)
    )
    session.commit()
    return model


def require_same_place(model: Model, wanted: ModelFileSpec) -> None:
    require_idle(model.teardown, model.name)
    if wanted.base is not None and wanted.base != model.base_model:
        raise ConflictError(
            f"{model.slug} is on {model.base_model}, not {wanted.base}: switch its base under Settings, "
            "Base and copies, or change base in the file"
        )
    if wanted.source.dataset is not None and model.dataset is not None and model.dataset.slug != wanted.dataset_slug:
        raise ConflictError(
            f"{model.slug} trains on the dataset {model.dataset.slug}, not {wanted.dataset_slug}; a model never "
            "switches dataset, so duplicate it to use another"
        )


def apply_general(
    session: Session, settings: Settings, model: Model, wanted: ModelFileSpec, changes: list[str]
) -> None:
    tags = [tag for tag in model.tags or [] if not is_system(tag)]
    asked = {"name": wanted.name.strip(), "description": wanted.description.strip(), "tags": wanted.tags}
    current = {"name": model.name, "description": model.description or "", "tags": tags}
    differing = [key for key in asked if asked[key] != current[key]]
    if differing:
        update_custom(session, settings, model, ModelUpdate.model_validate(asked))
        changes.append(", ".join(differing))


def apply_contract(
    session: Session,
    settings: Settings,
    store_: ArtifactStore,
    model: Model,
    wanted: ModelFileSpec,
    breaking: bool,
    changes: list[str],
) -> None:
    contract = wanted_contract(wanted)
    current = contract_of(model)
    if contract is None and model.preset == wanted.task:
        return
    chosen = contract if contract is not None else current
    if chosen == current and model.preset == wanted.task:
        return
    database = database_choice(session, wanted.database)
    moved = model.preset != wanted.task
    update = ContractUpdate(contract=contract_info(chosen), breaking=breaking, preset=wanted.task, database=database)
    update_contract(model.slug, update, session, settings, store_)
    changes.append("task and answers" if moved else "answers")


def apply_database(
    session: Session, settings: Settings, store_: ArtifactStore, model: Model, wanted: ModelFileSpec, changes: list[str]
) -> None:
    choice = database_choice(session, wanted.database)
    if choice is None or choice_ref(choice) == DatabaseRef.from_dict(model.database):
        return
    update_database(model.slug, choice, session, settings, store_)
    changes.append(f"database: {(model.database or {}).get('name')}")


def apply_scoring(
    session: Session, settings: Settings, queue: SqlJobQueue, model: Model, wanted: ModelFileSpec, changes: list[str]
) -> None:
    graders = [item.model_dump(exclude_none=True) for item in graders_of(wanted)]
    rescored = False
    if graders != list(model.graders or []):
        update_graders(model.slug, GradersUpdate(graders=graders_of(wanted)), session, settings)
        changes.append("graders")
        rescored = True
    if wanted.judge != model.judge_model:
        update_judge(model.slug, JudgeUpdate(model=wanted.judge), session, settings)
        changes.append("judge")
        rescored = True
    if rescored and model.versions:
        found = rescore_versions(model.slug, session, settings, queue)
        changes.append(f"scoring {len(found.versions)} versions again")


def apply_data(
    session: Session, settings: Settings, store_: ArtifactStore, model: Model, wanted: ModelFileSpec, changes: list[str]
) -> None:
    before = latest_dataset_version(model)
    mapping = mapping_of(session, wanted)
    if model.dataset is not None and mapping is not None and mapping_differs(model.dataset, wanted):
        update_mapping(model.slug, mapping, session, settings, store_)
    else:
        build_dataset_version(model.slug, session, settings, None)
    session.refresh(model)
    after = latest_dataset_version(model)
    if after is not None and (before is None or after.id != before.id):
        changes.append(f"data: dataset version v{after.number}")


def apply_file(
    session: Session,
    settings: Settings,
    store_: ArtifactStore,
    queue: SqlJobQueue,
    wanted: ModelFileSpec,
    breaking: bool = False,
) -> Applied:
    changes: list[str] = []
    model = session.scalar(select(Model).where(Model.slug == wanted.address))
    if model is None:
        model = created_model(session, settings, store_, wanted, changes)
        apply_target(session, settings, model, wanted, changes)
        return Applied(model, True, changes)
    require_same_place(model, wanted)
    if model.dataset is None:
        raise ConflictError(f"{model.slug} has no dataset; pick one on its Data tab")
    apply_general(session, settings, model, wanted, changes)
    apply_contract(session, settings, store_, model, wanted, breaking, changes)
    apply_database(session, settings, store_, model, wanted, changes)
    if (wanted.instructions or "").strip() != (model.instructions or ""):
        save_instructions(session, model, wanted.instructions or "")
        session.commit()
        changes.append("instructions")
    apply_scoring(session, settings, queue, model, wanted, changes)
    apply_data(session, settings, store_, model, wanted, changes)
    apply_examples(session, model, wanted, changes)
    apply_target(session, settings, model, wanted, changes)
    session.refresh(model)
    return Applied(model, False, changes)
