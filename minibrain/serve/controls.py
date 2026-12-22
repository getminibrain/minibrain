import json
import re
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from weakref import WeakKeyDictionary

BREAK = "\u200b"
SPACE_MARK = "\u2581"
ARGUMENTS = "arguments"
TOKENIZER_JSON = "tokenizer.json"
TOKENIZER_CONFIG = "tokenizer_config.json"
SPECIAL_TOKENS_MAP = "special_tokens_map.json"
TEMPLATE_JSON = "chat_template.json"
TEMPLATE_GLOB = "*.jinja"
MORE_TEMPLATES = "additional_chat_templates"
NAMED = ("bos_token", "eos_token", "unk_token", "pad_token", "sep_token", "cls_token", "mask_token")
LISTED = ("additional_special_tokens", "extra_special_tokens")
GGUF_UNKNOWN = 1 << 0
GGUF_CONTROL = 1 << 3
GGUF_USER_DEFINED = 1 << 4

Added = tuple[str, bool]
Stamp = tuple[tuple[str, int, int], ...]


def breakable(token: str) -> bool:
    return len(token) > 1 and BREAK not in token and bool(token.replace(SPACE_MARK, " ").strip())


def control_tokens(added: Iterable[Added], template: str) -> tuple[str, ...]:
    found = {token for token, special in added if special or token in template}
    return tuple(sorted(token for token in found if breakable(token)))


def trie_of(tokens: Iterable[str]) -> dict[str, Any]:
    root: dict[str, Any] = {}
    for token in tokens:
        node = root
        for character in token:
            node = node.setdefault(character, {})
        node[""] = {}
    return root


def branch(node: dict[str, Any]) -> str:
    parts = [re.escape(character) + branch(child) for character, child in sorted(node.items()) if character]
    if not parts:
        return ""
    body = parts[0] if len(parts) == 1 else f"(?:{'|'.join(parts)})"
    return f"(?:{body})?" if "" in node else body


@lru_cache(maxsize=64)
def token_pattern(tokens: tuple[str, ...]) -> re.Pattern[str] | None:
    return re.compile(branch(trie_of(tokens))) if tokens else None


def broken(match: re.Match[str]) -> str:
    found = match.group(0)
    return found[0] + BREAK + found[1:]


@dataclass(frozen=True)
class Controls:
    tokens: tuple[str, ...] = ()

    def text(self, value: str) -> str:
        pattern = token_pattern(self.tokens)
        if pattern is None:
            return value
        found, count = pattern.subn(broken, value)
        while count:
            found, count = pattern.subn(broken, found)
        return found

    def arguments(self, raw: str) -> str:
        try:
            parsed = json.loads(raw)
            found = self.value(parsed)
        except (ValueError, RecursionError):
            return self.text(raw)
        return raw if found == parsed else json.dumps(found, ensure_ascii=False)

    def value(self, item: Any, key: object = None) -> Any:
        if not self.tokens:
            return item
        if isinstance(item, str):
            return self.arguments(item) if key == ARGUMENTS else self.text(item)
        if isinstance(item, Mapping):
            return {self.value(name): self.value(inner, name) for name, inner in item.items()}
        if isinstance(item, list | tuple):
            return [self.value(inner) for inner in item]
        return item


def template_text(template: object) -> str:
    if isinstance(template, str):
        return template
    if isinstance(template, Mapping):
        return "\n".join(template_text(found) for found in template.values())
    if isinstance(template, list):
        return "\n".join(template_text(at(found, "template") or found) for found in template)
    return ""


def tokenizer_added(tokenizer: object) -> list[Added]:
    decoder = getattr(tokenizer, "added_tokens_decoder", None) or {}
    added = [(str(token.content), bool(token.special)) for token in decoder.values()]
    return added + [(str(token), True) for token in getattr(tokenizer, "all_special_tokens", None) or ()]


KNOWN: WeakKeyDictionary[Any, Controls] = WeakKeyDictionary()


def tokenizer_controls(tokenizer: object) -> Controls:
    with suppress(KeyError, TypeError):
        return KNOWN[tokenizer]
    template = template_text(getattr(tokenizer, "chat_template", None))
    found = Controls(control_tokens(tokenizer_added(tokenizer), template))
    with suppress(TypeError):
        KNOWN[tokenizer] = found
    return found


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def at(data: object, name: str) -> object:
    return data.get(name) if isinstance(data, Mapping) else None


def token_text(value: object) -> str | None:
    found = value.get("content") if isinstance(value, Mapping) else value
    return found if isinstance(found, str) else None


def listed_added(entries: object) -> list[Added]:
    items = entries.values() if isinstance(entries, Mapping) else entries if isinstance(entries, list) else []
    found = [(token_text(item), not isinstance(item, Mapping) or bool(item.get("special"))) for item in items]
    return [(text, special) for text, special in found if text is not None]


def named_added(config: object) -> list[Added]:
    named = [token_text(at(config, name)) for name in NAMED]
    listed = [text for name in LISTED for text, _ in listed_added(at(config, name))]
    return [(text, True) for text in named + listed if text is not None]


def folder_templates(folder: Path, config: object) -> str:
    files = sorted(folder.glob(TEMPLATE_GLOB)) + sorted((folder / MORE_TEMPLATES).glob(TEMPLATE_GLOB))
    found = [path.read_text(encoding="utf-8") for path in files]
    stored = template_text(at(read_json(folder / TEMPLATE_JSON), "chat_template"))
    return "\n".join([*found, stored, template_text(at(config, "chat_template"))])


def folder_stamp(folder: Path) -> Stamp:
    names = (TOKENIZER_JSON, TOKENIZER_CONFIG, SPECIAL_TOKENS_MAP, TEMPLATE_JSON)
    stats = [(name, (folder / name).stat()) for name in names if (folder / name).is_file()]
    return tuple((name, stat.st_mtime_ns, stat.st_size) for name, stat in stats)


@lru_cache(maxsize=32)
def stamped_controls(folder: Path, stamp: Stamp) -> Controls:
    config = read_json(folder / TOKENIZER_CONFIG)
    listed = listed_added(at(read_json(folder / TOKENIZER_JSON), "added_tokens"))
    decoded = listed_added(at(config, "added_tokens_decoder"))
    named = named_added(config) + named_added(read_json(folder / SPECIAL_TOKENS_MAP))
    return Controls(control_tokens(listed + decoded + named, folder_templates(folder, config)))


def folder_controls(folder: Path) -> Controls:
    return stamped_controls(folder, folder_stamp(folder))


def gguf_added(vocabulary: Any) -> list[Added]:
    found: list[Added] = []
    for token in range(vocabulary.n_vocab()):
        attributes = vocabulary.token_get_attr(token)
        if attributes & (GGUF_UNKNOWN | GGUF_CONTROL | GGUF_USER_DEFINED):
            found.append((vocabulary.token_get_text(token), bool(attributes & (GGUF_UNKNOWN | GGUF_CONTROL))))
    return found


def gguf_controls(model: Any, template: str) -> tuple[str, ...]:
    return control_tokens(gguf_added(model._model), template)
