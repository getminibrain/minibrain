import argparse
import csv
import json
import random
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from datasets import ClassLabel, Dataset, DatasetDict, concatenate_datasets, load_dataset

from minibrain.data.near import repeats

OUT = Path(__file__).parent
LARGE = OUT / "large"
SEED = 7
CARD_ROWS_PER_INTENT = 100
CARD_NEAR_COPY = 0.7
CARD_INTENTS = {
    "Refund_not_showing_up": "refund_missing",
    "card_payment_fee_charged": "payment_fee_charged",
    "card_payment_not_recognised": "payment_not_recognised",
    "card_payment_wrong_exchange_rate": "wrong_exchange_rate",
    "declined_card_payment": "payment_declined",
    "extra_charge_on_statement": "extra_charge",
    "pending_card_payment": "payment_pending",
    "request_refund": "refund_request",
    "reverted_card_payment?": "payment_reverted",
    "transaction_charged_twice": "charged_twice",
}


@dataclass(frozen=True)
class LargeSource:
    repo: str
    revision: str
    file: str
    columns: tuple[str, str]


LARGE_SOURCES = (
    LargeSource(
        "fancyzhx/dbpedia_14",
        "9abd46cf7fc8b4c64290f26993c540b92aa145ac",
        "demo_dbpedia14.parquet",
        ("text", "category"),
    ),
    LargeSource(
        "fancyzhx/amazon_polarity",
        "9d9c45c18f8c3cf1b23a3c27917b60cbf28f3289",
        "demo_amazon_polarity.parquet",
        ("review", "sentiment"),
    ),
)


def load_rows(repo: str, config: str | None, revision: str, label_column: str) -> list[tuple[str, str]]:
    splits = load_dataset(repo, config, revision=revision)
    if not isinstance(splits, DatasetDict):
        raise TypeError(f"expected splits for {repo}")
    rows: list[tuple[str, str]] = []
    for split in splits.values():
        if not isinstance(split, Dataset):
            raise TypeError(f"expected a Dataset in {repo}")
        feature = split.features[label_column]
        if not isinstance(feature, ClassLabel):
            raise TypeError(f"expected ClassLabel for {repo}.{label_column}")
        rows += [(row["text"], feature.names[row[label_column]]) for row in split.to_list()]
    random.Random(SEED).shuffle(rows)
    return rows


def card_payments(banking: list[tuple[str, str]]) -> list[tuple[str, str]]:
    rows = [(text.strip(), CARD_INTENTS[label]) for text, label in banking if label in CARD_INTENTS]
    random.Random(SEED).shuffle(rows)
    copies = repeats([text for text, _ in rows], CARD_NEAR_COPY)
    taken: Counter[str] = Counter()
    kept = []
    for (text, intent), copy_of in zip(rows, copies, strict=True):
        if copy_of is None and taken[intent] < CARD_ROWS_PER_INTENT:
            taken[intent] += 1
            kept.append((text, intent))
    return kept


def write_csv(path: Path, header: tuple[str, str], rows: list[tuple[str, str]]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def write_jsonl(path: Path, keys: tuple[str, str], rows: list[tuple[str, str]]) -> None:
    path.write_text("".join(json.dumps(dict(zip(keys, row, strict=True))) + "\n" for row in rows))


def write_parquet(path: Path, keys: tuple[str, str], rows: list[tuple[str, str]]) -> None:
    Dataset.from_list([dict(zip(keys, row, strict=True)) for row in rows]).to_parquet(str(path))


def build_large(source: LargeSource) -> int:
    splits = load_dataset(source.repo, revision=source.revision)
    if not isinstance(splits, DatasetDict):
        raise TypeError(f"expected splits for {source.repo}")
    merged = concatenate_datasets(list(splits.values()))
    feature = merged.features["label"]
    if not isinstance(feature, ClassLabel):
        raise TypeError(f"expected ClassLabel for {source.repo}.label")
    text, label = source.columns

    def renamed(batch: dict[str, list[Any]]) -> dict[str, list[str]]:
        return {text: batch["content"], label: [feature.names[value] for value in batch["label"]]}

    shuffled = merged.shuffle(seed=SEED).flatten_indices()
    rows = shuffled.map(renamed, batched=True, remove_columns=shuffled.column_names)
    LARGE.mkdir(exist_ok=True)
    rows.to_parquet(str(LARGE / source.file))
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild the demo data files")
    parser.add_argument("--large", action="store_true", help="also build the large files into demo_data/large")
    args = parser.parse_args()
    banking = load_rows("PolyAI/banking77", None, "1846984189f2bc0ac51c6fc3a600fa9e1714e0c6", "label")
    clinc = load_rows("clinc/clinc_oos", "plus", "155b9c710419136e17307b80d0a13e68cd46b4ec", "intent")
    cards = card_payments(banking)
    write_csv(OUT / "demo_banking77.csv", ("text", "category"), banking)
    write_parquet(OUT / "demo_clinc150.parquet", ("text", "intent"), clinc)
    write_jsonl(OUT / "demo_card_payments.jsonl", ("message", "intent"), cards)
    print(f"banking77={len(banking)} clinc150={len(clinc)} card_payments={len(cards)}")
    if args.large:
        for source in LARGE_SOURCES:
            print(f"{source.file}={build_large(source)}")


if __name__ == "__main__":
    main()
