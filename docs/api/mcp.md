---
title: MCP server
description: Let Claude Code, Cursor, VS Code and other agents list, train, compare and deploy your models through MCP.
sidebar:
  order: 9
---

minibrain speaks the [Model Context Protocol](https://modelcontextprotocol.io) (MCP), which lets an agent such as
Claude Code, Cursor or VS Code call its tools. The agent reads models, versions, scores and datasets, adds a model,
trains, scores and compares versions, deploys or rolls back, follows jobs and calls deployed models, all with an API
key's role. New to it: the [MCP quickstart](../get-started/mcp-quickstart.md) goes from install to a deployed model
in six steps.

:::note[At a glance]
- Click **API keys › Connect an agent**, pick your agent and copy the setup it fills in.
- A key's MCP role is Viewer or Builder, never Admin.
:::

For Claude Code:

```sh
claude mcp add --transport http minibrain http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer mb_…"
```

| Transport | Where | For |
|---|---|---|
| Streamable HTTP | `/mcp` on the coordinator, such as `http://127.0.0.1:8000/mcp` | Agents that send a bearer header: Claude Code, Cursor, VS Code, Windsurf, Gemini CLI |
| stdio | `minibrain mcp`, on a machine with minibrain installed | Agents that start a command: Claude Desktop, Codex CLI, Zed, Goose |

Both run every tool through the coordinator's `/api` routes with the key: an agent does what the key can do through
the API, and nothing more.

## Create a key with MCP access

Needs: the Builder role.

1. Open **API keys** and click **Create key**.
2. **Name** it after the agent or the person using it, such as `claude-code-ana`.
3. **Models**: **All models**, or the models it may see and change. `add_model` and `list_datasets` reach data
   beyond one model, so they need **All models**.
4. **Documents**: the access groups whose documents it reads, as for any key.
5. **Agents (MCP)**: **Viewer** or **Builder** ([what each role may do](../operate/accounts.md#roles)).
6. **Expires**, then click **Create key**.

**Connect** opens with the key, shown once. Its **Agent (MCP)** tab holds the setup for each agent below, with your
address and key filled in. A Builder's key with MCP access expires within 90 days; an Admin's can last longer. The key
list shows each key's **Agents** role; a key with **None** calls `/v1` only.

## Connect an agent

The quickest way: **API keys › Connect an agent**, pick your agent, and click **Create a key for** it. That makes a
Builder key for all models, named after the agent, and fills it into the setup to copy. **Use › Connect** on a model
offers the same. By hand, replace `mb_…` below with a key and `http://127.0.0.1:8000` with your install's address.

:::caution
Keep a project's agent config out of version control: it holds the key.
:::

### Claude Code

```sh
claude mcp add --transport http minibrain http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer mb_…"
```

`--scope user` adds it to every project. `/mcp` in Claude Code lists the server and its tools.

### Cursor

`~/.cursor/mcp.json` for every project, or `.cursor/mcp.json` for one:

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

### Claude Desktop

Claude Desktop starts servers as commands, so it runs `minibrain mcp` over stdio. The machine needs the `minibrain`
command ([Installer](../install/installer.md)); give its full path, as `which minibrain` prints it, if the agent does
not find it. Edit `claude_desktop_config.json` (**Settings › Developer › Edit Config**; on macOS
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

`minibrain mcp` reads the key from `MINIBRAIN_API_KEY` and the coordinator's address from `--url` or `MINIBRAIN_URL`
(`http://127.0.0.1:8000` when neither is set). It calls the coordinator over HTTP, so it runs on any machine that
reaches the coordinator:

```sh
MINIBRAIN_URL=https://minibrain.example.com MINIBRAIN_API_KEY=mb_… minibrain mcp
```

## Tools

[MCP tools](../reference/mcp-tools.md) lists every tool, what it does and the role it needs. A key lists only the tools
its role allows. Each tool declares its arguments as a JSON schema and returns JSON.

| Mark | Tools | Why |
|---|---|---|
| `readOnlyHint` | Every tool that only reads | They change nothing |
| `destructiveHint` | `deploy_version`, `rollback_model`, `undeploy_model` | They change what apps get under the model's API name, so clients can ask first |
| Description starts with **Costly** | `add_model`, `train_model`, `try_instructions`, `rescore_model` | They start jobs that use GPU time |

- A refused call comes back as a tool error with the API's status and message, such as
  `409: support-triage@3 does not meet the deploy rule: …`, so the agent can say why.
- The server's instructions tell the agent which key a missing tool needs, so it answers "deploying needs a Builder
  key; a Builder or Admin creates one under API keys" rather than that no tool does it.
- Downloading a base model is not a tool: it accepts the base's licence for the whole install, so an Admin downloads it
  in **Discover**.

## Resources

| URI | Holds |
|---|---|
| `minibrain://models/{model}/card` | The model card of the deployed version, else the newest ready one, as Markdown |
| `minibrain://models/{model}/versions/{version}/card` | One version's model card, as Markdown |
| `minibrain://models/{model}/versions/{version}/evaluation` | One version's evaluation, as JSON |

The resource list holds the card of each custom model with a ready version.

## Security model

| Rule | How it holds |
|---|---|
| Role | A key's MCP role is Viewer or Builder, never Admin: policies, accounts and install settings stay with people who sign in |
| Person | The key acts as the person who created it, with the key's role or that person's own when it is lower. Demote the person and their keys lose the same rights at once. Turning off the account deletes the keys it created |
| Scope | The key never gets more than its own scope, on `/v1`, `/mcp` and `/api` alike: its models, its access groups and its role. Another model answers 403 (`This API key does not cover …`); another model's job answers 404, as an unknown one does. `call_model` searches an index with the key's access groups, not its creator's |
| Scored answers | A version's scored answers carry text from the model's index, so a key sees them only when it reads every document there |
| Audit | Every change is in the [audit log](../operate/audit.md) under the person, with the key's ID (`mb_` and the next 7 characters), its name, **Through** MCP (or Management API for direct `/api` calls) and **Signed in with** API key |
| Refusals | `/mcp` answers 401 without a valid key and 403 for a key without MCP access. A revoked or expired key is refused on its next call |
| TLS | Put `/mcp` behind the same TLS reverse proxy as the UI ([Network and ports](../operate/network.md)): the key travels in the `Authorization` header |

### The /api routes a key reaches

A key with MCP access also works as a bearer token, without a CSRF token, on the `/api` routes the tools and
`minibrain run` call ([Config as code](../install/config-as-code.md)). Every other `/api` route answers 403 to a
key. The routes it reaches:

- reading models, versions, cards, `model.yaml` and jobs;
- adding versions, rescoring, deploying and undeploying;
- pausing and resuming training, and calling a model;
- on **All models**: listing datasets, adding a model, applying a model file and uploading a data file
  ([Send rows from a script](../build/data.md#send-rows-from-a-script)).

## Troubleshooting

### MB-SERVE-01

```text
invalid API key
API key expired
```

**Fix:** For `invalid API key`, the key is wrong or revoked: check it, or create another. For `API key expired`, create
a new key.

### MB-MCP-01

```text
This API key calls models on /v1 only
```

**Fix:** Create a key with **Agents (MCP)** set.

### MB-MCP-02

```text
… needs a Builder key; a Builder or Admin creates one under API keys
```

**Fix:** The key, or the person who created it, is a Viewer.

### MB-SERVE-02

```text
This API key does not cover …
```

**Fix:** The model is outside the key's **Models**: edit its scope.

### MB-MCP-03

```text
… needs an API key for all models
```

**Fix:** `add_model` and `list_datasets` need a key on **All models**.

### MB-MCP-04

```text
… is not on this install; an admin downloads it in Discover
```

**Fix:** An Admin downloads the base in **Discover**.

### MB-MCP-05

Tools are missing

**Fix:** A Viewer key lists only the Viewer tools ([MCP tools](../reference/mcp-tools.md)).
