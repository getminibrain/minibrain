import json
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from pydantic_core import ErrorDetails

from minibrain.api.schemas import Cleanup, GraderConfig, MetricName, PresetKey, TrainingSettings
from minibrain.presets import preset
from minibrain.provision import SECTIONS
from minibrain.registry.service import slugify
from minibrain.tasks.promotion import Rule, RuleError, Threshold, allowed_target

FILE_NAME = "model.yaml"
INSTALL_KEYS = frozenset(SECTIONS)
UNBUILT_FIELDS = {
    "teacher": "labelling by a teacher model is not built yet, so a model file cannot name one",
    "golden": "list the test set under test_examples",
    "index": "a model file cannot hold an index yet; set it up on the model's Index tab",
    "retrieval": "a model file cannot hold retrieval settings yet; set them on the model's Index tab",
}
UNBUILT_TASKS = {
    "text-to-sql": "Text-to-SQL is written task: sql, with the database it queries",
    "answer": "a model file cannot hold an Answer model and its index yet; add it with Add model",
}
UNBUILT_STEPS = {
    "strip_html": "strip_html is not built yet",
    "chunk": "chunk is not built yet",
    "dedupe_near": "dedupe_near is not built yet",
    "generate_qa": "generate_qa is not built yet",
    "pii_scrub": "pii_scrub is written personal_data: mask",
}
STEP_NAMES = "personal_data, max_tokens, conflicts, rare and per_label"
PLACE_ONLY = {
    "start_version": "start_version names a version on one install; leave it out of the file",
    "machine": "machine names one machine; use pool to say where training runs",
}
LABEL_TASKS = ("classify", "custom")
SCHEMA_TASKS = ("extract", "custom")
FIELD_ORDER = (
    "name",
    "api_name",
    "description",
    "tags",
    "task",
    "base",
    "labels",
    "schema",
    "database",
    "instructions",
    "source",
    "steps",
    "graders",
    "judge",
    "recipe",
    "target",
    "test_examples",
)


class ModelFileError(ValueError):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class SourceSpec(Strict):
    dataset: str | None = Field(default=None, min_length=1, max_length=80)
    sql: str | None = Field(default=None, min_length=1)
    tables: list[str] | None = Field(default=None, min_length=1, max_length=20)
    input: str | None = Field(default=None, min_length=1)
    label: str | None = Field(default=None, min_length=1)
    messages: str | None = Field(default=None, min_length=1)
    user: str | None = Field(default=None, min_length=1)
    assistant: str | None = Field(default=None, min_length=1)
    skip_empty: bool = False

    @model_validator(mode="after")
    def one_form(self) -> "SourceSpec":
        columns = self.column_fields()
        if self.sql is not None and (self.tables is not None or columns):
            raise ValueError("write the rows as sql, or as tables with columns, not both")
        if columns and self.tables is None:
            raise ValueError("name the source tables the columns come from under tables")
        if self.tables is not None and self.template() is None:
            raise ValueError("with tables, name input and label, a messages column, or user and assistant templates")
        if self.skip_empty and (self.tables is None or self.messages is not None):
            raise ValueError("skip_empty applies to input and label, or user and assistant templates")
        if self.sql is None and self.tables is None and self.dataset is None:
            raise ValueError("give the rows as sql, as tables with columns, or name an existing dataset")
        return self

    def column_fields(self) -> list[str]:
        named = {"input": self.input, "label": self.label, "messages": self.messages}
        named |= {"user": self.user, "assistant": self.assistant}
        return [key for key, value in named.items() if value is not None]

    def template(self) -> dict[str, str] | None:
        given = set(self.column_fields())
        if given == {"input", "label"} and self.input and self.label:
            return {"input_column": self.input, "label_column": self.label}
        if given == {"messages"} and self.messages:
            return {"messages": self.messages}
        if given == {"user", "assistant"} and self.user and self.assistant:
            return {"user": self.user, "assistant": self.assistant}
        return None


class DatabaseSpec(Strict):
    connection: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="A PostgreSQL or MySQL connection's name, as under Settings, Connections.",
    )
    demo: str | None = Field(default=None, min_length=1, max_length=40, description="A demo database, such as shop.")

    @model_validator(mode="after")
    def one_database(self) -> "DatabaseSpec":
        if (self.connection is None) == (self.demo is None):
            raise ValueError("name one database: a connection by its name, or a demo such as shop")
        return self


class StepsSpec(Cleanup):
    model_config = ConfigDict(extra="forbid")


class GraderSpec(GraderConfig):
    model_config = ConfigDict(extra="forbid")


class RecipeSpec(TrainingSettings):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def portable(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key, reason in PLACE_ONLY.items():
                if data.get(key) is not None:
                    raise ValueError(reason)
        return data


class TargetSpec(Strict):
    min_score: float | None = Field(default=None, description="The score the main metric, or metric, must reach.")
    metric: MetricName | None = Field(
        default=None, description="The metric min_score is for; the main one if left out."
    )
    required: bool = Field(
        default=True, description="Whether the deploy rule requires min_score; false keeps it as the goal only."
    )
    thresholds: list[str] = Field(
        default_factory=list,
        description="More checks on metrics the model's graders produce, such as macro_f1 >= 0.8.",
    )
    beats_live: bool = True
    general_drop: float | None = Field(
        default=None, ge=0, le=1, description="How far general ability may fall below v0's, such as 0.05."
    )

    @field_validator("thresholds")
    @classmethod
    def written(cls, value: list[str]) -> list[str]:
        for item in value:
            try:
                Threshold.parse(item)
            except (RuleError, ValueError) as error:
                raise ValueError(str(error)) from error
        return value

    @model_validator(mode="after")
    def scored(self) -> "TargetSpec":
        if self.metric is not None and self.min_score is None:
            raise ValueError("metric names the metric min_score is for; give min_score too")
        return self

    def rule(self, main_metric: str | None) -> Rule:
        found = [Threshold.parse(item) for item in self.thresholds]
        target: float | None = None
        if self.min_score is not None:
            metric = self.metric or main_metric
            if metric is None:
                raise RuleError("this model has no main metric, so name the metric min_score is for")
            if metric == main_metric:
                target = allowed_target(self.min_score)
            else:
                found.insert(0, Threshold(metric, ">=", self.min_score))
        return Rule(tuple(found), self.beats_live, self.general_drop, target, self.required)


def written(rule: Rule, main: str | None) -> str | None:
    shown = [item.text() for item in rule.thresholds]
    if rule.target is not None and main is not None:
        shown.insert(0, Threshold(main, ">=", rule.target).text())
    return ", ".join(shown) or None


class TurnSpec(Strict):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1)


class ExampleSpec(Strict):
    input: str | None = Field(default=None, min_length=1)
    messages: list[TurnSpec] | None = Field(default=None, min_length=1, max_length=200)
    expected: str = Field(min_length=1)

    @model_validator(mode="after")
    def one_input(self) -> "ExampleSpec":
        if (self.input is None) == (self.messages is None):
            raise ValueError("a test example has an input or messages, and an expected answer")
        return self

    def turns(self) -> list[dict[str, str]]:
        if self.messages is not None:
            return [turn.model_dump() for turn in self.messages]
        return [{"role": "user", "content": self.input or ""}]

    def key(self) -> tuple[tuple[tuple[str, str], ...], str]:
        turns = tuple((turn["role"], turn["content"].strip()) for turn in self.turns())
        return turns, self.expected.strip()


class ModelFileSpec(Strict):
    name: str = Field(min_length=1, max_length=80)
    api_name: str | None = Field(default=None, min_length=1, max_length=48)
    description: str = Field(default="", max_length=280)
    tags: list[str] = Field(default_factory=list, max_length=20)
    task: PresetKey = "general"
    base: str | None = Field(default=None, min_length=1, max_length=200)
    labels: list[str] | None = Field(default=None, min_length=1)
    json_schema: dict[str, Any] | None = Field(default=None, alias="schema")
    database: DatabaseSpec | None = None
    instructions: str | None = Field(default=None, max_length=32000)
    source: SourceSpec
    steps: StepsSpec | None = None
    graders: list[GraderSpec] | None = None
    judge: str | None = Field(default=None, min_length=1, max_length=200)
    recipe: RecipeSpec | None = None
    target: TargetSpec | None = None
    test_examples: list[ExampleSpec] | None = None

    @model_validator(mode="after")
    def fits_task(self) -> "ModelFileSpec":
        if self.labels is not None and self.json_schema is not None:
            raise ValueError("give labels or a schema, not both")
        if self.labels is not None and self.task not in LABEL_TASKS:
            raise ValueError(f"labels are for the classify and custom tasks, not {self.task}")
        if self.json_schema is not None and self.task not in SCHEMA_TASKS:
            raise ValueError(f"a schema is for the extract and custom tasks, not {self.task}")
        chosen = preset(self.task)
        if chosen.database and self.database is None:
            raise ValueError(
                f"a {chosen.label} model queries a database: name it under database, as connection: <name> or "
                "demo: shop"
            )
        if not chosen.database and self.database is not None:
            raise ValueError(f"database is for the sql task, not {self.task}")
        if self.steps is not None and self.source.tables is None:
            raise ValueError("steps clean rows picked as tables with columns; with sql, write them into the query")
        return self

    @property
    def address(self) -> str:
        return self.api_name or slugify(self.name)

    @property
    def dataset_slug(self) -> str:
        return slugify(self.source.dataset or self.name)


def place(location: tuple[int | str, ...]) -> str:
    text = ""
    for part in location:
        text += f"[{part}]" if isinstance(part, int) else (f".{part}" if text else str(part))
    return text


def problem(error: ErrorDetails) -> str:
    where = place(tuple(part for part in error["loc"] if part not in ("function-after", "function-before")))
    if error["type"] == "extra_forbidden":
        return f"{where} is not a field of a model file"
    message = str(error["msg"]).removeprefix("Value error, ")
    return f"{where}: {message}" if where else message


def described(error: ValidationError) -> str:
    return "; ".join(dict.fromkeys(problem(item) for item in error.errors()))


def refuse_install_file(data: dict[str, Any]) -> None:
    found = sorted(INSTALL_KEYS & set(data))
    if found and "source" not in data:
        raise ModelFileError(
            f"this looks like the install's minibrain.yaml ({', '.join(found)}); "
            "minibrain run takes a model.yaml, with name, task and source"
        )


def refuse_unbuilt(data: dict[str, Any]) -> None:
    for key, reason in UNBUILT_FIELDS.items():
        if key in data:
            raise ModelFileError(f"{key}: {reason}")
    task = str(data.get("task", "")).strip().lower()
    if task in UNBUILT_TASKS:
        raise ModelFileError(f"task: {UNBUILT_TASKS[task]}")
    steps = data.get("steps")
    if isinstance(steps, list):
        for item in steps:
            reason = UNBUILT_STEPS.get(str(item))
            if reason is not None:
                raise ModelFileError(f"steps: {reason}; the steps are {STEP_NAMES}")
        raise ModelFileError(f"steps: write them as a mapping such as personal_data: mask; the steps are {STEP_NAMES}")


def example_lines(path: Path) -> list[Any]:
    found: list[Any] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            found.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ModelFileError(f"test_examples: {path.name} line {number} is not JSON: {error.msg}") from error
    return found


def with_examples(data: dict[str, Any], folder: Path | None) -> dict[str, Any]:
    given = data.get("test_examples")
    if not isinstance(given, str):
        return data
    if folder is None:
        raise ModelFileError("test_examples: list the examples in the file, not as a path")
    path = (folder / given).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ModelFileError(f"test_examples: {given} is outside the model file's folder; keep it beside the file")
    if not path.is_file():
        raise ModelFileError(f"test_examples: no file {given} next to the model file")
    return data | {"test_examples": example_lines(path)}


def with_recipe(data: dict[str, Any]) -> dict[str, Any]:
    given = data.get("recipe")
    if given == "default":
        return data | {"recipe": {}}
    if isinstance(given, str):
        raise ModelFileError("recipe: saved recipes are not built yet; write the training settings under recipe")
    return data


def validated(data: Any, folder: Path | None = None) -> ModelFileSpec:
    if not isinstance(data, dict):
        raise ModelFileError("a model file is a mapping of fields such as name, task and source")
    refuse_install_file(data)
    refuse_unbuilt(data)
    try:
        return ModelFileSpec.model_validate(with_recipe(with_examples(data, folder)))
    except ValidationError as error:
        raise ModelFileError(described(error)) from error


def parse(text: str, folder: Path | None = None) -> ModelFileSpec:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ModelFileError(f"not valid YAML: {str(error).splitlines()[0]}") from error
    return validated(data, folder)


def load(path: Path) -> ModelFileSpec:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ModelFileError(f"cannot read {path}: {error.strerror or error}") from error
    return parse(text, path.parent)


def nested(value: BaseModel) -> dict[str, Any]:
    return value.model_dump(by_alias=True, exclude_none=True, exclude_defaults=True)


def as_data(found: ModelFileSpec) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": found.name,
        "api_name": found.api_name,
        "description": found.description or None,
        "tags": found.tags or None,
        "task": found.task,
        "base": found.base,
        "labels": found.labels,
        "schema": found.json_schema,
        "database": nested(found.database) if found.database is not None else None,
        "instructions": found.instructions,
        "source": nested(found.source),
        "steps": nested(found.steps) if found.steps is not None else None,
        "graders": [nested(item) for item in found.graders] if found.graders is not None else None,
        "judge": found.judge,
        "recipe": nested(found.recipe) if found.recipe is not None else None,
        "target": nested(found.target) if found.target is not None else None,
        "test_examples": [nested(item) for item in found.test_examples] if found.test_examples is not None else None,
    }
    return {key: data[key] for key in FIELD_ORDER if data[key] is not None}


class Dumper(yaml.SafeDumper):
    pass


def text_style(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|" if "\n" in value else None)


Dumper.add_representer(str, text_style)


def render(found: ModelFileSpec) -> str:
    return yaml.dump(as_data(found), Dumper=Dumper, sort_keys=False, allow_unicode=True, width=120)
