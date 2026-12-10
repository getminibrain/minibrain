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

<p class="docs-meta">
<a href="concepts.md">New to training models?</a> ·
<a href="mcp-quickstart.md">Use it from an AI agent</a> ·
<a href="https://getminibrain.com/llms.txt">llms.txt</a>
</p>

<img class="docs-hero dark:sl-hidden" src="../assets/screenshots/hero-light.webp" alt="Travel desk's Overview in minibrain: deployed v1 on local; 367 requests in 24 hours at p95 83 ms with no errors; v1 live at 90.2% label accuracy, 30.4 points above v0's 59.8%; and its latest activity">
<img class="docs-hero light:sl-hidden" src="../assets/screenshots/hero-dark.webp" alt="Travel desk's Overview in minibrain: deployed v1 on local; 367 requests in 24 hours at p95 83 ms with no errors; v1 live at 90.2% label accuracy, 30.4 points above v0's 59.8%; and its latest activity">

## Start

```sh
curl -LsSf https://getminibrain.com/install.sh | sh
```

It installs minibrain and starts it. The [Quickstart](quickstart.md) takes you from there to a trained model that
beats its baseline and answers over the API, in about 15 minutes.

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
