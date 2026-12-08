import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from minibrain.artifacts import ArtifactStore
from minibrain.data.dataset_folders import children_of, create_folder, free_dataset_name
from minibrain.data.dataset_versions import take_version
from minibrain.data.limits import load_limits
from minibrain.data.mapping import read_map
from minibrain.data.names import free_name
from minibrain.data.shared import Added, NameTaken, Outcome, add_dataset, add_source, proposed_map, table_of
from minibrain.registry import settings_store
from minibrain.registry.models import Dataset, DatasetFolder, Source
from minibrain.registry.service import NotFoundError, latest_version
from minibrain.settings import Settings, demo_file, demo_folder_path

DEMO_TAG = "minibrain:demo"
DEMO_FOLDER = "Demo"
FOLDER_KEY = "demo_data.folder"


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


def small_demos(row_limit: int) -> list[DemoData]:
    return [demo for demo in DEMO_DATA if not demo.large and demo.rows <= row_limit]


def built_large_demos() -> list[DemoData]:
    return [demo for demo in DEMO_DATA if demo.large and demo.present()]


@dataclass(frozen=True)
class DemoAdded:
    datasets: list[Dataset]
    sources: list[Source]


def add_demo_data(
    session: Session, settings: Settings, store: ArtifactStore, small: bool = True, large: bool = False
) -> DemoAdded:
    demos = small_demos(load_limits(session).row_limit) if small else []
    datasets = [demo_dataset(session, settings, store, demo.file) for demo in demos if not demo.documents]
    sources = [dataset.source for dataset in datasets if dataset.source is not None]
    sources += [add_demo(session, store, demo.file).source for demo in demos if demo.documents]
    if large:
        sources += [add_demo(session, store, demo.file).source for demo in built_large_demos()]
    return DemoAdded(datasets, sources)
