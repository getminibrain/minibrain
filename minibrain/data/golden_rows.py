from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

import duckdb

from minibrain.data.splits import DatasetVersionError, example_of, read_split
from minibrain.encryption.duck import register
from minibrain.tasks.examples import Example

SCORED_SPLITS = ("golden", "eval")


def normalized(text: str) -> str:
    return " ".join(text.split()).lower()


def golden_inputs(examples: Iterable[Example]) -> frozenset[str]:
    return frozenset(normalized(example.input) for example in examples)


@lru_cache(maxsize=16)
def read_golden(path: str) -> tuple[Example, ...]:
    with duckdb.connect() as connection:
        register(connection)
        found = connection.execute(
            "SELECT CAST(messages AS VARCHAR), CAST(input AS VARCHAR), CAST(expected AS VARCHAR) "
            "FROM read_parquet(?) ORDER BY input, expected",
            [path],
        ).fetchall()
    examples = (example_of(messages, text, expected) for messages, text, expected in found)
    return tuple(example for example in examples if example is not None)


def data_split(data: str | None, name: str) -> list[Example]:
    if data is None:
        return []
    try:
        return read_split(data, name)
    except DatasetVersionError:
        return []


def scoring_splits(data: str | Path | None, golden: str | Path | None) -> dict[str, list[Example]]:
    chosen = list(read_golden(str(golden))) if golden is not None else []
    inputs = golden_inputs(chosen)
    location = str(data) if data is not None else None
    found = {
        name: [example for example in data_split(location, name) if normalized(example.input) not in inputs]
        for name in SCORED_SPLITS
    }
    found["eval"] = found["eval"] + chosen
    return found
