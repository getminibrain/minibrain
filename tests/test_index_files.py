from pathlib import Path
from typing import Any

import pytest

from minibrain.registry.models import Artifact, IndexChunk, IndexDocument
from minibrain.retrieval import extract
from minibrain.retrieval.chunks import chunked, is_document
from minibrain.retrieval.documents import DocumentError, bucket_reader
from minibrain.retrieval.extract import ENCRYPTED_PDF, ENCRYPTED_WORD, NO_PDF_TEXT, Unreadable, extracted
from minibrain.tasks.sources import Source, fitted
from tests.conftest import Harness
from tests.fake_documents import OLE_HEADER, docx_bytes, encrypted_pdf, pdf_bytes
from tests.fake_embedder import FakeEmbedder
from tests.test_answer import ask, key
from tests.test_extract import answer_all
from tests.test_retrieval import DOCUMENTS, SLUG, create_answerer, sync

LEAVE_PAGES = [
    "Leave policy\nThis policy covers every member of staff.",
    "",
    "Annual leave\nStaff get 25 days of paid annual leave each year.\nFive unused days carry over.",
]
WORD_BLOCKS = [
    ("h1", "Expenses"),
    ("p", "Claim travel expenses within 30 days in the finance portal."),
    ("h2", "Receipts"),
    ("p", "Keep every receipt for six years."),
    ("table", "Item | Limit\nHotel | 150 pounds"),
]


def send(harness: Harness, files: dict[str, bytes]) -> Any:
    sent = [("files", (name, raw, "application/octet-stream")) for name, raw in files.items()]
    return harness.client.post(f"/api/models/{SLUG}/index/files", files=sent, data={"access_groups": ""})


def problems_by_document(status: dict[str, Any]) -> dict[str, str]:
    return {item["document"]: item["problem"] for item in status["problems"]}


def test_pdf_text_keeps_its_pages() -> None:
    found = extracted("Leave policy.pdf", pdf_bytes(LEAVE_PAGES, title="Leave policy"))
    assert (found.title, found.pages) == ("Leave policy", 3)
    assert [mark.page for mark in found.breaks] == [1, 3]
    pieces = chunked(found.text, found.breaks)
    assert [piece.page for piece in pieces] == [1, 3]
    assert pieces[1].text.startswith("Annual leave") and "25 days" in pieces[1].text
    assert all(found.text[piece.start : piece.start + 12] == piece.text[:12] for piece in pieces)
    assert extracted("untitled.pdf", pdf_bytes(["Text"])).title == "untitled.pdf"
    assert is_document("Leave policy.PDF") and is_document("notes.docx") and not is_document("old.doc")


def test_word_headings_split_sections() -> None:
    found = extracted("Expenses.docx", docx_bytes(WORD_BLOCKS))
    assert found.title == "Expenses" and found.pages is None
    pieces = chunked(found.text, found.breaks)
    assert [piece.text.split("\n")[0] for piece in pieces] == ["Expenses", "Receipts"]
    assert "Hotel | 150 pounds" in pieces[1].text and "30 days" in pieces[0].text
    assert all(piece.page is None for piece in pieces)
    titled = extracted("expenses.docx", docx_bytes(WORD_BLOCKS, title="Expense rules"))
    assert titled.title == "Expense rules"


def test_unreadable_files_say_why() -> None:
    with pytest.raises(Unreadable, match=r"^No text in this PDF: scanned pages need OCR"):
        extracted("scan.pdf", pdf_bytes(["", ""]))
    with pytest.raises(Unreadable) as encrypted:
        extracted("locked.pdf", encrypted_pdf(["Secret plans"]))
    assert str(encrypted.value) == ENCRYPTED_PDF
    with pytest.raises(Unreadable, match="cannot be read"):
        extracted("broken.pdf", b"%PDF-1.4\nnot really a pdf")
    with pytest.raises(Unreadable) as locked:
        extracted("locked.docx", OLE_HEADER)
    assert str(locked.value) == ENCRYPTED_WORD
    with pytest.raises(Unreadable, match=r"not a \.docx file"):
        extracted("broken.docx", b"PK\x03\x04 truncated")
    with pytest.raises(Unreadable, match="No text in this Word file"):
        extracted("empty.docx", docx_bytes([]))


def test_size_and_page_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "MAX_PAGES", 2)
    with pytest.raises(Unreadable, match="has 3 pages; minibrain reads at most 2 a file"):
        extracted("long.pdf", pdf_bytes(LEAVE_PAGES))
    monkeypatch.setattr(extract, "MAX_PACKED_BYTES", 1_000_000)
    with pytest.raises(Unreadable, match="larger than 1 MB, the most minibrain reads in one PDF"):
        extracted("big.pdf", b"%PDF" + b"0" * 1_000_001)
    with pytest.raises(Unreadable, match="in one Word file"):
        extracted("big.docx", b"PK" + b"0" * 1_000_001)


def test_sources_keep_their_page_through_the_budget() -> None:
    found = [Source(0, "Leave policy", "Leave policy.pdf", 7, "Staff get 25 days.", 1.0, 3)]
    kept = fitted(found, budget=1000, most=5)
    assert (kept[0].number, kept[0].page) == (1, 3)
    assert Source.from_dict(kept[0].as_dict()) == kept[0]
    assert "page" not in Source(1, "Notes", "notes.md", 1, "Text").as_dict()


def test_pdf_pages_reach_chunks_search_and_citations(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    added = send(
        harness,
        {
            "Leave policy.pdf": pdf_bytes(LEAVE_PAGES, title="Leave policy"),
            "Expenses.docx": docx_bytes(WORD_BLOCKS),
            "vpn.html": DOCUMENTS["vpn.html"].encode(),
        },
    )
    assert added.status_code == 201, added.text
    status = sync(harness)
    assert (status["documents"], status["problems"]) == (3, []), status["problems"]
    documents = {
        item["location"]: item for item in harness.client.get(f"/api/models/{SLUG}/index/documents").json()["items"]
    }
    assert documents["Leave policy.pdf"]["pages"] == 3 and documents["Leave policy.pdf"]["chunks"] == 2
    assert documents["Expenses.docx"]["pages"] is None and documents["Expenses.docx"]["chunks"] == 2
    with harness.sessions() as session:
        pages = sorted(
            (row.page, row.text.split("\n")[0])
            for row in session.query(IndexChunk).join(IndexDocument).filter(IndexDocument.key == "Leave policy.pdf")
        )
    assert pages == [(1, "Leave policy"), (3, "Annual leave")]
    hits = harness.client.post(f"/api/models/{SLUG}/index/search", json={"query": "annual leave days carry over"})
    top = hits.json()["hits"][0]
    assert (top["location"], top["page"]) == ("Leave policy.pdf", 3)
    assert hits.json()["terms"] == ["annual", "leave", "days", "carry", "over"]
    answer_all(harness)
    citations = ask(harness, key(harness), "How many days of paid annual leave do staff get?")["citations"]
    assert (citations[0]["document"], citations[0]["page"], citations[0]["title"]) == (
        "Leave policy.pdf",
        3,
        "Leave policy",
    )
    assert all(item["page"] is None for item in citations if item["document"] != "Leave policy.pdf")


def test_a_scanned_pdf_gets_a_clear_message_and_the_rest_syncs(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    added = send(harness, {"scan.pdf": pdf_bytes(["", ""]), "leave.md": DOCUMENTS["leave.md"].encode()})
    assert added.status_code == 201, added.text
    status = sync(harness)
    assert (status["documents"], status["sync_error"]) == (1, None)
    assert problems_by_document(status) == {"scan.pdf": NO_PDF_TEXT}


def test_encrypted_corrupt_and_large_files_fail_alone(
    harness: Harness, embedder: FakeEmbedder, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_answerer(harness)
    root = tmp_path / "policies"
    root.mkdir()
    (root / "leave.pdf").write_bytes(pdf_bytes(LEAVE_PAGES))
    (root / "locked.pdf").write_bytes(encrypted_pdf(["Secret plans"]))
    (root / "broken.pdf").write_bytes(b"%PDF-1.7\n1 0 obj << /Type /Catalog")
    (root / "locked.docx").write_bytes(OLE_HEADER)
    (root / "broken.docx").write_bytes(b"PK\x03\x04 not a zip")
    (root / "huge.pdf").write_bytes(b"%PDF" + b"0" * 2_000_000)
    (root / "expenses.docx").write_bytes(docx_bytes(WORD_BLOCKS))
    monkeypatch.setattr(extract, "MAX_PACKED_BYTES", 1_000_000)
    assert harness.client.put("/api/policies/data_folders", json={"value": [str(tmp_path)]}).status_code == 200
    added = harness.client.post(f"/api/models/{SLUG}/index/sources", json={"kind": "folder", "path": str(root)})
    assert added.status_code == 201, added.text
    status = sync(harness)
    assert (status["documents"], status["sync_error"]) == (2, None)
    found = problems_by_document(status)
    assert set(found) == {"locked.pdf", "broken.pdf", "locked.docx", "broken.docx", "huge.pdf"}
    assert found["locked.pdf"] == ENCRYPTED_PDF and found["locked.docx"] == ENCRYPTED_WORD
    assert "cannot be read" in found["broken.pdf"] and "not a .docx file" in found["broken.docx"]
    assert found["huge.pdf"] == "huge.pdf is larger than 1 MB, the most minibrain reads in one PDF; split it"


def test_uploads_take_pdf_and_word_up_to_their_own_limit(
    harness: Harness, embedder: FakeEmbedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_answerer(harness)
    monkeypatch.setattr(extract, "MAX_PACKED_BYTES", 1_000_000)
    refused = send(harness, {"huge.pdf": b"%PDF" + b"0" * 1_000_001})
    assert refused.status_code == 409 and "larger than 1 MB, the most minibrain reads in one PDF" in refused.text
    old = send(harness, {"old.doc": b"\xd0\xcf\x11\xe0"})
    assert old.status_code == 409 and "PDF or Word (.docx)" in old.text
    assert send(harness, {"leave.pdf": pdf_bytes(LEAVE_PAGES)}).status_code == 201


def test_a_replaced_upload_releases_the_file_it_replaced(harness: Harness, embedder: FakeEmbedder) -> None:
    create_answerer(harness)
    assert send(harness, {"notes.txt": b"first notes about leave"}).status_code == 201
    with harness.sessions() as session:
        first = {item.id for item in session.query(Artifact).filter(Artifact.name == "notes.txt")}
    assert send(harness, {"notes.txt": b"second notes about leave"}).status_code == 201
    with harness.sessions() as session:
        second = {item.id for item in session.query(Artifact).filter(Artifact.name == "notes.txt")}
    assert len(first) == len(second) == 1 and first != second


class GrowingBucket:
    def __init__(self, raw: bytes) -> None:
        self.raw = raw

    def cat_file(self, name: str, start: int | None = None, end: int | None = None) -> bytes:
        return self.raw[start:end]


def test_an_object_that_grew_after_listing_is_refused() -> None:
    read = bucket_reader(GrowingBucket(b"x" * 6_000_000), "docs/notes.txt", "notes.txt", 10, ())
    with pytest.raises(DocumentError, match="larger than 5 MB"):
        read()
