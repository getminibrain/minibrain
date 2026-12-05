---
title: MCP server
description: Let Claude, Cursor and other agents list, train, compare and deploy your models through MCP, with an API key's role.
sidebar:
  order: 9
---

minibrain speaks the [Model Context Protocol](https://modelcontextprotocol.io) (MCP), so an agent such as Claude Code,
Claude Desktop or Cursor can work with your install: list models, versions, scores and datasets, add a model, train
and score versions, compare them, deploy or roll back, follow, pause and resume jobs and call a deployed model.

| Transport | Where | For |
|---|---|---|
| Streamable HTTP | `/mcp` on the coordinator, such as `http://127.0.0.1:8000/mcp` | Claude Code, Cursor and any client that sends a bearer header |
| stdio | `minibrain mcp`, on a machine with minibrain installed | Claude Desktop and clients that start a command |

Both run every tool through the coordinator's `/api` routes with the key, so an agent can do what the key can do through the
API, and nothing more.

## Create a key with MCP access

Admins create these keys.

1. Open **API keys** and click **Create key**.
2. **Name** it after the agent or the person using it, such as `claude-code-ana`.
3. Pick its **Scope** and **Models**: the models the key calls on `/v1`, as for any key. The MCP tools see and change
   only those models, and read only the documents the key's **Documents** labels open. `add_model` and
   `list_datasets` reach data beyond any one model, so they need **All models**.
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

`minibrain mcp` reads the key from `MINIBRAIN_API_KEY` and the coordinator's address from `MINIBRAIN_URL` or `--url`
(`http://127.0.0.1:8000` when neither is set). It calls the coordinator's `/api` over HTTP, so it can run on any machine that
reaches the coordinator. Any other client that starts a command works the same way:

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
| `add_model` | Adds a custom model on a base and a dataset, or with no data yet; version 0 is scored on the dataset, or shows `"score": "Not scored"` until a dataset or test examples are added ([start with no data](../guides/evaluation.md#start-with-no-data)) | Builder |
| `train_model` | Starts a training run; the new version is scored when it ends | Builder |
| `try_instructions` | Adds a prompt-only version with new instructions and scores it | Builder |
| `rescore_model` | Scores every version again with the current graders | Builder |
| `deploy_version` | Deploys a version; one never live must pass the deploy rule | Builder |
| `rollback_model` | Deploys the version live before the current one, or the one given | Builder |
| `undeploy_model` | Stops serving the model; its versions and data stay | Builder |
| `pause_job` | Pauses a training run: a running one saves a checkpoint and frees its GPU, a queued one waits | Builder |
| `resume_job` | Resumes a paused training run from its checkpoint, on the machine that holds it | Builder |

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
- The key never gets more than its own scope, on `/v1`, `/mcp` and `/api` alike: its models, its document labels and
  its role. Lists show only its models and their jobs; another model answers 403 (`This API key does not cover …`)
  and another model's job 404, as an unknown one does. `call_model` searches a model's index with the key's labels,
  not the groups of the person who created the key.
- Every tool calls the `/api` route the UI calls, with the same role checks, so the agent can do through MCP only what
  the key can do through `/api`.
- A key with MCP access also works as a bearer token on the `/api` routes the tools and `minibrain run` call, with no
  CSRF token ([Config as code](../guides/config-as-code.md)): reading and listing models, versions, model cards,
  `minibrain.yaml` and jobs; adding versions, rescoring, deploying and undeploying; pausing and resuming training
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
| `This needs the Builder role` | The key, or the person who created it, is a Viewer |
| `This API key does not cover …` | The model is outside the key's **Models**: edit its scope |
| `This needs an API key for all models` | `add_model` and `list_datasets` need a key on **All models** |
| Tools are missing | A Viewer key lists only the Viewer tools |
