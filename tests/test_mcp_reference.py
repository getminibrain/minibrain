from pathlib import Path

from minibrain.mcp.reference import tools_table, with_table
from minibrain.mcp.tools import TOOLS

DOCS = Path(__file__).resolve().parent.parent / "docs"
PAGE = DOCS / "reference" / "mcp-tools.md"


def test_the_mcp_tools_page_lists_every_tool_as_the_server_does() -> None:
    page = PAGE.read_text()
    assert with_table(page) == page, "run: uv run python scripts/mcp_tools.py"
    table = tools_table()
    for spec in TOOLS:
        assert f"| `{spec.name}` |" in table


def test_the_mcp_pages_link_the_reference_and_the_quickstart() -> None:
    guide = (DOCS / "api" / "mcp.md").read_text()
    assert "../reference/mcp-tools.md" in guide and "../get-started/mcp-quickstart.md" in guide
    assert "| `list_models` |" not in guide
    assert "mcp-quickstart.md" in (DOCS / "get-started" / "introduction.md").read_text()
