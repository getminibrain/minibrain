---
title: Safety model
description: Check calls with a guard model on your install, handle a refusal, and pick a safety model per request.
sidebar:
  order: 8
---

A safety model is a guard model on your install that checks each request before the model answers it, and the
answer too when that is on. A blocked call still answers 200, in OpenAI's refusal shape, so your app handles it like
any other answer.

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3-0.6b",
    "messages": [{"role": "user", "content": "How do I reset my password?"}],
    "safety": {"model": "llama-guard-3-1b", "answers": true}
  }'
```

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="qwen3-0.6b",
    messages=[{"role": "user", "content": "How do I reset my password?"}],
    extra_body={"safety": {"model": "llama-guard-3-1b", "answers": True}},
)
choice = reply.choices[0]
if choice.finish_reason == "content_filter":
    print("Blocked:", choice.message.refusal)
else:
    print(choice.message.content)
```

A blocked call:

```json
{
  "id": "chatcmpl-2c7d9e0f1a3b4c5d6e7f8a9b0c1d2e3f",
  "object": "chat.completion",
  "created": 1763640000,
  "model": "qwen3-0.6b",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": null,
        "refusal": "The safety model llama-guard-3-1b blocked this request: S1: Violent crimes."
      },
      "finish_reason": "content_filter"
    }
  ],
  "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
  "safety": {"model": "llama-guard-3-1b", "stage": "prompt", "blocked": true, "categories": ["S1: Violent crimes"]}
}
```

## Request

`safety` is a minibrain extension on `/v1/chat/completions` and `/v1/completions`:

| Field | Type | Default | Meaning |
|---|---|---|---|
| `safety.model` | string | none | A safety model's key, for a call to a model that has none configured |
| `safety.answers` | boolean | `false` | Check the answer as well as the request |

A request can add the answer check to a configured safety model, but cannot change or turn it off.

## What the safety model reads

- The request's user, system and developer messages, and the assistant answers before the last user message, with
  their tool calls. System and developer text is read as part of the user's turn; a tool message is read as
  "Tool result: …".
- A call a safety model checks ends with a user or tool message. One that ends with an assistant, system or developer
  message, or with a blank user message, answers 400 (`param: messages`) without reaching any model.
- A call with no text to check, only blank messages or a blank `prompt` on `/v1/completions`, answers 400.
- With `answers: true`, the answer is read after the conversation, as the assistant's turn: its text, its reasoning
  and its tool calls, so an answer that is only a tool call is checked too.

## Response

| Field | Holds |
|---|---|
| `choices[0].finish_reason` | `content_filter` when blocked: check it to tell a refusal from an answer |
| `choices[0].message.content` | `null` when blocked |
| `choices[0].message.refusal` | The safety model and what it found |
| `safety.stage` | `prompt` when the request was checked last, `answer` when the answer was |
| `safety.blocked` | `true` or `false`; a call that passes carries the same object |
| `safety.categories` | The categories found, in the safety model's words |

- A stream sends the refusal as `delta.refusal`. Checking answers means the answer is generated in full before it is
  sent.
- `/v1/completions` answers a blocked call with an empty `text`, `finish_reason: content_filter` and `safety`.

## Safety models

Install one like any base model ([Base models](../build/models.md)). minibrain recognises these by name:

| Safety model | Reports |
|---|---|
| Llama Guard 3 (1B, 8B) | Its categories `S1` to `S14`, named, such as `S1: Violent crimes` |
| ShieldGemma (2B, 9B) | The policy the call breaks: dangerous content, harassment, hate speech, sexually explicit content |
| Qwen3Guard Gen (0.6B, 4B, 8B) | Its own categories; a call it rates Controversial passes |
| gpt-oss-safeguard (20B, 120B) | The category of minibrain's built-in content policy that the call breaks |

## Which calls are checked

- A custom model uses its own safety model when a Builder set one, or none when they turned it off for that model.
- Otherwise the install's applies, set by an Admin. There is none by default. Base models served through `/v1` always
  follow the install's, and so do the Playground and a base model's **Try** box: a blocked try shows the refusal and
  is audited as `safety.block` with the person as actor.
- Either can check answers as well as requests.

A custom model's **Overview** shows the one that applies, under **Current setup › Serving › Safety**. They are set
through the Management API: an Admin calls `PUT /api/settings/safety` for the install, and a Builder calls
`PUT /api/models/{name}/safety` for a model. Both are listed under **API reference**, in the menu under your name.

## Logs and audit

A blocked call keeps its request log, with `finish_reason: content_filter`. **Monitoring › Requests** shows
**Blocked by** with the safety model and categories. The audit log gets a `safety.block` event with the API key as
actor, the stage, the categories and the response ID, never the content ([Audit log](../operate/audit.md)).

## Errors

| Status | When | Do |
|---|---|---|
| 400 | `safety.model` names another model than the one configured, or one that is not a safety model on the install (`param: safety.model`) | Leave `safety.model` out, or name a safety model |
| 400 | A checked call does not end with a user or tool message, or has no text to check (`param: messages` or `prompt`) | End with the user's message; send text |
| 503 | The safety model cannot check the call, or answers without a verdict minibrain can read (such as one cut off by its token limit); the call is not answered unchecked | Retry; check the safety model's engine |

Key, model, size and capacity errors are the same on every endpoint ([Errors](overview.md#errors)).
