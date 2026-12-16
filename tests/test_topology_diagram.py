import re
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "docs" / "diagrams" / "topology.html"
ESCAPE = re.compile(r"function escapeText\(text\) \{\s*return String\(text\)((?:\.replace\(/[^/]+/g, \"[^\"]+\"\))+);")
STEP = re.compile(r"\.replace\(/([^/]+)/g, \"([^\"]+)\"\)")


def escaped(text: str) -> str:
    found = ESCAPE.search(PAGE.read_text())
    assert found is not None
    for mark, entity in STEP.findall(found.group(1)):
        text = text.replace(mark, entity)
    return text


def test_the_diagram_escapes_text_for_attributes_as_well_as_elements() -> None:
    assert escaped('"Intel One Mono" <b> & co') == "&quot;Intel One Mono&quot; &lt;b&gt; &amp; co"
