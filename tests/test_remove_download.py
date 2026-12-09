from pathlib import Path
from typing import Any

import pytest

from minibrain.auth.roles import Role
from minibrain.models.hardware import GIB
from minibrain.policy import PREFIX
from minibrain.registry.models import JobKind
from minibrain.registry.settings_store import write
from minibrain.retrieval.embedders import DEFAULT_EMBEDDER
from minibrain.storage import Space
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder
from tests.test_retrieval import DOCUMENTS, SLUG, create_answerer, sync, upload
from tests.test_teardown import BASE, add_base, add_custom, row

EMBEDDER_NAME = "Granite Embedding 30M English"


def removal(harness: Harness, key: str) -> dict[str, Any]:
    found = harness.client.get(f"/api/models/{key}/removal")
    assert found.status_code == 200, found.text
    return found.json()


def catalogue_entry(harness: Harness, key: str) -> dict[str, Any]:
    entries = harness.client.get("/api/catalog").json()["entries"]
    return next(entry for entry in entries if entry["id"] == key)


def finish_download(harness: Harness) -> str:
    claim = harness.claim([JobKind.DOWNLOAD])
    assert claim is not None
    folder = Path(claim["params"]["out"])
    for entry in claim["params"]["files"]:
        target = folder / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as stream:
            stream.truncate(entry["size"])
    finished = {"token": claim["token"], "result": {"files": claim["params"]["files"]}, "outputs": {}}
    assert harness.internal(f"/jobs/{claim['job_id']}/complete", finished).status_code == 204
    return str(claim["params"]["base_model_id"])


def download(harness: Harness, key: str) -> str:
    variant = catalogue_entry(harness, key)["variants"][0]["id"]
    body = {"variant": variant, "accept_license": True}
    started = harness.client.post(f"/api/catalog/{key}/download", json=body)
    assert started.status_code == 202, started.text
    return finish_download(harness)


@pytest.fixture
def downloads(monkeypatch: pytest.MonkeyPatch, harness: Harness) -> None:
    monkeypatch.setattr("minibrain.api.catalog.cached_fully", lambda _variant: True)
    monkeypatch.setattr("minibrain.storage.disk_space", lambda _path: Space(free=100 * GIB, total=200 * GIB))
    with harness.sessions() as session:
        write(session, f"{PREFIX}model_sources", "any")
        session.commit()


def test_removal_names_everything_that_needs_the_base_and_refuses_until_nothing_does(harness: Harness) -> None:
    add_base(harness)
    foo = add_custom(harness, "Foo")
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": True}).status_code == 200
    found = removal(harness, BASE)
    assert (found["deployed"], found["embedding"], found["indexes"]) == (True, False, [])
    assert found["models"] == [{"key": foo, "name": "Foo", "live": False}]
    assert found["refusal"] == "Tiny is deployed; undeploy it first; Foo is built on it; delete them first"
    refused = harness.client.delete(f"/api/models/{BASE}")
    assert refused.status_code == 409 and row(harness, BASE, "base") is not None
    assert harness.client.post(f"/api/models/{BASE}/deploy", json={"deployed": False}).status_code in (200, 202)
    harness.settle()
    assert harness.client.delete(f"/api/models/{foo}").status_code == 202
    harness.settle()
    assert removal(harness, BASE)["refusal"] is None
    assert harness.client.delete(f"/api/models/{BASE}").status_code == 202
    harness.settle()
    assert row(harness, BASE, "base") is None


def test_only_an_admin_sees_what_removing_a_base_affects(harness: Harness) -> None:
    add_base(harness)
    for role in (Role.VIEWER, Role.BUILDER):
        assert harness.person(role).get(f"/api/models/{BASE}/removal").status_code == 403


def test_an_embedding_model_names_its_indexes_and_they_keep_their_documents(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    create_answerer(harness)
    upload(harness, DOCUMENTS)
    synced = sync(harness)
    assert synced["documents"] == 3 and synced["chunks"] > 0
    found = removal(harness, DEFAULT_EMBEDDER)
    assert found["embedding"] is True and found["refusal"] is None and found["models"] == []
    assert found["indexes"] == [
        {"model": SLUG, "name": "Handbook", "documents": 3, "chunks": synced["chunks"]},
    ]
    assert harness.client.delete(f"/api/models/{DEFAULT_EMBEDDER}").status_code == 202
    harness.settle()
    index = harness.client.get(f"/api/models/{SLUG}/index").json()
    assert (index["documents"], index["chunks"]) == (3, synced["chunks"])
    assert (index["embedder"]["key"], index["embedder"]["state"]) == (DEFAULT_EMBEDDER, "missing")


def test_a_running_index_sync_holds_its_embedding_model(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    upload(harness, DOCUMENTS)
    assert harness.client.post(f"/api/models/{SLUG}/index/sync").status_code == 200
    found = removal(harness, DEFAULT_EMBEDDER)
    assert [job["kind"] for job in found["jobs"]] == [JobKind.INDEX_SYNC]
    assert found["refusal"] == "1 job needs it; wait for it or cancel it"
    refused = harness.client.delete(f"/api/models/{DEFAULT_EMBEDDER}")
    assert refused.status_code == 409
    assert refused.json()["detail"].startswith("Handbook syncs an index with granite embedding 30m english")
    assert harness.app.state.indexer.run_once()
    assert removal(harness, DEFAULT_EMBEDDER)["refusal"] is None


def test_downloading_a_removed_model_again_keeps_its_name_so_its_indexes_search_again(
    harness: Harness, embedder: FakeEmbedder, downloads: None
) -> None:
    assert download(harness, DEFAULT_EMBEDDER) == DEFAULT_EMBEDDER
    create_answerer(harness)
    assert harness.client.get(f"/api/models/{SLUG}/index").json()["embedder"]["state"] == "ready"
    assert harness.client.delete(f"/api/models/{DEFAULT_EMBEDDER}").status_code == 202
    harness.settle()
    assert catalogue_entry(harness, DEFAULT_EMBEDDER)["added"] == []
    assert harness.client.get(f"/api/models/{SLUG}/index").json()["embedder"]["state"] == "missing"
    assert download(harness, DEFAULT_EMBEDDER) == DEFAULT_EMBEDDER
    assert harness.client.get(f"/api/models/{SLUG}/index").json()["embedder"]["state"] == "ready"


def test_a_base_being_removed_reads_as_removing_in_the_catalogue(
    harness: Harness, embedder: FakeEmbedder, downloads: None
) -> None:
    download(harness, DEFAULT_EMBEDDER)
    assert harness.client.delete(f"/api/models/{DEFAULT_EMBEDDER}").status_code == 202
    added = catalogue_entry(harness, DEFAULT_EMBEDDER)["added"]
    assert [item["removing"] for item in added] == [True]
    harness.settle()
    assert catalogue_entry(harness, DEFAULT_EMBEDDER)["added"] == []
