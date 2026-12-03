import io
import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from minibrain.artifacts import ArtifactStore
from minibrain.data.dataset_folders import children_of, create_folder, datasets_in, free_dataset_name
from minibrain.data.dataset_versions import cleanup, take_version
from minibrain.data.limits import load_limits
from minibrain.data.mapping import read_map
from minibrain.data.names import free_name
from minibrain.data.removal import index_readers, remove_dataset, remove_source
from minibrain.data.shared import Added, NameTaken, Outcome, add_dataset, add_source, proposed_map, table_of
from minibrain.data.transcoded import drop_fallbacks
from minibrain.registry import settings_store
from minibrain.registry.models import SYSTEM_ACTOR, AuditEvent, Dataset, DatasetFolder, Model, Source, now
from minibrain.registry.service import NotFoundError, latest_version
from minibrain.settings import Settings, demo_file, demo_folder_path

log = logging.getLogger("minibrain.data")

DEMO_TAG = "minibrain:demo"
DEMO_FOLDER = "Demo"
DEMO_DATA_ENV = "MINIBRAIN_DEMO_DATA"
OFF_VALUES = frozenset({"0", "false", "no", "off"})
SEEDING_KEY = "demo_data.seeding"
FOLDER_KEY = "demo_data.folder"
SEEDED = "seeded"
SEEDING_OFF = "off"
NOT_FRESH = "existing data"
SEEDING_FAILED = "failed"


@dataclass(frozen=True)
class DemoData:
    file: str
    name: str
    format: str
    rows: int
    labels: int
    description: str
    credit: str
    large: bool = False
    task: str = "Classify"
    documents: bool = False

    @property
    def path(self) -> Path:
        if self.documents:
            return demo_folder_path(Path(self.file).stem)
        return demo_file(f"{LARGE_FOLDER}/{self.file}" if self.large else self.file)

    def present(self) -> bool:
        return self.path.is_dir() if self.documents else self.path.is_file()


LARGE_FOLDER = "large"
BUILD_LARGE = "uv run python demo_data/build.py --large"
DOCUMENT_SUFFIX = ".md"
HEADING = "# "
TEXT_COLUMN = "text"
TITLE_COLUMN = "title"
KEY_COLUMN = "file"

DEMO_DATA = (
    DemoData(
        file="demo_travel_intents.jsonl",
        name="Demo travel intents",
        format="JSON Lines",
        rows=750,
        labels=5,
        description="Sort travel support messages into intents such as lost luggage or refunds. The quick demo.",
        credit="Filtered from CLINC150 (Larson et al., EMNLP 2019), CC BY 3.0.",
    ),
    DemoData(
        file="demo_banking77.csv",
        name="Demo Banking77",
        format="CSV",
        rows=13_083,
        labels=77,
        description="Banking customer questions in 77 intents. Where training pays: many similar labels.",
        credit="Casanueva et al., PolyAI 2020, CC BY 4.0.",
    ),
    DemoData(
        file="demo_clinc150.parquet",
        name="Demo CLINC150",
        format="Parquet",
        rows=23_850,
        labels=151,
        description="150 intents plus out of scope. The hard one.",
        credit="Larson et al., EMNLP 2019, CC BY 3.0.",
    ),
    DemoData(
        file="demo_invoice_fields.jsonl",
        name="Demo invoice fields",
        format="JSON Lines",
        rows=300,
        labels=0,
        description="Pull the vendor, number, total, currency, due date and PO out of invoice emails and notes.",
        credit="Invented for minibrain: every company, invoice and amount is fictional.",
        task="Extract",
    ),
    DemoData(
        file="demo_reply_drafts.jsonl",
        name="Demo reply drafts",
        format="JSON Lines",
        rows=240,
        labels=0,
        description="Turn support agents' rough drafts into replies in a bookshop's house style.",
        credit="Invented for minibrain: the shop, every customer and every order are fictional.",
        task="Rewrite",
    ),
    DemoData(
        file="demo_shop_questions.jsonl",
        name="Demo shop questions",
        format="JSON Lines",
        rows=233,
        labels=0,
        description="Questions about an invented garden shop and the SQL that answers them, on the Demo shop database.",
        credit="Invented for minibrain: the shop, every customer and every order are fictional.",
        task="Text-to-SQL",
    ),
    DemoData(
        file="demo_hr_policies.jsonl",
        name="Demo HR policies",
        format="Markdown",
        rows=5,
        labels=0,
        description="Five short HR policies of an invented bicycle maker, one document each, for an Answer model's "
        "index: annual leave, sickness, hybrid working, expenses and parental leave.",
        credit="Invented for minibrain: the company and every policy in it are fictional.",
        task="Answer",
        documents=True,
    ),
    DemoData(
        file="demo_dbpedia14.parquet",
        name="Demo DBpedia-14",
        format="Parquet",
        rows=630_000,
        labels=14,
        description="Wikipedia abstracts in 14 topics. A realistic large run.",
        credit="Zhang et al., NeurIPS 2015, from DBpedia, CC BY-SA 3.0.",
        large=True,
    ),
    DemoData(
        file="demo_amazon_polarity.parquet",
        name="Demo Amazon reviews",
        format="Parquet",
        rows=4_000_000,
        labels=2,
        description="Product reviews, positive or negative. A stress test.",
        credit="Zhang et al., NeurIPS 2015, from McAuley and Leskovec 2013, Apache 2.0.",
        large=True,
    ),
)


def available_demos() -> list[DemoData]:
    return [demo for demo in DEMO_DATA if not demo.large or demo.present()]


def find_demo(file: str) -> DemoData:
    for demo in DEMO_DATA:
        if demo.file == file:
            return demo
    raise NotFoundError(f"no demo data called {file}")


def demo_path(demo: DemoData) -> Path:
    if not demo.present():
        raise NotFoundError(f"{demo.name} is not built on this install: run {BUILD_LARGE} first")
    return demo.path


def title_of(text: str, fallback: str) -> str:
    heading = next((line for line in text.splitlines() if line.startswith(HEADING)), None)
    return heading.removeprefix(HEADING).strip() if heading else fallback


def document_rows(folder: Path) -> bytes:
    rows = []
    for path in sorted(folder.glob(f"*{DOCUMENT_SUFFIX}")):
        text = path.read_text(encoding="utf-8").strip()
        row = {KEY_COLUMN: path.name, TITLE_COLUMN: title_of(text, path.stem), TEXT_COLUMN: text}
        rows.append(json.dumps(row, ensure_ascii=False))
    return ("\n".join(rows) + "\n").encode()


def demo_stream(demo: DemoData) -> BinaryIO:
    path = demo_path(demo)
    return io.BytesIO(document_rows(path)) if demo.documents else path.open("rb")


def is_demo(item: Source | Dataset) -> bool:
    return DEMO_TAG in (item.tags or [])


def demo_documents(session: Session) -> tuple[DemoData, Source] | None:
    for demo in DEMO_DATA:
        if not demo.documents:
            continue
        found = session.scalars(select(Source).where(Source.filename == demo.file).order_by(Source.id))
        source = next((item for item in found if is_demo(item)), None)
        if source is not None:
            return demo, source
    return None


def document_columns() -> dict[str, str | None]:
    return {"text": TEXT_COLUMN, "title": TITLE_COLUMN, "key": KEY_COLUMN, "access": None}


def seeding_on() -> bool:
    return os.environ.get(DEMO_DATA_ENV, "").strip().lower() not in OFF_VALUES


def demo_folder_id(session: Session) -> int | None:
    found = settings_store.read(session, FOLDER_KEY)
    return found if isinstance(found, int) and session.get(DatasetFolder, found) is not None else None


def demo_folder(session: Session) -> DatasetFolder:
    found = demo_folder_id(session)
    if found is not None:
        return session.get_one(DatasetFolder, found)
    name = free_name(DEMO_FOLDER, [folder.name for folder in children_of(session, None)])
    folder = create_folder(session, name, None)
    settings_store.write(session, FOLDER_KEY, folder.id)
    return folder


def add_demo(session: Session, store: ArtifactStore, file: str, name_taken: NameTaken = NameTaken.KEEP_BOTH) -> Added:
    demo = find_demo(file)
    with demo_stream(demo) as stream:
        added = add_source(session, store, demo.file, stream, name_taken)
    if added.outcome == Outcome.CREATED:
        added.source.description = f"Demo data: {demo.description} {demo.credit}"
        added.source.tags = [DEMO_TAG]
    return added


def demo_dataset(session: Session, settings: Settings, store: ArtifactStore, file: str) -> Dataset:
    demo = find_demo(file)
    source = add_demo(session, store, file).source
    mapping = proposed_map([table_of(settings, store, source)])
    found = session.scalars(select(Dataset).where(Dataset.source_id == source.id))
    dataset = next((item for item in found if mapping is not None and read_map(item.template) == mapping), None)
    if dataset is None:
        folder = demo_folder(session)
        name = free_dataset_name(session, demo.name, folder.id)
        dataset = add_dataset(session, settings, store, name, source, folder)
        dataset.description = demo.description
        dataset.tags = [DEMO_TAG]
    if latest_version(dataset) is None:
        take_version(session, settings, dataset)
    return dataset


def seeded_demos(row_limit: int) -> list[DemoData]:
    return [demo for demo in DEMO_DATA if not demo.large and demo.rows <= row_limit]


def fresh_install(session: Session) -> bool:
    return all(session.scalar(select(table.id).limit(1)) is None for table in (Source, Dataset, Model))


@dataclass(frozen=True)
class Seeded:
    datasets: list[Dataset]
    documents: list[Source]


def seed_demo_data(session: Session, settings: Settings, store: ArtifactStore) -> Seeded:
    demos = seeded_demos(load_limits(session).row_limit)
    datasets = [demo_dataset(session, settings, store, demo.file) for demo in demos if not demo.documents]
    documents = [add_demo(session, store, demo.file).source for demo in demos if demo.documents]
    session.add(
        AuditEvent(
            actor=SYSTEM_ACTOR,
            action="demo_data.seed",
            target="demo_data",
            detail={"datasets": [dataset.name for dataset in datasets], "documents": [item.name for item in documents]},
        )
    )
    return Seeded(datasets, documents)


def seeding_record(state: str, **detail: Any) -> dict[str, Any]:
    return {"state": state, "at": now().isoformat(), **detail}


def first_start_seeding(session: Session, settings: Settings, store: ArtifactStore) -> dict[str, Any]:
    if not seeding_on():
        return seeding_record(SEEDING_OFF)
    if not fresh_install(session):
        return seeding_record(NOT_FRESH)
    seeded = seed_demo_data(session, settings, store)
    datasets = [dataset.slug for dataset in seeded.datasets]
    return seeding_record(SEEDED, datasets=datasets, documents=[source.name for source in seeded.documents])


def seed_on_first_start(sessions: sessionmaker[Session], settings: Settings, store: ArtifactStore) -> str | None:
    with sessions() as session:
        if settings_store.read(session, SEEDING_KEY) is not None:
            return None
        try:
            record = first_start_seeding(session, settings, store)
        except Exception as error:
            log.exception("the demo data was not added")
            session.rollback()
            record = seeding_record(SEEDING_FAILED, error=str(error))
        settings_store.write(session, SEEDING_KEY, record)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return None
        return record["state"]


ItemKind = Literal["dataset", "source"]


@dataclass(frozen=True)
class DemoItem:
    kind: ItemKind
    key: str
    name: str
    reason: str | None = None
    models: list[str] = field(default_factory=list)


@dataclass
class DemoRemoval:
    datasets: list[Dataset]
    sources: list[Source]
    kept: list[DemoItem]

    @property
    def removed(self) -> list[DemoItem]:
        return [DemoItem("dataset", dataset.slug, dataset.name) for dataset in self.datasets] + [
            DemoItem("source", str(source.id), source.name) for source in self.sources
        ]


def model_phrase(names: list[str]) -> str:
    return f"{names[0]} uses it" if len(names) == 1 else f"{', '.join(names)} use it"


def kept_dataset(dataset: Dataset) -> DemoItem:
    names = sorted(model.name for model in dataset.models)
    reason = f"{model_phrase(names)}; it stays until {'that model is' if len(names) == 1 else 'they are'} deleted"
    return DemoItem("dataset", dataset.slug, dataset.name, reason, names)


def removal_plan(session: Session) -> DemoRemoval:
    demo_datasets = [dataset for dataset in session.scalars(select(Dataset).order_by(Dataset.name)) if is_demo(dataset)]
    removable = [dataset for dataset in demo_datasets if not dataset.models]
    kept = [kept_dataset(dataset) for dataset in demo_datasets if dataset.models]
    leaving = {dataset.id for dataset in removable}
    sources: list[Source] = []
    for source in session.scalars(select(Source).order_by(Source.name)):
        if not is_demo(source):
            continue
        staying = [dataset for dataset in source.datasets if dataset.id not in leaving]
        readers = sorted(model.name for model in index_readers(session, source))
        if not staying and not readers:
            sources.append(source)
            continue
        models = sorted({model.name for dataset in staying for model in dataset.models} | set(readers))
        names = ", ".join([dataset.name for dataset in staying] + [f"the index of {name}" for name in readers])
        kept.append(DemoItem("source", str(source.id), source.name, f"{source.name} is used by {names}", models))
    return DemoRemoval(removable, sources, kept)


@dataclass(frozen=True)
class DemoRemoved:
    removed: list[DemoItem]
    kept: list[DemoItem]
    tables: list[str]


def drop_demo_folder(session: Session) -> None:
    folder_id = demo_folder_id(session)
    if folder_id is not None and not datasets_in(session, folder_id) and not children_of(session, folder_id):
        session.delete(session.get_one(DatasetFolder, folder_id))
        session.flush()


def remove_demo_data(session: Session, settings: Settings, store: ArtifactStore) -> DemoRemoved:
    plan = removal_plan(session)
    removed = plan.removed
    for dataset in plan.datasets:
        remove_dataset(session, dataset)
    tables = []
    for source in plan.sources:
        session.expire(source, ["datasets"])
        tables.append(remove_source(session, store, source))
    cleanup(session, settings)
    drop_demo_folder(session)
    return DemoRemoved(removed, plan.kept, tables)


def drop_tables(store: ArtifactStore, tables: list[str]) -> None:
    for table in tables:
        drop_fallbacks(store, table)
