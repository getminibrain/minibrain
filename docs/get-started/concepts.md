---
title: Concepts
description: How minibrain improves a model, in plain words, then every term it uses, linked to its page.
sidebar:
  order: 5
---

New to training models? This page explains the ideas in plain words first. The terms minibrain uses follow, each
linked to the page that covers it.

## In plain words

### A base model is a capable generalist

An open model such as Qwen3 has learned from a vast amount of text, so it already writes, reads and follows
instructions. Think of a capable new hire on day one: good at general work, but knowing nothing about your business.

### Version 0 is instructions, not training

You tell the model what you want and show it a few examples. minibrain calls that version 0, or v0. For many tasks
this alone is good enough, and you never need to train.

### Training teaches your task

Training shows the model many of your own examples, each a question and the answer you want, and adjusts it to give
those answers. minibrain trains a small add-on called an adapter (LoRA) instead of changing the whole model, so a run
is quick and the base stays as it was. The new hire has now studied a thousand of your past tickets.

### Held-out rows keep the score honest

Before anything trains, minibrain sets some of your rows aside. No version ever learns from them, and every version
is scored on them. It is an exam with questions the student has never seen: a high score means the model learned the
task, not the answers.

### Each version has to beat the baseline

Every version is scored on the same held-out rows and shown against v0, such as `+18.0 pts vs v0`. You deploy the one
that wins, and you can always roll back to an earlier one.

### The model is yours

The weights, data, scores and logs stay on your machines. A trained version exports as standard model files
(safetensors) that other tools can run.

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
| [API key](../api/overview.md#create-an-api-key) | A key starting with `mb_` that names the models it may call |
| [Feedback](../build/feedback.md) | A rating or correction of an answer. Once a reviewer accepts it, it joins the next training data |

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
