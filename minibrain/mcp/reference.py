from minibrain.auth.roles import LABELS
from minibrain.mcp.tools import COSTLY, TOOLS, ToolSpec

BEGIN = "<!-- tools:begin -->"
END = "<!-- tools:end -->"
HEADER = ("| Tool | Does | Role | Marks |", "|---|---|---|---|")


def does(spec: ToolSpec) -> str:
    text = spec.description.removeprefix(COSTLY)
    return (text[:1].upper() + text[1:]).replace("|", "\\|")


def marks(spec: ToolSpec) -> str:
    found = []
    if spec.costly:
        found.append("Costly")
    if spec.destructive:
        found.append("Changes what apps get")
    if not spec.changes:
        found.append("Read-only")
    return ", ".join(found) or "Changes data"


def tools_table() -> str:
    rows = [f"| `{spec.name}` | {does(spec)} | {LABELS[spec.role]} | {marks(spec)} |" for spec in TOOLS]
    return "\n".join([*HEADER, *rows])


def with_table(page: str) -> str:
    start = page.index(BEGIN) + len(BEGIN)
    end = page.index(END)
    return f"{page[:start]}\n{tools_table()}\n{page[end:]}"
