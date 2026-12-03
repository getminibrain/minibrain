import json
from collections.abc import Iterator
from typing import Any

import pytest

from minibrain.data.demo_data import document_rows, find_demo
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder, fake_embedder, install_embedder

SLUG = "handbook"
FILE = "demo_hr_policies.jsonl"
INDEX = f"/api/models/{SLUG}/index"
TITLES = ["Annual leave", "Expenses", "Hybrid working", "Parental leave", "Sickness absence"]


@pytest.fixture
def embedder() -> Iterator[FakeEmbedder]:
    with fake_embedder() as found:
        yield found


def answerer(harness: Harness) -> None:
    install_embedder(harness.sessions)
    created = harness.client.post("/api/models", json={"name": "Handbook", "preset": "answer"})
    assert created.status_code == 201, created.text


def index(harness: Harness) -> dict[str, Any]:
    found = harness.client.get(INDEX)
    assert found.status_code == 200, found.text
    return found.json()


def add_demo_documents(harness: Harness) -> dict[str, Any]:
    added = harness.client.post(f"/api/demo-data/{FILE}")
    assert added.status_code == 201, added.text
    return added.json()


def test_the_demo_documents_are_small_invented_markdown_files() -> None:
    demo = find_demo(FILE)
    files = sorted(demo.path.glob("*.md"))
    assert (demo.documents, demo.task, demo.rows, len(files)) == (True, "Answer", 5, 5)
    assert all(1_000 < path.stat().st_size < 4_000 for path in files)
    assert all("fictional" in path.read_text() for path in files)
    rows = [json.loads(line) for line in document_rows(demo.path).decode().splitlines()]
    assert sorted(row["title"] for row in rows) == TITLES
    assert [row["file"] for row in rows] == [path.name for path in files]
    assert all(row["text"].startswith(f"# {row['title']}") for row in rows)


def test_data_add_lists_the_documents_and_adds_them_as_one_demo_source(harness: Harness) -> None:
    listed = {item["file"]: item for item in harness.client.get("/api/demo-data").json()}
    assert (listed[FILE]["documents"], listed[FILE]["rows"], listed[FILE]["task"]) == (True, 5, "Answer")
    assert listed["demo_travel_intents.jsonl"]["documents"] is False
    source = add_demo_documents(harness)
    assert (source["name"], source["demo"], source["rows"]) == (FILE, True, 5)
    assert [column["name"] for column in source["columns"]] == ["file", "title", "text"]
    assert harness.client.post(f"/api/demo-data/{FILE}").json()["id"] == source["id"]


def test_an_answer_model_indexes_the_demo_documents_and_keeps_them_through_removal(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    answerer(harness)
    assert index(harness)["demo_documents"] is None
    missing = harness.client.post(f"{INDEX}/demo-documents")
    assert missing.status_code == 404
    assert missing.json()["detail"] == (
        "the demo documents are not on this install: add them under Data, Add, Demo data"
    )
    source = add_demo_documents(harness)
    offered = index(harness)["demo_documents"]
    assert (offered["source_id"], offered["name"], offered["documents"]) == (source["id"], "Demo HR policies", 5)
    added = harness.client.post(f"{INDEX}/demo-documents")
    assert added.status_code == 201, added.text
    [read] = added.json()["sources"]
    assert (read["kind"], read["source_id"], read["text"], read["title"], read["key"]) == (
        "table",
        source["id"],
        "text",
        "title",
        "file",
    )
    assert added.json()["demo_documents"] is None
    assert harness.client.post(f"{INDEX}/demo-documents").status_code == 409
    started = harness.client.post(f"{INDEX}/sync")
    assert started.status_code == 200, started.text
    assert harness.app.state.indexer.run_once()
    assert (index(harness)["documents"], index(harness)["sync_error"]) == (5, None)
    documents = harness.client.get(f"{INDEX}/documents").json()["items"]
    assert sorted(item["title"] for item in documents) == TITLES
    found = harness.client.post(f"{INDEX}/search", json={"query": "How many days of annual leave do I get?"})
    assert found.json()["hits"][0]["title"] == "Annual leave"
    refused = harness.client.delete(f"/api/sources/{source['id']}")
    assert refused.status_code == 409
    assert refused.json()["detail"] == f"{FILE} is read by the index of Handbook; remove it from that index first"
    preview = harness.client.get("/api/demo-data/removal").json()
    assert preview["removed"] == []
    assert [(item["kind"], item["name"], item["models"], item["reason"]) for item in preview["kept"]] == [
        ("source", FILE, ["Handbook"], f"{FILE} is used by the index of Handbook")
    ]
    assert harness.client.delete("/api/demo-data").json()["kept"] == preview["kept"]
    assert index(harness)["documents"] == 5


def test_removed_demo_documents_are_no_longer_offered(harness: Harness) -> None:
    answerer(harness)
    add_demo_documents(harness)
    assert index(harness)["demo_documents"] is not None
    removed = harness.client.delete("/api/demo-data").json()
    assert [(item["kind"], item["name"]) for item in removed["removed"]] == [("source", FILE)]
    assert index(harness)["demo_documents"] is None
    assert harness.client.post(f"{INDEX}/demo-documents").status_code == 404
