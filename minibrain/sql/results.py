import hashlib
import json
import math
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from datetime import time as clock
from decimal import Decimal
from typing import Any, Protocol

from minibrain.sql.statements import StatementRefused, checked, query_of

ROW_LIMIT = 1000
QUERY_SECONDS = 10
DECIMALS = 6
ERROR_CHARACTERS = 400


class QueryFailed(Exception):
    pass


class Database(Protocol):
    @property
    def dialect(self) -> str: ...

    def fetch(self, sql: str, limit: int, seconds: float) -> tuple[int, list[tuple[Any, ...]]]: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class Outcome:
    rows: int = 0
    columns: int = 0
    truncated: bool = False
    unordered: str = ""
    ordered: str = ""
    error: str | None = None
    seconds: float = 0.0

    @property
    def ran(self) -> bool:
        return self.error is None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Outcome":
        return Outcome(
            rows=int(data.get("rows") or 0),
            columns=int(data.get("columns") or 0),
            truncated=bool(data.get("truncated")),
            unordered=str(data.get("unordered") or ""),
            ordered=str(data.get("ordered") or ""),
            error=str(data["error"]) if data.get("error") else None,
            seconds=float(data.get("seconds") or 0.0),
        )


def number_text(value: float) -> str:
    if not math.isfinite(value):
        return str(value)
    rounded = round(value, DECIMALS)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.{DECIMALS}f}".rstrip("0")


def canonical(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int | float | Decimal):
        return number_text(float(value))
    if isinstance(value, datetime | date | clock):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value.total_seconds())
    if isinstance(value, bytes | bytearray | memoryview):
        return bytes(value).hex()
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, default=str)


def digest(rows: Sequence[Sequence[str]]) -> str:
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()


def outcome_of(columns: int, rows: Sequence[Sequence[Any]], limit: int, seconds: float) -> Outcome:
    kept = rows[:limit]
    cells = [[canonical(value) for value in row] for row in kept]
    signatures = [digest([sorted(row[index] for row in cells)]) for index in range(columns)]
    order = sorted(range(columns), key=lambda index: (signatures[index], index))
    arranged = [[row[index] for index in order] for row in cells]
    return Outcome(
        rows=len(kept),
        columns=columns,
        truncated=len(rows) > limit,
        unordered=digest(sorted(arranged)),
        ordered=digest(arranged),
        seconds=round(seconds, 4),
    )


def clipped(message: str) -> str:
    text = " ".join(message.split()) or "the query failed"
    return text if len(text) <= ERROR_CHARACTERS else f"{text[: ERROR_CHARACTERS - 1]}…"


def run_query(database: Database, sql: str, limit: int = ROW_LIMIT, seconds: float = QUERY_SECONDS) -> Outcome:
    try:
        cleaned = checked(query_of(sql))
    except StatementRefused as error:
        return Outcome(error=f"Not run: {error}.")
    started = time.monotonic()
    try:
        columns, rows = database.fetch(cleaned, limit, seconds)
    except QueryFailed as error:
        return Outcome(error=clipped(str(error)), seconds=round(time.monotonic() - started, 4))
    return outcome_of(columns, rows, limit, time.monotonic() - started)


@dataclass(frozen=True)
class Comparison:
    matched: bool
    note: str | None = None


def compare(expected: Outcome, answer: Outcome, ordered: bool) -> Comparison:
    if not expected.ran:
        return Comparison(False, "The expected query failed, so this row cannot be matched.")
    if not answer.ran:
        return Comparison(False)
    if expected.columns != answer.columns:
        return Comparison(False, f"{answer.columns} columns, and the expected query returns {expected.columns}.")
    if expected.truncated or answer.truncated:
        if not (expected.truncated and answer.truncated):
            return Comparison(False)
        if not ordered:
            return Comparison(
                False,
                f"Both return more than {ROW_LIMIT:,} rows, which are compared only when the expected query has "
                "ORDER BY.",
            )
    same = expected.ordered == answer.ordered if ordered else expected.unordered == answer.unordered
    return Comparison(same)
