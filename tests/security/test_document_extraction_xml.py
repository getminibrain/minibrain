import io
import time
import zipfile
from pathlib import Path

import pytest

from minibrain.retrieval.extract import Unreadable, extracted

CANARY = "file-behind-an-entity-never-read-3b7d"
CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)
RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/></Relationships>'
)
LAUGHS = "".join(f'<!ENTITY l{level} "{f"&l{level - 1};" * 10 if level else "lol"}">' for level in range(10))


def word_file(doctype: str, body: str) -> bytes:
    document = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>{doctype}'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        f"<w:p><w:r><w:t>{body}</w:t></w:r></w:p><w:p><w:r><w:t>plain text</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", RELS)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def text_or_refusal(raw: bytes) -> str:
    try:
        return extracted("hostile.docx", raw).text
    except Unreadable as error:
        return str(error)


def test_word_files_never_read_files_through_external_entities(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text(CANARY)
    doctype = f'<!DOCTYPE w:document [<!ENTITY leak SYSTEM "{secret.as_uri()}">]>'
    assert CANARY not in text_or_refusal(word_file(doctype, "&leak;"))


@pytest.mark.parametrize("parameter", [False, True], ids=["general", "parameter"])
def test_word_files_never_expand_entity_bombs(parameter: bool) -> None:
    doctype = f"<!DOCTYPE w:document [{LAUGHS}]>"
    if parameter:
        doctype = "<!DOCTYPE w:document [<!ENTITY % p \"<!ENTITY boom '&#37;p;'>\">%p;]>"
    start = time.monotonic()
    found = text_or_refusal(word_file(doctype, "&l9;" if not parameter else "&boom;"))
    assert time.monotonic() - start < 5
    assert found.count("lol") < 1000
