import errno
import json
from pathlib import Path
from typing import Any

from minibrain.data.watched import FOLDER_CHANGED, Watched, watch
from minibrain.ml.context import FinalError, JobSpec, emit, run_child, write_result
from minibrain.models.files import Progress, write_stream
from minibrain.models.sources import FOLDER, StorageSource, location_url
from minibrain.models.transfer import Target, check_room, disk_full

TOKENIZER_FILES = ("tokenizer.json", "tokenizer_config.json")
PICKLE_SUFFIXES = (".bin", ".pt", ".pth", ".pkl", ".ckpt")
SHARD_INDEX = "model.safetensors.index.json"
HF_METADATA = ".cache/huggingface/download/config.json.metadata"


def json_object(source: StorageSource, name: str) -> dict[str, Any]:
    try:
        found = json.loads(source.read_text(name))
    except ValueError as error:
        raise FinalError(f"{name} is not valid JSON: {error}") from error
    if not isinstance(found, dict):
        raise FinalError(f"{name} is not a JSON object")
    return found


def architectures_of(config: dict[str, Any]) -> list[str]:
    found = config.get("architectures")
    return [str(name) for name in found] if isinstance(found, list) else []


def shards_of(index: dict[str, Any]) -> set[str]:
    found = index.get("weight_map", {})
    if not isinstance(found, dict):
        raise FinalError(f"{SHARD_INDEX} has a weight_map that is not an object")
    return {str(name) for name in found.values()}


def checklist(source: StorageSource, files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = {entry["path"] for entry in files}
    checks: list[dict[str, Any]] = []
    has_config = "config.json" in names
    checks.append(
        {
            "label": "config.json",
            "ok": has_config,
            "detail": None if has_config else "Missing: import a Hugging Face format folder",
        }
    )
    if has_config:
        try:
            architectures = architectures_of(json_object(source, "config.json"))
        except FinalError as error:
            architectures, unreadable = [], str(error)
        else:
            unreadable = None
        causal = any(name.endswith("ForCausalLM") for name in architectures)
        checks.append(
            {
                "label": "Causal language model",
                "ok": causal,
                "detail": None
                if causal
                else unreadable or f"This folder has {', '.join(architectures) or 'no architecture'}",
            }
        )
    weights = [entry for entry in files if entry["path"].endswith(".safetensors")]
    pickled = not weights and any(name.endswith(PICKLE_SUFFIXES) for name in source.names())
    checks.append(
        {
            "label": f"Weights: {len(weights)} .safetensors {'file' if len(weights) == 1 else 'files'}"
            if weights
            else "Weights",
            "ok": bool(weights),
            "detail": None
            if weights
            else "Only pickle weights, which can run code when loaded; use the safetensors version"
            if pickled
            else "No .safetensors weights",
        }
    )
    if SHARD_INDEX in names:
        try:
            missing = sorted(shards_of(json_object(source, SHARD_INDEX)) - names)
        except FinalError as error:
            missing, unreadable = [], str(error)
        else:
            unreadable = None
        checks.append(
            {
                "label": "All weight shards",
                "ok": not missing and unreadable is None,
                "detail": unreadable or (f"Missing {', '.join(missing[:3])}" if missing else None),
            }
        )
    tokenizer = bool(names.intersection(TOKENIZER_FILES))
    checks.append(
        {
            "label": "Tokenizer",
            "ok": tokenizer,
            "detail": None if tokenizer else "No tokenizer.json or tokenizer_config.json",
        }
    )
    return checks


def validate(source: StorageSource, files: list[dict[str, Any]]) -> None:
    names = {entry["path"] for entry in files}
    if "config.json" not in names:
        raise FinalError("No config.json: import a Hugging Face format folder (config, tokenizer, safetensors)")
    architectures = architectures_of(json_object(source, "config.json"))
    if not any(name.endswith("ForCausalLM") for name in architectures):
        raise FinalError(
            f"Only causal language models are supported; this folder has {architectures or 'no architecture'}"
        )
    if not any(name.endswith(".safetensors") for name in names):
        if any(name.endswith(PICKLE_SUFFIXES) for name in source.names()):
            raise FinalError(
                "Only pickle weights found: pickle weights can run code when loaded; use the safetensors version"
            )
        raise FinalError("No .safetensors weights in the folder")
    if SHARD_INDEX in names:
        missing = sorted(shards_of(json_object(source, SHARD_INDEX)) - names)
        if missing:
            raise FinalError(f"Sharded weights are incomplete: missing {', '.join(missing[:3])}")
    if not names.intersection(TOKENIZER_FILES):
        raise FinalError("No tokenizer files (tokenizer.json or tokenizer_config.json) in the folder")


def detected_revision(source: StorageSource) -> str | None:
    try:
        first = source.read_text(HF_METADATA).splitlines()[0].strip()
    except (FileNotFoundError, OSError, IndexError):
        return None
    return first if len(first) == 40 else None


def match(spec: JobSpec, revision: str | None) -> dict[str, Any] | None:
    variants: list[dict[str, Any]] = spec.raw.get("catalog", [])
    chosen = spec.raw.get("variant_id")
    if chosen:
        found = next((variant for variant in variants if variant["id"] == chosen), None)
        if found is None:
            raise FinalError(f"Catalogue entry {chosen} is unknown")
        return found
    return next((variant for variant in variants if revision and variant["revision"] == revision), None)


def verify_one(variant: dict[str, Any], found: dict[str, Any]) -> None:
    expected = next((item for item in variant["files"] if item["path"] == found["path"]), None)
    if expected is None:
        return
    wrong_size = found["size"] != expected["size"]
    if wrong_size or (expected.get("sha256") and found["sha256"] != expected["sha256"]):
        raise FinalError(f"{expected['path']} does not match the catalogue checksum for {variant['repo']}")


def verify(variant: dict[str, Any], copied: dict[str, dict[str, Any]]) -> None:
    for expected in variant["files"]:
        found = copied.get(expected["path"])
        if found is None:
            raise FinalError(f"{expected['path']} is missing; the folder does not match {variant['repo']}")
        verify_one(variant, found)


def watched_files(kind: str, url: str, files: list[dict[str, Any]]) -> dict[str, Watched]:
    if kind != FOLDER:
        return {}
    root = Path(url)
    return {entry["path"]: watch([root / entry["path"]], root) for entry in files}


def unchanged(guards: dict[str, Watched], target: Path, path: str) -> None:
    guard = guards.get(path)
    if guard is not None and guard.changed():
        target.unlink(missing_ok=True)
        raise FinalError(f"{path}: {FOLDER_CHANGED}; import it again once the folder is settled")


def main(spec: JobSpec) -> None:
    url = location_url(spec.raw["source_type"], spec.raw["location"])
    source = StorageSource(url)
    files = source.files()
    guards = watched_files(spec.raw["source_type"], url, files)
    validate(source, files)
    variant = match(spec, detected_revision(source))
    staging = Target.of(spec)
    out = staging.out
    out.mkdir(parents=True, exist_ok=True)
    check_room(out, files, staging.bucket)
    progress = Progress(sum(entry["size"] for entry in files), "importing")
    copied: dict[str, dict[str, Any]] = {}
    for entry in files:
        target = out / entry["path"]
        try:
            digest = write_stream(source.chunks(entry["path"]), target, progress, entry["path"])
        except OSError as error:
            if error.errno == errno.ENOSPC:
                raise disk_full(out, entry["path"]) from error
            raise
        unchanged(guards, target, entry["path"])
        found = {"path": entry["path"], "size": target.stat().st_size, "sha256": digest}
        if variant is not None:
            verify_one(variant, found)
        copied[entry["path"]] = found
        staging.publish(found)
    if variant is not None:
        verify(variant, copied)
    manifest = sorted(copied.values(), key=lambda item: item["path"])
    record = {"source": url, "files": manifest, "variant_id": variant["id"] if variant else None}
    staging.finish(record)
    result = {"files": manifest, "size_bytes": progress.total, "source": url, "variant_id": record["variant_id"]}
    write_result(spec, result)
    done = "Imported and verified against the catalogue" if variant else "Imported, not verified against the catalogue"
    emit("import.done", done, progress=1.0, files=len(manifest), bytes=progress.total, verified=variant is not None)


if __name__ == "__main__":
    run_child(main)
