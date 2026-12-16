import re
from collections.abc import Mapping
from typing import Any

import httpx
from packaging.version import InvalidVersion, Version

from minibrain.artifacts import plain_name
from minibrain.base_models import GGUF_SUFFIX, TOKENIZER_COMPAT
from minibrain.ml.context import FinalError, JobSpec, emit, run_child, write_result
from minibrain.models.catalog import unreachable_text
from minibrain.outbound import OutboundRefusedError, Rule, outbound_client, rule_of
from minibrain.versions import running

REQUIRED = ("id", "repo", "variants", "min_version")
CATALOGUE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
LICENCE_FIELDS = ("license", "license_name", "license_url")
FORMATS = ("safetensors", "gguf")
Shape = Mapping[str, type | tuple[type, ...]]
OPTIONAL_TEXT = (str, type(None))
OPTIONAL_INT = (int, type(None))
ENTRY_SHAPE: Shape = {
    "name": str,
    "description": str,
    "provider": str,
    "repo": str,
    "capabilities": list,
    "license": str,
    "license_name": str,
    "license_summary": str,
    "license_url": str,
    "gated": bool,
    "recommended": bool,
    "recommendation": OPTIONAL_TEXT,
    "template_kwargs": dict,
    "stop_tokens": list,
    "popularity": int,
    "context_tokens": OPTIONAL_INT,
    "released": OPTIONAL_TEXT,
    "position": int,
    "family": str,
    "generation": str,
    "architecture": str,
    "tier": str,
    "params_b": (int, float),
    "moe": bool,
    "shape": (dict, type(None)),
    "superseded_by": OPTIONAL_TEXT,
    "variants": list,
}
VARIANT_SHAPE: Shape = {
    "id": str,
    "label": str,
    "format": str,
    "precision": str,
    "repo": str,
    "revision": str,
    "files": list,
    "size_bytes": int,
    "weights_bytes": int,
    "runtimes": list,
    "requires": dict,
}
FILE_SHAPE: Shape = {"path": str, "size": int, "sha256": OPTIONAL_TEXT}


def lacking(entry: dict[str, Any]) -> list[str]:
    missing = [key for key in REQUIRED if key not in entry]
    blank = [key for key in LICENCE_FIELDS if not isinstance(entry.get(key), str) or not entry[key].strip()]
    return missing + blank


def release(text: str) -> Version | None:
    try:
        return Version(text)
    except InvalidVersion:
        return None


def catalogue_path(path: str) -> bool:
    folder, _, name = path.rpartition("/")
    quant_folder = name.endswith(GGUF_SUFFIX) and plain_name(folder)
    return (folder in ("", TOKENIZER_COMPAT) or quant_folder) and plain_name(name)


def catalogue_id(found: Any) -> bool:
    return isinstance(found, str) and CATALOGUE_ID.fullmatch(found) is not None


def variant_names(variant: dict[str, Any]) -> list[str]:
    paths = [item.get("path") for item in variant.get("files") or [] if isinstance(item, dict)]
    bad_id = [] if catalogue_id(variant.get("id")) else [str(variant.get("id"))]
    return bad_id + [str(found) for found in paths if not isinstance(found, str) or not catalogue_path(found)]


def unsafe_names(entry: dict[str, Any]) -> list[str]:
    listed = entry["variants"] if isinstance(entry["variants"], list) else []
    variants = [variant for variant in listed if isinstance(variant, dict)]
    bad_id = [] if catalogue_id(entry["id"]) else [str(entry["id"])]
    return bad_id + [name for variant in variants for name in variant_names(variant)]


def snapshot_entries(snapshot: dict[str, Any]) -> list[Any]:
    entries = snapshot.get("entries")
    if not isinstance(entries, list) or not snapshot.get("snapshot"):
        raise FinalError("The catalogue file has no snapshot or entries")
    return entries


def validate(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    entries = snapshot_entries(snapshot)
    for entry in entries:
        missing = lacking(entry)
        if missing:
            raise FinalError(f"Catalogue entry {entry.get('id', '?')} lacks {', '.join(missing)}")
        unsafe = unsafe_names(entry)
        if unsafe:
            raise FinalError(f"Catalogue entry {entry['id']!r} names a file or id with a folder in it: {unsafe[0]!r}")
    return entries


def mistyped(item: dict[str, Any], shape: Shape) -> list[str]:
    return [key for key, kind in shape.items() if key in item and not isinstance(item[key], kind)]


def newer_release(item: dict[str, Any], current: Version | None) -> str | None:
    if "min_version" not in item:
        return None
    needed = release(str(item["min_version"]))
    if needed is None:
        return f"has min_version {item['min_version']!r}, not a version"
    if current is not None and needed > current:
        return f"needs minibrain {needed} or newer"
    return None


def file_problem(files: list[Any]) -> str | None:
    for item in files:
        if (
            not isinstance(item, dict)
            or [key for key in ("path", "size") if key not in item]
            or mistyped(item, FILE_SHAPE)
        ):
            return "lists a file in a form this release cannot read"
    return None


def variant_problem(variant: Any, current: Version | None) -> str | None:
    if not isinstance(variant, dict):
        return "is not a variant this release can read"
    newer = newer_release(variant, current)
    if newer is not None:
        return newer
    missing = [key for key in VARIANT_SHAPE if key not in variant]
    if missing:
        return f"lacks {', '.join(missing)}"
    wrong = mistyped(variant, VARIANT_SHAPE)
    if wrong:
        return f"has {wrong[0]} in a form this release cannot read"
    if variant["format"] not in FORMATS:
        return f"has format {variant['format']!r}, which this release cannot run"
    unsafe = variant_names(variant)
    if unsafe:
        return f"names a file or id this release does not accept: {unsafe[0]!r}"
    return file_problem(variant["files"])


def entry_problem(entry: Any, current: Version | None) -> str | None:
    if not isinstance(entry, dict):
        return "is not an entry this release can read"
    newer = newer_release(entry, current)
    if newer is not None:
        return newer
    missing = lacking(entry)
    if missing:
        return f"lacks {', '.join(missing)}"
    if not catalogue_id(entry["id"]):
        return f"has id {entry['id']!r}, which this release does not accept"
    wrong = mistyped(entry, ENTRY_SHAPE)
    if wrong:
        return f"has {wrong[0]} in a form this release cannot read"
    return None


def name_of(item: Any, fallback: str) -> str:
    found = item.get("id") if isinstance(item, dict) else None
    return found if isinstance(found, str) and found else fallback


def readable(entries: list[Any], current: Version | None) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    kept: list[dict[str, Any]] = []
    skipped: list[tuple[str, str]] = []
    for position, entry in enumerate(entries, start=1):
        name = name_of(entry, f"entry {position}")
        problem = entry_problem(entry, current)
        if problem is not None:
            skipped.append((name, problem))
            continue
        variants = []
        for place, variant in enumerate(entry["variants"], start=1):
            unread = variant_problem(variant, current)
            if unread is None:
                variants.append(variant)
            else:
                skipped.append((name_of(variant, f"{name} variant {place}"), unread))
        if variants or not entry["variants"]:
            kept.append(entry | {"variants": variants})
    return kept, skipped


def fetched(url: str, rule: Rule) -> dict[str, Any] | None:
    try:
        with outbound_client(rule, timeout=httpx.Timeout(30.0), follow_redirects=True) as client:
            response = client.get(url)
        if response.status_code >= 400:
            return None
        found = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def main(spec: JobSpec) -> None:
    url = str(spec.raw.get("url") or "")
    emit("sync.fetch", f"Fetching {url}", progress=0.2, url=url)
    snapshot = fetched(url, rule_of(spec.raw.get("network")))
    if snapshot is None:
        text = unreachable_text(url)
        write_result(spec, {"unreachable": text})
        emit("sync.unreachable", text, progress=1.0, url=url)
        return
    current = release(running())
    kept, skipped = readable(snapshot_entries(snapshot), current)
    for name, reason in skipped:
        emit("sync.skipped", f"Skipped {name}: it {reason}", level="warning", id=name, reason=reason)
    write_result(spec, {"snapshot": snapshot["snapshot"], "entries": kept, "skipped": [name for name, _ in skipped]})
    emit(
        "sync.done",
        f"{len(kept)} entries from snapshot {snapshot['snapshot']}"
        + (f"; {len(skipped)} skipped, written for a newer minibrain" if skipped else ""),
        progress=1.0,
        entries=len(kept),
        skipped=len(skipped),
        snapshot=snapshot["snapshot"],
    )


if __name__ == "__main__":
    run_child(main, (OutboundRefusedError,))
