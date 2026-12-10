---
title: Concepts
description: The terms minibrain uses, from base model and dataset to pool and engine, each linked to the page that covers it.
sidebar:
  order: 6
---

This page defines the terms minibrain uses, in the order you meet them. Each links to the page that covers it.

## What goes into a model

| Term | Meaning |
|---|---|
| [Base model](../guides/models.md) | An open model, such as Qwen3, that every version builds on. From the catalogue, Hugging Face, a bucket or a folder on the server |
| [Dataset](../guides/data.md) | Rows of text the model reads, each with the answer it should give, built from files or tables |
| [Dataset version](../guides/data.md#dataset-versions) | A saved, unchanging copy of a dataset's rows. Every training run and score uses one |
| [Held-out rows](../guides/data.md#splits) | Rows of a dataset version that no version trains on. Every version is scored on them |
| [Model](../guides/custom-models.md) | What apps call, by its API name: one base model, one dataset and a list of versions |

## Versions and scores

| Term | Meaning |
|---|---|
| [Version](../guides/training.md#what-a-version-keeps) | One fixed result: the base, the instructions and, once trained, the weights and the data they learned from. Numbered from v0; never changes |
| [Version 0](../guides/training.md#when-to-train) | The untrained baseline made with the model: the base with instructions and a few examples. Deployable as it is |
| [Adapter](../guides/training.md#what-a-run-does) | The LoRA weights a run trains on top of the base. The base's own weights stay unchanged |
| [Grader](../guides/evaluation.md#how-a-version-is-scored) | A check that scores each answer on the held-out rows, such as Label accuracy or Exact match |
| [Deploy rule](../guides/evaluation.md#the-deploy-rule) | The checks a version's scores must pass to be deployed. By default: at least as good as the live version |

## Calling a model

| Term | Meaning |
|---|---|
| [Deployment](../guides/deployments.md) | A model's live version running on a pool, with a number of replicas |
| [API key](../api/overview.md#create-an-api-key) | A key starting with `mb_` that names the models it may call |
| [Feedback](../guides/feedback.md) | A rating or correction of an answer. Once a reviewer accepts it, it joins the next training data |

## Where it runs

| Term | Meaning |
|---|---|
| [Job](../reference/jobs.md) | Work minibrain runs for you, such as a download, a training run or scoring, with its logs on **Jobs** |
| [Pool](../install/machines.md#pools) | A named group of machines that trains and serves. `local` is the machine `minibrain serve` runs on |
| [Coordinator](../reference/architecture.md#processes) | The process that owns the database, jobs and settings, and serves the UI and the API |
| [Gateway](../reference/how-serving-works.md#the-request-path) | The process that checks the API key of each `/v1` request and routes it to an engine |
| [Worker](../install/machines.md#what-runs-on-the-machine) | The process that runs jobs on its machine and starts engines for the models deployed to its pool. Other machines join with `minibrain worker` |
| [Engine](../reference/how-serving-works.md#engines) | The process that runs one base model, with its versions' adapters loaded, and answers requests |

`minibrain serve` runs a coordinator, a gateway and a worker together on one machine.
