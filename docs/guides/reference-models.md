---
title: Reference models
description: Score GPT, Claude, Gemini, Claude on Amazon Bedrock or any OpenAI-compatible model on the same held-out rows as your own model, compare score and cost, and forward your apps' calls to one through an upstream route.
sidebar:
  order: 7
---

A reference model is a model you rent from a provider, such as GPT, Claude or Gemini, or Claude running in your own
AWS account on Amazon Bedrock, scored on the same rows as your own model. It answers the question most people ask first: is my model as good as theirs, and how much cheaper is it?
Reference models are off until an admin turns them on, because scoring one sends rows of your data to that provider.

The same reference model can also answer your apps' calls through an [upstream route](#upstream-routes), so you
collect training data from the model you use today, and [label rows without answers](labelling.md).

## Turn them on

An admin turns on **Reference models** at the top of **Settings › Reference models**, under **Policy**. It is off by
default, and the server refuses every reference model action while it is off.

- Lock it from `minibrain.yaml` (`policy.reference_models: true` or `false`) or with
  `MINIBRAIN_POLICY_REFERENCE_MODELS`; the UI then shows it as set by configuration ([Policies](../security/policies.md)).
- `MINIBRAIN_OFFLINE=1` turns it off, whatever the file or the environment says.
- Each provider's address must also pass the Network policy. With Allowlist, add the provider's host (such as
  `api.openai.com`, or `bedrock-mantle.us-east-1.api.aws` for Amazon Bedrock) under **Allowed hosts**.

## Add a reference model

**Settings › Reference models › Add reference model** (Admin role) asks for:

| Field | What to give |
|---|---|
| Name | How it shows beside your versions, such as `GPT-5 mini` |
| Provider | OpenAI, Anthropic, Google, Amazon Bedrock ([Claude on Amazon Bedrock](#claude-on-amazon-bedrock)), or OpenAI-compatible for any server that speaks the OpenAI chat completions API (vLLM, a gateway, an Azure deployment) |
| Model ID | The provider's own name for the model |
| Base URL | Empty for the provider's own API (`https://api.openai.com/v1`, `https://api.anthropic.com/v1`, `https://generativelanguage.googleapis.com/v1beta`); required for OpenAI-compatible |
| API key | Write-only: encrypted on this server and never shown again |
| Inside your network | For a private endpoint only, such as a self-hosted server or a VPC endpoint ([Inside your network](#inside-your-network)) |
| Input price, Output price | The provider's list price per 1M tokens, in the currency set under Settings › Compute › Compute prices |

- The key is sealed with AES-256-GCM under its own data key, wrapped by the install's master key, with the reference
  model's ID as associated data, the same way as connection secrets ([Encryption at rest](../security/encryption.md)).
  The API only says whether a key is set.
- **Test** sends one short message (`Reply with the word OK.`) and no data. It can test unsaved settings, and uses the
  saved key only for the saved address.
- Changing the provider or the base URL needs the key again: a saved key goes only to the address it was saved for.
- The audit events also record the region, the kind of credentials and the inside-your-network mark, never a secret.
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
  `response_format` with a JSON schema, strict when the schema allows it; Anthropic and Amazon Bedrock
  `output_config.format`; Google `responseJsonSchema`), and free text is sent as is.

The answers go through the model's graders, judge included, exactly as a version's do. A job runs on the worker on the
coordinator's own machine, four requests at a time; GPU machines never call a provider. A run is refused, before
anything is sent, when the policy is off, the address is blocked, or the reference model changed after the run was
queued.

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
| Keep request inputs and answers | Keep each call's last user message and answer with its log, so the calls can become training data. New routes follow the install's default for request content, and an admin's lock under Settings › Request logs applies as it does to models |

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
  To count tokens, minibrain asks OpenAI, Anthropic and Google for the usage of a stream (Amazon Bedrock always
  reports it) and drops that last usage chunk again when your app did not ask for it with
  `stream_options.include_usage`.
- Amazon Bedrock has no OpenAI-compatible endpoint for Claude, so minibrain translates: the call becomes a Messages
  API request (system and developer messages as `system`, tools as tools with `tool_choice`, tool calls and results
  as `tool_use` and `tool_result` blocks, `stop` as `stop_sequences`, a JSON schema `response_format` as
  `output_config.format`, `reasoning_effort` as `output_config.effort`, base64 images as image blocks), and the answer
  and the stream come back as OpenAI chat completions and chunks, tool calls and usage included. `temperature`,
  `top_p`, `n` and other settings the Messages API does not take are left out.
- Only `/v1/chat/completions` is forwarded. `/v1/completions` on a route answers 400, and `/v1/feedback` takes
  feedback for your own models only.
- Calls go out from the coordinator. A standalone gateway passes a route's calls to the coordinator with the app's key, so the coordinator checks the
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

## Claude on Amazon Bedrock

Claude runs on Amazon Bedrock inside your own AWS account: in an AWS region, or through a VPC endpoint or an
on-premises endpoint that keeps traffic off the internet. Connected as a reference model it is the same Claude, billed
and governed by AWS, and it does every job a reference model does: it labels rows as a teacher, is scored against your
versions, and answers an upstream route. The rows stay inside your AWS boundary, and a model you train on its answers
is yours.

### Connect it

**Settings › Reference models › Add reference model**, with **Amazon Bedrock** as the provider, asks for:

| Field | What to give |
|---|---|
| Region | The AWS region, such as `us-east-1` or `eu-central-1` |
| Model ID | Pick one or type it: `anthropic.claude-opus-5-5`, `anthropic.claude-sonnet-5-5`, `anthropic.claude-haiku-5-5`, `anthropic.claude-fable-5-1`, `anthropic.claude-opus-4-8`, `anthropic.claude-haiku-4-5`. Bedrock decides which ones your account may call under Model access |
| Endpoint | Empty for the regional endpoint `https://bedrock-mantle.<region>.api.aws`, or the [private endpoint](#a-vpc-or-on-premises-endpoint) to call instead |
| Authentication | **Bedrock API key** or **Access key** ([Authentication](#authentication)) |
| Input price, Output price | Your Bedrock price per 1M tokens. Bedrock prices Claude apart from Anthropic, and a regional endpoint costs more than the global one, so copy them from your AWS price list |

minibrain calls the Claude Messages API that Bedrock serves at `<endpoint>/anthropic/v1/messages`, with the requests
it sends to Anthropic: the instructions as the system prompt, a label set or JSON schema as `output_config.format`,
and no sampling settings. It sends `anthropic-version: 2026-10-21`, or `2023-06-01` for models older than Claude 4.7,
which Bedrock serves on that version only. Claude Fable 5.2 is not served on this endpoint.

**Test** sends `Reply with the word OK.` the same way, signed the same way, and says how long the model took and how
many tokens it used.

### Authentication

| Choice | What to give | How it is sent |
|---|---|---|
| Bedrock API key | A long-term or short-term Amazon Bedrock API key | `Authorization: Bearer <key>` |
| Access key | An access key ID and secret access key, and a session token for temporary keys | Each request is signed with AWS Signature Version 4 for the `bedrock-mantle` service and the region |

- The IAM identity behind either needs `bedrock-mantle:CreateInference` on the models you call; an API key also needs
  `bedrock-mantle:CallWithBearerToken`. AWS prefers signing over long-term API keys, and an admin can block long-term
  keys with a policy.
- Signing uses `botocore`'s SigV4 signer, which hashes with SHA-256 and HMAC through Python's OpenSSL, so it stays
  FIPS-ready. minibrain does not read the AWS credential chain, `~/.aws` or instance roles: it uses the keys you give.
- Everything you give is write-only and sealed like any reference model key, the access key ID too. Switching between
  an API key and an access key needs the new credentials. Temporary keys from AWS STS stop working when they expire;
  give new ones under **Replace** then.

### A VPC or on-premises endpoint

To keep traffic inside your network, create an interface VPC endpoint for `bedrock-mantle`, or use the endpoint of
your on-premises or private setup, and give its address as **Endpoint**, such as
`https://vpce-0abc123-xyz.bedrock-mantle.us-east-1.vpce.amazonaws.com`. minibrain calls
`<endpoint>/anthropic/v1/messages` and signs for that host and the region you set. With private DNS on the VPC
endpoint, the regional address already resolves to it, and Endpoint can stay empty.

- The endpoint's host must pass the Network policy. With Allowlist, add it, or `bedrock-mantle.<region>.api.aws`,
  under **Allowed hosts**. **Settings › Network › Destinations** lists it with whether it is allowed.
- Changing the endpoint, or the region while Endpoint is empty, needs the credentials again: a saved key goes only to
  the address it was saved for.

### Inside your network

Tick **Inside your network** when the address is a private endpoint inside your own network, such as a VPC endpoint,
an on-premises endpoint or a self-hosted server. It is your word, not a check minibrain makes, and it is offered for
any address except the public APIs of OpenAI, Anthropic and Google.

- The Score and Label rows dialogs then say the rows go to Amazon Bedrock at the endpoint's host and stay inside your
  network, instead of saying they leave this install, and drop the line about the provider's terms.
- Each run keeps the mark it was sent with: the reference model and its routes show **Inside your network**, its runs
  show **Data stayed inside your network**, and the audit events `model.reference_score` and `model.label` record
  `inside_network`.
- **Settings › Network › Destinations** notes that an admin marked the address inside your network.
- `MINIBRAIN_OFFLINE=1`, the Reference models policy and the Network policy apply exactly as before: the mark changes
  what the pages say, never what is allowed.

## What is sent and recorded

Every run is recorded in the audit log twice: `model.reference_score` when a Builder asks for it (the reference model,
its address, the number of rows and the dataset version) and `reference_model.send` each time the key is handed to the
job (the job and its attempt). The first also shows in the model's Activity.

The provider receives the rows, v0's instructions and its few-shot examples, under the provider's own terms. minibrain
keeps the answers with the run so it can grade them again, and keeps no prompts or answers in job logs. An upstream
route sends each call as your app made it. Settings › Network › Destinations lists each reference model's address and
each upstream route, with whether it is allowed ([Network and ports](../security/network.md#what-leaves-your-network)).

### Models whose data was sent

A model whose rows went to a provider outside your network says so where people look at it: **Data sent to OpenAI**
under its name on **Models** and on its page, or **Data sent to OpenAI and Anthropic** when there were two, **Data
sent to 3 providers** past that. An OpenAI-compatible address is named by its host.

- Hover the mark for every run that sent rows, newest first: a reference model that answered the held-out rows, or a
  teacher that labelled rows ([Labelling](labelling.md)), with the provider, the rows sent, the date and a link to the
  job.
- Runs to an address marked **Inside your network** are left out: those rows stayed inside. So is a run whose job
  never started, such as one cancelled while queued.
- The list comes from the audit log (`model.reference_score` and `model.label`), so removing a run from Evaluation
  keeps it on the list. `GET /api/models` returns the runs in each custom model's `data_sent`.
