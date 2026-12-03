from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.checks import EXAMPLES, TABLE_ROWS, Finding, clip
from minibrain.data.splits import read_split
from minibrain.jobs.queue import enqueue
from minibrain.registry.files import dataset_version_location
from minibrain.registry.models import ACTIVE_JOB_STATUSES, DatasetVersion, Job, JobKind, JobStatus, Model, Version
from minibrain.sql.results import ROW_LIMIT, Outcome
from minibrain.sql.runs import finished_sql_jobs, merged_runs
from minibrain.sql.statements import query_key, query_of
from minibrain.tasks.examples import Example
from minibrain.tasks.graders import EXECUTION
from minibrain.tasks.rescore import RESCORE
from minibrain.tasks.service import split_examples
from minibrain.wording import agree

CHECK = "queries_run"
CHECKED = "checked_dataset_version"
EVAL_JOB = "eval_job"
SPLITS = ("golden", "eval", "shots", "train")
CHECKED_QUERIES = 2000


def execution_config(version: Version) -> dict[str, Any] | None:
    return next((dict(config) for config in version.graders if config.get("name") == EXECUTION), None)


def database_name(database: Mapping[str, Any] | None) -> str:
    return str((database or {}).get("name") or "the database")


def checked_examples(session: Session, store: ArtifactStore, dataset_version: DatasetVersion) -> list[Example]:
    location = dataset_version_location(session, store, dataset_version)
    found: dict[str, Example] = {}
    for name in SPLITS:
        for example in read_split(location, name):
            found.setdefault(query_key(example.expected), example)
            if len(found) >= CHECKED_QUERIES:
                return list(found.values())
    return list(found.values())


def checking(session: Session, model_id: int | None, dataset_version_id: int | None) -> bool:
    if model_id is None or dataset_version_id is None:
        return True
    kept = (*ACTIVE_JOB_STATUSES, JobStatus.SUCCEEDED)
    jobs = session.scalars(select(Job).where(Job.kind == JobKind.SQL, Job.model_id == model_id, Job.status.in_(kept)))
    return any(job.params.get(CHECKED) == dataset_version_id for job in jobs)


def queued_queries(examples: Mapping[str, Sequence[Example]], answers: Mapping[str, Sequence[str]]) -> dict[str, str]:
    queries: dict[str, str] = {}
    for name, rows in examples.items():
        for example, answer in zip(rows, answers.get(name, []), strict=False):
            queries[query_key(example.expected)] = query_of(example.expected)
            queries[query_key(answer)] = query_of(answer)
    return queries


def queue_sql(
    session: Session,
    store: ArtifactStore,
    version: Version,
    answers: Mapping[str, Sequence[str]],
    eval_job: int,
    rescored: bool,
) -> Job | None:
    config = execution_config(version)
    examples = split_examples(session, store, version)
    if config is None or not examples:
        return None
    queries = queued_queries(examples, answers)
    params: dict[str, Any] = {
        "slug": version.model.slug,
        "number": version.number,
        "database": dict(config.get("database") or {}),
        EVAL_JOB: eval_job,
    }
    dataset_version = version.dataset_version
    if (
        dataset_version is not None
        and dataset_version.counts
        and not checking(session, version.model_id, dataset_version.id)
    ):
        for example in checked_examples(session, store, dataset_version):
            queries.setdefault(query_key(example.expected), query_of(example.expected))
        params[CHECKED] = dataset_version.id
    connection = params["database"].get("connection")
    if isinstance(connection, int):
        params["connection_id"] = connection
    params["queries"] = [{"key": key, "sql": sql} for key, sql in queries.items()]
    if rescored:
        params[RESCORE] = True
    return enqueue(session, JobKind.SQL, params, version.model_id, version.id, f"sql:{version.id}:{eval_job}")


def eval_job_of(session: Session, job: Job) -> Job | None:
    found = job.params.get(EVAL_JOB)
    return session.get(Job, found) if isinstance(found, int) else None


def queries_text(count: int) -> str:
    return f"{count:,} expected {'query' if count == 1 else 'queries'}"


def problem_of(outcome: Outcome) -> str | None:
    if not outcome.ran:
        return outcome.error
    if outcome.rows == 0:
        return "Returns no rows."
    if outcome.truncated:
        return f"Returns more than {ROW_LIMIT:,} rows; only ordered results this large can be compared."
    return None


def queries_run(session: Session, store: ArtifactStore, model: Model, dataset_version: DatasetVersion) -> Finding:
    title = "Expected queries run and return rows"
    name = database_name(model.database)
    jobs = [
        job for job in finished_sql_jobs(session, model_id=model.id) if job.params.get(CHECKED) == dataset_version.id
    ]
    if not jobs:
        return Finding(
            CHECK,
            "skipped",
            title,
            f"Not checked yet: the expected queries run on {name} when a version is scored on this data.",
        )
    runs = merged_runs(jobs[-1:])
    examples = [
        example for example in checked_examples(session, store, dataset_version) if query_key(example.expected) in runs
    ]
    broken = [
        (example, problem)
        for example in examples
        if (problem := problem_of(Outcome.from_dict(runs[query_key(example.expected)]))) is not None
    ]
    if not broken:
        return Finding(
            CHECK, "ok", title, f"Each of the {queries_text(len(examples))} checked runs on {name} and returns rows."
        )
    count = len(broken)
    return Finding(
        CHECK,
        "warning",
        "Expected queries that fail or return nothing",
        f"{queries_text(count)} of {len(examples):,} checked on {name} {agree(count, 'fails', 'fail')} "
        "to run, returns no rows or returns too many to compare. Rows with them teach the model wrong SQL and score "
        "every version 0; fix the queries, or drop the rows.",
        count=count,
        examples=tuple(f"{clip(example.input, 60)} → {clip(problem, 80)}" for example, problem in broken[:EXAMPLES]),
        rows=count,
        columns=("Question", "Expected SQL", "Problem"),
        table=tuple(
            (clip(example.input), clip(example.expected), clip(problem, 200))
            for example, problem in broken[:TABLE_ROWS]
        ),
    )
