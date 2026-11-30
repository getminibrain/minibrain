from typing import Any

from minibrain.connections.s3 import env_connection
from minibrain.connections.store import Resolved
from minibrain.ml.context import FinalError, JobSpec, emit, run_child, write_result
from minibrain.sql.databases import DatabaseProblem, DatabaseRef, OpenDatabase, open_database
from minibrain.sql.results import run_query

REPORT_EVERY = 25


def connection_of(ref: DatabaseRef) -> Resolved | None:
    if ref.connection is None:
        return None
    found = env_connection()
    if found is None:
        raise FinalError("the database connection was not handed to this job")
    config, secret = found
    return Resolved(id=ref.connection, name=config.database or "the database", config=config, secret=secret)


def database_of(raw: dict[str, Any]) -> OpenDatabase:
    ref = DatabaseRef.from_dict(raw.get("database"))
    if ref is None:
        raise FinalError("this job names no database to run the queries on")
    try:
        return open_database(ref, connection_of(ref))
    except DatabaseProblem as error:
        raise FinalError(str(error)) from error


def run_all(database: OpenDatabase, queries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    runs: dict[str, dict[str, Any]] = {}
    total = len(queries)
    for index, item in enumerate(queries, start=1):
        runs[str(item["key"])] = run_query(database, str(item["sql"])).as_dict()
        if index % REPORT_EVERY == 0 or index == total:
            failed = sum(1 for run in runs.values() if run.get("error"))
            emit("sql.progress", f"Ran {index} of {total} queries", progress=index / total, failed=failed)
    return runs


def main(spec: JobSpec) -> None:
    queries = list(spec.raw.get("queries") or [])
    database = database_of(spec.raw)
    emit("sql.start", f"Running {len(queries)} queries on a {database.dialect} database, read-only")
    try:
        try:
            database.tables()
        except DatabaseProblem as error:
            raise RuntimeError(str(error)) from error
        runs = run_all(database, queries)
    finally:
        database.close()
    write_result(spec, {"runs": runs})
    failed = sum(1 for run in runs.values() if run.get("error"))
    emit("sql.done", f"Ran {len(runs)} queries; {failed} failed", progress=1.0)


if __name__ == "__main__":
    run_child(main)
