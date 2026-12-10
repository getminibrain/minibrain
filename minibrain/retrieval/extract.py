import io
import logging
import zipfile
from collections.abc import Iterator
from typing import Any

from docx import Document as open_word
from pypdf import PdfReader

from minibrain.retrieval.chunks import PDF_SUFFIX, WORD_SUFFIX, Readable, Section, joined, suffix_of

MAX_PACKED_BYTES = 15_000_000
MAX_PAGES = 2_000
MAX_UNPACKED_BYTES = 200_000_000
MAX_TEXT_CHARS = 20_000_000
TOO_MUCH_TEXT = (
    f"This file holds more than {MAX_TEXT_CHARS // 1_000_000} million characters of text, the most minibrain reads in "
    "one file; split it."
)
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
NO_PDF_TEXT = "No text in this PDF: scanned pages need OCR, which minibrain does not do yet."
NO_WORD_TEXT = "No text in this Word file: it holds only pictures or objects minibrain does not read."
ENCRYPTED_PDF = "This PDF is encrypted: save a copy without a password and index that."
ENCRYPTED_WORD = "This Word file is password-protected: save a copy without a password and index that."
DAMAGED_PDF = "This PDF cannot be read: it may be damaged. Save it again from the program that made it."
DAMAGED_WORD = "This Word file cannot be read: it may be damaged. Save it again from Word as .docx."
HEADING_STYLES = ("heading", "title")
TITLE_STYLE = "title"
CELL_GAP = " | "

logging.getLogger("pypdf").setLevel(logging.ERROR)


class Unreadable(Exception):
    pass


def leaf(name: str) -> str:
    return name.rsplit("/", 1)[-1]


def limit_text(size: int) -> str:
    return f"{size // 1_000_000} MB"


def pdf_title(reader: Any, name: str) -> str:
    try:
        found = reader.metadata.title if reader.metadata is not None else None
    except Exception:
        found = None
    cleaned = " ".join(str(found).split()) if isinstance(found, str) else ""
    return cleaned or leaf(name)


def pdf_document(name: str, raw: bytes) -> Readable:
    try:
        reader = PdfReader(io.BytesIO(raw))
        encrypted = reader.is_encrypted
    except Exception as error:
        raise Unreadable(DAMAGED_PDF) from error
    if encrypted:
        raise Unreadable(ENCRYPTED_PDF)
    try:
        count = len(reader.pages)
    except Exception as error:
        raise Unreadable(DAMAGED_PDF) from error
    if count > MAX_PAGES:
        raise Unreadable(f"This PDF has {count:,} pages; minibrain reads at most {MAX_PAGES:,} a file. Split it.")
    sections = []
    total = 0
    for number in range(1, count + 1):
        try:
            text = reader.pages[number - 1].extract_text() or ""
        except Exception as error:
            raise Unreadable(f"Page {number} of this PDF cannot be read: it may be damaged.") from error
        total += len(text)
        if total > MAX_TEXT_CHARS:
            raise Unreadable(TOO_MUCH_TEXT)
        sections.append(Section(text, number))
    if not any(section.text.strip() for section in sections):
        raise Unreadable(NO_PDF_TEXT)
    return joined(pdf_title(reader, name), sections, count)


def unpacked_size(raw: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return sum(item.file_size for item in archive.infolist())


def checked_word(raw: bytes) -> None:
    if raw.startswith(OLE_MAGIC):
        raise Unreadable(ENCRYPTED_WORD)
    try:
        size = unpacked_size(raw)
    except (zipfile.BadZipFile, OSError, ValueError) as error:
        raise Unreadable(
            "This Word file cannot be read: it is not a .docx file. It may be damaged, or an older .doc renamed to "
            ".docx; save it again as .docx."
        ) from error
    if size > MAX_UNPACKED_BYTES:
        raise Unreadable(f"This Word file unpacks to more than {limit_text(MAX_UNPACKED_BYTES)}; split it.")


def style_name(paragraph: Any) -> str:
    try:
        return str(paragraph.style.name or "").strip().lower()
    except Exception:
        return ""


def is_heading(paragraph: Any) -> bool:
    return style_name(paragraph).startswith(HEADING_STYLES) and bool(paragraph.text.strip())


def table_lines(table: Any) -> Iterator[str]:
    for row in table.rows:
        cells: list[str] = []
        for cell in row.cells:
            text = " ".join(cell.text.split())
            if text and (not cells or cells[-1] != text):
                cells.append(text)
        if cells:
            yield CELL_GAP.join(cells)


def word_blocks(document: Any) -> Iterator[tuple[bool, str]]:
    total = 0
    for block in document.iter_inner_content():
        if hasattr(block, "rows"):
            lines = list(table_lines(block))
            found = (False, "\n".join(lines)) if lines else None
        else:
            found = (is_heading(block), block.text) if block.text.strip() else None
        if found is None:
            continue
        total += len(found[1])
        if total > MAX_TEXT_CHARS:
            raise Unreadable(TOO_MUCH_TEXT)
        yield found


def word_title(document: Any, headings: list[tuple[str, str]], name: str) -> str:
    try:
        own = " ".join(str(document.core_properties.title or "").split())
    except Exception:
        own = ""
    titled = next((text for style, text in headings if style == TITLE_STYLE), None)
    return own or titled or (headings[0][1] if headings else leaf(name))


def word_document(name: str, raw: bytes) -> Readable:
    checked_word(raw)
    try:
        document = open_word(io.BytesIO(raw))
        blocks = list(word_blocks(document))
        headings = [
            (style_name(paragraph), " ".join(paragraph.text.split()))
            for paragraph in document.paragraphs
            if is_heading(paragraph)
        ]
    except Unreadable:
        raise
    except Exception as error:
        raise Unreadable(DAMAGED_WORD) from error
    sections: list[list[str]] = []
    for heading, text in blocks:
        if heading or not sections:
            sections.append([])
        sections[-1].append(text)
    if not sections:
        raise Unreadable(NO_WORD_TEXT)
    return joined(word_title(document, headings, name), [Section("\n\n".join(parts)) for parts in sections])


def size_problem(name: str, size: int) -> str | None:
    if size > MAX_PACKED_BYTES:
        kind = "PDF" if suffix_of(name) == PDF_SUFFIX else "Word file"
        return f"larger than {limit_text(MAX_PACKED_BYTES)}, the most minibrain reads in one {kind}; split it"
    return None


def extracted(name: str, raw: bytes) -> Readable:
    problem = size_problem(name, len(raw))
    if problem is not None:
        raise Unreadable(f"This file is {problem}.")
    found = word_document(name, raw) if suffix_of(name) == WORD_SUFFIX else pdf_document(name, raw)
    if len(found.text) > MAX_TEXT_CHARS:
        raise Unreadable(TOO_MUCH_TEXT)
    return found
