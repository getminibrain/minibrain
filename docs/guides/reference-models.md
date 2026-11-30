---
title: Reference models
description: Score GPT, Claude, Gemini or any OpenAI-compatible model on the same held-out rows as your own model, and compare score and cost.
sidebar:
  order: 5
---

A reference model is a model you rent from a provider, such as GPT, Claude or Gemini, scored on the same rows as your
own model. It answers the question most people ask first: is my model as good as theirs, and how much cheaper is it?
Reference models are off until an admin turns them on, because scoring one sends rows of your data to that provider.

## Turn them on

An admin turns on **Reference models** under **Settings › Security › Reference models**. It is off by default, and
the server refuses every reference model action while it is off.

- Lock it from `minibrain.yaml` (`policy.reference_models: true` or `false`) or with
  `MINIBRAIN_POLICY_REFERENCE_MODELS`; the UI then shows it as set by configuration ([Policies](../security/policies.md)).
- `MINIBRAIN_OFFLINE=1` turns it off, whatever the file or the environment says.
- Each provider's address must also pass the Network policy. With Allowlist, add the provider's host (such as
  `api.openai.com`) under **Allowed hosts**.

## Add a reference model

**Settings › Reference models › Add reference model** (Admin role) asks for:

| Field | What to give |
|---|---|
| Name | How it shows beside your versions, such as `GPT-5 mini` |
| Provider | OpenAI, Anthropic, Google, or OpenAI-compatible for any server that speaks the OpenAI chat completions API (vLLM, a gateway, an Azure deployment) |
| Model ID | The provider's own name for the model |
| Base URL | Empty for the provider's own API (`https://api.openai.com/v1`, `https://api.anthropic.com/v1`, `https://generativelanguage.googleapis.com/v1beta`); required for OpenAI-compatible |
| API key | Write-only: encrypted on this server and never shown again |
| Input price, Output price | The provider's list price per 1M tokens, in the currency set under Settings › General › Compute prices |

- The key is sealed with AES-256-GCM under its own data key, wrapped by the install's master key, with the reference
  model's ID as associated data, the same way as connection secrets ([Encryption at rest](../security/encryption.md)).
  The API only says whether a key is set.
- **Test** sends one short message (`Reply with the word OK.`) and no data. It can test unsaved settings, and uses the
  saved key only for the saved address.
- Changing the provider or the base URL needs the key again: a saved key goes only to the address it was saved for.
- Prices are never looked up online. Check them against the provider's price list.
- Adding, changing, testing and deleting are audited (`reference_model.create`, `reference_model.update` with the
  changed fields and whether the key was replaced, `reference_model.test`, `reference_model.delete`), never with the
  key.

## Score one

On a custom model's **Evaluation** tab, **Reference models › Score reference models** (Builder role) lists the
reference models that are ready. Pick one or more; the dialog says how many rows go to which provider before you send
them.

Each reference model then answers, in a background job:

- the same rows version 0 was scored on: its test set and held-out rows, from v0's dataset version (the earliest
  prompt-only version with held-out rows, when v0 has none);
- with v0's instructions and few-shot examples, the same prompt v0 was given;
- held to the same answer format: a label set or a JSON schema is sent as the provider's structured output (OpenAI
  `response_format` with a JSON schema, strict when the schema allows it; Anthropic `output_config.format`; Google
  `responseJsonSchema`), and free text is sent as is.

The answers go through the model's graders, judge included, exactly as a version's do. A job runs on the worker on
main's own machine, four requests at a time; GPU machines never call a provider. A run is refused, before anything is
sent, when the policy is off, the address is blocked, or the reference model changed after the run was queued.

### Errors and limits

- Rate limits (429), overloads (529) and server errors (5xx) are tried again, six attempts in all, with exponential
  backoff or after the wait the provider asks for in `Retry-After`.
- A refused key, an unknown model or address, or an account out of credit stops the run at once with the provider's
  reason. The key is never part of the message.
- A row the provider refuses (400) counts as a wrong answer, and the run says how many rows failed. When more rows
  fail than 10% of them, or than three if that is more, the run stops with the last error.
- Each request may use up to 4,096 output tokens, or the model's own answer limit when that is higher, so models that
  think before they answer are not cut off.

## Read the results

Reference models sit beside the versions, never among them:

- **Scores** draws each scored reference model as a dashed line, and its headline adds the best one, such as
  `v3 91.0%, GPT-5 mini 89.0%, at 1/40 of its cost`. The cost compares your version's cost per 1M tokens from GPU time
  and the pool's price per hour with the reference model's list price on the same rows. Without a price for the pool,
  it shows the list price beside your version's GPU time per 1M tokens.
- **Reference models** lists every run: its score on the held-out rows, how far your latest version is from it, its
  list price per 1M tokens on this run's mix of input and output, what the run itself cost, and how many rows it sent.
- A reference model is never deployable and never the live version the deploy rule compares a new version against.
- When the versions are scored again after a change of graders or judge, reference answers are graded again too,
  without sending anything to the provider again.
- **Remove** deletes a run's answers and score. Deleting the reference model keeps its runs.

## What is sent and recorded

Every run is recorded in the audit log twice: `model.reference_score` when a Builder asks for it (the reference model,
its address, the number of rows and the dataset version) and `reference_model.send` each time the key is handed to the
job (the job and its attempt). The first also shows in the model's Activity.

The provider receives the rows, v0's instructions and its few-shot examples, under the provider's own terms. minibrain
keeps the answers with the run so it can grade them again, and keeps no prompts or answers in job logs. Settings ›
This install › Network lists each reference model's address and whether it is allowed ([Network and
ports](../security/network.md#what-leaves-your-network)).
