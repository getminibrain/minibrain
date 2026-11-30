---
title: Reference models
description: Score GPT, Claude, Gemini or any OpenAI-compatible model on the same held-out rows as your own model, compare score and cost, and forward your apps' calls to one through an upstream route.
sidebar:
  order: 5
---

A reference model is a model you rent from a provider, such as GPT, Claude or Gemini, scored on the same rows as your
own model. It answers the question most people ask first: is my model as good as theirs, and how much cheaper is it?
Reference models are off until an admin turns them on, because scoring one sends rows of your data to that provider.

The same reference model can also answer your apps' calls through an [upstream route](#upstream-routes), so you
collect training data from the model you use today, and [label rows without answers](labelling.md).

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

## Upstream routes

An upstream route gives a reference model an API name on your install. Your app sends its existing OpenAI-style chat
completion calls to minibrain under that name; the gateway forwards each call to the reference model, returns the
provider's answer unchanged, streaming included, and logs the call. Once a model trained on those calls scores well
enough, the app switches to it by changing only the model name.

### Add a route

**Settings › Reference models › Upstream routes › Add route** (Admin role) asks for:

| Field | What to give |
|---|---|
| Name | The model name your app sends, such as `support-gpt`. It shares API names with your models, so it cannot be a model's name, and a model added later cannot take it |
| Reference model | The reference model that answers |
| Keep request inputs and answers | Keep each call's last user message and answer with its log, so the calls can become training data. New routes follow the install's default for request content, and an admin's lock under Settings › Security applies as it does to models |

Adding a route needs the Reference models policy and an address the Network policy allows. Adding, changing and
deleting a route are audited (`upstream_route.create`, `upstream_route.update` with the changed fields,
`upstream_route.delete`). A reference model that a route forwards to cannot be deleted until the route points
elsewhere or is deleted.

### Call it

Create an API key that covers the route: under **API keys › Create key**, routes are listed with the models. A key
for all models reaches every route too. A key that does not cover the route gets 403, exactly as for a model, and
`GET /v1/models` lists the route for keys that cover it.

```python title="app.py"
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="support-gpt",
    messages=[{"role": "user", "content": "I was charged twice for my order"}],
)
```

- The body goes to the provider as your app sent it, with `model` set to the reference model's model ID and
  minibrain's own `safety` field left out. OpenAI and OpenAI-compatible routes use the provider's chat completions
  API; Anthropic and Google routes use their OpenAI-compatible endpoints
  (`https://api.anthropic.com/v1/chat/completions`, `<base URL>/openai/chat/completions` for Google).
- The answer comes back as the provider sent it, with its own `id` and `model`. A stream is relayed event by event.
  To count tokens, minibrain asks OpenAI, Anthropic and Google for the usage of a stream and drops that last usage
  chunk again when your app did not ask for it with `stream_options.include_usage`.
- Only `/v1/chat/completions` is forwarded. `/v1/completions` on a route answers 400, and `/v1/feedback` takes
  feedback for your own models only.
- Calls go out from main. A standalone gateway passes a route's calls to main with the app's key, so main checks the
  policy, holds the provider key and writes the log.
- Concurrency limits apply as for any model. The gateway does not retry a failed call: your app's own retries see
  the provider's answer.

### Errors

| Status | `code` | When |
|---|---|---|
| 403 | `upstream_not_allowed` | The Reference models policy is off, the install is offline, or the Network policy blocks the address. Nothing is sent |
| 503 | `upstream_unavailable` | The route has no reference model, or no key is saved |
| 429 | `upstream_rate_limited` | The provider is rate limiting the key; its `Retry-After` is passed on |
| 502 | `upstream_key_refused`, `upstream_out_of_credit`, `upstream_not_found` | The provider refused the reference model's key, the account is out of credit, or the provider does not know the model or address |
| 502 | `upstream_unavailable`, `upstream_unreachable` | The provider had a problem (5xx), or could not be reached |
| 504 | `upstream_timeout` | The provider did not answer in time |
| 400, 413, 422 | `upstream_refused` | The provider refused the request itself, with its reason |

Each message names the route, the reference model and the provider's reason, never the key.

### What is logged

Every call is in the request log with its time, key, status, latency and tokens, under the route's name. With
**Keep request inputs and answers** on, the log also keeps the last user message and the answer, for as long as Log
retention keeps request logs. Those calls become a dataset source: [Distillation](distillation.md).

## What is sent and recorded

Every run is recorded in the audit log twice: `model.reference_score` when a Builder asks for it (the reference model,
its address, the number of rows and the dataset version) and `reference_model.send` each time the key is handed to the
job (the job and its attempt). The first also shows in the model's Activity.

The provider receives the rows, v0's instructions and its few-shot examples, under the provider's own terms. minibrain
keeps the answers with the run so it can grade them again, and keeps no prompts or answers in job logs. An upstream
route sends each call as your app made it. Settings › This install › Network lists each reference model's address and
each upstream route, with whether it is allowed ([Network and ports](../security/network.md#what-leaves-your-network)).
