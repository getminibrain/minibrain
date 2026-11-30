---
title: MCP server
description: Let Claude, Cursor and other agents list, train, compare and deploy your models through MCP, with an API key's role.
sidebar:
  order: 9
---

minibrain speaks the [Model Context Protocol](https://modelcontextprotocol.io) (MCP), so an agent such as Claude Code,
Claude Desktop or Cursor can work with your install: list models, versions, scores and datasets, add a model, train
and score versions, compare them, deploy or roll back, follow jobs and call a deployed model.

| Transport | Where | For |
|---|---|---|
| Streamable HTTP | `/mcp` on main, such as `http://127.0.0.1:8000/mcp` | Claude Code, Cursor and any client that sends a bearer header |
| stdio | `minibrain mcp`, on a machine with minibrain installed | Claude Desktop and clients that start a command |

Both run every tool through main's `/api` routes with the key, so an agent can do what the key can do through the
API, and nothing more.

## Create a key with MCP access

Admins create these keys.

1. Open **API keys** and click **Create key**.
2. **Name** it after the agent or the person using it, such as `claude-code-ana`.
3. Pick its **Scope** and **Models**: the models the key calls on `/v1`, as for any key. The MCP tools do not use
   this scope; they act with the key's role.
4. Set **MCP access** to **Viewer** or **Builder** ([what each role may do](../security/accounts.md#roles)).
5. Pick when it **Expires** and click **Create key**. The key is shown once, with the setup for Claude Code, Cursor
   and Claude Desktop under **Connect an agent**.

The key list shows each key's **MCP access**. A key whose MCP access is **None** calls `/v1` only.

## Claude Code

```sh
claude mcp add --transport http minibrain http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer mb_…"
```

Add `--scope user` to use it in every project. In Claude Code, `/mcp` lists the server and its tools.

## Cursor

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

Keep a project's `.cursor/mcp.json` out of version control: it holds the key.

## Claude Desktop

Claude Desktop starts MCP servers as commands, so it runs `minibrain mcp` over stdio. The machine needs the
`minibrain` command ([Installer](../install/installer.md)); give its full path, as `which minibrain` prints it, if
Claude Desktop does not find it. Edit `claude_desktop_config.json` (**Settings › Developer › Edit Config**; on macOS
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

`minibrain mcp` reads the key from `MINIBRAIN_API_KEY` and main's address from `MINIBRAIN_URL` or `--url`
(`http://127.0.0.1:8000` when neither is set). It calls main's `/api` over HTTP, so it can run on any machine that
reaches main. Any other client that starts a command works the same way:

```sh
MINIBRAIN_URL=https://minibrain.example.com MINIBRAIN_API_KEY=mb_… minibrain mcp
```

## Tools

| Tool | Does | Role |
|---|---|---|
| `list_models` | Lists custom and base models, with deployment, current version and score | Viewer |
| `get_model` | Reads a model: base, dataset, output, deploy rule and every version with its score | Viewer |
| `get_version` | Reads a version's evaluation: scores per metric, latency, the deploy rule's checks, its training settings and, for Builders, the rows it got wrong | Viewer |
| `compare_versions` | Compares two versions on the same held-out rows; for Builders, how many rows got better or worse | Viewer |
| `list_jobs` | Lists recent jobs with status, progress, score and error, by model, status or kind | Viewer |
| `get_job` | Reads a job: status, progress, time left, why it waits, its error and result | Viewer |
| `call_model` | Sends a prompt to a deployed model, or to `name@N`, as the Playground does | Viewer |
| `list_datasets` | Lists datasets with rows, held-out splits and the models on them | Builder |
| `add_model` | Adds a custom model on a base and a dataset and scores version 0 | Builder |
| `train_model` | Starts a training run; the new version is scored when it ends | Builder |
| `try_instructions` | Adds a prompt-only version with new instructions and scores it | Builder |
| `rescore_model` | Scores every version again with the current graders | Builder |
| `deploy_version` | Deploys a version; one never live must pass the deploy rule | Builder |
| `rollback_model` | Deploys the version live before the current one, or the one given | Builder |
| `undeploy_model` | Stops serving the model; its versions and data stay | Builder |

A Viewer key lists only the Viewer tools. Each tool declares its arguments as a JSON schema and returns JSON.

Tools are marked for the client:

- Read-only tools say so (`readOnlyHint`).
- `deploy_version`, `rollback_model` and `undeploy_model` are marked destructive (`destructiveHint`): they change
  what apps get under the model's API name, so clients can ask before running them.
- `add_model`, `train_model`, `try_instructions` and `rescore_model` start jobs that use GPU time; their descriptions
  begin with **Costly**.

A refused call comes back as a tool error with the API's status and message, such as
`403: This needs the Builder role` or `409: support-triage@3 does not meet the deploy rule: …`, so the agent can say
why.

## Resources

| URI | Holds |
|---|---|
| `minibrain://models/{model}/card` | The model card of the deployed version, else the newest ready one, as Markdown |
| `minibrain://models/{model}/versions/{version}/card` | One version's model card, as Markdown |
| `minibrain://models/{model}/versions/{version}/evaluation` | One version's evaluation, as JSON |

The resource list holds the model card of each custom model with a ready version.

## Security model

- Only admins create keys with MCP access, and their role is Viewer or Builder, never Admin: security policies,
  accounts and install settings stay with people who sign in.
- The key acts as the admin who created it, with the key's role, or that person's own role when it is lower: demote
  the person and their keys lose the same rights at once. Turning off the account deletes the keys it created.
- Every tool calls the `/api` route the UI calls, with the same role checks, so the agent can do through MCP only what
  the key can do through `/api`.
- A key with MCP access also works as a bearer token on `/api` itself (the Management API, in the account menu's
  **API reference**), with no CSRF token. `minibrain run` uses a Builder key this way
  ([Config as code](../guides/config-as-code.md)). It cannot reach `/api/keys`, `/api/accounts`, `/api/me` or the sign-in
  routes, so a key cannot make more keys or change an account.
- Every change is in the [audit log](../security/audit.md) under the person, with the key's ID (`mb_` and the next 7
  characters, as on the API keys page), its name, **Through** MCP (or Management API for direct `/api` calls), and
  **Signed in with** API key.
- `/mcp` answers 401 without a valid key and 403 for a key without MCP access. Expiry and revoking work as for every
  key: a revoked or expired key is refused on its next call.
- Put `/mcp` behind the same TLS reverse proxy as the UI ([Network](../security/network.md)); the key travels in
  the `Authorization` header.

## Troubleshooting

| Message | Means |
|---|---|
| `invalid API key` | The key is wrong or was revoked |
| `API key expired` | Create a new key |
| `This API key calls models on /v1 only` | The key has no MCP access: an admin creates one with it |
| `This needs the Builder role` | The key, or the person who created it, is a Viewer |
| Tools are missing | A Viewer key lists only the Viewer tools |
