CLIENT_HEADER = "x-minibrain-client"
MCP_CLIENT = "mcp"
API_CLIENT = "api"


def client_of(value: str | None) -> str:
    return MCP_CLIENT if (value or "").strip().lower() == MCP_CLIENT else API_CLIENT
