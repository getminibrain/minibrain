import json
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache, partial
from importlib.util import find_spec
from pathlib import Path

from sqlalchemy.orm import Session

from minibrain.base_models import tokenizer_folder
from minibrain.models.copies import BUCKET
from minibrain.models.registry import gguf_file, model_folder
from minibrain.registry.models import BaseModel, CatalogModel
from minibrain.settings import Settings

JSON_FILE = "tokenizer.json"
CONFIG_FILE = "tokenizer_config.json"
SENTENCEPIECE_FILE = "tokenizer.model"
TOKENIZER_FILES = (JSON_FILE, CONFIG_FILE, SENTENCEPIECE_FILE)
DETAIL_CHARACTERS = 200
IN_BUCKET = "The base model's files are in object storage, not on the coordinator"
NO_BASE = "The base model is not on this install"
NO_TOKENIZER = "No tokenizer in the base model's files on the coordinator"

Counter = Callable[[str], int]
Stamp = tuple[tuple[str, int, int], ...]


class Unreadable(Exception):
    pass


@dataclass(frozen=True)
class TokenCount:
    tokens: int | None
    reason: str | None = None


@dataclass(frozen=True)
class Loaded:
    counter: Counter | None
    reason: str | None = None


def requires(module: str, package: str) -> None:
    if find_spec(module) is None:
        raise Unreadable(f"Counting needs the {package} package on the coordinator")


def with_transformers(folder: Path) -> Counter:
    if not (folder / JSON_FILE).is_file() and (folder / SENTENCEPIECE_FILE).is_file():
        requires("sentencepiece", "sentencepiece")
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(str(folder), local_files_only=True)
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False))


def with_tokenizers(folder: Path) -> Counter:
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(folder / JSON_FILE))
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False).ids)


def with_llama_cpp(weights: Path) -> Counter:
    requires("llama_cpp", "llama-cpp-python")
    from llama_cpp import Llama

    vocabulary = Llama(model_path=str(weights), vocab_only=True, verbose=False)
    return lambda text: len(vocabulary.tokenize(text.encode(), add_bos=False, special=True))


def loaders(folder: Path, weights: str | None) -> list[Callable[[], Counter]]:
    found: list[Callable[[], Counter]] = []
    if any((folder / name).is_file() for name in TOKENIZER_FILES):
        found.append(partial(with_transformers, folder))
    if (folder / JSON_FILE).is_file():
        found.append(partial(with_tokenizers, folder))
    if weights is not None and (folder / weights).is_file():
        found.append(partial(with_llama_cpp, folder / weights))
    return found


def reason_for(error: Exception) -> str:
    if isinstance(error, Unreadable):
        return str(error)
    detail = next(iter(str(error).strip().splitlines()), "") or type(error).__name__
    return f"The base model's tokenizer could not be read: {detail[:DETAIL_CHARACTERS]}"


@lru_cache(maxsize=8)
def loaded(folder: Path, weights: str | None, stamp: Stamp) -> Loaded:
    found = Loaded(None, NO_TOKENIZER)
    for load in loaders(folder, weights):
        try:
            return Loaded(load())
        except Exception as error:
            found = Loaded(None, reason_for(error))
    return found


def stamp_of(folder: Path, names: tuple[str, ...]) -> Stamp:
    found: list[tuple[str, int, int]] = []
    for name in names:
        try:
            info = (folder / name).stat()
        except OSError:
            continue
        found.append((name, info.st_mtime_ns, info.st_size))
    return tuple(found)


def counter_for(settings: Settings, base: BaseModel) -> Loaded:
    if base.store == BUCKET:
        return Loaded(None, IN_BUCKET)
    weights = gguf_file(base)
    folder = model_folder(settings, base) if weights else tokenizer_folder(model_folder(settings, base))
    names = (*TOKENIZER_FILES, weights) if weights else TOKENIZER_FILES
    return loaded(folder, weights, stamp_of(folder, names))


def token_count(settings: Settings, base: BaseModel, text: str) -> TokenCount:
    found = counter_for(settings, base)
    if found.counter is None:
        return TokenCount(None, found.reason)
    try:
        return TokenCount(found.counter(text))
    except Exception as error:
        return TokenCount(None, reason_for(error))


def local_folder(settings: Settings, base: BaseModel) -> Path | None:
    if base.store == BUCKET:
        return None
    folder = model_folder(settings, base)
    return folder if any((folder / name).is_file() for name in TOKENIZER_FILES) else None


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
