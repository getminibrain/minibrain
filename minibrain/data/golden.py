import tempfile
from pathlib import Path

import duckdb
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.feedback import example_of, saved_examples
from minibrain.data.golden_rows import normalized, scoring_splits
from minibrain.data.sources import write_parquet
from minibrain.data.splits import DatasetVersionError
from minibrain.registry.files import ArtifactKind, dataset_version_location, ref, store_file
from minibrain.registry.models import GoldenSet, Model, Version, now
from minibrain.settings import Settings
from minibrain.tasks.examples import Example, encode_turns

GOLDEN_FILE = "golden_set.parquet"


def current_examples(session: Session, model: Model) -> list[Example]:
    found: dict[str, Example] = {}
    for item in reversed(saved_examples(session, model)):
        example = example_of(item)
        if example is not None:
            found[normalized(example.input)] = example
    return sorted(found.values(), key=lambda example: (example.input, example.expected))


def write_golden(examples: list[Example], target: Path) -> None:
    rows = [(encode_turns(example.turns), example.input, example.expected) for example in examples]
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE golden (messages VARCHAR, input VARCHAR, expected VARCHAR)")
        connection.executemany("INSERT INTO golden VALUES (?, ?, ?)", rows)
        write_parquet(connection, "SELECT * FROM golden ORDER BY input, expected", target)


def latest_golden_set(session: Session, model: Model) -> GoldenSet | None:
    query = select(GoldenSet).where(GoldenSet.model_id == model.id).order_by(GoldenSet.number.desc()).limit(1)
    return session.scalar(query)


def snapshot(session: Session, settings: Settings, store: ArtifactStore, model: Model) -> GoldenSet | None:
    examples = current_examples(session, model)
    if not examples:
        return None
    settings.work_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=settings.work_dir()) as scratch:
        target = Path(scratch) / GOLDEN_FILE
        write_golden(examples, target)
        artifact = store_file(session, store, target, ArtifactKind.GOLDEN_SET)
    latest = latest_golden_set(session, model)
    if latest is not None and latest.artifact_id == artifact.id:
        return latest
    highest = session.scalar(select(func.max(GoldenSet.number)).where(GoldenSet.model_id == model.id)) or 0
    found = GoldenSet(model_id=model.id, number=highest + 1, artifact_id=artifact.id, rows=len(examples))
    found.created_at = now()
    session.add(found)
    session.flush()
    return found


def golden_location(session: Session, store: ArtifactStore, golden_set: GoldenSet) -> str:
    found = ref(session, golden_set.artifact_id)
    if found is None:
        raise DatasetVersionError(f"golden set v{golden_set.number} has no file")
    return store.url(found["id"], found["name"])


def data_location(session: Session, store: ArtifactStore, version: Version) -> str | None:
    found = version.dataset_version
    return dataset_version_location(session, store, found) if found is not None and found.counts else None


def golden_splits(
    session: Session, store: ArtifactStore, version: Version, golden: GoldenSet | None
) -> dict[str, list[Example]]:
    data = data_location(session, store, version)
    chosen = golden_location(session, store, golden) if golden is not None else None
    if data is None and chosen is None:
        return {}
    return scoring_splits(data, chosen)


def version_splits(session: Session, store: ArtifactStore, version: Version) -> dict[str, list[Example]]:
    return golden_splits(session, store, version, version.golden_set)


def scorable_rows(version: Version) -> bool:
    data = version.dataset_version
    return (data is not None and bool(data.counts)) or version.golden_set is not None
