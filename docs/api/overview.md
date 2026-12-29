---
title: API overview
description: Call your models from an app through the OpenAI-compatible /v1 API, with an API key and any OpenAI client.
sidebar:
  order: 1
---

minibrain serves every deployed model on an OpenAI-compatible API under `/v1`. Point any OpenAI client at your
install's `/v1`, give it a minibrain API key and send a model's API name as `model`.

:::note[At a glance]
- A key starts with `mb_` and is shown once.
- `support-triage` calls a model's live version; `support-triage@2` calls version 2.
- Messages are text only.
:::

## Call a model

Needs: an API key that covers the model ([Create an API key](#create-an-api-key)).

```sh
export MINIBRAIN_API_KEY=mb_…
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "support-triage", "messages": [{"role": "user", "content": "I was charged twice for my order"}]}'
```

```python title="app.py"
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="support-triage",
    messages=[{"role": "user", "content": "I was charged twice for my order"}],
)
print(reply.choices[0].message.content)
```

```js title="app.mjs"
import OpenAI from "openai";

const client = new OpenAI({ baseURL: "http://127.0.0.1:8000/v1", apiKey: process.env.MINIBRAIN_API_KEY });
const reply = await client.chat.completions.create({
  model: "support-triage",
  messages: [{ role: "user", content: "I was charged twice for my order" }],
});
console.log(reply.choices[0].message.content);
```

The answer:

```json
{
  "id": "chatcmpl-5f0c2a1e9b7d4c3a8e6f1d2b3c4a5e6f",
  "object": "chat.completion",
  "created": 1763640000,
  "model": "support-triage",
  "choices": [{"index": 0, "message": {"role": "assistant", "content": "billing"}, "finish_reason": "stop"}],
  "usage": {"prompt_tokens": 61, "completion_tokens": 2, "total_tokens": 63}
}
```

The SDKs also read `OPENAI_BASE_URL` and `OPENAI_API_KEY`, so tools built on them work with those two set. Fields
that are not in OpenAI's API, such as `top_k` or `safety`, go in `extra_body` with the Python SDK.

## Base URL

Your install's address followed by `/v1`: `http://127.0.0.1:8000/v1` on a default install. A model's
**Use › Connect** dialog shows it under **Base URL**, next to the model's API name. Installs with standalone gateways
serve `/v1` from those too, usually behind a load balancer
([The load balancer](../reference/distributed.md#the-load-balancer)).

## Create an API key

Needs: the Builder role.

<img class="docs-shot dark:sl-hidden" data-path="/api-keys" src="../assets/screenshots/api-keys-light.webp" alt="The API keys page with three keys, each with its key ID, the models in its scope, MCP access, who created it, when, when it was last used and when it expires, and the Create key button marked">
<img class="docs-shot light:sl-hidden" data-path="/api-keys" src="../assets/screenshots/api-keys-dark.webp" alt="The API keys page with three keys, each with its key ID, the models in its scope, MCP access, who created it, when, when it was last used and when it expires, and the Create key button marked">

1. Open **API keys** and click **Create key**.
2. **Name**: the app that will use it. The name shows in the key list and the request log.
3. **Models**: **All models**, which includes models and upstream routes added later, or **Selected models**.
4. **Documents**, for models that answer from documents: **Open documents** reads documents with no access group,
   and **Access groups** adds groups you are in, such as `hr`. Admins can also pick **All documents**
   ([Who sees which documents](../build/answer.md#who-sees-which-documents)).
5. **Agents (MCP)**: **None** for an app. **Viewer** or **Builder** lets agents use the key through the
   [MCP server](mcp.md).
6. **Expires**: **Install default**, 30, 90 or 180 days, or 1 year.
7. Click **Create key**.

**Connect** opens with the key, which starts with `mb_`. It is shown once: copy it now. The **API** tab has the call
in curl, Python, JavaScript and common frameworks; **Agent (MCP)** has the setup for each agent.

- A Builder's key for all models, or with MCP access, expires within 90 days. The API key expiry policy caps every
  new key ([Policies](../operate/policies.md)); with no cap, **Install default** never expires.
- **Use › Connect** on a model creates a key for that model alone in one click. The model's **API keys** tab lists
  the keys that can call it.
- **Edit scope** and **Revoke** are in each key's row menu. Gateways get the change within a second.
- Turning off an account deletes the keys it created. While the person who created a key holds no role, the key answers 401 on `/v1`, as a revoked one does, and works again once they get a role; a Viewer's keys keep working.

Send the key as a bearer token on every request: `Authorization: Bearer mb_…`.

## Name the model

| `model` | Calls |
|---|---|
| `support-triage` | A custom model's live version. Deploying another version moves the name to it |
| `support-triage@2` | Version 2, deployed or not ([Deployments](../build/deployments.md#call-a-version-by-number)) |
| `qwen3-0.6b` | A base model deployed on its own, by its key |
| `support-gpt` | An upstream route: forwarded to a reference model such as GPT, Claude or Gemini, whose answer comes back unchanged ([Upstream routes](../build/reference-models.md#upstream-routes)) |

A custom model's API name never changes and is never reused. `GET /v1/models` lists every name the key can call:

```sh
curl http://127.0.0.1:8000/v1/models -H "Authorization: Bearer $MINIBRAIN_API_KEY"
```

```json
{"object": "list", "data": [
  {"id": "support-triage", "object": "model", "created": 0, "owned_by": "minibrain"},
  {"id": "support-triage@0", "object": "model", "created": 0, "owned_by": "minibrain"},
  {"id": "support-triage@1", "object": "model", "created": 0, "owned_by": "minibrain"}
]}
```

## Endpoints

| Endpoint | Does |
|---|---|
| `GET /v1/models` | Lists the names the key can call |
| `POST /v1/chat/completions` | Answers a conversation ([Chat completions](chat-completions.md)) |
| `POST /v1/completions` | Continues a prompt without the chat template ([Text completions](text-completions.md)) |
| `POST /v1/feedback` | Rates or corrects an answer ([Send feedback](chat-completions.md#send-feedback-on-an-answer)) |

Agents such as Claude Code and Cursor use the [MCP server](mcp.md) at `/mcp` instead. Every field of these endpoints
is in the [API reference](https://getminibrain.com/docs/api-reference). Scripts that train, deploy or follow jobs use
`/api`, the [Management API](management.md) the UI runs on.

## Errors

Most refusals are an OpenAI `error` object, with the field at fault in `param`:

```json
{"error": {"message": "temperature: Input should be less than or equal to 2", "type": "invalid_request_error",
           "param": "temperature", "code": "invalid_value"}}
```

401, 403, 409, 421 and most 503s are a plain `{"detail": "…"}` instead, such as
`{"detail": "this API key does not cover support-triage"}`. The OpenAI SDKs raise both as their usual exceptions
(`openai.BadRequestError`, `openai.AuthenticationError` and so on).

| Status | When | Do |
|---|---|---|
| 400 | A field is invalid, out of range, or not supported by this model or its engine | Fix the field `param` names |
| 401 | The key is missing, unknown or expired. A call without a known key is refused before its body is read | Send a valid key |
| 403 | The key does not cover this model | Edit the key's scope |
| 404 | No model has this name, or it is not deployed (`model_not_found`) | Deploy it, or call the version the message names |
| 409 | The version was trained on base weights that changed since | Restore the base's files, or train a new version |
| 413 | The body is over 8 MiB (`body_too_large`) | Send less |
| 421 | The install answers only to the host names an Admin listed in `server.hosts`, and the request used another | Call the address the Admin gives ([Names minibrain answers to](../operate/accounts.md#names-minibrain-answers-to)) |
| 422 | The answer does not match `response_format` or the model's JSON schema | [Structured output](structured-output.md#how-the-answer-is-checked) |
| 429 | An upstream route's provider is rate-limiting (`upstream_rate_limited`) | Wait as `Retry-After` says |
| 502 | An upstream route's provider failed or refused the key (`upstream_…`). A provider's own 4xx refusal keeps its status, with `upstream_refused` | Read the message; fix the route's key |
| 503 | The gateway is answering as many calls as it takes, or reading 4 bodies over 1 MiB at once and this one waited 5 seconds (`overloaded`), an engine is starting, an On demand model did not load in time or failed to load (`model_load_timeout`, `model_load_failed`), a safety model cannot check the call, or a standalone gateway has gone longer than the **Gateway without coordinator** policy without hearing from a coordinator | Retry after `Retry-After` |

minibrain itself does not rate-limit keys.

### Busy and starting models

- A stream whose client reads nothing for 60 seconds is ended, and an answer running longer than the **Longest
  call** policy (60 minutes by default) ends with an error event, `code: answer_too_long`, then
  `data: [DONE]`. Either way its place is freed and its generation stops. Engines that run in the engine's own
  process (`transformers`, MLX, llama.cpp) finish generating without waiting for the client to read.
- Each gateway answers up to 64 chat and text completions at once, streams included
  (`MINIBRAIN_GATEWAY_CONCURRENCY`, [Configuration](../install/configuration.md#environment-variables)). One more gets
  a 503 at once, with `Retry-After: 5`.
- A call to a model whose engine is starting or fetching weights waits up to 5 seconds, then gets a 503 with
  `Retry-After: 10`. The engine keeps starting.
- A call to an On demand model that placement unloaded waits while it loads, up to the **Wait for a model to load**
  policy, then gets a 503 with `Retry-After: 30` and `code: model_load_timeout`. A load that fails gets a 503 with
  `code: model_load_failed` and the reason ([When an On demand model loads](../build/gpu-classes.md#when-an-on-demand-model-loads)).
- `NAME@N` for a version that is not live loads it on first call, in free GPU memory only: in the model's pool when one
  is picked for its deployment, otherwise where **Automatic** places it ([Pools](../build/deployments.md#pools)). Calls
  get the same 503 until it is up. It unloads after 15 idle minutes.
- A 503 names the kind of reason in plain words and the request ID, such as "no engine serves support-triage@2
  right now (request 4f0c…)", "the engine for qwen3-8b cannot be reached right now" or "Qwen3 8B cannot be loaded: it
  ran out of memory". It never names an address, a machine, a pool or an engine's own error text: the full reason is in
  the gateway's log under that request ID, and on the model's page for Admins.
- Every response carries `X-Request-ID`, the ID a 503 names; send your own to follow a call through the logs
  ([Follow a request](../operate/logs.md#follow-a-request)).
- The OpenAI SDKs retry a 503 twice and honour `Retry-After`. Raise `max_retries` for models that take longer than
  about half a minute to start.

## What differs from OpenAI

Requests and responses follow OpenAI's Chat Completions and legacy Completions APIs. The differences:

- `model` is one of your install's names.
- A custom model answers after its own instructions and drops your `system` messages. One that answers with labels or
  a JSON schema always answers that way ([Messages](chat-completions.md#messages)).
- Messages are text only: image, audio and file parts are a 400.
- `n` and `best_of` take only 1. `logprobs`, `logit_bias`, `functions` and `function_call` are a 400.
- Extensions: `top_k`, `min_p`, `repetition_penalty`, `safety` and `retrieval` in requests; `reasoning_content`,
  `safety` and `citations` in answers ([Citations](chat-completions.md#citations)). Other fields, such as `user` or
  `metadata`, are accepted and ignored.
- No embeddings, images, audio, files or Responses API.

Every call is logged with its model, version, key, status, latency and token counts. Its content is kept only when the
model's **Keep request inputs and answers** switch is on
([Kept inputs and answers](../build/monitoring.md#kept-inputs-and-answers)).
