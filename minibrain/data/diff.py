from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

import duckdb

from minibrain.encryption.duck import register

ChangeKind = Literal["added", "removed", "relabelled"]

CHANGE_KINDS: tuple[ChangeKind, ...] = get_args(ChangeKind)


@dataclass(frozen=True)
class LabelShift:
    label: str
    before: int
    after: int


@dataclass(frozen=True)
class Diff:
    rows_before: int
    rows_after: int
    added: int
    removed: int
    relabelled: int
    unchanged: int
    labels: list[LabelShift]


@dataclass(frozen=True)
class ChangedRow:
    change: ChangeKind
    input: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class ChangedRows:
    rows: list[ChangedRow]
    total: int
    counts: dict[ChangeKind, int]


KEYED = (
    "SELECT trim(CAST(input AS VARCHAR)) AS key, trim(CAST(input AS VARCHAR)) AS input, "
    "min(trim(CAST(expected AS VARCHAR))) AS label FROM read_parquet($path) "
    "WHERE coalesce(trim(CAST(input AS VARCHAR)), '') <> '' AND coalesce(trim(CAST(expected AS VARCHAR)), '') <> '' "
    "GROUP BY ALL"
)

MATCHING = (
    "CREATE TEMP TABLE matching AS WITH changes AS ("
    "SELECT 'added' AS change, 1 AS rank, new.input, NULL AS before, new.label AS after "
    "FROM new ANTI JOIN old USING (key) "
    "UNION ALL SELECT 'removed', 2, old.input, old.label, NULL FROM old ANTI JOIN new USING (key) "
    "UNION ALL SELECT 'relabelled', 3, new.input, old.label, new.label FROM old JOIN new USING (key) "
    "WHERE old.label <> new.label) "
    "SELECT * FROM changes WHERE $search = '' OR contains(lower(input), $search) "
    "OR contains(lower(coalesce(before, '')), $search) OR contains(lower(coalesce(after, '')), $search)"
)


@contextmanager
def keyed(before: Path | str, after: Path | str) -> Iterator[duckdb.DuckDBPyConnection]:
    with duckdb.connect() as connection:
        register(connection)
        connection.execute("CREATE TEMP TABLE old AS " + KEYED, {"path": str(before)})
        connection.execute("CREATE TEMP TABLE new AS " + KEYED, {"path": str(after)})
        yield connection


def compare(before: Path | str, after: Path | str) -> Diff:
    with keyed(before, after) as connection:
        totals = connection.execute(
            "SELECT (SELECT count(*) FROM read_parquet(?)), (SELECT count(*) FROM read_parquet(?)), "
            "count(*) FILTER (WHERE old.key IS NULL), count(*) FILTER (WHERE new.key IS NULL), "
            "count(*) FILTER (WHERE old.label <> new.label), count(*) FILTER (WHERE old.label = new.label) "
            "FROM old FULL JOIN new USING (key)",
            [str(before), str(after)],
        ).fetchone()
        labels = connection.execute(
            "WITH a AS (SELECT label, count(*) AS n FROM old GROUP BY label), "
            "b AS (SELECT label, count(*) AS n FROM new GROUP BY label) "
            "SELECT label, coalesce(a.n, 0), coalesce(b.n, 0) FROM a FULL JOIN b USING (label) "
            "ORDER BY greatest(coalesce(a.n, 0), coalesce(b.n, 0)) DESC, label"
        ).fetchall()
    rows_before, rows_after, added_count, removed_count, relabelled_count, unchanged = totals or (0,) * 6
    return Diff(
        rows_before=int(rows_before),
        rows_after=int(rows_after),
        added=int(added_count),
        removed=int(removed_count),
        relabelled=int(relabelled_count),
        unchanged=int(unchanged),
        labels=[LabelShift(label=str(label), before=int(old), after=int(new)) for label, old, new in labels],
    )


def changed_rows(
    before: Path | str,
    after: Path | str,
    kinds: Sequence[ChangeKind] = CHANGE_KINDS,
    search: str = "",
    offset: int = 0,
    limit: int = 50,
) -> ChangedRows:
    needle = search.strip().lower()
    with keyed(before, after) as connection:
        connection.execute(MATCHING, {"search": needle})
        counted = connection.execute("SELECT change, count(*) FROM matching GROUP BY change").fetchall()
        found = connection.execute(
            "SELECT change, input, before, after FROM matching WHERE list_contains($kinds, change) "
            "ORDER BY rank, input LIMIT $limit OFFSET $offset",
            {"kinds": list(kinds), "limit": limit, "offset": offset},
        ).fetchall()
    counts: dict[ChangeKind, int] = dict.fromkeys(CHANGE_KINDS, 0)
    for kind, size in counted:
        counts[kind] = int(size)
    return ChangedRows(
        rows=[ChangedRow(change=kind, input=str(text), before=old, after=new) for kind, text, old, new in found],
        total=sum(counts[kind] for kind in kinds),
        counts=counts,
    )
