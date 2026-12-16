import json
import random
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from minibrain.auth.roles import Role
from minibrain.registry.models import BaseModel, IndexChunk, IndexDocument, JobKind, ModelIndex
from minibrain.retrieval import index as retrieval_index
from minibrain.retrieval.chunks import CHUNK_CHARACTERS, chunk, readable
from minibrain.retrieval.search import EVERYTHING, Access, Passage, Snapshot
from minibrain.tasks.sources import Source, cited, fitted, rendered
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder, fake_embedder, install_embedder
from tests.test_extract import dataset_of

SLUG = "handbook"
WIDER = "wider-embedder"

DOCUMENTS = {
    "leave.md": "# Leave policy\n\nStaff get 25 days of paid annual leave each year. Five unused days carry over.",
    "expenses.md": "# Expenses\n\nClaim travel expenses within 30 days in the finance portal. Keep every receipt.",
    "vpn.html": "<html><head><title>VPN access</title><style>p{}</style></head><body><p>Connect to the VPN with "
    "the authenticator app before you open internal tools.</p></body></html>",
}
SALARIES = "# Salary bands\n\nEngineer band 3 pays between 60,000 and 75,000 pounds a year."

QUESTIONS = [
    ("How many days of annual leave do staff get?", "Staff get 25 days of paid annual leave each year [1]."),
    ("How long do I have to claim travel expenses?", "Claim travel expenses within 30 days [1]."),
    ("What do I need before using the VPN?", "Connect with the authenticator app first [1]."),
    ("Can unused leave carry over?", "Five unused days carry over [1]."),
    ("Where do I claim expenses?", "In the finance portal [1]."),
]


def passages(texts: dict[str, tuple[str, tuple[str, ...]]], embedder: FakeEmbedder) -> Snapshot:
    found = [
        Passage(index, index, title, f"{title}.md", labels, 0, text)
        for index, (title, (text, labels)) in enumerate(texts.items())
    ]
    vectors = embedder.documents([f"{item.title}\n{item.text}" for item in found])
    return Snapshot.of(found, vectors)


def questions_csv(rounds: int = 4) -> bytes:
    rows = [
        {"question": f"{question} ({index})", "answer": answer}
        for index in range(rounds)
        for question, answer in QUESTIONS
    ]
    return "\n".join(json.dumps(row) for row in rows).encode() + b"\n"


def create_answerer(harness: Harness) -> dict[str, Any]:
    install_embedder(harness.sessions)
    dataset = dataset_of(harness, "questions.jsonl", questions_csv())
    created = harness.client.post("/api/models", json={"name": "Handbook", "preset": "answer", "dataset": dataset})
    assert created.status_code == 201, created.text
    return created.json()


def upload(harness: Harness, files: dict[str, str], groups: str = "") -> dict[str, Any]:
    sent = [("files", (name, text.encode(), "text/plain")) for name, text in files.items()]
    found = harness.client.post(f"/api/models/{SLUG}/index/files", files=sent, data={"access_groups": groups})
    assert found.status_code == 201, found.text
    return found.json()


def sync(harness: Harness) -> dict[str, Any]:
    started = harness.client.post(f"/api/models/{SLUG}/index/sync")
    assert started.status_code == 200, started.text
    assert harness.app.state.indexer.run_once()
    return harness.client.get(f"/api/models/{SLUG}/index").json()


def test_chunks_stay_under_the_size_and_overlap() -> None:
    sentence = "The quick brown fox jumps over the lazy dog near the river bank. "
    text = sentence * 80
    pieces = chunk(text)
    assert len(pieces) > 1
    assert all(len(piece.text) <= CHUNK_CHARACTERS for piece in pieces)
    assert all(text[piece.start : piece.start + 10] == piece.text[:10] for piece in pieces)
    assert pieces[1].start < pieces[0].start + len(pieces[0].text)
    assert pieces[-1].text.endswith("river bank.")
    long_word = "x" * 3000
    assert [len(piece.text) for piece in chunk(long_word)] == [1200, 1200, 600]
    assert chunk("   \n\n  ") == []


def test_documents_read_as_text_with_a_title() -> None:
    page = readable("guides/vpn.html", DOCUMENTS["vpn.html"])
    assert page.title == "VPN access"
    assert "authenticator app" in page.text and "<p>" not in page.text and "p{}" not in page.text
    notes = readable("leave.md", DOCUMENTS["leave.md"])
    assert notes.title == "Leave policy"
    assert readable("notes/plain.txt", "no heading here").title == "plain.txt"


def test_hybrid_search_ranks_by_words_and_meaning(embedder: FakeEmbedder) -> None:
    snapshot = passages(
        {
            "Leave": (DOCUMENTS["leave.md"], ()),
            "Expenses": (DOCUMENTS["expenses.md"], ()),
            "VPN": ("Connect to the VPN with the authenticator app before you open internal tools.", ()),
            "Salaries": (SALARIES, ("hr",)),
        },
        embedder,
    )
    query = "how many days of annual leave"
    hits = snapshot.search(embedder.queries([query])[0], query, EVERYTHING, 3)
    assert hits[0].passage.title == "Leave"
    assert hits[0].score == 1.0 and hits[0].lexical > 0 and hits[0].relevant(0.6)
    assert [hit.score for hit in hits] == sorted((hit.score for hit in hits), reverse=True)
    vpn = snapshot.search(embedder.queries(["authenticator"])[0], "authenticator", EVERYTHING, 1)
    assert vpn[0].passage.title == "VPN"


def test_access_groups_hide_chunks_from_callers_outside_them(embedder: FakeEmbedder) -> None:
    snapshot = passages({"Salaries": (SALARIES, ("hr",)), "Leave": (DOCUMENTS["leave.md"], ())}, embedder)
    query = "engineer band salary pounds"
    vector = embedder.queries([query])[0]
    assert {hit.passage.title for hit in snapshot.search(vector, query, Access(), 5)} == {"Leave"}
    assert snapshot.search(vector, query, Access(groups=frozenset({"hr"})), 5)[0].passage.title == "Salaries"
    assert snapshot.search(vector, query, EVERYTHING, 5)[0].passage.title == "Salaries"
    narrowed = EVERYTHING.narrowed(["sales"])
    assert {hit.passage.title for hit in snapshot.search(vector, query, narrowed, 5)} == {"Leave"}
    assert Access(groups=frozenset({"hr"})).narrowed(["hr", "it"]) == Access(groups=frozenset({"hr"}))
    assert Access(groups=frozenset({"hr"})).narrowed(None).groups == {"hr"}
    hidden = passages({"Salaries": (SALARIES, ("hr",))}, embedder)
    assert hidden.search(vector, query, Access(), 5) == []


def test_sources_fit_the_token_budget_and_citations_are_read() -> None:
    found = [Source(0, f"Doc {index}", f"doc{index}.md", index, "word " * 200) for index in range(6)]
    kept = fitted(found, budget=600, most=5)
    assert [source.number for source in kept] == [1, 2]
    assert len(fitted(found, budget=100_000, most=3)) == 3
    assert fitted(found, budget=10, most=3) == []
    assert rendered(kept).startswith("Sources:\n\n[1] Doc 0\n")
    assert cited("Yes [2]. Also [1, 3] and [9].", 3) == [1, 2, 3]


def test_an_answer_model_waits_for_its_index_then_scores_with_sources(harness: Harness, embedder: FakeEmbedder) -> None:
    created = create_answerer(harness)
    assert created["preset"] == "answer"
    index = harness.client.get(f"/api/models/{SLUG}/index").json()
    assert (index["retrieval"], index["embedder"]["state"], index["synced_at"]) == ("on", "ready", None)
    versions = harness.client.get(f"/api/models/{SLUG}/versions").json()
    assert (versions[0]["status"], versions[0]["shots"]) == ("ready", 0)
    assert harness.claim([JobKind.EVAL]) is None
    refused = harness.client.post(f"/api/models/{SLUG}/index/sync")
    assert refused.status_code == 409 and "add a source" in refused.json()["detail"]
    upload(harness, DOCUMENTS)
    upload(harness, {"salaries.md": SALARIES}, groups="hr, finance")
    status = sync(harness)
    assert (status["documents"], status["chunks"], status["sync_error"]) == (4, 4, None), (
        status["sources"],
        status["problems"],
    )
    assert status["synced_at"] is not None and status["job"]["status"] == "succeeded"
    assert [source["documents"] for source in status["sources"]] == [3, 1]
    assert status["sources"][1]["access_groups"] == ["finance", "hr"]
    claim = harness.claim([JobKind.EVAL])
    assert claim is not None
    sources = claim["params"]["sources"]
    assert set(sources) == {"golden", "eval"}
    first = sources["eval"][0]
    assert first and first[0]["number"] == 1 and first[0]["document"]
    assert "Sources:" not in claim["params"]["prompting"]["instructions"]


def test_sync_only_embeds_changed_documents_and_drops_removed_ones(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    upload(harness, {name: text for name, text in DOCUMENTS.items() if name != "expenses.md"})
    finance = upload(harness, {"expenses.md": DOCUMENTS["expenses.md"]}, "finance")["sources"][-1]
    first = sync(harness)
    assert first["documents"] == 3
    before = embedder.embedded
    again = sync(harness)
    assert embedder.embedded == before and again["documents"] == 3
    upload(harness, {"leave.md": DOCUMENTS["leave.md"].replace("25 days", "28 days")})
    sync(harness)
    assert embedder.embedded == before + 1
    assert finance["access_groups"] == ["finance"]
    removed = harness.client.delete(f"/api/models/{SLUG}/index/sources/{finance['id']}")
    assert removed.status_code == 200
    final = sync(harness)
    assert (final["documents"], final["chunks"]) == (2, 2)
    with harness.sessions() as session:
        titles = {row.title for row in session.query(IndexDocument).all()}
        texts = [row.text for row in session.query(IndexChunk).all()]
    assert titles == {"Leave policy", "VPN access"}
    assert any("28 days" in text for text in texts)


def test_folder_documents_are_read_only_when_their_files_change(
    harness: Harness, embedder: FakeEmbedder, tmp_path: Path
) -> None:
    create_answerer(harness)
    root = tmp_path / "docs"
    (root / "nested").mkdir(parents=True)
    (root / "leave.md").write_text(DOCUMENTS["leave.md"])
    (root / "nested" / "vpn.html").write_text(DOCUMENTS["vpn.html"])
    (root / "data.csv").write_text("a,b\n1,2\n")
    (root / ".hidden.md").write_text("secret")
    refused = harness.client.post(f"/api/models/{SLUG}/index/sources", json={"kind": "folder", "path": str(root)})
    assert refused.status_code == 409 and "Folder sources" in refused.json()["detail"]
    assert harness.client.put("/api/policies/data_folders", json={"value": [str(tmp_path)]}).status_code == 200
    added = harness.client.post(
        f"/api/models/{SLUG}/index/sources", json={"kind": "folder", "path": str(root), "access_groups": ["it"]}
    )
    assert added.status_code == 201, added.text
    duplicate = harness.client.post(f"/api/models/{SLUG}/index/sources", json={"kind": "folder", "path": str(root)})
    assert duplicate.status_code == 409
    status = sync(harness)
    assert status["documents"] == 2
    with harness.sessions() as session:
        rows = {row.key: row for row in session.query(IndexDocument).all()}
    assert set(rows) == {"leave.md", "nested/vpn.html"} and rows["leave.md"].access_groups == ["it"]
    before = embedder.embedded
    sync(harness)
    assert embedder.embedded == before
    (root / "leave.md").write_text(DOCUMENTS["leave.md"] + "\n\nPart-time staff get leave pro rata.")
    (root / "nested" / "vpn.html").unlink()
    final = sync(harness)
    assert final["documents"] == 1 and embedder.embedded == before + 1


def test_a_table_becomes_one_document_a_row_with_access_groups_from_a_column(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    create_answerer(harness)
    lines = ["id,title,body,groups"]
    lines += ["1,Leave,Staff get 25 days of paid leave,", "2,Bands,Band 3 pays 60000 pounds,hr;finance", "3,,,"]
    source = harness.client.post(
        "/api/sources", files={"file": ("policies.csv", "\n".join(lines).encode(), "text/csv")}
    )
    assert source.status_code == 201, source.text
    source_id = source.json()["id"]
    wrong = {"kind": "table", "source_id": source_id, "text": "missing"}
    refused = harness.client.post(f"/api/models/{SLUG}/index/sources", json=wrong)
    assert refused.status_code == 409 and "no column missing" in refused.json()["detail"]
    body = {"kind": "table", "source_id": source_id, "text": "body", "title": "title", "key": "id", "access": "groups"}
    assert harness.client.post(f"/api/models/{SLUG}/index/sources", json=body).status_code == 201
    status = sync(harness)
    assert status["documents"] == 2
    documents = harness.client.get(f"/api/models/{SLUG}/index/documents").json()["items"]
    labelled = {item["title"]: item["access_groups"] for item in documents}
    assert labelled == {"Leave": [], "Bands": ["finance", "hr"]}
    public = harness.client.post(f"/api/models/{SLUG}/index/search", json={"query": "band pounds", "groups": []})
    assert [hit["title"] for hit in public.json()["hits"]] == ["Leave"]
    allowed = harness.client.post(f"/api/models/{SLUG}/index/search", json={"query": "band pounds", "groups": ["hr"]})
    assert allowed.json()["hits"][0]["title"] == "Bands"


def test_index_settings_sources_and_roles(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    changed = harness.client.put(
        f"/api/models/{SLUG}/index", json={"retrieval": "required", "top_k": 3, "context_tokens": 900}
    )
    assert changed.status_code == 200, changed.text
    assert (changed.json()["retrieval"], changed.json()["top_k"], changed.json()["context_tokens"]) == (
        "required",
        3,
        900,
    )
    assert harness.client.put(f"/api/models/{SLUG}/index", json={"top_k": 99}).status_code == 422
    wrong = harness.client.put(f"/api/models/{SLUG}/index", json={"embedder": "qwen3-0.6b"})
    assert wrong.status_code == 409
    viewer = harness.person(Role.VIEWER)
    assert viewer.get(f"/api/models/{SLUG}/index").status_code == 200
    assert viewer.post(f"/api/models/{SLUG}/index/sync").status_code == 403
    assert viewer.get(f"/api/models/{SLUG}/index/documents").status_code == 403
    upload(harness, {"leave.md": DOCUMENTS["leave.md"]})
    source = harness.client.get(f"/api/models/{SLUG}/index").json()["sources"][0]
    assert harness.client.delete(f"/api/models/{SLUG}/index/sources/{source['id']}").status_code == 200
    assert harness.client.get(f"/api/models/{SLUG}/index").json()["sources"] == []
    bad = [("files", ("table.csv", b"a,b\n", "text/csv"))]
    assert harness.client.post(f"/api/models/{SLUG}/index/files", files=bad).status_code == 409
    with harness.sessions() as session:
        index = session.get(ModelIndex, 1)
        assert index is not None and index.retrieval == "required"
    actions = [event["action"] for event in harness.client.get("/api/audit").json()["events"]]
    assert {"index.update", "index.file_add", "index.source_remove"} <= set(actions)


def test_vectors_are_stored_as_float32(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    upload(harness, {"leave.md": DOCUMENTS["leave.md"]})
    sync(harness)
    with harness.sessions() as session:
        row = session.query(IndexChunk).one()
    assert np.frombuffer(row.vector, dtype=np.float32).shape == (256,)


LABEL_POOL = ("hr", "finance", "it", "sales", "HR", " hr", "", "*")


def label_sets(chooser: random.Random, most: int) -> list[str]:
    return chooser.sample(LABEL_POOL, chooser.randint(0, most))


def test_narrowing_never_lets_a_caller_read_more() -> None:
    chooser = random.Random(7)
    for _ in range(3000):
        access = Access(chooser.random() < 0.3, frozenset(label_sets(chooser, 3)))
        groups = label_sets(chooser, 4) if chooser.random() < 0.8 else None
        narrowed = access.narrowed(groups)
        for _ in range(4):
            labels = label_sets(chooser, 3)
            if narrowed.allows(labels):
                assert access.allows(labels), (access, groups, labels)
        assert narrowed.narrowed(groups) == narrowed or groups is None


def test_removing_a_source_drops_its_documents_at_once(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    upload(harness, {"leave.md": DOCUMENTS["leave.md"]})
    hr = upload(harness, {"salaries.md": SALARIES}, groups="hr")["sources"][-1]
    status = sync(harness)
    assert (status["documents"], status["changed"]) == (2, False)
    removed = harness.client.delete(f"/api/models/{SLUG}/index/sources/{hr['id']}").json()
    assert (removed["documents"], removed["chunks"], removed["changed"]) == (1, 1, False)
    titles = {item["title"] for item in harness.client.get(f"/api/models/{SLUG}/index/documents").json()["items"]}
    assert titles == {"Leave policy"}
    found = harness.client.post(f"/api/models/{SLUG}/index/search", json={"query": "engineer band pounds"}).json()
    assert "Salary bands" not in {hit["title"] for hit in found["hits"]}
    last = removed["sources"][0]["id"]
    emptied = harness.client.delete(f"/api/models/{SLUG}/index/sources/{last}").json()
    assert (emptied["documents"], emptied["chunks"], emptied["sources"]) == (0, 0, [])
    refused = harness.client.post(f"/api/models/{SLUG}/index/sync")
    assert refused.status_code == 409 and "add a source" in refused.json()["detail"]


def test_search_uses_the_model_the_documents_were_embedded_with_until_a_sync_embeds_them_again(
    harness: Harness,
) -> None:
    with fake_embedder({WIDER: 384}):
        create_answerer(harness)
        install_embedder(harness.sessions, WIDER)
        upload(harness, {"leave.md": DOCUMENTS["leave.md"]})
        sync(harness)
        changed = harness.client.put(f"/api/models/{SLUG}/index", json={"embedder": WIDER})
        assert changed.status_code == 200, changed.text
        assert changed.json()["embedded_with"] == "granite embedding 30m english"
        before = harness.client.post(f"/api/models/{SLUG}/index/search", json={"query": "annual leave"})
        assert before.status_code == 200, before.text
        assert before.json()["hits"][0]["similarity"] > 0
        assert sync(harness)["embedded_with"] is None
        with harness.sessions() as session:
            row = session.query(IndexChunk).one()
        assert np.frombuffer(row.vector, dtype=np.float32).shape == (384,)
        after = harness.client.post(f"/api/models/{SLUG}/index/search", json={"query": "annual leave"})
        assert after.status_code == 200, after.text
        assert after.json()["hits"][0]["similarity"] > 0


def test_chunks_embedded_at_another_size_are_still_found_by_their_words(embedder: FakeEmbedder) -> None:
    found = [
        Passage(0, 0, "Leave policy", "leave.md", (), 0, DOCUMENTS["leave.md"]),
        Passage(1, 1, "Expenses", "expenses.md", (), 0, DOCUMENTS["expenses.md"]),
    ]
    vectors = [
        embedder.documents([f"{found[0].title}\n{found[0].text}"])[0],
        FakeEmbedder(384).documents([f"{found[1].title}\n{found[1].text}"])[0],
    ]
    snapshot = Snapshot.of(found, vectors)
    query = "claim travel expenses"
    hits = {hit.passage.title: hit for hit in snapshot.search(embedder.queries([query])[0], query, EVERYTHING, 2)}
    assert hits["Expenses"].similarity == 0 and hits["Expenses"].lexical > 0
    assert hits["Leave policy"].similarity >= 0


def test_a_new_embedder_copy_is_built_beside_the_cached_one_and_swapped_in(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = [
        {"path": "config.json", "size": 2, "sha256": "aa"},
        {"path": "weights/model.bin", "size": 2, "sha256": "bb"},
    ]
    base = BaseModel(id="e5-small", name="e5 small", files=files, revision="r1", store="s3")
    seen: list[bool] = []

    def stored(_settings: Any, _base: Any, name: str) -> bytes:
        cached = harness.settings.home / "cache" / "embedders" / base.id
        seen.append((cached / "config.json").read_text() == "v1" if (cached / ".complete").is_file() else False)
        return b"v2" if name == "config.json" else b"ww"

    monkeypatch.setattr(retrieval_index, "stored_file", lambda *_: b"v1")
    first = retrieval_index.local_copy(harness.settings, base)
    base.files = [{**entry, "sha256": "cc"} for entry in files]
    monkeypatch.setattr(retrieval_index, "stored_file", stored)
    second = retrieval_index.local_copy(harness.settings, base)
    assert first == second and seen == [True, True]
    assert (second / "config.json").read_text() == "v2" and (second / "weights" / "model.bin").read_text() == "ww"
    assert sorted(path.name for path in second.parent.iterdir()) == [base.id]
