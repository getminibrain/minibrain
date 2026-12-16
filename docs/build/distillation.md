---
title: Distillation
description: Train your own model on the calls your app already makes to a hosted model, then compare the two.
sidebar:
  order: 14
---

Distillation trains a model of your own on another model's answers. If your app already calls a hosted model, send
those calls through minibrain, turn the logged calls into a dataset and train on it. Once your model scores well enough
against the one you call today, switch your app over by changing the model name.

:::caution
OpenAI's, Anthropic's and Google's terms forbid using their models' answers to train other models, and accounts can
be suspended for it. Distil from an open-weight model whose licence allows it ([Provider terms](#provider-terms)).
:::

## Distil a model

Needs: an Admin for step 1, the Builder role for the rest.

1. An Admin turns on the Reference models policy, adds the reference model your app calls, and adds an upstream route
   to it with **Keep request inputs and answers** on, under **Settings › Reference models**
   ([Upstream routes](reference-models.md#upstream-routes)).
2. Create an API key that covers the route (**API keys › Create key**).
3. In your app, set the base URL to your install's `/v1`, the key to the minibrain key, and `model` to the route's
   name, such as `support-gpt`. The answers are still the provider's.
4. Once calls are logged, turn them into a source with **Data › Add › Upstream route calls**
   ([Add the calls as a source](#add-the-calls-as-a-source)).
5. Click **Create dataset** on the source. `input` maps to the input and `output` to the answer.
6. Add a model on the dataset (**Models › Add model**), with the **Output** that fits the answers: **Labels**,
   **JSON fields**, **Rewritten text** or **Free text**. Version 0 is scored at once.
7. Train a version from the model's **Train** page ([Train a version](training.md)).
8. On the model's **Evaluation** tab, click **Score reference models** to send the same held-out rows to the
   reference model ([Score one](reference-models.md#score-one)). Its score and list price sit beside your versions.
9. Deploy the version that passes the deploy rule ([Deployments](deployments.md)), add the model to the key, and
   change `model` in your app from the route's name to the model's API name.

The route can stay for other apps, or be deleted under **Settings › Reference models**.

An open-weight model on a server inside your network, added as an OpenAI-compatible reference model with **Inside your
network** ticked, keeps the calls inside your network ([Inside your network](reference-models.md#inside-your-network)).

## Provider terms

A provider's terms decide whether you may train on its model's answers. The terms differ by provider and change, so
read the agreement your organisation signed. This is not legal advice. In December 2026 the public terms said:

| Provider | Document | What it says |
|---|---|---|
| OpenAI | Services Agreement | Forbids using its output to develop models that compete with OpenAI's products and services. Models that mainly categorise, classify or organise data, such as classifiers, are excepted when no third party gets them |
| Anthropic | Usage Policy | Forbids using Claude's outputs to train a model without Anthropic's prior authorisation |
| Google | Gemini API Additional Terms of Service | Forbids using the service to develop models that compete with it |

Claude on Amazon Bedrock is under Anthropic's terms too.

minibrain warns where these answers would become training data: in **Add upstream route calls** and on the source when
the route goes to OpenAI, Anthropic, Google or Claude on Amazon Bedrock, on any dataset built on such a source, and in
the **Label rows** dialog ([Labelling](labelling.md#provider-terms)). The warning does not block anything. An
OpenAI-compatible reference model is not flagged, since it is often an open-weight model: check its licence and the
host's terms yourself.

For training data, use an open-weight teacher whose licence allows training on its outputs:

| Model | Licence |
|---|---|
| gpt-oss (20b, 120b) | Apache 2.0 |
| DeepSeek (V3, R1) | MIT |
| GLM (4.5 and later) | MIT |
| Qwen (most sizes) | Apache 2.0; a few carry Qwen's own licence |

Serve it on your own machines or through a host that speaks the chat completions API, add it as an OpenAI-compatible
reference model, and point the upstream route at it.

minibrain has no way yet to keep only the inputs of logged calls and have an open-weight reference model answer them:
a dataset needs rows with answers, so a dataset of inputs alone is refused. Until then, send the app's calls through a
route to an open-weight model from the start.

Scoring a reference model on your held-out rows trains nothing, so these terms do not stop it
([Reference models](reference-models.md)). A model you run yourself is covered by its own licence
([Licences and policies](models.md#licences-and-policies)).

## Add the calls as a source

**Data › Add › Upstream route calls** asks for:

| Field | Default | What to give |
|---|---|---|
| **Route** | none | The upstream route |
| **From**, **To** | the first call, now | The range of calls |
| **Name** | the route's name followed by "calls" | The source's name |

The dialog counts the answered calls in the range and how many kept their input and answer. Only those are copied:
failed calls, and calls made while the route did not keep content, are left out.

The source is a JSON Lines file on your install with the columns `input` (the last user message), `output` (the
reference model's answer), `at` and `response_id`. It is a copy taken when you add it: later calls do not change it.
Adding the same calls twice finds the source already there. `POST /api/sources/upstream-route` does the same.

## Reading the scores

On distilled data the expected answers are the reference model's own earlier answers. Its score measures how
consistently it answers the same rows again; your model's score measures how closely it matches the reference model.

## Limits

- Each log keeps the last user message and the answer only while the route keeps inputs and answers, and only for as
  long as **Log retention** keeps request logs ([Request logs](../operate/policies.md#request-logs)). Add the calls
  as a source before then.
- An upstream route forwards chat completions only.
