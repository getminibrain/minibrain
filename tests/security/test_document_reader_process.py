import io
import os
import signal
import sys
import threading
import time
import zipfile
import zlib
from collections.abc import Iterator

import pytest

from minibrain.retrieval import extract, reader_process
from minibrain.retrieval.chunks import Readable
from minibrain.retrieval.reader_process import TOO_LARGE, TOO_SLOW, Reader, ReaderFailed
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder
from tests.security.test_document_extraction_xml import word_file
from tests.test_retrieval import SLUG, create_answerer, sync


def pdf(pages: int, content_mb: float, words: str = "a") -> bytes:
    operator = f"BT /F1 1 Tf ({words}) Tj ET\n".encode()
    content = operator * max(1, int(content_mb * 1_000_000 / len(operator)))
    packed = zlib.compress(content, 9)
    kids = " ".join(f"{5 + index} 0 R" for index in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(packed) + packed + b"\nendstream",
    ]
    page = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] /Resources << /Font << /F1 3 0 R >> >> /Contents 4 0 R >>"
    )
    objects += [page] * pages
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def word_bomb(unpacked_mb: int) -> bytes:
    unit = "<w:p/>"
    buffer = io.BytesIO(word_file("", "start"))
    with zipfile.ZipFile(buffer) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    document = (
        parts["word/document.xml"]
        .decode()
        .replace("<w:body>", "<w:body>" + unit * (unpacked_mb * 1_000_000 // len(unit)))
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in parts.items():
            archive.writestr(name, document if name == "word/document.xml" else body)
    return out.getvalue()


@pytest.fixture
def reader() -> Iterator[Reader]:
    found = Reader(seconds=3)
    yield found
    found.stop()


def test_documents_are_read_in_one_child_that_is_reused(reader: Reader) -> None:
    first = reader.read("a.pdf", pdf(1, 0.001, "hello"))
    child = reader.process.pid if reader.process else None
    second = reader.read("b.docx", word_file("", "contract terms"))
    assert "hello" in first.text and "contract terms" in second.text
    assert reader.process is not None and reader.process.pid == child and child != os.getpid()


def test_a_file_over_the_time_limit_is_stopped_and_the_next_file_gets_a_new_child(reader: Reader) -> None:
    reader.read("warm.pdf", pdf(1, 0.001))
    before = reader.process.pid if reader.process else None
    start = time.monotonic()
    with pytest.raises(ReaderFailed) as raised:
        reader.read("slow.pdf", pdf(40, 1.0))
    assert str(raised.value) == TOO_SLOW
    assert time.monotonic() - start < 10
    assert "next" in reader.read("next.pdf", pdf(1, 0.001, "next")).text
    assert reader.process is not None and reader.process.pid != before


def test_a_child_that_dies_fails_only_that_file(reader: Reader) -> None:
    reader.read("warm.pdf", pdf(1, 0.001))
    process = reader.process
    assert process is not None
    threading.Timer(0.5, lambda: os.killpg(process.pid, signal.SIGKILL)).start()
    with pytest.raises(ReaderFailed):
        reader.read("slow.pdf", pdf(40, 1.0))
    assert "after" in reader.read("after.pdf", pdf(1, 0.001, "after")).text


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the memory limit is set on Linux only")
def test_a_file_that_needs_more_than_two_gib_is_stopped() -> None:
    found = Reader(seconds=600)
    try:
        with pytest.raises(ReaderFailed) as raised:
            found.read("bomb.docx", word_bomb(150))
        assert str(raised.value) == TOO_LARGE
        assert "after" in found.read("after.pdf", pdf(1, 0.001, "after")).text
    finally:
        found.stop()


def test_extracted_text_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "MAX_TEXT_CHARS", 1000)
    for name, raw in (("long.pdf", pdf(3, 0.01)), ("long.docx", word_file("", "x" * 2000))):
        with pytest.raises(extract.Unreadable, match="million characters"):
            extract.extracted(name, raw)


def test_a_sync_reads_around_a_bad_file_and_does_not_read_it_again_until_it_changes(
    harness: Harness, embedder: FakeEmbedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reader_process.READER, "seconds", 2.0)
    calls: list[str] = []
    original = reader_process.READER.read

    def counted(name: str, raw: bytes) -> Readable:
        calls.append(name)
        return original(name, raw)

    monkeypatch.setattr(reader_process.READER, "read", counted)
    create_answerer(harness)
    files = [("files", ("good.pdf", pdf(1, 0.001, "leave policy"), "application/pdf"))]
    files.append(("files", ("slow.pdf", pdf(40, 1.0), "application/pdf")))
    assert harness.client.post(f"/api/models/{SLUG}/index/files", files=files).status_code == 201
    first = sync(harness)
    assert first["documents"] == 1
    assert [problem["problem"] for problem in first["problems"]] == [TOO_SLOW]
    assert sorted(calls) == ["good.pdf", "slow.pdf"]
    calls.clear()
    second = sync(harness)
    assert calls == [] and [problem["problem"] for problem in second["problems"]] == [TOO_SLOW]
    replaced = [("files", ("slow.pdf", pdf(1, 0.001, "fixed"), "application/pdf"))]
    assert harness.client.post(f"/api/models/{SLUG}/index/files", files=replaced).status_code == 201
    third = sync(harness)
    assert calls == ["slow.pdf"] and third["problems"] == [] and third["documents"] == 2
    reader_process.READER.stop()


def test_stopping_the_child_closes_its_pipes(reader: Reader) -> None:
    reader.read("warm.pdf", pdf(1, 0.001))
    process = reader.process
    assert process is not None and process.stdin is not None and process.stdout is not None
    reader.stop()
    assert process.stdin.closed and process.stdout.closed


def test_a_child_that_never_reads_cannot_block_the_send(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        reader_process, "python_module", lambda _: [sys.executable, "-c", "import time; time.sleep(60)"]
    )
    stuck = Reader(seconds=1)
    failures: list[BaseException] = []

    def send() -> None:
        try:
            stuck.read("large.pdf", b"%PDF" + b"0" * 4_000_000)
        except ReaderFailed as error:
            failures.append(error)

    worker = threading.Thread(target=send, daemon=True)
    worker.start()
    worker.join(10)
    finished = not worker.is_alive()
    stuck.stop()
    worker.join(10)
    assert finished and [str(error) for error in failures] == [TOO_SLOW]
