---
title: Introduction
description: What minibrain is, how to get a first answer, and where to go next for what you want to do.
sidebar:
  order: 1
---

<img class="docs-lockup dark:sl-hidden" src="https://getminibrain.com/brand/minibrain-light.svg" alt="minibrain">
<img class="docs-lockup light:sl-hidden" src="https://getminibrain.com/brand/minibrain-dark.svg" alt="minibrain">

minibrain trains AI models on your data, proves each version with evals, and serves the best one behind an
OpenAI-compatible API, all on your own machines. It is open source and runs models of any size.

Using an AI agent? Give it [`llms.txt`](https://getminibrain.com/llms.txt), or let it drive minibrain through the
[MCP quickstart](mcp-quickstart.md).

New to training models? [Concepts](concepts.md) explains the ideas in plain words, in five minutes.

## Get a first answer

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
minibrain serve
```

Open the setup link it prints, add the demo model and deploy it, then call it like any OpenAI model:

```python title="app.py"
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="mb_…")
reply = client.chat.completions.create(
    model="demo-travel-intents",
    messages=[{"role": "user", "content": "My suitcase did not arrive"}],
)
print(reply.choices[0].message.content)
```

Every step, with what you see after each: [Quickstart](quickstart.md).

## Choose what to do

<div class="docs-cards not-content">
<a class="docs-card" data-icon="school" href="first-model.md"><strong>Build a model on your data</strong><span>From a CSV or a database to a scored, deployed model.</span></a>
<a class="docs-card" data-icon="plug-connected" href="../api/overview.md"><strong>Call it from your app</strong><span>Keys, endpoints and errors of the OpenAI-compatible API.</span></a>
<a class="docs-card" data-icon="topology-star-3" href="../install/production.md"><strong>Run it in production</strong><span>The coordinator, gateways and GPU machines, step by step.</span></a>
<a class="docs-card" data-icon="lock" href="../operate/security.md"><strong>Review its security</strong><span>Data, access, encryption, audit and what leaves your network.</span></a>
</div>

## What you can build

<div class="docs-cards docs-cards-3 not-content">
<a class="docs-card" data-icon="arrows-split" href="first-model.md"><strong>Classify and route</strong><span>Sort messages, tickets or documents into your labels.</span></a>
<a class="docs-card" data-icon="braces" href="../build/extract.md"><strong>Extract to JSON</strong><span>Pull fields out of text into a schema you define.</span></a>
<a class="docs-card" data-icon="pencil" href="../build/rewrite.md"><strong>Rewrite in your style</strong><span>Turn drafts into your house style and tone.</span></a>
<a class="docs-card" data-icon="sql" href="../build/text-to-sql.md"><strong>Text-to-SQL</strong><span>Questions to one read-only query on your database.</span></a>
<a class="docs-card" data-icon="file-text" href="../build/answer.md"><strong>Answer from documents</strong><span>Answers that cite your documents, by access group.</span></a>
<a class="docs-card" data-icon="file-search" href="../build/your-own-rag.md"><strong>Your own RAG</strong><span>Train a model to answer from what your own search finds.</span></a>
</div>

## How it works

Every model improves in the same loop, and every version is scored on the same held-out rows, so versions compare
fairly.

<ol class="docs-steps not-content">
<li><a href="../build/data.md"><strong>Add data</strong></a><span>Upload a file or read rows from a database. Held-out rows are set aside: no version trains on them.</span></li>
<li><a href="../build/evaluation.md"><strong>Read the baseline</strong></a><span>Version 0 is the base model with your instructions and no training, scored on the held-out rows.</span></li>
<li><a href="../build/training.md"><strong>Train when it pays</strong></a><span>If v0 falls short, train. The new version is scored on the same rows and shown against v0, such as <code>+18.0 pts vs v0</code>.</span></li>
<li><a href="../build/deployments.md"><strong>Deploy the best</strong></a><span>Its API name answers with that version. Earlier versions stay callable as <code>name@N</code>.</span></li>
<li><a href="../build/feedback.md"><strong>Improve from use</strong></a><span>Reviewed feedback and new rows feed the next version, and the loop starts again.</span></li>
</ol>

Weights, data, scores and logs stay on your machines, and every trained version exports as safetensors.

## Already use OpenAI?

Change `base_url` to your install's `/v1` and the key to a minibrain key; the rest of your code stays
([What differs from OpenAI](../api/overview.md#what-differs-from-openai)).
