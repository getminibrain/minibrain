---
title: MCP quickstart
description: Have Claude Code, Cursor or another agent train, deploy and call a model on minibrain over MCP.
sidebar:
  order: 3
---

MCP, the Model Context Protocol, lets an agent call minibrain's tools. Here you install minibrain, add the demo model
with one click, connect your agent with one command, and ask it to train, deploy and call the model. About 15
minutes, most of it training.

Needs: Linux or a Mac with Apple silicon, internet access for the downloads, and an agent that speaks MCP, such as
Claude Code, Claude Desktop, Cursor, VS Code, Windsurf, Codex CLI, Gemini CLI, Zed or Goose.

## 1. Install

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
```

When it asks **Start minibrain now?**, press Enter. The setup page opens in your browser: enter an email and a
password of at least 12 characters, and click **Create admin account**.

## 2. Add the demo model

On **Home**, click **Add the demo model and data**, then **Add demo data and model** in the dialog. This downloads the
base, Qwen3 0.6B, and accepts its Apache 2.0 licence for the install, which only an Admin can do: agents never download
a base. **Demo travel intents** opens, and its version 0 is scored within a few minutes.

## 3. Connect your agent

1. Open **API keys** and click **Connect an agent**.
2. Pick your agent, then click **Create a key for** it. The key is a Builder key for all models, named after the
   agent, and is shown once.
3. Copy the setup it fills in and run it. For Claude Code:

```sh
claude mcp add --transport http minibrain http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer mb_…"
```

<img class="dark:sl-hidden" src="../assets/screenshots/connect-agent-light.webp" alt="Connect an agent: Create a key for Claude Code, ringed, above the claude mcp add command it fills in">
<img class="light:sl-hidden" src="../assets/screenshots/connect-agent-dark.webp" alt="Connect an agent: Create a key for Claude Code, ringed, above the claude mcp add command it fills in">

Every agent's setup: [Connect an agent](../api/mcp.md#connect-an-agent).

## 4. Ask for the whole journey

> Train the Demo travel intents model on minibrain until a version beats v0, deploy the best one, and ask it "my
> suitcase did not arrive".

The agent works through the tools on its own and reports as it goes:

1. `train_model` starts v1, and `get_job` follows the run. About 6 minutes on an Apple silicon Mac.
2. `compare_versions` puts v1 beside v0 on the same held-out rows.
3. `deploy_version` makes the better one live as `demo-travel-intents`.
4. `call_model` asks it, and the answer is one of the 5 intents, such as `lost_luggage`.

Prefer one step at a time? Ask each on its own:

| Ask | Tools | Result |
|---|---|---|
| Train a new version of Demo travel intents and tell me when it is scored. | `train_model`, `get_job` | v1, scored |
| Compare it with version 0, and deploy it if it is better. | `compare_versions`, `deploy_version` | `demo-travel-intents` answers with v1 |
| Ask the model: my suitcase did not arrive. | `call_model` | An intent, such as `lost_luggage` |
| Undeploy it. | `undeploy_model` | Calls stop; versions, scores and data stay |

Every change the agent makes is in **Settings › Audit log** under your name, with the key and "MCP" in its details.

## Next

- [MCP tools](../reference/mcp-tools.md): every tool, the role it needs, and which ones use GPU time.
- [MCP server](../api/mcp.md): roles and the security model.
- [Your first model](first-model.md): the same journey in the UI, on your own data.

## If something goes wrong

### MB-MCP-01

```text
This API key calls models on /v1 only. Create one with MCP access under API keys, or ask an admin.
```

**Fix:** The key has no agent access: create one with **Connect an agent**.

### MB-MCP-06

The agent cannot reach `127.0.0.1:8000`

**Fix:** Keep `minibrain serve` running, and run the agent on the same machine or point the setup at the install's
address.

### MB-MCP-02

The agent says it may not train or deploy

**Fix:** The key has Viewer access: create a Builder key with **Connect an agent**.
