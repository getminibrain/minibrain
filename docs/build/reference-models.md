---
title: Reference models
description: Score GPT, Claude, Gemini or any OpenAI-compatible model on your held-out rows, and forward app calls to one.
sidebar:
  order: 16
---

A reference model is a model you rent, such as GPT, Claude or Gemini, or Claude in your own AWS account on Amazon
Bedrock, scored on the same rows as your own model. It answers the first question most people ask: is my model as good
as theirs, and how much cheaper? The same reference model can also answer your apps' calls through an
[upstream route](#upstream-routes), which collects training data, and [label rows](labelling.md) that have no answer.

:::note[At a glance]
- An Admin adds one under **Settings › Reference models**; a Builder scores it on a model's **Evaluation** tab.
- Off until an Admin turns them on, because scoring one sends rows of your data to the provider.
:::

## Turn them on

Needs: the Admin role.

1. Open **Settings › Reference models** and turn on **Reference models** under **Policy**.
2. Under **Settings › Network**, make sure the Network policy allows the provider's host, such as `api.openai.com`.
   With **Allowlist**, add it under **Allowed hosts**.

`minibrain.yaml` (`policy.reference_models`) or `MINIBRAIN_POLICY_REFERENCE_MODELS` locks the setting
([Policies](../operate/policies.md)). `MINIBRAIN_OFFLINE=1` turns it off whatever they say.

## Add a reference model

Needs: the Admin role.

**Settings › Reference models › Add reference model** asks for:

<img class="docs-shot dark:sl-hidden" data-path="/settings/reference-models" src="../assets/screenshots/reference-models-light.webp" alt="The New reference model dialog: name GPT-5 mini, provider OpenAI, model ID gpt-5-mini, base URL, API key and input and output prices">
<img class="docs-shot light:sl-hidden" data-path="/settings/reference-models" src="../assets/screenshots/reference-models-dark.webp" alt="The New reference model dialog: name GPT-5 mini, provider OpenAI, model ID gpt-5-mini, base URL, API key and input and output prices">

| Field | What to give |
|---|---|
| Name | How it shows beside your versions, such as `GPT-5 mini` |
| Provider | OpenAI, Anthropic, Google, Amazon Bedrock ([Claude on Amazon Bedrock](#claude-on-amazon-bedrock)), or OpenAI-compatible for any server that speaks the chat completions API |
| Model ID | The provider's name for the model |
| Base URL | Empty for the provider's own API; required for OpenAI-compatible |
| API key | Write-only: encrypted on this server and never shown again |
| Inside your network | Only for a private endpoint ([Inside your network](#inside-your-network)) |
| Input price, Output price | The provider's list price per 1M tokens. Never looked up online |

**Test** sends one short message, "Reply with the word OK.", and no data. The key is sealed with AES-256-GCM like
connection secrets ([Encryption at rest](../operate/encryption.md)), and goes only to the address it was saved for:
changing the provider or base URL needs the key again. Adding, changing, testing and deleting are audited, never with
the key.

## Score one

Needs: the Builder role.

1. On a custom model's **Evaluation** tab, click **Reference models › Score reference models**.
2. Pick one or more. The dialog says how many rows go to which provider.
3. Click **Send N rows and score**. A background job sends them.

Each reference model answers the rows v0 was scored on, with v0's instructions and its few-shot examples, the example
rows v0 carries in its prompt. It is held to the same answer format: a label set or JSON schema is sent as the
provider's structured output. The answers then go through the model's graders, judge included, like a version's.

- Jobs run on the coordinator's machine, 4 requests at a time. GPU machines never call a provider.
- Rate limits (429), overloads (529) and server errors (5xx) are retried, 6 attempts in all, honouring `Retry-After`.
- A refused key, an unknown model or an account out of credit stops the run at once with the provider's reason.
- A row the provider refuses counts as wrong. Past 10% of rows failed, or 3 if that is more, the run stops.
- Each request may use up to 4,096 output tokens, or the model's own answer limit when higher.

## Read the results

Reference models sit beside your versions, never among them:

- **Scores** draws each as a dashed line, and the [headline](evaluation.md#the-headline) adds the best one, such as
  `+2.0 pts vs GPT-5 mini at 1/40 of its cost`. The cost compares your GPU time at the pool's price with the
  reference model's list price on the same rows.
- **Reference models** lists each run: its score, how far your latest version is from it, its list price per 1M tokens,
  what the run cost, and how many rows it sent.
- A reference model is never deployable, and never the live version the deploy rule compares against.
- Re-scoring after a change of graders or judge grades the reference answers again, without calling the provider.
- **Remove** deletes a run. Deleting the reference model keeps its runs.

## Upstream routes

An upstream route gives a reference model an API name on your install. Your app sends its usual chat completion calls
to minibrain under that name; the gateway forwards each one, returns the provider's answer unchanged, streaming
included, and logs it. Once a model trained on those calls scores well enough, the app switches by changing the model
name.

### Add a route

Needs: the Admin role, and the Reference models policy on.

**Settings › Reference models › Upstream routes › Add route** asks for:

| Field | What to give |
|---|---|
| Name | The model name your app sends, such as `support-gpt`. It shares the API name space with your models |
| Reference model | The one that answers |
| Keep request inputs and answers | Keep each call's last user message and answer, so the calls can become training data |

### Call it

An API key must cover the route: **API keys › Create key** lists routes with the models, and a key for all models
covers every route.

```python title="app.py"
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="support-gpt",
    messages=[{"role": "user", "content": "I was charged twice for my order"}],
)
```

- The body goes to the provider as sent, with `model` set to the reference model's ID. OpenAI-compatible and OpenAI
  routes use chat completions; Anthropic and Google routes use their OpenAI-compatible endpoints.
- Amazon Bedrock has no OpenAI-compatible endpoint for Claude, so minibrain translates the call to the Messages API
  and the answer back, tools, streams and usage included. Settings the Messages API does not take, such as
  `temperature`, are left out.
- Only `/v1/chat/completions` is forwarded; `/v1/completions` on a route answers `400`.
- Calls go out from the coordinator, which holds the provider key. The gateway does not retry a failed call.

| Status | `code` | When |
|---|---|---|
| 403 | `upstream_not_allowed` | The policy is off, the install is offline, or the Network policy blocks the address |
| 503 | `upstream_unavailable` | The route has no reference model, or no key is saved |
| 429 | `upstream_rate_limited` | The provider is rate limiting; its `Retry-After` is passed on |
| 502 | `upstream_key_refused`, `upstream_out_of_credit`, `upstream_not_found` | The provider refused the key, the account is out of credit, or the model or address is unknown |
| 502 | `upstream_unavailable`, `upstream_unreachable` | The provider failed (5xx), or could not be reached |
| 504 | `upstream_timeout` | The provider did not answer in time |
| 400, 413, 422 | `upstream_refused` | The provider refused the request, with its reason |

Every call is in the request log under the route's name. With **Keep request inputs and answers** on, its last user
message and answer are kept as long as Log retention allows, and become a dataset source
([Distillation](distillation.md)).

## Claude on Amazon Bedrock

Claude on Amazon Bedrock runs inside your own AWS account, in a region or behind a VPC or on-premises endpoint. As a
reference model it scores against your versions, labels rows and answers upstream routes, and the rows stay inside
your AWS boundary. Its answers are under Anthropic's terms, which forbid training other models on them: score with it,
and label or distil with an open-weight model ([Provider terms](distillation.md#provider-terms)).

**Add reference model** with **Amazon Bedrock** as the provider asks for:

| Field | What to give |
|---|---|
| Region | The AWS region, such as `us-east-1` |
| Model ID | Pick or type one: `anthropic.claude-opus-5-5`, `anthropic.claude-sonnet-5-5`, `anthropic.claude-haiku-5-5`, `anthropic.claude-fable-5-1`, `anthropic.claude-opus-4-8`, `anthropic.claude-haiku-4-5` |
| Endpoint | Empty for `https://bedrock-mantle.<region>.api.aws`, or a [private endpoint](#a-vpc-or-on-premises-endpoint) |
| Authentication | **Bedrock API key**, sent as a bearer token, or **Access key**: an access key ID, a secret and, for temporary keys, a session token, used to sign each request with AWS Signature Version 4 |
| Input price, Output price | Your Bedrock price per 1M tokens, from your AWS price list |

- minibrain calls the Claude Messages API at `<endpoint>/anthropic/v1/messages`, with `anthropic-version: 2026-10-21`,
  or `2023-06-01` for models older than Claude 4.7.
- The IAM identity needs `bedrock-mantle:CreateInference` on the models; an API key also needs
  `bedrock-mantle:CallWithBearerToken`.
- minibrain uses only the keys you give: never the AWS credential chain, `~/.aws` or instance roles. Signing uses
  `botocore` with SHA-256 through OpenSSL.
- Every credential is write-only and sealed. Temporary keys stop working when they expire: give new ones under
  **Replace**.

### A VPC or on-premises endpoint

To keep traffic inside your network, create an interface VPC endpoint for `bedrock-mantle`, or use your private
setup's endpoint, and give it as **Endpoint**, such as
`https://vpce-0abc123-xyz.bedrock-mantle.us-east-1.vpce.amazonaws.com`. Its host must pass the Network policy. With
private DNS on the VPC endpoint, the regional address already resolves to it, and **Endpoint** can stay empty.

### Inside your network

Tick **Inside your network** when the address is a private endpoint in your own network: a VPC endpoint, an
on-premises endpoint or a self-hosted server. It is your word, not a check, and is not offered for the public OpenAI,
Anthropic and Google APIs.

The Score and Label dialogs then say the rows stay inside your network, its runs show **Data stayed inside your
network**, and the audit events record `inside_network`. Policies apply exactly as before: the mark changes what the
pages say, never what is allowed.

## What is sent and recorded

The provider receives the rows, v0's instructions and its few-shot examples, under its own terms. minibrain keeps the
answers with the run so it can grade them again, and keeps no prompts or answers in job logs. Each run is audited as
`model.reference_score` when a Builder asks for it and `reference_model.send` each time the key is handed to the job.
**Settings › Network › Destinations** lists each address with whether it is allowed
([Network and ports](../operate/network.md#what-leaves-your-network)).

### Models whose data was sent

A model whose rows went to a provider outside your network says so under its name on **Models** and on its page:
**Data sent to OpenAI**, **Data sent to OpenAI and Anthropic**, or **Data sent to 3 providers**. Hover it for every run
that sent rows: scoring or [labelling](labelling.md), with the provider, rows, date and job. Runs marked inside your
network, and runs that never started, are left out. The list comes from the audit log, so removing a run keeps it.
`GET /api/models` returns it as `data_sent`.
