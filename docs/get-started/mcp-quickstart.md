---
title: MCP quickstart
description: Have Claude Code, Cursor or another agent add, train, deploy and call a model on minibrain over MCP.
sidebar:
  order: 3
---

MCP, the Model Context Protocol, lets an agent call minibrain's tools. Here an agent adds, trains, deploys and calls
a model on the demo data.

Needs: Linux or a Mac with Apple silicon, internet access for the downloads, and an agent that speaks MCP, such as
Claude Code, Claude Desktop, Cursor, VS Code, Windsurf, Codex CLI, Gemini CLI, Zed or Goose.

## 1. Install and start

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
minibrain serve
```

Open the setup link the terminal prints, enter an email and a password of at least 12 characters, and click
**Create admin account**.

## 2. Add the demo data and its base

Agents never download a base: a download accepts the base's licence for the whole install, which is an Admin's call.

1. On **Data**, open the **+** menu and click **Demo data and model…**. Keep **Sources and datasets** ticked and
   click **Add demo data**. The dataset **Demo travel intents** is now under **Data**.
2. Open **Discover**, find **Qwen3 0.6B** and click **Download**. Tick its licence, Apache 2.0, and click
   **Download**. The row reads **Downloaded** once the download ends.

## 3. Create a key for the agent

1. Open **API keys** and click **Create key**.
2. **Name**: the agent, such as `claude-code`.
3. **Models**: keep **All models**. An agent adds models only with a key for all models.
4. **Agents (MCP)**: **Builder**. A Viewer key reads and calls models; a Builder key also adds, trains and deploys.
5. Click **Create key**.

The **Connect** dialog opens with the key filled in. The key is shown once.

## 4. Add minibrain to the agent

In **Connect**, open **Agent (MCP)**, pick your agent and copy its setup. For Claude Code:

<img class="dark:sl-hidden" src="../assets/screenshots/connect-agent-light.webp" alt="The Connect dialog's Agent (MCP) tab with the claude mcp add command for Claude Code">
<img class="light:sl-hidden" src="../assets/screenshots/connect-agent-dark.webp" alt="The Connect dialog's Agent (MCP) tab with the claude mcp add command for Claude Code">

```sh
claude mcp add --transport http minibrain http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer mb_…"
```

Every agent's setup: [Connect an agent](../api/mcp.md#connect-an-agent).

## 5. Ask for a model

> Add a minibrain model called Travel intents on Qwen3 0.6B with the Demo travel intents dataset.

The agent calls `list_datasets`, then `add_model`. v0 is scored on the held-out rows, and the agent reports the score.
The model is on **Models** under the same name.

## 6. Train, deploy, call, undeploy

Ask one at a time:

| Ask | Tools | Result |
|---|---|---|
| Train a new version and tell me when it is scored. | `train_model`, `get_job` | v1, scored. A few minutes on a laptop |
| Compare it with version 0, and deploy it if it is better. | `compare_versions`, `deploy_version` | `travel-intents` answers with v1 |
| Ask the model: my suitcase did not arrive. | `call_model` | An intent, such as `lost_luggage` |
| Undeploy it. | `undeploy_model` | Calls to `travel-intents` stop; versions, scores and data stay |

Every change the agent makes is in **Settings › Audit log** under your name, with the key and "MCP" in its details.

## Next

- [MCP tools](../reference/mcp-tools.md): every tool, the role it needs, and which ones use GPU time.
- [MCP server](../api/mcp.md): roles and the security model.
- [Your first model](first-model.md): the same journey in the UI, on your own data.
