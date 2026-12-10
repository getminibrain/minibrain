---
title: MCP quickstart
description: Have Claude Code, Cursor or another agent train, deploy and call a model on minibrain over MCP.
sidebar:
  order: 3
---

MCP, the Model Context Protocol, lets an agent call minibrain's tools. Here you install minibrain, add the demo model
with one click, connect your agent, and ask it to train, deploy and call the model. About 10 minutes, most of it
training.

Needs: Linux or a Mac with Apple silicon, internet access for the downloads, and an agent that speaks MCP, such as
Claude Code, Claude Desktop, Cursor, VS Code, Windsurf, Codex CLI, Gemini CLI, Zed or Goose.

<div class="docs-flow">

1. Install minibrain:

   ```sh
   curl -LsSf https://getminibrain.com/install.sh | sh
   ```

2. Press **Y** to start it, and create your admin account in the page that opens.

3. On **Home**, click **Add the demo model and data**, then **Add demo data and model**. It downloads the base, Qwen3
   0.6B, and scores **Demo travel intents** version 0 in about 3 minutes. Agents never download a base: accepting its
   licence is an Admin's step.

   <img class="dark:sl-hidden" src="../assets/screenshots/demo-dialog-light.webp" alt="The demo dialog with Demo sources and datasets and A demo model ticked, and Add demo data and model ringed">
   <img class="light:sl-hidden" src="../assets/screenshots/demo-dialog-dark.webp" alt="The demo dialog with Demo sources and datasets and A demo model ticked, and Add demo data and model ringed">

4. Open **API keys**, click **Connect an agent**, pick your agent and click **Create a key for** it. The key is a
   Builder key for all models, named after the agent, and is shown once.

   <img class="dark:sl-hidden" src="../assets/screenshots/connect-agent-light.webp" alt="Connect an agent: Create a key for Claude Code, ringed, above the claude mcp add command it fills in">
   <img class="light:sl-hidden" src="../assets/screenshots/connect-agent-dark.webp" alt="Connect an agent: Create a key for Claude Code, ringed, above the claude mcp add command it fills in">

5. Run the setup it fills in. For Claude Code:

   ```sh
   claude mcp add --transport http minibrain http://127.0.0.1:8000/mcp \
     --header "Authorization: Bearer mb_…"
   ```

   Every agent's setup: [Connect an agent](../api/mcp.md#connect-an-agent).

6. Ask your agent:

   > Train the Demo travel intents model on minibrain until a version beats v0, deploy the best one, and ask it "my
   > suitcase did not arrive".

   It calls `train_model` and follows the run with `get_job`, about 6 minutes on an Apple silicon Mac. Then
   `compare_versions` puts v1 beside v0, `deploy_version` makes the better one live as `demo-travel-intents`, and
   `call_model` asks it. The answer is one of the 5 intents, such as `lost_luggage`.

</div>

Every change the agent makes is in **Settings › Audit log** under your name, with the key and "MCP" in its details.

## One step at a time

Ask each on its own:

| Ask | Tools | Result |
|---|---|---|
| Train a new version of Demo travel intents and tell me when it is scored. | `train_model`, `get_job` | v1, scored |
| Compare it with version 0, and deploy it if it is better. | `compare_versions`, `deploy_version` | `demo-travel-intents` answers with v1 |
| Ask the model: my suitcase did not arrive. | `call_model` | An intent, such as `lost_luggage` |
| Undeploy it. | `undeploy_model` | Calls stop; versions, scores and data stay |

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
