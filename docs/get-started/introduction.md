---
title: Introduction
description: What minibrain is, and how a model goes from your data to an OpenAI-compatible API on your own machines.
sidebar:
  order: 1
---

minibrain is an open-source platform that trains, evaluates and serves models of any size on your own data and your
own machines. Apps call the models through an OpenAI-compatible API, so any OpenAI client works. It is one Python
package with the UI built in; `minibrain serve` runs it on one machine.

## From data to an API

1. **Add data.** Upload a CSV or JSON Lines file, or read rows from a database. Each dataset sets aside held-out
   rows: no version trains on them, and every version is scored on them.
2. **Add a model.** Pick an open base model such as Qwen3, a dataset and the output, such as labels, JSON or free
   text.
3. **Read the baseline.** Version 0 is the base with instructions and no training. It is scored on the held-out rows
   as soon as the base is on the install.
4. **Train when it pays.** If v0 is good enough, keep it. Otherwise train. The new version is scored on the same
   rows and shown against v0, such as `+18.0 pts vs v0`.
5. **Deploy the winner.** The model's API name, such as `support-triage`, now answers with that version.
6. **Call it** with an API key and any OpenAI client.
7. **Improve it.** Reviewed feedback and new data make the next version, scored and compared the same way.

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="support-triage",
    messages=[{"role": "user", "content": "I was charged twice"}],
)
print(reply.choices[0].message.content)
```

`support-triage` calls the live version; `support-triage@2` calls version 2.

Weights, data, scores and logs stay on your infrastructure, and every trained version exports as safetensors.
minibrain also runs air-gapped. Each term above is defined in [Concepts](concepts.md).

## Where to start

| To | Read |
|---|---|
| Get a first answer in a few minutes | [Quickstart](quickstart.md) |
| Build a model on your own data | [Your first model](first-model.md) |
| Have Claude Code, Cursor or another agent build it | [MCP quickstart](mcp-quickstart.md) |
| Call a model from your app | [API overview](../api/overview.md) |
| Run it on several machines | [Deploy in production](../install/production.md) |
| Review how it handles data and access | [Security overview](../operate/security.md) |

## Updates and feedback

After an upgrade, Admins get one notification: "minibrain is updated to v0.2.1: see what's new". **What's new**, in
the menu under your name, opens the release highlights at any time
([See what's new](../install/upgrades.md#see-whats-new)).

**Send feedback**, in the same menu, reaches the people who build minibrain. So does a GitHub issue or discussion
([Request a feature or report a problem](../operate/troubleshooting.md#request-a-feature-or-report-a-problem)).
