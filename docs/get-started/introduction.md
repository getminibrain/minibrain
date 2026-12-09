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

1. **Add data.** Upload a CSV or JSON Lines file, or read rows from a database. A dataset sets held-out rows aside,
   rows no version trains on, to score every version on.
2. **Add a model.** Pick an open base model, such as Qwen3, the dataset and the output: labels, JSON or free text.
3. **Read the baseline.** Version 0 is the base with instructions and no training. It is scored on the held-out rows
   as soon as the base is on the install.
4. **Train when it pays.** If v0 is good enough, keep it. Otherwise train: the new version is scored on the same rows
   and shown against v0, such as `+18 vs v0`.
5. **Deploy the winner.** Its API name, such as `support-triage`, now answers with that version.
6. **Call it** with an API key and any OpenAI client.
7. **Improve it.** Reviewed feedback and new data make the next version, scored and compared the same way.

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="mb_...")
reply = client.chat.completions.create(
    model="support-triage",
    messages=[{"role": "user", "content": "I was charged twice"}],
)
print(reply.choices[0].message.content)
```

`support-triage` calls the live version; `support-triage@2` calls version 2.

Weights, data, scores and logs stay on your infrastructure, and every trained version exports as safetensors.
minibrain also runs air-gapped. Each term above is defined in [Concepts](concepts.md).

## Updates and feedback

After an upgrade, admins get one notification, "minibrain is updated to v0.2.0: see what's new". **What's new**, in
the menu under your name, opens the release highlights any time
([See what's new](../install/upgrades.md#see-whats-new)).
**Send feedback**, in the same menu, reaches the people who build minibrain; so does a GitHub issue or discussion
([Request a feature or report a problem](../reference/troubleshooting.md#request-a-feature-or-report-a-problem)).

## Next

- [Quickstart](quickstart.md): install, add the demo model and call it, in three steps.
- [MCP quickstart](mcp-quickstart.md): let Claude Code, Cursor or another agent build and deploy a model.
- [Your first model](first-model.md): the steps above on your own data, with training.
