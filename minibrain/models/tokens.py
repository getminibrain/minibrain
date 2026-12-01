import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from minibrain.models.copies import BUCKET
from minibrain.models.registry import model_folder
from minibrain.registry.models import BaseModel, CatalogModel
from minibrain.settings import Settings

TOKENIZER_FILES = ("tokenizer.json", "tokenizer_config.json", "tokenizer.model")


@lru_cache(maxsize=4)
def tokenizer_at(folder: str) -> Any:
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(folder, local_files_only=True)


def local_folder(settings: Settings, base: BaseModel) -> Path | None:
    if base.store == BUCKET:
        return None
    folder = model_folder(settings, base)
    return folder if any((folder / name).is_file() for name in TOKENIZER_FILES) else None


def token_count(settings: Settings, base: BaseModel, text: str) -> int | None:
    folder = local_folder(settings, base)
    if folder is None:
        return None
    try:
        return len(tokenizer_at(str(folder)).encode(text, add_special_tokens=False))
    except (OSError, ValueError):
        return None


def configured_context(folder: Path) -> int | None:
    try:
        value = json.loads((folder / "config.json").read_text()).get("max_position_embeddings")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, int) and value > 0 else None


def context_tokens(session: Session, settings: Settings, base: BaseModel) -> int | None:
    catalog = session.get(CatalogModel, base.catalog_id) if base.catalog_id else None
    if catalog is not None and catalog.context_tokens:
        return catalog.context_tokens
    folder = local_folder(settings, base)
    return configured_context(folder) if folder else None
