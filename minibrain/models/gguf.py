import re
import struct
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, BinaryIO

from minibrain.models.templates import GGUF_MAGIC, MAX_KEYS, read_exact, read_text, read_u64, skip_value

INTEGERS = {4: "<I", 5: "<i", 10: "<Q", 11: "<q"}
ALIGNMENT = 32
MAX_TENSORS = 1 << 20
MAX_DIMENSIONS = 8
EXPERT_TENSOR = re.compile(r"blk\.(\d+)\.ffn_(?:up|down|gate|gate_up)_(?:ch|)exps\.")
LOOKUP_TABLE = "per_layer_token_embd."


@dataclass(frozen=True)
class Header:
    numbers: dict[str, int]
    offsets: dict[str, int]
    data_start: int

    def sizes(self, file_size: int) -> dict[str, int]:
        ordered = sorted(self.offsets.items(), key=lambda item: item[1])
        if not ordered:
            return {}
        ends = [offset for _, offset in ordered[1:]] + [file_size - self.data_start]
        return {name: end - offset for (name, offset), end in zip(ordered, ends, strict=True)}

    def number(self, suffix: str) -> int | None:
        return next((value for key, value in self.numbers.items() if key.endswith(suffix)), None)

    def loaded_layers(self) -> int | None:
        blocks = self.number(".block_count")
        return None if blocks is None else blocks - (self.number(".nextn_predict_layers") or 0)


def read_header(stream: BinaryIO) -> Header:
    if stream.read(4) != GGUF_MAGIC:
        raise ValueError("not a GGUF file")
    read_exact(stream, 4)
    tensors, keys = read_u64(stream), read_u64(stream)
    if tensors > MAX_TENSORS or keys > MAX_KEYS:
        raise ValueError("the GGUF header lists more tensors or keys than any model has")
    numbers: dict[str, int] = {}
    for _ in range(keys):
        key = read_text(stream)
        kind = struct.unpack("<I", read_exact(stream, 4))[0]
        if kind in INTEGERS:
            form = INTEGERS[kind]
            numbers[key] = struct.unpack(form, read_exact(stream, struct.calcsize(form)))[0]
        else:
            skip_value(stream, kind)
    offsets: dict[str, int] = {}
    for _ in range(tensors):
        name = read_text(stream)
        dimensions = struct.unpack("<I", read_exact(stream, 4))[0]
        if dimensions > MAX_DIMENSIONS:
            raise ValueError(f"GGUF tensor {name} has {dimensions} dimensions")
        read_exact(stream, 8 * dimensions + 4)
        offsets[name] = read_u64(stream)
    alignment = numbers.get("general.alignment") or ALIGNMENT
    return Header(numbers, offsets, -(-stream.tell() // alignment) * alignment)


def expert_bytes(sizes: dict[str, int], layers: int) -> dict[int, int]:
    found: dict[int, int] = {}
    for name, size in sizes.items():
        matched = EXPERT_TENSOR.match(name)
        if matched is not None and int(matched.group(1)) < layers:
            found[int(matched.group(1))] = found.get(int(matched.group(1)), 0) + size
    return found


def expert_facts(found: dict[int, int]) -> dict[str, int]:
    first = min(found)
    if sorted(found) != list(range(first, first + len(found))):
        raise ValueError("the GGUF's expert layers are not one run of layers")
    return {"bytes": sum(found.values()), "layers": len(found)} | ({"first": first} if first else {})


def variant_facts(headers: Mapping[str, tuple[Header, int]]) -> dict[str, dict[str, Any]]:
    layers = next((found for header, _ in headers.values() if (found := header.loaded_layers())), 0)
    facts: dict[str, dict[str, Any]] = {}
    experts: dict[int, int] = {}
    holder = None
    for path, (header, file_size) in headers.items():
        sizes = header.sizes(file_size)
        if sizes and all(name.startswith(LOOKUP_TABLE) for name in sizes):
            facts[path] = {"in_ram": True}
            continue
        for layer, size in expert_bytes(sizes, layers).items():
            holder = holder or path
            experts[layer] = experts.get(layer, 0) + size
    if holder is not None:
        facts[holder] = {"experts": expert_facts(experts)}
    return facts
