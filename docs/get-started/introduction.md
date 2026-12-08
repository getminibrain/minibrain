---
title: Introduction
description: What minibrain is, how a model goes from your data to an API, and the few things you work with.
sidebar:
  order: 1
---

minibrain is an open-source platform to train, evaluate and serve models of any size on your own data, on your own
hardware or cloud. Apps call the models through an OpenAI-compatible API, so any OpenAI client works. It is one Python
package with the web UI built in, and one command runs it on a single machine.

## What you get

- Models of any size, from a fast task model to a private frontier endpoint, on the open base model that fits the job.
- Evaluation first: every model starts as a scored baseline, and each trained version is compared on the same
  held-out rows.
- Private by default: it runs on your infrastructure, from signed releases. It can also run fully air-gapped.
- Yours to keep: weights, data, scores and logs stay on your infrastructure, and you can export a model at any time.

## From data to an API

1. Add data. Upload a CSV or JSON Lines file, or read rows from a database. minibrain makes it a dataset and sets
   held-out rows aside for scoring. No data yet? A model can start without it.
2. Add a model. Pick a base model, the dataset and the output: labels, JSON or free text.
3. Read the baseline. Version 0, the base model with instructions, is scored on the held-out rows as soon as the base
   is on the install.
4. Train only when it pays. If version 0 is good enough, keep it. Otherwise train with one click: the new version is
   scored on the same rows and shown against the baseline, such as `+18 vs v0`.
5. Deploy the version that wins. Its API name, such as `support-triage`, now routes to it.
6. Call it over the API with an API key and any OpenAI client.
7. Improve it. Reviewed feedback and new data lead to the next version, which is scored and compared the same way.

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="mb_...")
reply = client.chat.completions.create(
    model="support-triage",
    messages=[{"role": "user", "content": "I was charged twice"}],
)
print(reply.choices[0].message.content)
```

`support-triage` follows the live version; `support-triage@2` calls version 2.

## Concepts

A model has one base model, one dataset and a list of versions, and a deployment runs its live version on a pool of
machines: [Concepts](concepts.md) explains every term.

## Updates and feedback

After an upgrade, admins get one notification, "minibrain is updated to v0.1.3: see what's new", which opens the
highlights of the new release; **What's new** in the menu under your name opens them any time
([See what's new](../install/upgrades.md#see-whats-new)). Tell the people who build minibrain what you need with
**Send feedback** in the same menu, or on GitHub through an issue or a discussion
([Request a feature or report a problem](../reference/troubleshooting.md#request-a-feature-or-report-a-problem)).
minibrain is open source: the line at the foot of **What's new** links to the repository, and a star helps others
find it.

## Where to go next

- [Quickstart](quickstart.md): install, add the demo model and get an answer over the API, in three steps.
- [MCP quickstart](mcp-quickstart.md): have Claude Code, Cursor or another agent add, train and deploy a model.
- [Installation](installation.md): run minibrain on your machine in a few minutes.
- [Your first model](first-model.md): the steps above, click by click, ending with a call from Python.
- [Data](../guides/data.md) and [Base models](../guides/models.md): what goes into a model.
- [API overview](../api/overview.md): call your models from apps.
- [Add machines](../install/machines.md): train and serve on more GPUs.
