import re
from collections.abc import Sequence
from dataclasses import dataclass
from html.parser import HTMLParser

CHUNK_CHARACTERS = 1200
OVERLAP_CHARACTERS = 200
CHARACTERS_PER_TOKEN = 4
BREAK = re.compile(r"(?<=[.!?。])\s+|\n\s*\n+")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)
BLOCK_TAGS = frozenset(
    {"p", "div", "br", "li", "ul", "ol", "tr", "table", "section", "article", "h1", "h2", "h3", "h4", "h5", "h6"}
)
SKIPPED_TAGS = frozenset({"script", "style", "head", "noscript", "template"})
HTML_SUFFIXES = (".html", ".htm")
TEXT_SUFFIXES = (".txt", ".md", ".markdown", ".rst", *HTML_SUFFIXES)
PDF_SUFFIX = ".pdf"
WORD_SUFFIX = ".docx"
PACKED_SUFFIXES = (PDF_SUFFIX, WORD_SUFFIX)
DOCUMENT_SUFFIXES = (*TEXT_SUFFIXES, *PACKED_SUFFIXES)
GAP = "\n\n"


@dataclass(frozen=True)
class Piece:
    start: int
    text: str
    page: int | None = None


@dataclass(frozen=True)
class Section:
    text: str
    page: int | None = None


@dataclass(frozen=True)
class Break:
    start: int
    page: int | None = None


def tokens(text: str) -> int:
    return -(-len(text) // CHARACTERS_PER_TOKEN)


def units(text: str, size: int) -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    begin = 0
    for match in BREAK.finditer(text):
        found.append((begin, match.start()))
        begin = match.end()
    found.append((begin, len(text)))
    return [part for start, end in found if text[start:end].strip() for part in split_long(text, start, end, size)]


def split_long(text: str, start: int, end: int, size: int) -> list[tuple[int, int]]:
    parts: list[tuple[int, int]] = []
    while end - start > size:
        cut = text.rfind(" ", start + size // 2, start + size)
        cut = cut if cut > start else start + size
        parts.append((start, cut))
        start = cut
        while start < end and text[start].isspace():
            start += 1
    if start < end:
        parts.append((start, end))
    return parts


def chunk(text: str, size: int = CHUNK_CHARACTERS, overlap: int = OVERLAP_CHARACTERS) -> list[Piece]:
    found = units(text, size)
    pieces: list[Piece] = []
    first = 0
    while first < len(found):
        last = first
        while last + 1 < len(found) and found[last + 1][1] - found[first][0] <= size:
            last += 1
        start, end = found[first][0], found[last][1]
        pieces.append(Piece(start, text[start:end].strip()))
        if last + 1 >= len(found):
            break
        following = last + 1
        while following - 1 > first and end - found[following - 1][0] <= overlap:
            following -= 1
        first = following
    return pieces


class TextOfHtml(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0
        self.title: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIPPED_TAGS:
            self.skipping += 1
        if tag == "title":
            self.in_title = True
        if tag in BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED_TAGS and self.skipping:
            self.skipping -= 1
        if tag == "title":
            self.in_title = False
        if tag in BLOCK_TAGS:
            self.parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title.append(data)
        elif not self.skipping:
            self.parts.append(data)


@dataclass(frozen=True)
class Readable:
    title: str
    text: str
    breaks: tuple[Break, ...] = ()
    pages: int | None = None


def tidy(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.replace("\r\n", "\n").replace("\x00", "").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def readable(name: str, raw: str) -> Readable:
    stem = name.rsplit("/", 1)[-1]
    if name.lower().endswith(HTML_SUFFIXES):
        parser = TextOfHtml()
        parser.feed(raw)
        parser.close()
        title = " ".join("".join(parser.title).split())
        return Readable(title or stem, tidy("".join(parser.parts)))
    heading = HEADING.search(raw)
    return Readable(heading.group(1).strip() if heading else stem, tidy(raw))


def joined(title: str, sections: Sequence[Section], pages: int | None = None) -> Readable:
    parts: list[str] = []
    breaks: list[Break] = []
    start = 0
    for section in sections:
        text = tidy(section.text)
        if not text:
            continue
        if parts:
            start += len(GAP)
        breaks.append(Break(start, section.page))
        parts.append(text)
        start += len(text)
    return Readable(title, GAP.join(parts), tuple(breaks), pages)


def chunked(text: str, breaks: Sequence[Break]) -> list[Piece]:
    if not breaks:
        return chunk(text)
    ends = [mark.start for mark in breaks[1:]] + [len(text)]
    return [
        Piece(mark.start + piece.start, piece.text, mark.page)
        for mark, end in zip(breaks, ends, strict=True)
        for piece in chunk(text[mark.start : end])
    ]


def suffix_of(name: str) -> str:
    leaf = name.rsplit("/", 1)[-1].lower()
    dot = leaf.rfind(".")
    return leaf[dot:] if dot >= 0 else ""


def is_packed(name: str) -> bool:
    return suffix_of(name) in PACKED_SUFFIXES


def is_document(name: str) -> bool:
    return suffix_of(name) in DOCUMENT_SUFFIXES
