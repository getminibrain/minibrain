import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal, cast

from pydantic import BaseModel, Field

from minibrain.api.schemas import EngineFailureInfo, EngineFailureReason, EngineLogLine
from minibrain.jobs.output import LEVELS, OutputParser, utc_now
from minibrain.models.deployments import Owner, served_base, serving_pool
from minibrain.registry.compute import replica_host
from minibrain.registry.engine_failures import Failures, advice_of, label_of, last_failure, restartable
from minibrain.registry.models import EngineReplica
from minibrain.serve.engine_output import CRASHED, REASONS, unstamped

LogLevel = Literal["debug", "info", "warning", "error"]
RUNNING = "running"


class EngineLog(BaseModel):
    engine_id: str
    base_model: str
    pool: str
    host: str
    state: str
    complete: bool = Field(
        description="False when only the last lines reached the coordinator; the rest stays on its machine."
    )
    lines: list[EngineLogLine]
    failure: EngineFailureInfo | None = None


def reason_value(replica: EngineReplica) -> EngineFailureReason:
    reason = replica.reason if replica.reason in REASONS else CRASHED
    return cast(EngineFailureReason, reason)


def failure_text(replica: EngineReplica) -> str:
    return replica.error or f"The engine for {replica.base_model} on {replica_host(replica)} failed."


def failure_info(replica: EngineReplica) -> EngineFailureInfo:
    return EngineFailureInfo(
        engine_id=replica.id,
        reason=reason_value(replica),
        label=label_of(replica.reason),
        text=failure_text(replica),
        advice=advice_of(replica.reason),
        exit_code=replica.exit_code,
        base_model=replica.base_model,
        pool=replica.pool,
        host=replica_host(replica),
        failed_at=replica.failed_at or replica.seen_at,
        tail=tail_lines(replica, explained=False),
        restartable=restartable(replica),
    )


def failure_of(replica: EngineReplica) -> EngineFailureInfo | None:
    return failure_info(replica) if replica.failed_at is not None else None


DeploymentFailure = Callable[[Owner, str | None], EngineFailureInfo | None]


def deployment_failures(failures: Failures) -> DeploymentFailure:
    def failure(row: Owner, health: str | None) -> EngineFailureInfo | None:
        found = row.deployment
        if found is None or health == RUNNING:
            return None
        replica = last_failure(failures, served_base(row), serving_pool(found), found.created_at)
        return failure_info(replica) if replica is not None else None

    return failure


def no_failures(_row: Owner, _health: str | None) -> EngineFailureInfo | None:
    return None


def json_entry(line: str) -> dict[str, Any] | None:
    if not line.startswith("{"):
        return None
    try:
        value = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict) or value.get("level") not in LEVELS or not isinstance(value.get("message"), str):
        return None
    return value


def line_of(record: dict[str, Any]) -> EngineLogLine:
    message = str(record["message"])
    level = str(record["level"])
    detail = (record.get("data") or {}).get("traceback")
    entry = json_entry(message)
    if entry is not None:
        message, level = str(entry["message"]), str(entry["level"])
        detail = entry.get("exception") or detail
    at = datetime.fromisoformat(str(record["at"]))
    return EngineLogLine(
        at=at if at.tzinfo else at.replace(tzinfo=UTC),
        level=cast(LogLevel, level),
        message=message,
        detail=str(detail) if detail else None,
    )


def log_lines(text: str) -> list[EngineLogLine]:
    moment = {"at": utc_now()}
    parser = OutputParser(lambda: moment["at"])
    records: list[dict[str, Any]] = []
    for raw in text.splitlines():
        at, line = unstamped(raw)
        if at is not None:
            moment["at"] = at
        records += parser.feed(line)
    records += parser.flush(final=True)
    return [line_of(record) for record in records]


def tail_lines(replica: EngineReplica, explained: bool = True) -> list[EngineLogLine]:
    lines = [line.model_copy(update={"at": None}) for line in log_lines("\n".join(replica.tail or []))]
    if lines or not explained or replica.failed_at is None:
        return lines
    return [EngineLogLine(at=replica.failed_at, level="error", message=failure_text(replica))]
