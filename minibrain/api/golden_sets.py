from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from minibrain.api.access import builder, viewer
from minibrain.api.deps import QueueDep, SessionDep, SettingsDep, StoreDep
from minibrain.api.feedback import ExampleTurn
from minibrain.api.jobs import cancel
from minibrain.api.schemas import GoldenSetRef, ModelDetail, OutputSuggestion, RescoreResult
from minibrain.api.views import contract_info, detail
from minibrain.artifacts import ArtifactStore
from minibrain.auth.identity import current_actor
from minibrain.data import feedback as store
from minibrain.data.golden import current_examples, golden_location, latest_golden_set, snapshot
from minibrain.data.golden_import import MAX_EXAMPLES, Parsed, parse_examples
from minibrain.data.golden_rows import golden_inputs, normalized, read_golden
from minibrain.data.sources import NumberedRow, rows_matching, rows_numbered
from minibrain.data.splits import answer_labels, example_of
from minibrain.registry.files import dataset_version_location
from minibrain.registry.models import (
    ACTIVE_JOB_STATUSES,
    AuditEvent,
    DatasetVersion,
    JobKind,
    Model,
    Version,
    VersionStatus,
    now,
)
from minibrain.registry.service import ConflictError, get_model, latest_dataset_version
from minibrain.tasks.contracts import suggested_contract
from minibrain.tasks.examples import Example
from minibrain.tasks.promotion import Rule, RuleError
from minibrain.tasks.rescore import GOLDEN_SET, rescore_golden
from minibrain.tasks.service import rule_of

router = APIRouter(prefix="/api/models")
reader = APIRouter(prefix="/api/test-examples")

CANDIDATES = 50
CONTENT_MAX = 5_000_000
PICKED_MAX = 500


class GoldenSetInfo(BaseModel):
    examples: int = Field(description="Test examples in the golden set now.")
    latest: GoldenSetRef | None = Field(description="The newest version of the golden set a version was scored on.")
    changed: bool = Field(description="The golden set differs from the one the newest scored version used.")
    stale: list[int] = Field(description="Versions scored on another golden set than today's, newest first.")
    scoring: list[int] = Field(description="Versions being scored on today's golden set.")


class ImportBody(BaseModel):
    content: str = Field(
        min_length=1,
        max_length=CONTENT_MAX,
        description="JSON Lines, a JSON list, CSV or TSV: input or messages, and expected (or answer or label).",
    )


class ImportResult(BaseModel):
    added: int
    duplicates: int = Field(description="Examples whose input is already in the golden set; left as they are.")
    skipped: int = Field(description="Rows that could not be read as an example.")
    problems: list[str] = Field(description="Why rows were skipped, the first 20.")


class ExamplesRead(BaseModel):
    examples: int = Field(description="Examples read from the text.")
    skipped: int = Field(description="Rows that could not be read as an example.")
    problems: list[str] = Field(description="Why rows were skipped, the first 20.")
    output: OutputSuggestion = Field(description="The output a model on these examples gives, from their answers.")


class CandidateRow(BaseModel):
    row: int = Field(description="The row's number in the dataset version.")
    messages: list[ExampleTurn]
    input: str
    expected: str
    in_golden_set: bool


class CandidatePage(BaseModel):
    dataset_version_id: int | None
    dataset_version_number: int | None
    total: int
    offset: int
    rows: list[CandidateRow]


class PickBody(BaseModel):
    dataset_version_id: int
    rows: list[int] = Field(min_length=1, max_length=PICKED_MAX)


class TargetBody(BaseModel):
    target: float | None = Field(ge=0, le=1, description="The score the main metric should reach, such as 0.85.")
    requires_target: bool = Field(default=True, description="Whether the deploy rule requires it.")


def contents(examples: list[Example] | tuple[Example, ...]) -> frozenset[tuple[str, str]]:
    return frozenset((normalized(example.input), example.expected) for example in examples)


def scored_with(session: Session, store_: ArtifactStore, version: Version) -> frozenset[tuple[str, str]]:
    found = version.golden_set
    return contents(read_golden(golden_location(session, store_, found))) if found is not None else frozenset()


def rescorable(version: Version) -> bool:
    data = version.dataset_version
    has_data = data is not None and bool(data.counts)
    return version.status == VersionStatus.READY and (has_data or version.golden_set is not None)


def golden_info(session: Session, store_: ArtifactStore, model: Model) -> GoldenSetInfo:
    current = current_examples(session, model)
    wanted = contents(current)
    versions = sorted(model.versions, key=lambda item: item.number, reverse=True)
    scoring = golden_jobs(model)
    stale = [
        version.number
        for version in versions
        if version.number not in scoring
        and (rescorable(version) or (version.status == VersionStatus.READY and wanted))
        and scored_with(session, store_, version) != wanted
    ]
    latest = latest_golden_set(session, model)
    newest = next((version for version in versions if version.metrics is not None), None)
    return GoldenSetInfo(
        examples=len(current),
        latest=GoldenSetRef(number=latest.number, examples=latest.rows) if latest is not None else None,
        changed=newest is not None and scored_with(session, store_, newest) != wanted,
        stale=stale,
        scoring=scoring,
    )


def golden_jobs(model: Model) -> list[int]:
    return sorted(
        {
            job.version.number
            for job in model.jobs
            if job.kind == JobKind.EVAL
            and job.status in ACTIVE_JOB_STATUSES
            and GOLDEN_SET in job.params
            and job.version is not None
        },
        reverse=True,
    )


@router.get("/{name}/golden-set", dependencies=[Depends(viewer)], summary="Read a model's golden set")
def read_golden_set(name: str, session: SessionDep, store_: StoreDep) -> GoldenSetInfo:
    return golden_info(session, store_, get_model(session, name))


def import_result(parsed: Parsed, added: store.AddedExamples) -> ImportResult:
    return ImportResult(
        added=added.added, duplicates=added.duplicates, skipped=parsed.skipped, problems=parsed.problems
    )


def room_for(session: Session, model: Model, incoming: int) -> None:
    have = len(current_examples(session, model))
    if have + incoming > MAX_EXAMPLES:
        raise ConflictError(f"A golden set holds at most {MAX_EXAMPLES:,} examples; {model.name} has {have:,}.")


@router.post(
    "/{name}/test-examples/import",
    dependencies=[Depends(builder)],
    summary="Add test examples from a file or pasted text",
    description=(
        "Reads JSON Lines, a JSON list, CSV or TSV: each example has an input (or messages) and the expected answer. "
        "Inputs already in the golden set are left as they are. Audited as feedback.example_import."
    ),
)
def import_examples(name: str, body: ImportBody, session: SessionDep) -> ImportResult:
    model = get_model(session, name)
    parsed = parse_examples(body.content)
    room_for(session, model, len(parsed.examples))
    added = store.add_examples(session, model, parsed.examples, current_actor(), store.ORIGIN_IMPORT)
    session.commit()
    return import_result(parsed, added)


@reader.post(
    "/read",
    dependencies=[Depends(builder)],
    summary="Read test examples before a model exists",
    description=(
        "Reads JSON Lines, a JSON list, CSV or TSV as Import does, and suggests the output a model on these examples "
        "gives from their expected answers. Stores nothing."
    ),
)
def read_examples(body: ImportBody) -> ExamplesRead:
    parsed = parse_examples(body.content)
    answers = [example.expected for example in parsed.examples]
    found = suggested_contract(answer_labels(parsed.examples), answers)
    return ExamplesRead(
        examples=len(parsed.examples),
        skipped=parsed.skipped,
        problems=parsed.problems,
        output=OutputSuggestion(
            contract=contract_info(found.contract),
            basis=found.basis.replace("in the data", "in the test examples"),
            preset=found.preset,
        ),
    )


def candidate(row: NumberedRow, present: frozenset[str]) -> CandidateRow | None:
    number, messages, text, expected = row
    example = example_of(messages, text, expected)
    if example is None:
        return None
    return CandidateRow(
        row=number,
        messages=[ExampleTurn.model_validate(turn) for turn in example.messages()],
        input=example.input,
        expected=example.expected,
        in_golden_set=normalized(example.input) in present,
    )


def data_of(model: Model) -> DatasetVersion | None:
    found = latest_dataset_version(model)
    return found if found is not None and found.rows else None


@router.get(
    "/{name}/golden-set/candidates",
    dependencies=[Depends(builder)],
    summary="List dataset rows to pick for the golden set",
)
def golden_candidates(
    name: str,
    session: SessionDep,
    store_: StoreDep,
    q: str = Query("", max_length=200),
    offset: int = Query(0, ge=0),
    limit: int = Query(CANDIDATES, ge=1, le=200),
) -> CandidatePage:
    model = get_model(session, name)
    data = data_of(model)
    if data is None:
        return CandidatePage(dataset_version_id=None, dataset_version_number=None, total=0, offset=offset, rows=[])
    present = golden_inputs(current_examples(session, model))
    found, total = rows_matching(dataset_version_location(session, store_, data), q.strip(), offset, limit)
    rows = [item for item in (candidate(row, present) for row in found) if item is not None]
    return CandidatePage(
        dataset_version_id=data.id, dataset_version_number=data.number, total=total, offset=offset, rows=rows
    )


@router.post(
    "/{name}/test-examples/from-dataset",
    dependencies=[Depends(builder)],
    summary="Add dataset rows to the golden set",
    description=(
        "Copies the picked rows of the model's dataset version into the golden set. Versions trained from now on "
        "leave those inputs out of their training data. Audited as feedback.example_import."
    ),
)
def pick_examples(name: str, body: PickBody, session: SessionDep, store_: StoreDep) -> ImportResult:
    model = get_model(session, name)
    data = session.get(DatasetVersion, body.dataset_version_id)
    if data is None or model.dataset_id is None or data.dataset_id != model.dataset_id:
        raise ConflictError(f"pick rows of a version of the dataset {model.name} uses")
    rows = rows_numbered(dataset_version_location(session, store_, data), sorted(set(body.rows)))
    examples = [found for found in (example_of(*row[1:]) for row in rows) if found is not None]
    parsed = Parsed(skipped=len(set(body.rows)) - len(examples))
    room_for(session, model, len(examples))
    added = store.add_examples(session, model, examples, current_actor(), store.ORIGIN_DATASET)
    session.commit()
    return import_result(parsed, added)


@router.post(
    "/{name}/golden-set/score",
    dependencies=[Depends(builder)],
    summary="Score versions on today's golden set",
    description=(
        "Takes a new version of the golden set when it changed and scores every ready version again on it, so "
        "versions stay comparable. Audited as model.golden_score."
    ),
)
def score_on_golden_set(
    name: str, session: SessionDep, settings: SettingsDep, store_: StoreDep, queue: QueueDep
) -> RescoreResult:
    model = get_model(session, name)
    golden = snapshot(session, settings, store_, model)
    jobs = rescore_golden(session, settings, golden, model, lambda job: cancel(session, queue, job, reason="rescore"))
    numbers = [job.version.number for job in jobs if job.version is not None]
    facts = {"name": model.name, "golden_set": golden.number if golden is not None else None, "versions": numbers}
    session.add(AuditEvent(actor=current_actor(), action="model.golden_score", target=model.slug, detail=facts))
    session.commit()
    return RescoreResult(versions=numbers, jobs=[job.id for job in jobs])


@router.put(
    "/{name}/target",
    dependencies=[Depends(builder)],
    summary="Set a custom model's target score",
    description=(
        "The score the main metric should reach on the held-out rows. When version 0 meets it, no training is "
        "needed; with requires_target the deploy rule also requires it. Audited as model.target."
    ),
)
def set_target(name: str, body: TargetBody, session: SessionDep, settings: SettingsDep) -> ModelDetail:
    model = get_model(session, name)
    before = rule_of(model)
    try:
        rule = Rule.from_dict(before.as_dict() | {"target": body.target, "requires_target": body.requires_target})
    except RuleError as error:
        raise ConflictError(str(error)) from error
    if rule != before:
        model.promotion = rule.as_dict()
        model.updated_at = now()
        facts = {
            "name": model.name,
            "from": {"target": before.target, "requires_target": before.requires_target},
            "to": {"target": rule.target, "requires_target": rule.requires_target},
        }
        session.add(AuditEvent(actor=current_actor(), action="model.target", target=model.slug, detail=facts))
        session.commit()
    return detail(settings, model)
