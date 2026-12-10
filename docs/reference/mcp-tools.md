---
title: MCP tools
description: Every tool minibrain's MCP server offers, the role its key needs, and which tools cost GPU time.
sidebar:
  order: 5
---

This page lists every tool the [MCP server](../api/mcp.md) offers. A key lists only the tools its role allows.
Builder tools also need the model in the key's scope; `add_model` and `list_datasets` need a key for all models. No
key has the Admin role. Setup: [MCP quickstart](../get-started/mcp-quickstart.md).

| Mark | Means |
|---|---|
| Read-only | Changes nothing (`readOnlyHint`) |
| Changes data | Changes a job or a model, not what apps get |
| Costly | Starts a job that uses GPU time |
| Changes what apps get | Changes the version apps get under the model's API name; clients may ask before running it (`destructiveHint`) |

<!-- tools:begin -->
| Tool | Does | Role | Marks |
|---|---|---|---|
| `list_models` | Lists the models on this minibrain install: custom models (yours, with versions, scores and deployment) and the base models they build on. Use a model's API name with the other tools. | Viewer | Read-only |
| `get_model` | Reads one model: its base, dataset, output format, deploy rule and every version with its held-out score, status and whether it passes the deploy rule. | Viewer | Read-only |
| `get_version` | Reads one version's evaluation: held-out and test-set scores per metric, latency, the deploy rule's checks, its training settings and, for Builders, the held-out rows it got wrong. | Viewer | Read-only |
| `compare_versions` | Compares two versions of a model on the same held-out rows: scores side by side, the change per metric and, for Builders, how many rows got better or worse with examples of the worse ones. | Viewer | Read-only |
| `list_datasets` | Lists the datasets on this install with their rows, held-out splits and the models trained on them. add_model takes a dataset's slug. | Builder | Read-only |
| `list_jobs` | Lists recent jobs, newest first: training, scoring, downloads and the rest, with status, progress, score and error. Filter by model, status or kind. | Viewer | Read-only |
| `get_job` | Reads one job: status, progress, time left, why it waits, its error and its result. | Viewer | Read-only |
| `pause_job` | Pauses a training run: a running one saves a checkpoint at its current step, stops and frees its GPU; a queued one waits. Only training runs pause. Continue it with resume_job. | Builder | Changes data |
| `resume_job` | Queues a paused training run again on the machine that holds its checkpoint, where it continues from that step. Refused when that machine has left its pool. | Builder | Changes data |
| `call_model` | Sends a prompt to a deployed model, or to version N with name@N, and returns its answer. The call runs as in the Playground, with the model's instructions and output format. | Viewer | Read-only |
| `add_model` | Adds a custom model on a base, with a dataset or none yet. With a dataset, it starts scoring version 0 (the base with the model's instructions) on the dataset's held-out rows; on a base still downloading, once it is here. With no data, version 0 is Not scored until a dataset or test examples are added, and still deploys under the default deploy rule. A classify model with no data needs its labels. | Builder | Costly |
| `train_model` | Starts a training run on the model's newest dataset version, using GPU time. The new version is scored on the same held-out rows when training ends; follow it with get_job. | Builder | Costly |
| `try_instructions` | Adds a prompt-only version with these instructions, saves them as the model's instructions and scores the version on the held-out rows, without training. | Builder | Costly |
| `rescore_model` | Scores every ready version again with the model's current graders and judge, so their scores stay comparable. | Builder | Costly |
| `deploy_version` | Makes a version the one apps get under the model's API name, and deploys the model if it is not. A version that was never live must pass the model's deploy rule. Apps get the new answers within seconds. | Builder | Changes what apps get |
| `rollback_model` | Deploys the version that was live before the current one, or the version given. Apps get its answers within seconds. | Builder | Changes what apps get |
| `undeploy_model` | Stops serving the model: apps calling its API name get 404 until it is deployed again. Its versions, scores and data stay. | Builder | Changes what apps get |
<!-- tools:end -->

Downloading a base model is not a tool: it accepts the base's licence for the whole install, so an Admin downloads it
in **Discover**.

`uv run python scripts/mcp_tools.py` generates the table from the server's tools; a test fails when they differ.
