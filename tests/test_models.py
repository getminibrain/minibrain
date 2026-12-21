import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
from packaging.version import Version
from sqlalchemy import select

from minibrain.base_models import QWEN3_0_6B, BaseModelSpec
from minibrain.ml.context import FinalError
from minibrain.models.catalog import bundled, seed
from minibrain.models.copies import Progress
from minibrain.models.hardware import GIB, Hardware, fit
from minibrain.models.rules import publisher_of
from minibrain.models.sources import StorageSource, location_url
from minibrain.models.sync import readable, validate
from minibrain.registry.models import AuditEvent, CatalogModel, CatalogVariant, Job, JobKind, JobStatus
from minibrain.serve.engine import remote_base
from minibrain.storage import Space
from minibrain.worker import HttpClient
from tests.conftest import Harness, blank_dataset
from tests.fake_hub import FILES, REPO, REVISION, manifest
from tests.test_flow import SLUG, add_version, bearer, create_on_data, create_with_dataset, deploy, finish


def add_tiny(harness: Harness, gated: bool = False) -> None:
    with harness.sessions() as session:
        entry = CatalogModel(
            id="tiny",
            name="Tiny",
            description="A test model",
            provider="Test",
            repo=REPO,
            capabilities=["Chat"],
            license="apache-2.0",
            license_name="Apache 2.0",
            license_summary="Permissive",
            license_url="https://x",
            gated=gated,
            template_kwargs={},
            stop_tokens=["<|im_end|>"],
            position=99,
        )
        entry.variants.append(
            CatalogVariant(
                id="tiny:bf16",
                position=0,
                label="BF16",
                format="safetensors",
                precision="bf16",
                repo=REPO,
                revision=REVISION,
                files=manifest(),
                size_bytes=sum(len(d) for d in FILES.values()),
                weights_bytes=len(FILES["model.safetensors"]),
                runtimes=["transformers"],
                requires={},
            )
        )
        session.add(entry)
        session.commit()


def rows(harness: Harness, query: str = "") -> dict[str, dict]:
    return {row["key"]: row for row in harness.client.get(f"/api/models{query}").json()}


def download_tiny(harness: Harness) -> dict:
    body = {"variant": "tiny:bf16", "accept_license": True}
    response = harness.client.post("/api/catalog/tiny/download", json=body)
    assert response.status_code == 202, response.text
    return response.json()


def pull_base(client: HttpClient, token: str, key: str, folder: Path) -> BaseModelSpec:
    spec, fetch = remote_base(client, token, key, folder)
    fetch(Progress())
    return spec


def test_bundled_catalogue_is_seeded_once_and_real(harness: Harness) -> None:
    entries = harness.client.get("/api/catalog").json()["entries"]
    ids = [entry["id"] for entry in entries]
    assert ids[:2] == ["qwen3-0.6b", "qwen3-1.7b"]
    qwen = entries[0]["variants"][0]
    assert qwen["revision"] == "c1899de289a04d12100db370d81485cdf75e47ca"
    assert qwen["files"] >= 5 and qwen["size_bytes"] > 1_000_000_000
    llama = next(entry for entry in entries if entry["id"] == "llama-3.1-8b-instruct")
    assert llama["gated"] is True and llama["variants"][0]["size_bytes"] < 20_000_000_000
    assert (entries[0]["license_use"], llama["license_use"]) == ("commercial", "restricted")
    assert (entries[0]["context_tokens"], entries[0]["released"]) == (40960, "2025-04-27")
    with harness.sessions() as session:
        assert seed(session) is False
    assert bundled()["snapshot"]


def test_fit_levels_have_a_basis() -> None:
    mac = Hardware("mac", "Apple GPU", "mps", 11 * GIB, 16 * GIB, "GPU-usable unified memory")
    assert fit(1 * GIB, {}, mac)["level"] == "fits"
    assert fit(8 * GIB, {}, mac)["level"] == "limited"
    assert fit(16 * GIB, {}, mac)["level"] == "insufficient"
    fp8 = fit(9 * GIB, {"accelerator": "cuda", "note": "FP8 needs an NVIDIA GPU."}, mac)
    assert (fp8["level"], fp8["basis"]) == ("insufficient", "FP8 needs an NVIDIA GPU.")
    unknown = fit(1 * GIB, {}, None)
    assert unknown["level"] == "unknown" and unknown["basis"].startswith("Needs about")


def test_download_appears_in_my_models_and_validates(harness: Harness, hub: Path) -> None:
    add_tiny(harness)
    assert harness.client.post("/api/catalog/tiny/download", json={"variant": "tiny:bf16"}).status_code == 409
    row = download_tiny(harness)
    assert (row["kind"], row["availability"]["state"], row["deployment"]["state"], row["publisher"]) == (
        "base",
        "downloading",
        "not_deployed",
        "Test",
    )
    added = next(e for e in harness.client.get("/api/catalog").json()["entries"] if e["id"] == "tiny")["added"]
    assert added[0]["availability"]["state"] == "downloading"
    assert harness.worker(kinds=["download"]).run_once()
    detail = harness.client.get("/api/models/tiny").json()
    assert detail["availability"]["state"] == "available"
    assert detail["license_ack_by"] == "admin@example.com"
    assert (detail["parameters"], detail["context_tokens"]) == (round(len(FILES["model.safetensors"]) / 2), None)
    stored = Path(detail["storage_path"])
    assert all(hashlib.sha256((stored / name).read_bytes()).hexdigest() for name in FILES)
    (stored / "model.safetensors").unlink()
    assert rows(harness)["tiny"]["availability"]["state"] == "missing"


def test_delete_base_model_frees_its_files_once_nothing_uses_it(harness: Harness, hub: Path) -> None:
    add_tiny(harness)
    download_tiny(harness)
    assert harness.client.delete("/api/models/tiny").status_code == 409
    assert harness.worker(kinds=["download"]).run_once()
    stored = Path(harness.client.get("/api/models/tiny").json()["storage_path"])
    assert rows(harness)["tiny"]["size_bytes"] == sum(len(data) for data in FILES.values())
    harness.client.post("/api/models/tiny/deploy", json={"deployed": True})
    assert "undeploy it first" in harness.client.delete("/api/models/tiny").json()["detail"]
    harness.client.post("/api/models/tiny/deploy", json={"deployed": False})
    custom = harness.client.post(
        "/api/models",
        json={
            "dataset": blank_dataset(harness.client),
            "preset": "classify",
            "labels": ["billing", "bug"],
            "name": "Tickets",
            "base_model": "tiny",
        },
    ).json()
    assert "Tickets is trained on Tiny" in harness.client.delete("/api/models/tiny").json()["detail"]
    assert harness.client.delete(f"/api/models/{custom['slug']}").status_code == 202
    harness.settle()
    assert harness.client.delete("/api/models/tiny").status_code == 202
    harness.settle()
    assert not stored.exists() and "tiny" not in rows(harness)
    assert harness.client.get("/api/models/tiny").status_code == 404
    with harness.sessions() as session:
        deleted = session.query(AuditEvent).filter(AuditEvent.action == "model.delete").all()
        assert sorted((event.target, event.detail["kind"]) for event in deleted) == [
            (custom["slug"], "custom"),
            ("tiny", "base"),
        ]


def test_starting_a_download_or_an_import_is_audited_and_names_who_added_it(
    harness: Harness, hub: Path, tmp_path: Path
) -> None:
    add_tiny(harness)
    download_tiny(harness)
    folder = tmp_path / "base"
    folder.mkdir()
    for name, data in FILES.items():
        (folder / name).write_bytes(data)
    body = {"name": "Base One", "source_type": "folder", "location": str(folder)}
    assert harness.client.post("/api/models/import", json=body).status_code == 202
    with harness.sessions() as session:
        found = {event.action: event for event in session.query(AuditEvent)}
    assert (found["model.download"].target, found["model.download"].detail["repo"]) == ("tiny", REPO)
    assert (found["model.import"].target, found["model.import"].detail["source"]) == ("base-one", str(folder))
    for key, text in (("tiny", "started downloading"), ("base-one", "started importing")):
        page = harness.client.get(f"/api/models/{key}/overview").json()
        assert page["created_by"] == "admin@example.com"
        events = harness.client.get(f"/api/models/{key}/activity").json()["events"]
        assert [event["text"].startswith(text) for event in events] == [True]


def test_download_is_refused_when_the_model_disk_is_too_full(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_tiny(harness)
    monkeypatch.setattr("minibrain.storage.disk_space", lambda _path: Space(free=GIB // 2, total=GIB))
    response = harness.client.post("/api/catalog/tiny/download", json={"variant": "tiny:bf16", "accept_license": True})
    assert response.status_code == 409 and response.json()["detail"].startswith("Needs ")
    catalog = harness.client.get("/api/catalog").json()
    assert (catalog["store_free_bytes"], catalog["store_total_bytes"]) == (GIB // 2, GIB)


def test_checksum_mismatch_is_retried_not_trusted(harness: Harness, hub: Path) -> None:
    add_tiny(harness)
    (hub / REPO / "resolve" / REVISION / "model.safetensors").write_bytes(b"tampered" * 875)
    download_tiny(harness)
    harness.worker(kinds=["download"]).run_once()
    job = harness.client.get("/api/jobs?kind=download").json()["items"][0]
    assert job["status"] == "queued" and "failed validation" in (job["error"] or "")
    assert rows(harness)["tiny"]["availability"]["state"] == "downloading"


def test_gated_download_fails_with_the_fix_and_retries(harness: Harness, hub: Path, monkeypatch) -> None:
    add_tiny(harness, gated=True)
    response = harness.client.post("/api/catalog/tiny/download", json={"variant": "tiny:bf16", "accept_license": True})
    assert response.status_code == 409 and "set HF_TOKEN" in response.json()["detail"]
    monkeypatch.setenv("HF_TOKEN", "hf_test")
    download_tiny(harness)
    monkeypatch.delenv("HF_TOKEN")
    harness.worker(kinds=["download"]).run_once()
    failed = harness.client.get("/api/models/tiny").json()
    assert failed["availability"]["state"] == "not_downloaded"
    assert failed["activity"]["label"] == "Download failed" and "HF_TOKEN" in failed["error"]
    monkeypatch.setenv("HF_TOKEN", "hf_test")
    assert harness.client.post("/api/models/tiny/retry").json()["availability"]["state"] == "downloading"
    assert harness.worker(kinds=["download"]).run_once()
    assert rows(harness)["tiny"]["availability"]["state"] == "available"


def test_import_from_a_folder(harness: Harness, tmp_path: Path) -> None:
    folder = tmp_path / "corp-model"
    folder.mkdir()
    for name, data in FILES.items():
        (folder / name).write_bytes(data)
    body = {"name": "Corp LLM", "source_type": "folder", "location": str(folder), "tags": ["legal"]}
    row = harness.client.post("/api/models/import", json=body).json()
    assert (row["key"], row["availability"]["state"]) == ("corp-llm", "importing")
    assert row["imported_from"] == {"kind": "folder", "location": str(folder)}
    assert harness.worker(kinds=["import"]).run_once()
    detail = harness.client.get("/api/models/corp-llm").json()
    assert detail["availability"]["state"] == "available"
    assert {f["path"]: f["sha256"] for f in detail["files"]}["model.safetensors"] == manifest()[1]["sha256"]
    inferred = body | {"name": "Corp LLM 2", "source_type": None}
    assert harness.client.post("/api/models/import", json=inferred).json()["key"] == "corp-llm-2"
    assert harness.worker(kinds=["import"]).run_once()
    bad = harness.client.post("/api/models/import", json=body | {"name": "Empty", "location": str(tmp_path)}).json()
    harness.worker(kinds=["import"]).run_once()
    assert "config.json" in harness.client.get(f"/api/models/{bad['key']}").json()["error"]


def test_storage_sources_read_buckets_and_folders(tmp_path: Path) -> None:
    import fsspec

    memory = fsspec.filesystem("memory")
    for name, data in FILES.items():
        memory.pipe(f"/bucket/model/{name}", data)
    source = StorageSource("memory://bucket/model")
    assert [entry["path"] for entry in source.files()] == sorted(FILES)
    assert b"".join(source.chunks("tokenizer.json")) == FILES["tokenizer.json"]
    assert location_url("s3", "s3://bucket/x/") == "s3://bucket/x"
    assert location_url("folder", "~/models") == str(Path("~/models").expanduser())


LICENSED = {
    "license": "apache-2.0",
    "license_name": "Apache 2.0",
    "license_url": "https://www.apache.org/licenses/LICENSE-2.0",
}


def tiny_variant(revision: str = REVISION) -> dict[str, Any]:
    return {
        "id": "tiny:bf16",
        "label": "BF16",
        "format": "safetensors",
        "precision": "bf16",
        "repo": REPO,
        "revision": revision,
        "files": manifest(),
        "size_bytes": 1,
        "weights_bytes": 1,
        "runtimes": ["transformers"],
        "requires": {},
    }


def publish_catalogue(
    hub: Path,
    monkeypatch: pytest.MonkeyPatch,
    revision: str,
    newer: tuple[str, ...] = (),
    odd: tuple[dict[str, Any], ...] = (),
) -> None:
    variant = tiny_variant(revision)
    tiny = {"id": "tiny", "repo": REPO, "min_version": "0.1.0", "popularity": 7, "variants": [variant, *odd]}
    later = [tiny | {"id": key, "min_version": "99.0", "variants": [variant | {"id": f"{key}:bf16"}]} for key in newer]
    snapshot = {"snapshot": "9999-01-01.1", "entries": [item | LICENSED for item in [tiny, *later]]}
    (hub / "catalog.json").write_text(json.dumps(snapshot))
    monkeypatch.setenv("MINIBRAIN_CATALOG_URL", f"{os.environ['MINIBRAIN_HF_ENDPOINT']}/catalog.json")


def test_catalogue_sync_reads_our_url_and_keeps_pins(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_tiny(harness)
    download_tiny(harness)
    harness.worker(kinds=["download"]).run_once()
    publish_catalogue(hub, monkeypatch, "b" * 40, newer=("huge",))
    assert harness.client.post("/api/catalog/sync").status_code == 202
    assert harness.worker(kinds=["catalog_sync"]).run_once()
    found = harness.client.get("/api/catalog").json()
    assert found["catalog_check"]["outcome"] == "updated"
    assert found["catalog_check"]["text"].endswith("1 need a newer minibrain and stay out until you upgrade")
    assert "huge" not in [entry["id"] for entry in found["entries"]]
    row = rows(harness)["tiny"]
    assert row["update_available"] is True
    assert harness.client.get("/api/models/tiny").json()["revision"] == REVISION
    with harness.sessions() as session:
        entry = session.get(CatalogModel, "tiny")
        assert entry is not None and entry.popularity == 7
    assert harness.client.get("/api/catalog/settings").json() == {"daily_sync": False, "daily_sync_locked": None}


def test_my_models_shows_training_and_serving_independently(harness: Harness) -> None:
    create_on_data(harness)
    finish(harness, "eval", accuracy=0.4)
    deploy(harness)
    add_version(harness, "lora")
    claim = harness.claim(["train"])
    assert claim is not None
    harness.engine_ready(QWEN3_0_6B.key)
    progress = [{"kind": "event", "name": "train.step", "message": "", "data": {"progress": 0.65}}]
    harness.internal(f"/jobs/{claim['job_id']}/events", {"token": claim["token"], "events": progress})
    row = rows(harness)[SLUG]
    assert (row["activity"]["label"], row["activity"]["progress"]) == ("v1 training", 0.65)
    assert (row["deployment"]["label"], row["deployment"]["state"]) == ("v0 · Running", "running")
    assert row["availability"]["state"] == "none"
    harness.internal(f"/jobs/{claim['job_id']}/fail", {"token": claim["token"], "error": "oom", "retryable": False})
    assert rows(harness)[SLUG]["activity"] == {
        "state": "failed",
        "label": "Training failed",
        "kind": "train",
        "version": 1,
        "progress": None,
        "job_id": claim["job_id"],
    }
    harness.client.post(
        "/api/models",
        json={
            "dataset": blank_dataset(harness.client),
            "preset": "classify",
            "labels": ["billing", "bug"],
            "name": "Draft",
        },
    )
    assert rows(harness)["draft"]["activity"]["label"] == "v0 ready"
    harness.client.patch("/api/models/draft", json={"tags": ["x"]})
    assert rows(harness)["draft"]["tags"] == ["x"]


def test_ready_candidate_is_reported(harness: Harness) -> None:
    create_on_data(harness)
    finish(harness, "eval", accuracy=0.4)
    add_version(harness, "lora")
    finish(harness, "train")
    finish(harness, "eval", accuracy=0.9)
    row = rows(harness)[SLUG]
    assert (row["activity"]["label"], row["ready_version"], row["availability"]["state"]) == (
        "v1 ready",
        1,
        "available",
    )


def test_base_models_deploy_through_the_gateway(harness: Harness, tmp_path: Path) -> None:
    folder = tmp_path / "base"
    folder.mkdir()
    for name, data in FILES.items():
        (folder / name).write_bytes(data)
    harness.client.post(
        "/api/models/import", json={"name": "Base One", "source_type": "folder", "location": str(folder)}
    )
    harness.worker(kinds=["import"]).run_once()
    assert harness.client.post("/api/models/base-one/deploy", json={"deployed": True}).status_code == 200
    harness.engine_ready("base-one")
    headers = bearer(harness, ("base", "base-one"))
    models = harness.client.get("/v1/models", headers=headers).json()
    assert [model["id"] for model in models["data"]] == ["base-one"]
    chat = {
        "model": "base-one",
        "messages": [{"role": "system", "content": "Be brief"}, {"role": "user", "content": "Hi"}],
    }
    reply = harness.client.post("/v1/chat/completions", headers=headers, json=chat)
    assert reply.status_code == 200
    sent = harness.backend.requests[-1]
    assert sent.messages == chat["messages"] and sent.base.key == "base-one" and sent.base.path
    create_with_dataset(harness)
    other = bearer(harness)
    assert harness.client.post("/v1/chat/completions", headers=other, json=chat).status_code == 403
    tested = harness.client.post("/api/models/base-one/test", json={"text": "Hello"}).json()
    assert tested["output"] == "billing"
    assert rows(harness)["base-one"]["deployment"]["label"] == "Running"


def hf_folder(root: Path, revision: str | None = REVISION) -> Path:
    root.mkdir(parents=True)
    for name, data in FILES.items():
        (root / name).write_bytes(data)
    if revision is not None:
        meta = root / ".cache" / "huggingface" / "download"
        meta.mkdir(parents=True)
        (meta / "config.json.metadata").write_text(f"{revision}\netag\n1700000000\n")
    return root


def import_folder(harness: Harness, name: str, folder: Path, **extra: str) -> dict:
    body = {"name": name, "source_type": "folder", "location": str(folder), **extra}
    row = harness.client.post("/api/models/import", json=body).json()
    harness.worker(kinds=["import"]).run_once()
    return harness.client.get(f"/api/models/{row['key']}").json()


def test_hf_download_folder_is_verified_against_the_catalogue(harness: Harness, tmp_path: Path) -> None:
    add_tiny(harness)
    verified = import_folder(harness, "Tiny Copy", hf_folder(tmp_path / "hf"))
    assert (verified["verified"], verified["catalog_id"], verified["revision"]) == (True, "tiny", REVISION)
    assert verified["availability"]["state"] == "available"
    plain = import_folder(harness, "Plain", hf_folder(tmp_path / "plain", revision=None))
    assert (plain["verified"], plain["catalog_id"]) == (False, None)
    picked = import_folder(harness, "Picked", hf_folder(tmp_path / "picked", revision=None), variant_id="tiny:bf16")
    assert picked["verified"] is True
    tampered = hf_folder(tmp_path / "tampered")
    (tampered / "model.safetensors").write_bytes(b"other" * 1400)
    failed = import_folder(harness, "Tampered", tampered)
    assert "does not match the catalogue checksum" in failed["error"]


def test_import_rejects_pickle_and_incomplete_shards(harness: Harness, tmp_path: Path) -> None:
    pickle = tmp_path / "pickle"
    pickle.mkdir()
    (pickle / "config.json").write_text(json.dumps({"architectures": ["LlamaForCausalLM"]}))
    (pickle / "tokenizer.json").write_text("{}")
    (pickle / "pytorch_model.bin").write_bytes(b"not loaded")
    assert "pickle weights can run code" in import_folder(harness, "Pickle", pickle)["error"]
    sharded = hf_folder(tmp_path / "sharded", revision=None)
    index = {"weight_map": {"a": "model-00001-of-00002.safetensors", "b": "model-00002-of-00002.safetensors"}}
    (sharded / "model.safetensors.index.json").write_text(json.dumps(index))
    (sharded / "model-00001-of-00002.safetensors").write_bytes(b"shard")
    assert "missing model-00002-of-00002" in import_folder(harness, "Sharded", sharded)["error"]


def test_a_folder_with_broken_json_is_refused_once_with_the_file_named(harness: Harness, tmp_path: Path) -> None:
    broken = hf_folder(tmp_path / "broken", revision=None)
    (broken / "config.json").write_text("{not json")
    found = harness.client.post("/api/models/inspect", json={"location": str(broken)}).json()
    [causal] = [check for check in found["checks"] if check["label"] == "Causal language model"]
    assert not causal["ok"] and "config.json is not valid JSON" in causal["detail"]
    refused = import_folder(harness, "Broken", broken)
    assert "config.json is not valid JSON" in refused["error"]
    with harness.sessions() as session:
        job = session.scalars(select(Job).where(Job.kind == JobKind.IMPORT)).one()
        assert job.status == JobStatus.FAILED


def test_add_from_hugging_face_by_link_or_id(harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from minibrain.models.hubadd import HubAddError, parse_repo

    assert parse_repo("https://huggingface.co/Qwen/Qwen3-8B/tree/main") == "Qwen/Qwen3-8B"
    assert parse_repo(" Qwen/Qwen3-8B ") == "Qwen/Qwen3-8B"
    assert (publisher_of("meta-llama/Llama-3.1-8B"), publisher_of("someone/model"), publisher_of(None)) == (
        "Meta",
        None,
        None,
    )
    with pytest.raises(HubAddError):
        parse_repo("not a repo")
    api = hub / "api" / "models" / REPO
    config = {"model_type": "qwen3", "text_config": {"max_position_embeddings": 32768}}
    found = json.loads(api.read_text()) | {"config": config, "createdAt": "2025-04-27T08:00:00.000Z"}
    api.write_text(json.dumps(found))
    response = harness.client.post("/api/catalog/hub", json={"repo": f"{os.environ['MINIBRAIN_HF_ENDPOINT']}/{REPO}"})
    assert response.status_code == 201
    entry = response.json()
    assert (entry["origin"], entry["architecture"]) == ("hub", "qwen3")
    assert (entry["context_tokens"], entry["released"]) == (32768, "2025-04-27")
    assert entry["variants"][0]["revision"] == "b" * 40
    again = harness.client.post("/api/catalog/hub", json={"repo": REPO}).json()
    assert again["id"] == entry["id"]
    assert harness.client.delete(f"/api/catalog/{entry['id']}").status_code == 204
    assert harness.client.delete("/api/catalog/qwen3-0.6b").status_code == 409
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    assert harness.client.post("/api/catalog/hub", json={"repo": REPO}).status_code == 403


def test_any_architecture_can_be_added_from_the_hub(harness: Harness, hub: Path) -> None:
    added = harness.client.post("/api/catalog/hub", json={"repo": REPO})
    assert added.status_code == 201
    assert harness.client.post("/api/catalog/hub", json={"repo": "test/missing"}).status_code == 409


def test_inspect_reads_a_folder_before_importing(harness: Harness, tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "corp_model-v2"
    folder.mkdir()
    for name, data in FILES.items():
        (folder / name).write_bytes(data)
    found = harness.client.post("/api/models/inspect", json={"location": str(folder)}).json()
    assert (found["ok"], found["source_type"], found["name"], found["files"]) == (True, "folder", "corp model v2", 3)
    assert [check["ok"] for check in found["checks"]] == [True] * len(found["checks"])
    assert {check["label"] for check in found["checks"]} >= {"config.json", "Tokenizer"}
    assert found["fit"]["needed_bytes"] > 0 and found["train_fit"] is not None and found["quantized"] is None
    missing = harness.client.post("/api/models/inspect", json={"location": str(tmp_path / "gone")}).json()
    assert missing["problem_kind"] == "not_found"
    empty = harness.client.post("/api/models/inspect", json={"location": str(tmp_path)}).json()
    assert not empty["ok"] and "config.json" in empty["problem"]
    assert [check["label"] for check in empty["checks"] if not check["ok"]] == ["config.json", "Weights", "Tokenizer"]
    assert empty["problem_kind"] == "invalid"
    monkeypatch.delenv("MINIBRAIN_MODELS_S3_URL", raising=False)
    relative = harness.client.post("/api/models/inspect", json={"location": "models/qwen"}).json()
    assert "absolute folder path" in relative["problem"]
    monkeypatch.setenv("MINIBRAIN_MODELS_S3_URL", "s3://bucket/models")
    bucket = harness.client.post("/api/models/inspect", json={"location": "qwen"}).json()
    assert (bucket["source_type"], bucket["resolved"]) == ("s3", "s3://bucket/models/qwen")


def test_a_custom_model_can_start_on_a_base_that_is_still_importing(harness: Harness, tmp_path: Path) -> None:
    folder = tmp_path / "corp"
    folder.mkdir()
    for name, data in FILES.items():
        (folder / name).write_bytes(data)
    base = harness.client.post("/api/models/import", json={"name": "Corp base", "location": str(folder)}).json()
    created = harness.client.post(
        "/api/models",
        json={
            "dataset": blank_dataset(harness.client),
            "preset": "classify",
            "labels": ["billing", "bug"],
            "name": "On corp",
            "base_model": base["key"],
        },
    )
    assert created.status_code == 201
    pending = harness.client.post("/api/models/on-corp/versions", json={"kind": "prompt"})
    assert pending.status_code == 409 and "still being imported" in pending.json()["detail"]
    harness.worker(kinds=["import"]).run_once()
    trained = harness.client.post("/api/models/on-corp/versions", json={"kind": "lora"})
    assert "has no saved version yet" in trained.json()["detail"]
    missing = harness.client.post(
        "/api/models",
        json={
            "dataset": blank_dataset(harness.client),
            "preset": "classify",
            "labels": ["billing", "bug"],
            "name": "Nowhere",
            "base_model": "nope",
        },
    )
    assert missing.status_code == 409


def test_a_quantized_base_serves_but_is_not_trained(harness: Harness, tmp_path: Path) -> None:
    folder = tmp_path / "corp-fp8"
    folder.mkdir()
    for name, data in FILES.items():
        (folder / name).write_bytes(data)
    config = {"architectures": ["Qwen3ForCausalLM"], "quantization_config": {"quant_method": "fp8"}}
    (folder / "config.json").write_text(json.dumps(config))
    base = harness.client.post("/api/models/import", json={"name": "Corp FP8", "location": str(folder)}).json()
    harness.worker(kinds=["import"]).run_once()
    assert (
        harness.client.post(
            "/api/models",
            json={
                "dataset": blank_dataset(harness.client),
                "preset": "classify",
                "labels": ["billing", "bug"],
                "name": "On FP8",
                "base_model": base["key"],
            },
        ).status_code
        == 201
    )
    trained = harness.client.post("/api/models/on-fp8/versions", json={"kind": "lora"})
    assert trained.status_code == 409
    assert trained.json()["detail"] == "Corp FP8 is FP8, which serves only. Switch to a full-precision base to train."


def test_hub_entries_name_their_quantization() -> None:
    from minibrain.models.hubadd import describe

    info = {"sha": "c" * 40, "siblings": [{"rfilename": "model.safetensors", "size": 10}]}
    plain = describe(REPO, info, {"torch_dtype": "bfloat16"})["variants"][0]
    fp8 = describe(REPO, info, {"torch_dtype": "bfloat16", "quantization_config": {"quant_method": "fp8"}})
    assert (plain["precision"], fp8["variants"][0]["precision"]) == ("bfloat16", "fp8")


def test_a_custom_model_shows_its_base_download(harness: Harness, hub: Path) -> None:
    add_tiny(harness)
    download_tiny(harness)
    created = harness.client.post(
        "/api/models",
        json={
            "dataset": blank_dataset(harness.client),
            "preset": "classify",
            "labels": ["billing", "bug"],
            "name": "Tickets",
            "base_model": "tiny",
        },
    )
    assert created.status_code == 201, created.text
    assert rows(harness)["tickets"]["availability"]["state"] == "downloading"
    assert harness.worker(kinds=["download"]).run_once()
    assert rows(harness)["tickets"]["availability"]["state"] == "none"


def test_demo_starts_its_base_download_once(harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("minibrain.storage.disk_space", lambda _path: Space(free=100 * GIB, total=200 * GIB))
    first = harness.client.post("/api/demo-data", json={"datasets": False, "model": True, "accept_license": True})
    assert first.status_code == 201, first.text
    model = first.json()["model"]
    assert (model["base_name"], model["download_bytes"] > GIB) == ("Qwen3 0.6B", True)
    assert rows(harness)["qwen3-0.6b"]["availability"]["state"] == "downloading"
    second = harness.client.post("/api/demo-data", json={"datasets": False, "model": True}).json()["model"]
    assert (second["name"], second["download_bytes"]) == ("Demo travel intents 2", None)


def test_the_demo_downloads_its_base_only_once_its_licence_is_accepted(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("minibrain.storage.disk_space", lambda _path: Space(free=100 * GIB, total=200 * GIB))
    assert harness.client.get("/api/catalog").json()["demo_base"] == "qwen3-0.6b"
    refused = harness.client.post("/api/demo-data", json={"datasets": False, "model": True})
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "The demo needs Qwen3 0.6B, which is not on this install. "
        "Review and accept the Apache 2.0 before downloading Qwen3 0.6B"
    )
    assert harness.client.get("/api/models", params={"kind": "custom"}).json() == []
    assert "qwen3-0.6b" not in rows(harness)
    unaccepted = {"datasets": False, "model": True, "accept_license": False}
    assert harness.client.post("/api/demo-data", json=unaccepted).status_code == 409
    accepted = {"datasets": False, "model": True, "accept_license": True}
    assert harness.client.post("/api/demo-data", json=accepted).status_code == 201
    assert harness.client.get("/api/models/qwen3-0.6b").json()["license_ack_by"] == "admin@example.com"


def test_the_catalogue_defaults_to_getminibrain_com_and_follows_the_offline_switch(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MINIBRAIN_CATALOG_URL", raising=False)
    found = harness.client.get("/api/catalog").json()
    assert (found["catalog_url"], found["catalog_refusal"]) == ("https://getminibrain.com/catalog/v2.json", None)
    endpoints = harness.client.get("/api/system/install").json()["network"]["endpoints"]
    catalogue = next(item for item in endpoints if item["name"] == "Catalogue updates")
    assert (catalogue["url"], catalogue["allowed"]) == ("https://getminibrain.com/catalog/v2.json", True)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    refused = harness.client.post("/api/catalog/sync")
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "MINIBRAIN_OFFLINE=1 keeps this install from reaching the catalogue on getminibrain.com; "
        "the catalogue bundled with this release stays in use"
    )


def test_an_unreachable_catalogue_is_a_calm_check_with_the_bundled_one_in_use(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MINIBRAIN_CATALOG_URL", f"{os.environ['MINIBRAIN_HF_ENDPOINT']}/missing/catalog.json")
    before = len(harness.client.get("/api/catalog").json()["entries"])
    assert harness.client.post("/api/catalog/sync").status_code == 202
    assert harness.worker(kinds=["catalog_sync"]).run_once()
    found = harness.client.get("/api/catalog").json()
    assert found["sync_job"]["status"] == "succeeded" and len(found["entries"]) == before
    host = os.environ["MINIBRAIN_HF_ENDPOINT"].split("//")[1].split(":")[0]
    assert found["catalog_check"]["outcome"] == "unreachable"
    assert found["catalog_check"]["text"] == (
        f"The catalogue at {host} could not be reached; the catalogue bundled with this release stays in use"
    )


def test_a_synced_catalogue_entry_needs_a_licence() -> None:
    entry = {"id": "tiny", "repo": REPO, "min_version": "0.1.0", "variants": []}
    with pytest.raises(FinalError, match="Catalogue entry tiny lacks license, license_name, license_url"):
        validate({"snapshot": "1", "entries": [entry]})
    with pytest.raises(FinalError, match=r"Catalogue entry tiny lacks license_name$"):
        validate({"snapshot": "1", "entries": [entry | LICENSED | {"license_name": " "}]})
    assert validate({"snapshot": "1", "entries": [entry | LICENSED]}) == [entry | LICENSED]


def catalogue_entry(key: str, *variants: Any, **fields: Any) -> dict[str, Any]:
    listed = list(variants) or [tiny_variant() | {"id": f"{key}:bf16"}]
    return {"id": key, "repo": REPO, "min_version": "0.1.0", "variants": listed} | LICENSED | fields


def test_a_synced_catalogue_skips_variants_this_release_cannot_read_and_keeps_the_rest() -> None:
    good = tiny_variant()
    odd = [
        good | {"id": "tiny:exl3", "format": "exl3"},
        good | {"id": "tiny:nested", "format": "gguf", "files": [{"path": "a/b/model.gguf", "size": 1}]},
        good | {"id": "tiny:sharded", "files": {"shards": 2}},
        good | {"id": "tiny:sized", "size_bytes": "1 GB"},
        {"id": "tiny:bare", "label": "Bare"},
        ["tiny", "q4"],
    ]
    kept, skipped = readable([catalogue_entry("tiny", good, *odd)], Version("0.2.1"))
    assert kept == [catalogue_entry("tiny", good)]
    assert [name for name, _ in skipped] == [
        "tiny:exl3",
        "tiny:nested",
        "tiny:sharded",
        "tiny:sized",
        "tiny:bare",
        "tiny variant 7",
    ]
    assert skipped[0][1] == "has format 'exl3', which this release cannot run"
    assert skipped[4][1].startswith("lacks format, precision, repo, revision")


def test_a_synced_catalogue_ignores_fields_this_release_does_not_know() -> None:
    variant = tiny_variant() | {"layout": {"experts": 64}}
    entry = catalogue_entry("tiny", variant, modalities=["text", "image"], future={"anything": True})
    assert readable([entry], Version("0.2.1")) == ([entry], [])


def test_a_synced_catalogue_skips_what_needs_a_newer_release() -> None:
    future = tiny_variant() | {"id": "tiny:q4", "format": "gguf", "files": [{"path": "Q4/m.gguf", "size": 1}]}
    entries = [
        catalogue_entry("tiny", tiny_variant(), future | {"min_version": "0.3.0"}),
        catalogue_entry("later", min_version="0.3.0", variants={"form": "unknown"}),
        catalogue_entry("now", min_version="0.2.1"),
    ]
    kept, skipped = readable(entries, Version("0.2.1"))
    assert [entry["id"] for entry in kept] == ["tiny", "now"]
    assert kept[0]["variants"] == [tiny_variant()]
    assert skipped == [("tiny:q4", "needs minibrain 0.3.0 or newer"), ("later", "needs minibrain 0.3.0 or newer")]
    assert [entry["id"] for entry in readable(entries, Version("0.3.0"))[0]] == ["tiny", "now"]
    assert readable(entries, Version("0.3.0"))[1] == [("later", "has variants in a form this release cannot read")]


def test_a_synced_catalogue_skips_entries_it_cannot_read_and_keeps_the_rest() -> None:
    entries = [
        "tiny",
        catalogue_entry("unlicensed", license=""),
        catalogue_entry("../planted"),
        catalogue_entry("typed", popularity="many"),
        catalogue_entry("dated", min_version="soon"),
        catalogue_entry("hollow", tiny_variant() | {"format": "exl3"}),
        catalogue_entry("fine"),
    ]
    kept, skipped = readable(entries, Version("0.2.1"))
    assert [entry["id"] for entry in kept] == ["fine"]
    assert skipped == [
        ("entry 1", "is not an entry this release can read"),
        ("unlicensed", "lacks license"),
        ("../planted", "has id '../planted', which this release does not accept"),
        ("typed", "has popularity in a form this release cannot read"),
        ("dated", "has min_version 'soon', not a version"),
        ("tiny:bf16", "has format 'exl3', which this release cannot run"),
    ]


def test_a_catalogue_sync_keeps_the_entries_it_reads_when_one_variant_is_unreadable(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_tiny(harness)
    odd = tiny_variant() | {"id": "tiny:q4", "format": "gguf", "files": [{"path": "q4/deep/m.gguf", "size": 1}]}
    publish_catalogue(hub, monkeypatch, "b" * 40, newer=("huge",), odd=(odd,))
    assert harness.client.post("/api/catalog/sync").status_code == 202
    assert harness.worker(kinds=["catalog_sync"]).run_once()
    found = harness.client.get("/api/catalog").json()
    assert found["catalog_check"]["outcome"] == "updated"
    assert found["catalog_check"]["text"].endswith("2 need a newer minibrain and stay out until you upgrade")
    tiny = next(entry for entry in found["entries"] if entry["id"] == "tiny")
    assert [variant["id"] for variant in tiny["variants"]] == ["tiny:bf16"]
    with harness.sessions() as session:
        job = session.scalars(select(Job).where(Job.kind == JobKind.CATALOG_SYNC)).one()
        assert job.result is not None and job.result["skipped"] == ["tiny:q4", "huge"]


def test_demo_needing_a_download_offline_creates_nothing(
    harness: Harness, hub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("minibrain.api.catalog.cached_fully", lambda _variant: False)
    monkeypatch.setenv("MINIBRAIN_OFFLINE", "1")
    response = harness.client.post("/api/demo-data", json={"model": True, "accept_license": True})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail.startswith("The demo needs Qwen3 0.6B, which is not on this install.") and "Offline" in detail
    assert harness.client.get("/api/models", params={"kind": "custom"}).json() == []
    assert harness.client.get("/api/datasets").json() == []
