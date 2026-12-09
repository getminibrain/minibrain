---
title: MCP server
description: Let Claude Code, Cursor, VS Code and other agents list, train, compare and deploy your models through MCP, with an API key's role.
sidebar:
  order: 9
---

minibrain speaks the [Model Context Protocol](https://modelcontextprotocol.io) (MCP), so an agent such as Claude Code,
Cursor or VS Code can work with your install: list models, versions, scores and datasets, add a model, train and score
versions, compare them, deploy or roll back, follow, pause and resume jobs and call a deployed model. New to it? The
[MCP quickstart](../get-started/mcp-quickstart.md) goes from install to a deployed model in six steps.

| Transport | Where | For |
|---|---|---|
| Streamable HTTP | `/mcp` on the coordinator, such as `http://127.0.0.1:8000/mcp` | Agents that send a bearer header: Claude Code, Cursor, VS Code, Windsurf, Gemini CLI |
| stdio | `minibrain mcp`, on a machine with minibrain installed | Agents that start a command: Claude Desktop, Codex CLI, Zed, Goose |

Both run every tool through the coordinator's `/api` routes with the key, so an agent can do what the key can do through the
API, and nothing more.

## Create a key with MCP access

Admins and Builders create these keys. A Builder's key with MCP access, or for all models, expires within 90 days;
an admin's can last longer.

1. Open **API keys** and click **Create key**.
2. **Name** it after the agent or the person using it, such as `claude-code-ana`.
3. Pick its **Models**: **All models**, or the models it calls on `/v1`, as for any key. The MCP tools see and change
   only those models, and read only the documents its **Access groups** open. `add_model` and `list_datasets` reach
   data beyond any one model, so they need **All models**.
4. Set **Agents (MCP)** to **Viewer** or **Builder** ([what each role may do](../security/accounts.md#roles)).
5. Pick when it **Expires** and click **Create key**. **Connect** opens with the key filled in, shown once: its
   **Agent (MCP)** tab holds the setup for each agent below.

The key list shows each key's **Agents** role. A key whose role is **None** calls `/v1` only.

## Connect an agent

**Use › Connect** on a model's page, and the view after **Create key**, show each setup with your address and key
filled in. Replace `mb_…` below with the key, and `http://127.0.0.1:8000` with your install's address.

### Claude Code

```sh
claude mcp add --transport http minibrain http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer mb_…"
```

Add `--scope user` to use it in every project. In Claude Code, `/mcp` lists the server and its tools.

### Cursor

Add the server to `~/.cursor/mcp.json` for every project, or `.cursor/mcp.json` for one:

```json title="~/.cursor/mcp.json"
{
  "mcpServers": {
    "minibrain": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer mb_…" }
    }
  }
}
```

### VS Code

Copilot's agent mode reads `.vscode/mcp.json` in the workspace, or **MCP: Open User Configuration** for every one:

```json title=".vscode/mcp.json"
{
  "servers": {
    "minibrain": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer mb_…" }
    }
  }
}
```

### Windsurf

```json title="~/.codeium/windsurf/mcp_config.json"
{
  "mcpServers": {
    "minibrain": {
      "serverUrl": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer mb_…" }
    }
  }
}
```

### Gemini CLI

```json title="~/.gemini/settings.json"
{
  "mcpServers": {
    "minibrain": {
      "httpUrl": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer mb_…" }
    }
  }
}
```

Keep a project's agent config out of version control: it holds the key.

### Claude Desktop

Claude Desktop starts MCP servers as commands, so it runs `minibrain mcp` over stdio. The machine needs the
`minibrain` command ([Installer](../install/installer.md)); give its full path, as `which minibrain` prints it, if
the agent does not find it. Edit `claude_desktop_config.json` (**Settings › Developer › Edit Config**; on macOS
`~/Library/Application Support/Claude/`, on Windows `%APPDATA%\Claude\`) and restart Claude Desktop:

```json title="claude_desktop_config.json"
{
  "mcpServers": {
    "minibrain": {
      "command": "minibrain",
      "args": ["mcp"],
      "env": {
        "MINIBRAIN_URL": "http://127.0.0.1:8000",
        "MINIBRAIN_API_KEY": "mb_…"
      }
    }
  }
}
```

### Codex CLI

```toml title="~/.codex/config.toml"
[mcp_servers.minibrain]
command = "minibrain"
args = ["mcp"]
env = { MINIBRAIN_URL = "http://127.0.0.1:8000", MINIBRAIN_API_KEY = "mb_…" }
```

### Zed

```json title="~/.config/zed/settings.json"
{
  "context_servers": {
    "minibrain": {
      "source": "custom",
      "command": "minibrain",
      "args": ["mcp"],
      "env": {
        "MINIBRAIN_URL": "http://127.0.0.1:8000",
        "MINIBRAIN_API_KEY": "mb_…"
      }
    }
  }
}
```

### Goose

```yaml title="~/.config/goose/config.yaml"
extensions:
  minibrain:
    name: minibrain
    type: stdio
    enabled: true
    cmd: minibrain
    args: [mcp]
    envs:
      MINIBRAIN_URL: http://127.0.0.1:8000
      MINIBRAIN_API_KEY: mb_…
    timeout: 300
```

### Any other agent

`minibrain mcp` reads the key from `MINIBRAIN_API_KEY` and the coordinator's address from `MINIBRAIN_URL` or `--url`
(`http://127.0.0.1:8000` when neither is set). It calls the coordinator's `/api` over HTTP, so it can run on any machine that
reaches the coordinator:

```sh
MINIBRAIN_URL=https://minibrain.example.com MINIBRAIN_API_KEY=mb_… minibrain mcp
```

## Tools

[MCP tools](../reference/mcp-tools.md) lists every tool, what it does, the role it needs, and which ones are
**Costly** or change what apps get. A key lists only the tools its role allows. Each tool declares its arguments as a
JSON schema and returns JSON.

Tools are marked for the client:

- Read-only tools say so (`readOnlyHint`).
- `deploy_version`, `rollback_model` and `undeploy_model` are marked destructive (`destructiveHint`): they change
  what apps get under the model's API name, so clients can ask before running them.
- `add_model`, `train_model`, `try_instructions` and `rescore_model` start jobs that use GPU time; their descriptions
  begin with **Costly**.

The server's instructions tell the agent which key a missing tool needs, so it can answer "deploying needs a Builder
key; a Builder or Admin creates one under API keys" rather than that no tool does it. A tool called with a key whose role is too
low answers the same. Downloading a base model is not a tool: it accepts the base's licence for the whole install, so
an admin downloads it in **Discover**, and `add_model` on a base that is not here says so.

A refused call comes back as a tool error with the API's status and message, such as
`403: Creating a model needs an API key for all models; a Builder or Admin creates one under API keys` or
`409: support-triage@3 does not meet the deploy rule: …`, so the agent can say why.

## Resources

| URI | Holds |
|---|---|
| `minibrain://models/{model}/card` | The model card of the deployed version, else the newest ready one, as Markdown |
| `minibrain://models/{model}/versions/{version}/card` | One version's model card, as Markdown |
| `minibrain://models/{model}/versions/{version}/evaluation` | One version's evaluation, as JSON |

The resource list holds the model card of each custom model with a ready version.

## Security model

- Admins and Builders create keys with MCP access, and their role is Viewer or Builder, never Admin: security
  policies, accounts and install settings stay with people who sign in. A Builder's expires within 90 days, so an
  agent's reach never outlasts a quarter without someone renewing it.
- The key acts as the person who created it, with the key's role, or that person's own role when it is lower: demote
  the person and their keys lose the same rights at once. Turning off the account deletes the keys it created.
- The key never gets more than its own scope, on `/v1`, `/mcp` and `/api` alike: its models, its access groups and
  its role. Lists show only its models and their jobs; another model answers 403 (`This API key does not cover …`)
  and another model's job 404, as an unknown one does. `call_model` searches a model's index with the key's access
  groups, not those of the person who created the key.
- Every tool calls the `/api` route the UI calls, with the same role checks, so the agent can do through MCP only what
  the key can do through `/api`.
- A key with MCP access also works as a bearer token on the `/api` routes the tools and `minibrain run` call, with no
  CSRF token ([Config as code](../guides/config-as-code.md)): reading and listing models, versions, model cards,
  `model.yaml` and jobs; adding versions, rescoring, deploying and undeploying; pausing and resuming training
  runs; calling a model; and, for keys on
  **All models**, listing datasets, adding a model, applying a model file and uploading a data file
  ([Send rows from a script](../guides/data.md#send-rows-from-a-script)). Every other `/api` route answers 403 to
  a key, so a key cannot make more keys, change an account, search an index or read data rows another way.
- A version's scored answers and the rows it got wrong carry text from the model's index, so a key sees them only
  when it can read every document there.
- Every change is in the [audit log](../security/audit.md) under the person, with the key's ID (`mb_` and the next 7
  characters, as on the API keys page), its name, **Through** MCP (or Management API for direct `/api` calls), and
  **Signed in with** API key.
- `/mcp` answers 401 without a valid key and 403 for a key without MCP access. Expiry and revoking work as for every
  key: a revoked or expired key is refused on its next call.
- Put `/mcp` behind the same TLS reverse proxy as the UI ([Network and ports](../security/network.md)); the key travels in
  the `Authorization` header.

## Troubleshooting

| Message | Means |
|---|---|
| `invalid API key` | The key is wrong or was revoked |
| `API key expired` | Create a new key |
| `This API key calls models on /v1 only` | The key has no MCP access: an admin creates one with it |
| `… needs a Builder key; a Builder or Admin creates one under API keys` | The key, or the person who created it, is a Viewer |
| `This API key does not cover …` | The model is outside the key's **Models**: edit its scope |
| `… needs an API key for all models` | `add_model` and `list_datasets` need a key on **All models** |
| `… is not on this install; an admin downloads it in Discover` | The base is in the catalogue but not downloaded |
| Tools are missing | A Viewer key lists only the Viewer tools ([MCP tools](../reference/mcp-tools.md)) |
