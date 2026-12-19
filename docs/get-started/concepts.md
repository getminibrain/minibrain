---
title: Concepts
description: How minibrain improves a model, in plain words, then every term it uses, linked to its page.
sidebar:
  order: 5
---

New to training models? Start with the six ideas below, one card each. The terms minibrain uses follow, each linked
to the page that covers it.

## In plain words

<div class="docs-cards docs-cards-3 not-content">
<a class="docs-card" data-icon="box" href="../build/models.md"><strong>A base model is a capable generalist</strong><span>An open model such as Qwen3. It already writes and follows instructions, like a new hire on day one who knows nothing about your business.</span></a>
<a class="docs-card" data-icon="clipboard-text" href="../build/evaluation.md"><strong>Version 0 is instructions, not training</strong><span>The base with your instructions and a few examples. For many tasks it is good enough, and you never train.</span></a>
<a class="docs-card" data-icon="barbell" href="../build/training.md"><strong>Training teaches your task</strong><span>A small add-on, an adapter (LoRA), learns from your own question-and-answer rows. The base stays as it was.</span></a>
<a class="docs-card" data-icon="eye-off" href="../build/data.md#splits"><strong>Held-out rows keep the score honest</strong><span>Rows set aside that no version learns from. Every version is scored on them, like an exam with unseen questions.</span></a>
<a class="docs-card" data-icon="trophy" href="../build/evaluation.md#the-deploy-rule"><strong>Each version must beat the baseline</strong><span>Scored on the same rows and shown against v0, such as +18.0 pts. You deploy the winner and can always roll back.</span></a>
<a class="docs-card" data-icon="key" href="../build/training.md#what-a-version-keeps"><strong>The model is yours</strong><span>Weights, data, scores and logs stay on your machines, and a trained version exports as standard model files.</span></a>
</div>

## What goes into a model

| Term | Meaning |
|---|---|
| [Base model](../build/models.md) | An open model, such as Qwen3, that every version builds on. From the catalogue, Hugging Face, a bucket or a folder on the server |
| [Dataset](../build/data.md) | Rows of text the model reads, each with the answer it should give, built from files or tables |
| [Dataset version](../build/data.md#dataset-versions) | A saved, unchanging copy of a dataset's rows. Every training run and score uses one |
| [Held-out rows](../build/data.md#splits) | Rows of a dataset version that no version trains on. Every version is scored on them |
| [Model](../build/custom-models.md) | What apps call, by its API name: one base model, one dataset and a list of versions |

## Versions and scores

| Term | Meaning |
|---|---|
| [Version](../build/training.md#what-a-version-keeps) | One fixed result: the base, the instructions and, once trained, the weights and the data they learned from. Numbered from v0; never changes |
| [Version 0](../build/training.md#when-to-train) | The untrained baseline made with the model: the base with instructions and a few examples. Deployable as it is |
| [Adapter](../build/training.md#what-a-run-does) | The LoRA weights a run trains on top of the base. The base's own weights stay unchanged |
| [Grader](../build/evaluation.md#how-a-version-is-scored) | A check that scores each answer on the held-out rows, such as Label accuracy or Exact match |
| [Deploy rule](../build/evaluation.md#the-deploy-rule) | The checks a version's scores must pass to be deployed. By default: at least as good as the live version |

## Calling a model

| Term | Meaning |
|---|---|
| [Deployment](../build/deployments.md) | A model's live version running on a pool, with a number of replicas |
| [GPU class](../build/gpu-classes.md) | How a deployment holds GPU memory: Always on takes whole GPUs, Fixed reserves a size, On demand unloads to make room and loads on the next request |
| [API key](../api/overview.md#create-an-api-key) | A key starting with `mb_` that names the models it may call |
| [Feedback](../build/feedback.md) | A rating or correction of an answer. Once a reviewer accepts it, it joins the next training data |

## Where it runs

| Term | Meaning |
|---|---|
| [Job](../reference/jobs.md) | Work minibrain runs for you, such as a download, a training run or scoring, with its logs on **Jobs** |
| [Pool](../install/machines.md#pools) | A named group of machines that trains and serves. `local` is the machine `minibrain serve` runs on |
| [Coordinator](../reference/architecture.md#the-parts) | The process that owns the database, jobs and settings, and serves the UI and the API |
| [Gateway](../reference/how-serving-works.md#the-request-path) | The process that checks the API key of each `/v1` request and routes it to an engine |
| [Worker](../install/machines.md#what-runs-on-the-machine) | The process that runs jobs on its machine and starts engines for the models deployed to its pool. Other machines join with `minibrain worker` |
| [Engine](../reference/how-serving-works.md#engines) | The process that runs one base model, with its versions' adapters loaded, and answers requests |

`minibrain serve` runs a coordinator, a gateway and a worker together on one machine. How the parts fit together:
[How minibrain works](how-it-works.md).
