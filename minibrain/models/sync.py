import re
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


def lacking(entry: dict[str, Any]) -> list[str]:
    missing = [key for key in REQUIRED if key not in entry]
    blank = [key for key in LICENCE_FIELDS if not isinstance(entry.get(key), str) or not entry[key].strip()]
    return missing + blank


def release(text: str) -> Version | None:
    try:
        return Version(text)
    except InvalidVersion:
        return None


def runnable(entry: dict[str, Any], current: Version | None) -> bool:
    needed = release(str(entry["min_version"]))
    if needed is None:
        raise FinalError(f"Catalogue entry {entry['id']} has min_version {entry['min_version']!r}, not a version")
    return current is None or needed <= current


def catalogue_path(path: str) -> bool:
    folder, _, name = path.rpartition("/")
    quant_folder = name.endswith(GGUF_SUFFIX) and plain_name(folder)
    return (folder in ("", TOKENIZER_COMPAT) or quant_folder) and plain_name(name)


def unsafe_names(entry: dict[str, Any]) -> list[str]:
    listed = entry["variants"] if isinstance(entry["variants"], list) else []
    variants = [variant for variant in listed if isinstance(variant, dict)]
    ids = [entry["id"], *(variant.get("id") for variant in variants)]
    paths = [item.get("path") for variant in variants for item in variant.get("files") or [] if isinstance(item, dict)]
    bad_ids = [str(found) for found in ids if not isinstance(found, str) or not CATALOGUE_ID.fullmatch(found)]
    bad_paths = [str(found) for found in paths if not isinstance(found, str) or not catalogue_path(found)]
    return bad_ids + bad_paths


def validate(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    entries = snapshot.get("entries")
    if not isinstance(entries, list) or not snapshot.get("snapshot"):
        raise FinalError("The catalogue file has no snapshot or entries")
    for entry in entries:
        missing = lacking(entry)
        if missing:
            raise FinalError(f"Catalogue entry {entry.get('id', '?')} lacks {', '.join(missing)}")
        unsafe = unsafe_names(entry)
        if unsafe:
            raise FinalError(f"Catalogue entry {entry['id']!r} names a file or id with a folder in it: {unsafe[0]!r}")
    return entries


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
    entries = validate(snapshot)
    kept = [entry for entry in entries if runnable(entry, current)]
    skipped = [str(entry["id"]) for entry in entries if entry not in kept]
    write_result(spec, {"snapshot": snapshot["snapshot"], "entries": kept, "skipped": skipped})
    emit(
        "sync.done",
        f"{len(kept)} entries from snapshot {snapshot['snapshot']}"
        + (f"; {len(skipped)} need a newer minibrain and were skipped" if skipped else ""),
        progress=1.0,
        entries=len(kept),
        skipped=len(skipped),
        snapshot=snapshot["snapshot"],
    )


if __name__ == "__main__":
    run_child(main, (OutboundRefusedError,))
