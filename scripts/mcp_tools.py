import sys
from pathlib import Path

from minibrain.mcp.reference import with_table

PAGE = Path(__file__).resolve().parent.parent / "docs" / "reference" / "mcp-tools.md"


def main() -> int:
    page = PAGE.read_text()
    wanted = with_table(page)
    if "--check" in sys.argv:
        if wanted != page:
            print(f"{PAGE} does not match the MCP tools; run: uv run python scripts/mcp_tools.py")
            return 1
        return 0
    PAGE.write_text(wanted)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
