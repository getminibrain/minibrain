---
title: MCP quickstart
description: Drive minibrain from Claude Code, Cursor or another agent over MCP, from install to a trained, deployed and tested model.
sidebar:
  order: 3
---

Your agent adds, trains, deploys and tests a model on minibrain's demo data, through minibrain's MCP server. You need
Linux or a Mac with Apple silicon, internet access for the downloads, and an agent that speaks MCP, such as Claude Code,
Claude Desktop, Cursor, VS Code, Windsurf, Codex CLI, Gemini CLI, Zed or Goose.

## 1. Install and start

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
minibrain serve
```

Open the setup link the terminal prints, enter an email and a password of at least 12 characters, and click **Create
admin account**.

## 2. Add the demo data and its base

A new install starts empty, and agents never download base models: a download accepts the base's licence for the
whole install, which is an admin's call.

1. On **Home**, click **Add demo data**, keep **Sources and datasets** and click **Add demo data**. **Demo travel
   intents** is now in the **Demo** folder under **Data**.
2. Open **Discover**, find **Qwen3 0.6B** and click **Download**. The dialog names its licence, Apache 2.0; its
   **Download** accepts it for the install. The row reads **Downloaded** when the base is here.

## 3. Create a key for the agent

1. Open **API keys** and click **Create key**.
2. Name it after the agent, such as `claude-code`.
3. Keep **All models**: adding a model needs a key for all models.
4. Set **Agents (MCP)** to **Builder**: a Viewer key reads and calls models, a Builder key also adds, trains and
   deploys them.
5. Click **Create key**.

The **Connect** view opens with the key filled in. It is shown once.

## 4. Add minibrain to the agent

In **Connect**, open **Agent (MCP)**, pick your agent and copy its setup. For Claude Code:

```sh
claude mcp add --transport http minibrain http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer mb_…"
```

Every agent's setup is on [MCP server](../api/mcp.md#connect-an-agent).

## 5. Ask for a model

Ask the agent:

> Add a minibrain model called Travel intents on Qwen3 0.6B with the Demo travel intents dataset.

It calls `list_datasets`, then `add_model`. Version 0, the base with instructions, is scored on the held-out rows,
and the agent reports its score. The model is on **Models** under the same name.

## 6. Train, deploy, test, undeploy

Ask, one at a time:

1. > Train a new version and tell me when it is scored.

   `train_model` starts a training run; the agent follows it with `get_job`. On a laptop this takes a few minutes.
2. > Compare it with version 0, and deploy it if it is better.

   `compare_versions`, then `deploy_version`. Apps calling `travel-intents` now get the new version.
3. > Ask the model: my suitcase did not arrive.

   `call_model` sends the prompt and returns the answer, such as `lost_luggage`.
4. > Undeploy it.

   `undeploy_model` stops serving it. Its versions, scores and data stay.

Every change is in **Settings › Audit log**, under you, the key's ID and **Through MCP**.

## Next

- [MCP tools](../reference/mcp-tools.md): every tool, the role it needs, and which ones cost GPU time.
- [MCP server](../api/mcp.md): every agent's setup, roles and the security model.
- [Your first model](first-model.md): the same journey in the UI, on your own data.
