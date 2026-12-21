import secrets
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from minibrain.artifacts import Packing, Stored
from minibrain.auth.identity import current_actor, current_person
from minibrain.data.checks import Finding, blocking, run_checks
from minibrain.data.fakes import KEY_NAME as FAKE_KEY
from minibrain.data.fakes import Faker
from minibrain.data.feedback import FeedbackRow, training_rows
from minibrain.data.limits import load_limits
from minibrain.data.mapping import ColumnMap, read_map
from minibrain.data.personal import Recogniser, recognisers_of, scanner
from minibrain.data.runs import saving
from minibrain.data.schema_changes import (
    ANSWER,
    CONTEXT,
    INPUT,
    LABEL,
    ColumnChange,
    SchemaChange,
    Shape,
    ValueShare,
    compared,
    shape_of,
    usage_of,
)
from minibrain.data.shared import dataset_sql, dataset_tables, fingerprint
from minibrain.data.sources import (
    FeedbackTuple,
    SourceError,
    Table,
    copy_rows,
    count_feedback_changes,
    count_rows,
    matched_values,
    merge_rows,
    sampled,
    saved_values,
    without_context,
    write_rows,
)
from minibrain.data.splits import (
    HELD_OUT,
    MIN_ROWS,
    SPLITS,
    DatasetVersionError,
    Row,
    answer_labels,
    clean,
    held_out_inputs,
    held_out_rows,
    pairs,
    read_rows,
    split,
)
from minibrain.data.steps import FAKE, PII_SCRUB, Context, apply_steps, config_of
from minibrain.registry.files import (
    ArtifactKind,
    MissingArtifactError,
    dataset_version_location,
    drop_unreferenced,
    register,
    store_for,
)
from minibrain.registry.models import Artifact, AuditEvent, Dataset, DatasetVersion, Model, Version, now
from minibrain.registry.service import ConflictError, latest_dataset_version, latest_version
from minibrain.settings import Settings
from minibrain.tasks.examples import Example, encode_turns
from minibrain.upstream.calls import answers_kept
from minibrain.wording import plural

DATASET_VERSION_FILE = "dataset_version.parquet"


@dataclass(frozen=True)
class Changes:
    data: bool
    query: bool
    dataset: bool = False


SEEDS = 10_000


class OverLimitError(ConflictError):
    def __init__(self, total: int, limit: int) -> None:
        super().__init__(
            f"The query returns {total:,} rows; the limit is {limit:,}. Take a random sample of at most {limit:,} "
            "rows, filter the query, or raise the limit under Settings, Data."
        )
        self.total = total
        self.limit = limit


@dataclass(frozen=True)
class Sample:
    rows: int
    seed: int | None = None


def sampling(sample: Sample | None, total: int) -> tuple[int, int] | None:
    if sample is None or total <= sample.rows:
        return None
    return sample.rows, sample.seed if sample.seed is not None else secrets.randbelow(SEEDS - 1) + 1


@dataclass(frozen=True)
class Summary:
    counts: dict[str, int]
    labels: list[str]
    splits: dict[str, list[Example]] | None
    examples: int
    passages: int


def split_summary(rows: list[Row], held_out: frozenset[str] = frozenset()) -> Summary:
    examples = clean(rows)
    labels = answer_labels(examples)
    passages = sum(1 for example in examples if example.sources)
    try:
        splits = split(examples, held_out=held_out)
    except DatasetVersionError:
        return Summary({}, labels, None, len(examples), passages)
    return Summary({name: len(splits[name]) for name in SPLITS}, labels, splits, len(examples), passages)


@dataclass(frozen=True)
class Taken:
    stored: Stored
    rows: int
    counts: dict[str, int]
    labels: list[str]
    findings: list[Finding]
    passages: int = 0


NO_ANSWERS_YET = Finding(
    "empty",
    "warning",
    "No answers yet",
    "The rows are inputs whose answers were left out. Label them with a reference model and accept the answers on "
    "Feedback; accepted answers join the training data.",
)


def awaits_answers(dataset: Dataset | None) -> bool:
    return dataset is not None and bool(dataset.sources) and not all(map(answers_kept, dataset.sources))


def answers_pending(findings: list[Finding]) -> list[Finding]:
    return [NO_ANSWERS_YET if item.check == "empty" and item.count == 0 else item for item in findings]


def checked(
    session: Session,
    settings: Settings,
    target: Path,
    recognisers: tuple[Recogniser, ...] = (),
    faked: Sequence[str] = (),
    pending: bool = False,
) -> Taken:
    rows_read = read_rows(target)
    summary = split_summary(rows_read, held_out_inputs(target))
    findings = run_checks(
        pairs(rows_read),
        summary.splits,
        load_limits(session).checks(),
        labelled=bool(summary.labels),
        examples=summary.examples,
        scan=scanner(recognisers, home=settings.home),
        faked=faked,
    )
    if pending and summary.examples == 0:
        findings = answers_pending(findings)
    stop = blocking(findings)
    if stop is not None:
        raise ConflictError(f"{stop.title}: {stop.detail}")
    return Taken(
        stored=store_for(settings).put_file(target),
        rows=len(rows_read),
        counts=summary.counts,
        labels=summary.labels,
        findings=findings,
        passages=summary.passages,
    )


def registered(session: Session, result: Taken) -> Artifact:
    found = result.stored
    return register(session, found.id, ArtifactKind.DATASET_VERSION, Packing.FILE, DATASET_VERSION_FILE, found.size)


def stored(dataset: Dataset | None, result: Taken, moment: datetime) -> DatasetVersion:
    return DatasetVersion(
        dataset=dataset,
        hash=result.stored.id,
        artifact_id=result.stored.id,
        counts=result.counts,
        labels=result.labels,
        rows=result.rows,
        passages=result.passages,
        size=result.stored.size,
        created_at=moment,
    )


def taker() -> str | None:
    person = current_person()
    return person.actor if person is not None else None


def next_number(dataset: Dataset) -> int:
    return max((dataset_version.number or 0 for dataset_version in dataset.versions), default=0) + 1


def require_sample_fits(sample: Sample | None, limit: int) -> None:
    if sample is not None and sample.rows > limit:
        raise ConflictError(f"A sample holds at most {limit:,} rows, the most one dataset version holds.")


def audit_sample(session: Session, dataset: Dataset, found: DatasetVersion) -> None:
    if found.sample is None:
        return
    session.add(
        AuditEvent(
            actor=current_actor(),
            action="dataset.sample",
            target=f"dataset:{dataset.slug}",
            detail={"name": dataset.name, "version": found.number} | found.sample,
        )
    )


def audit_full(session: Session, dataset: Dataset, found: DatasetVersion) -> None:
    session.add(
        AuditEvent(
            actor=current_actor(),
            action="dataset.full",
            target=f"dataset:{dataset.slug}",
            detail={"name": dataset.name, "version": found.number, "rows": found.rows},
        )
    )


def faked_kinds(steps: list[dict[str, Any]] | None) -> list[str]:
    scrub = next((step for step in steps or [] if step.get("step") == PII_SCRUB), None)
    actions = (scrub or {}).get("actions") or {}
    return [kind for kind, action in actions.items() if action == FAKE]


def step_context(settings: Settings, recognisers: list[dict[str, str]] | None) -> Context:
    return Context(faker=Faker(settings.secret(FAKE_KEY)), recognisers=recognisers_of(recognisers), home=settings.home)


def stepped(settings: Settings, dataset: Dataset, target: Path, limit: int) -> list[dict[str, Any]] | None:
    return steps_applied(settings, dataset.steps or [], dataset.recognisers, target, limit)


def steps_applied(
    settings: Settings,
    steps: list[dict[str, Any]],
    recognisers: list[dict[str, str]] | None,
    target: Path,
    limit: int,
) -> list[dict[str, Any]] | None:
    if not steps:
        return None
    held = set(held_out_rows(target))
    applied = apply_steps(read_rows(target), steps, step_context(settings, recognisers))
    if len(applied.rows) > limit:
        raise ConflictError(
            f"The steps make {len(applied.rows):,} rows; the limit is {limit:,}. Chunk into larger pieces, filter "
            "the query, or raise the limit under Settings, Data."
        )
    if not applied.rows:
        raise ConflictError("The steps leave no rows, so there is no version to save.")
    write_rows(target, applied.rows, [HELD_OUT if row in held else None for row in applied.sources] if held else None)
    return applied.recorded(steps)


SAVED_COLUMNS = {INPUT: "input", CONTEXT: "input", ANSWER: "expected", LABEL: "expected"}
VALUE_ROWS = 100
SCAN_ROWS = 50_000


def value_share(session: Session, settings: Settings, version: DatasetVersion, tables: Sequence[Table]) -> ValueShare:
    by_name = {table.name.lower(): table for table in tables}
    seen: dict[str, list[str]] = {}

    def share(gone: ColumnChange, candidate: ColumnChange) -> float:
        column = SAVED_COLUMNS.get(gone.role or "")
        table = by_name.get(candidate.table.lower())
        if column is None or table is None:
            return 0.0
        try:
            if column not in seen:
                location = dataset_version_location(session, store_for(settings), version)
                seen[column] = saved_values(location, column, VALUE_ROWS)
            earlier = seen[column]
            return matched_values(table, candidate.column, earlier, SCAN_ROWS) / len(earlier) if earlier else 0.0
        except (SourceError, MissingArtifactError, OSError):
            return 0.0

    return share


def mapping_of(dataset: Dataset) -> ColumnMap | None:
    return read_map(dataset.template) if dataset.template else None


def schema_change_of(
    session: Session,
    settings: Settings,
    dataset: Dataset,
    tables: Sequence[Table],
    sql: str | None,
    mapping: ColumnMap | None,
    shape: Shape | None = None,
) -> SchemaChange | None:
    latest = latest_version(dataset)
    if latest is None or not latest.source_columns:
        return None
    current = shape if shape is not None else shape_of(tables)
    return compared(
        latest.number,
        latest.source_columns,
        current,
        usage_of(sql, mapping),
        columns_mode=mapping is not None,
        values=value_share(session, settings, latest, tables),
    )


def refuse_lost_columns(
    session: Session,
    settings: Settings,
    dataset: Dataset,
    tables: Sequence[Table],
    sql: str | None,
    mapping: ColumnMap | None,
    shape: Shape | None = None,
) -> None:
    found = schema_change_of(session, settings, dataset, tables, sql, mapping, shape)
    if found is not None and found.blocking:
        raise ConflictError(found.refusal)


@dataclass(frozen=True)
class Built:
    taken: Taken
    prints: dict[str, str]
    shape: Shape
    sql: str
    steps: list[dict[str, Any]] | None
    sample: dict[str, int] | None


def take_version(
    session: Session, settings: Settings, dataset: Dataset, sample: Sample | None = None
) -> DatasetVersion:
    with session.no_autoflush, saving():
        built = built_version(session, settings, dataset, sample)
    return recorded_version(session, dataset, built)


def built_version(session: Session, settings: Settings, dataset: Dataset, sample: Sample | None) -> Built:
    limit = load_limits(session).row_limit
    require_sample_fits(sample, limit)
    sql = dataset_sql(dataset)
    tables, aliases = dataset_tables(settings, store_for(settings), dataset)
    shape = shape_of(tables)
    refuse_lost_columns(session, settings, dataset, tables, sql, mapping_of(dataset), shape)
    prints = {table.name: table.fingerprint for table in tables}
    try:
        total = count_rows(tables, sql, aliases) if sample is not None else 0
    except SourceError as error:
        raise SourceError(without_context(str(error))) from error
    taken = sampling(sample, total)
    query = sampled(sql, *taken) if taken is not None else sql
    settings.work_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=settings.work_dir()) as scratch:
        target = Path(scratch) / DATASET_VERSION_FILE
        try:
            rows = copy_rows(tables, query, target, limit, aliases)
        except SourceError as error:
            raise SourceError(without_context(str(error))) from error
        if rows > limit:
            raise OverLimitError(count_rows(tables, sql, aliases), limit)
        if rows == 0:
            raise ConflictError("The query returns no rows, so there is no version to save.")
        applied = stepped(settings, dataset, target, limit)
        result = checked(
            session,
            settings,
            target,
            recognisers_of(dataset.recognisers),
            faked_kinds(dataset.steps),
            awaits_answers(dataset),
        )
    picked = {"rows": rows, "seed": taken[1], "total": total} if taken is not None else None
    return Built(result, prints, shape, sql, applied, picked)


def recorded_version(session: Session, dataset: Dataset, built: Built) -> DatasetVersion:
    result = built.taken
    artifact = registered(session, result)
    moment = now()
    found = latest_version(dataset)
    was_sampled = found is not None and found.sample is not None
    if found is None or found.hash != artifact.id:
        found = stored(dataset, result, moment)
        found.number = next_number(dataset)
        found.saved = True
        session.add(found)
    found.fingerprints = built.prints
    found.source_columns = built.shape
    found.checks = [finding.as_dict() for finding in result.findings]
    found.sql = built.sql
    found.steps = built.steps
    found.recognisers = dataset.recognisers
    found.sample = built.sample
    found.taken_at = moment
    found.taken_by = taker()
    session.flush()
    audit_sample(session, dataset, found)
    if was_sampled and found.sample is None:
        audit_full(session, dataset, found)
    return found


def version_if_mapped(
    session: Session, settings: Settings, dataset: Dataset | None, sample: Sample | None = None
) -> DatasetVersion | None:
    if dataset is None or not dataset.sql or not dataset.sources:
        return None
    return take_version(session, settings, dataset, sample)


def first_dataset_version(
    session: Session, settings: Settings, dataset: Dataset | None, sample: Sample | None = None
) -> None:
    if dataset is not None and latest_version(dataset) is None:
        version_if_mapped(session, settings, dataset, sample)


def plain_copy(settings: Settings, dataset_version: DatasetVersion, target: Path) -> None:
    with store_for(settings).open(dataset_version.artifact_id) as stream, target.open("wb") as sink:
        shutil.copyfileobj(stream, sink)


def feedback_tuples(extra: list[FeedbackRow]) -> list[FeedbackTuple]:
    return [(encode_turns(row.example.turns), row.example.input, row.example.expected, row.split) for row in extra]


def feedback_additions(session: Session, settings: Settings, model: Model, version: DatasetVersion) -> int:
    extra = training_rows(session, model)
    if not extra:
        return 0
    location = dataset_version_location(session, store_for(settings), version)
    return count_feedback_changes(location, feedback_tuples(extra))


@dataclass(frozen=True)
class Merged:
    taken: Taken
    added: int


def merged_copy(session: Session, settings: Settings, model: Model, version: DatasetVersion) -> Merged | None:
    extra = training_rows(session, model)
    if not extra:
        return None
    settings.work_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=settings.work_dir()) as scratch:
        target = Path(scratch) / DATASET_VERSION_FILE
        plain_copy(settings, version, target)
        merged = merge_rows(target, feedback_tuples(extra))
        if merged.changed == 0:
            return None
        result = checked(session, settings, target, recognisers_of(version.recognisers), faked_kinds(version.steps))
    return Merged(result, merged.added)


def with_feedback(session: Session, settings: Settings, model: Model, version: DatasetVersion) -> DatasetVersion:
    with session.no_autoflush:
        merged = merged_copy(session, settings, model, version)
    if merged is None:
        return version
    result = merged.taken
    artifact = registered(session, result)
    moment = now()
    found = next((copy for copy in version.copies if copy.hash == artifact.id), None)
    if found is None:
        found = stored(version.dataset, result, moment)
        found.base = version
        session.add(found)
    found.fingerprints = version.fingerprints
    found.source_columns = version.source_columns
    found.checks = [finding.as_dict() for finding in result.findings]
    found.sql = version.sql
    found.steps = version.steps
    found.recognisers = version.recognisers
    found.sample = version.sample
    found.feedback_rows = merged.added
    found.taken_at = moment
    found.taken_by = taker()
    session.flush()
    return found


def chosen_dataset_version(session: Session, model: Model, dataset_version_id: int | None) -> DatasetVersion:
    dataset = model.dataset
    if dataset_version_id is not None:
        found = session.get(DatasetVersion, dataset_version_id)
        if found is None or found.number is None or dataset is None or found.dataset_id != dataset.id:
            raise ConflictError(f"pick a version of the dataset {model.name} trains on")
        return found
    found = latest_dataset_version(model)
    if found is not None:
        return found
    if dataset is None:
        raise ConflictError("upload a data file or pick a dataset first")
    raise ConflictError(f"{dataset.name} has no saved version yet; update it on the Data page first")


def training_dataset_version(
    session: Session, settings: Settings, model: Model, dataset_version_id: int | None = None
) -> DatasetVersion:
    with session.no_autoflush:
        chosen = chosen_dataset_version(session, model, dataset_version_id)
    return with_feedback(session, settings, model, chosen)


def kept_rows(dataset_version: DatasetVersion) -> int | None:
    found = next((item for item in dataset_version.checks or [] if item.get("check") == "empty"), None)
    kept = found.get("count") if found is not None else None
    return kept if isinstance(kept, int) and kept > 0 else None


def too_few_rows(dataset_version: DatasetVersion) -> str | None:
    if dataset_version.counts:
        return None
    kept = kept_rows(dataset_version)
    have = plural(kept, "row") if kept is not None else f"fewer than {MIN_ROWS:,} rows"
    return (
        f"The data has {have} after removing empty and repeated inputs; "
        f"training and scoring need at least {MIN_ROWS:,}."
    )


def short_of_rows(dataset_version: DatasetVersion) -> str | None:
    if dataset_version.base is None and awaits_answers(dataset_version.dataset):
        return None
    return too_few_rows(dataset_version)


def require_splits(dataset_version: DatasetVersion) -> None:
    reason = too_few_rows(dataset_version)
    if reason is not None:
        raise ConflictError(reason)


def taken(dataset_version: DatasetVersion) -> tuple[datetime, int]:
    return (dataset_version.taken_at or dataset_version.created_at, dataset_version.id)


def version_number(dataset_version: DatasetVersion) -> int | None:
    if dataset_version.number is not None:
        return dataset_version.number
    return dataset_version.base.number if dataset_version.base is not None else None


def versions_of(dataset: Dataset) -> list[DatasetVersion]:
    numbered = [dataset_version for dataset_version in dataset.versions if dataset_version.number is not None]
    return sorted(numbered, key=lambda dataset_version: dataset_version.number or 0, reverse=True)


def current_prints(settings: Settings, dataset: Dataset) -> dict[str, str]:
    return {source.table_name: fingerprint(settings, source) for source in dataset.sources}


def changes_since(settings: Settings, dataset: Dataset, dataset_version: DatasetVersion | None) -> Changes | None:
    if dataset_version is None:
        return None
    if dataset_version.dataset_id != dataset.id:
        return Changes(data=False, query=False, dataset=True)
    changed = current_prints(settings, dataset) != (dataset_version.fingerprints or {})
    return Changes(data=changed, query=dataset.sql != dataset_version.sql or steps_changed(dataset, dataset_version))


def steps_changed(dataset: Dataset, dataset_version: DatasetVersion) -> bool:
    recorded = [config_of(item) for item in dataset_version.steps or []]
    return recorded != (dataset.steps or []) or (dataset_version.recognisers or []) != (dataset.recognisers or [])


def latest_ids(session: Session) -> set[int]:
    newest = (
        select(DatasetVersion.dataset_id, func.max(DatasetVersion.number).label("number"))
        .where(DatasetVersion.dataset_id.is_not(None), DatasetVersion.number.is_not(None))
        .group_by(DatasetVersion.dataset_id)
        .subquery()
    )
    found = select(DatasetVersion.id).join(
        newest, (DatasetVersion.dataset_id == newest.c.dataset_id) & (DatasetVersion.number == newest.c.number)
    )
    return set(session.scalars(found))


def doomed_dataset_versions(session: Session) -> list[DatasetVersion]:
    keep = load_limits(session).keep_versions
    used = set(session.scalars(select(Version.dataset_version_id)))
    candidates = list(session.scalars(select(DatasetVersion)))
    used |= {
        dataset_version.base_id
        for dataset_version in candidates
        if dataset_version.id in used and dataset_version.base_id is not None
    }
    newest = latest_ids(session)
    doomed: list[DatasetVersion] = []
    saved: dict[int, list[DatasetVersion]] = defaultdict(list)
    for dataset_version in candidates:
        if dataset_version.id in used:
            continue
        if (dataset_version.saved or dataset_version.number is not None) and dataset_version.dataset_id is not None:
            saved[dataset_version.dataset_id].append(dataset_version)
        else:
            doomed.append(dataset_version)
    for group in saved.values():
        older = sorted(group, key=taken, reverse=True)[keep:]
        doomed += [dataset_version for dataset_version in older if dataset_version.id not in newest]
    return doomed


def cleanup(session: Session, settings: Settings) -> int:
    doomed = doomed_dataset_versions(session)
    artifacts = {dataset_version.artifact_id for dataset_version in doomed}
    for dataset_version in doomed:
        session.delete(dataset_version)
    session.flush()
    drop_unreferenced(session, store_for(settings), artifacts)
    return len(doomed)
