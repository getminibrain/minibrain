---
title: Distillation
description: Train your own model on the calls your app already makes to GPT, Claude or Gemini, then compare it with that model on the same held-out rows.
sidebar:
  order: 12
---

If your app already calls GPT, Claude or Gemini, those calls are training data. Send them through an upstream route,
turn the logged calls into a dataset, and train a smaller model of your own on them. Claude on Amazon Bedrock works
too, through a VPC or on-premises endpoint if you have one, so the calls never leave your network
([Claude on Amazon Bedrock](reference-models.md#claude-on-amazon-bedrock)). When it scores well enough
against the model you call today, switch your app to it by changing the model name.

| Step | Where | Who |
|---|---|---|
| Add the reference model and an upstream route | **Settings › Reference models** | Admin |
| Point your app at the route | Your app: base URL, API key, model name | Builder |
| Add the logged calls as a source | **Data › Add › Upstream route calls** | Builder |
| Create a dataset and a model on it, then train | **Data**, **Models** | Builder |
| Compare with the reference model | The model's **Evaluation** tab | Builder |
| Switch the app | Your app: the model name | Builder |

## Route your app's calls

1. An admin turns on the Reference models policy, adds the reference model your app uses, and adds an upstream route
   to it with **Keep request inputs and answers** on ([Upstream routes](reference-models.md#upstream-routes)).
2. Create an API key that covers the route under **API keys**.
3. In your app, set the base URL to your install's `/v1`, the key to the minibrain key, and `model` to the route's
   name, such as `support-gpt`. Nothing else changes: the answers are the provider's.

Every call is logged under the route. With the route keeping inputs and answers, each log keeps the last user message
and the answer, for as long as Log retention keeps request logs, so add the calls as a source before then.

## Add the calls as a source

**Data › Add › Upstream route calls** asks for:

| Field | What to give |
|---|---|
| Route | The upstream route |
| From, To | The range of calls. Empty From starts at the first call; empty To ends now |
| Name | Optional; the default is the route's name followed by "calls" |

The dialog counts the answered calls in the range and how many kept their input and answer. Only those are copied:
calls that failed, or were made while the route did not keep content, are left out.

The source is a JSON Lines file stored on your infrastructure, with the columns `input` (the last user message),
`output` (the reference model's answer), `at` and `response_id`. It is a copy taken when you add it: later calls do
not change it, so a dataset built on it stays the same until you add a newer range. Adding the same calls twice
finds the source already there. `POST /api/sources/upstream-route` does the same from the API.

## Train and compare

1. **Create dataset** on the source. The mapping picks `input` as the input and `output` as the answer.
2. Add a model on the dataset with any preset: Classify when the answers are labels, Extract for JSON, Chat assistant
   or Rewrite for text. Version 0 is scored on the held-out rows at once.
3. Train from the model's **Train** page ([Train a version](training.md)).
4. On the model's **Evaluation** tab, **Score reference models** sends the same held-out rows to the reference model
   ([Score one](reference-models.md#score-one)). Its score and list price sit beside your versions.

On distilled data the expected answers are the reference model's own earlier answers, so its score measures how
consistently it answers the same rows again, and your model's score measures how closely it matches the reference
model.

## Switch the app

Deploy the version that passes the deploy rule ([Deployments](deployments.md)), create or widen a key to cover the
model, and change `model` in your app from the route's name to the model's API name. The route can stay for other
apps or be deleted under **Settings › Reference models**.
