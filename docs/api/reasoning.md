---
title: Reasoning
description: Turn a model's reasoning on or off with reasoning_effort, and read it apart from the answer.
sidebar:
  order: 7
---

Some models reason before they answer. `reasoning_effort` on `/v1/chat/completions` turns that on or off, and the
reasoning comes back in its own field, `reasoning_content`, never mixed into the answer.

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3-0.6b",
    "reasoning_effort": "low",
    "max_tokens": 2048,
    "messages": [{"role": "user", "content": "How many times does the letter r appear in strawberry?"}]
  }'
```

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="qwen3-0.6b",
    messages=[{"role": "user", "content": "How many times does the letter r appear in strawberry?"}],
    reasoning_effort="low",
    max_tokens=2048,
)
message = reply.choices[0].message
print("Reasoning:", getattr(message, "reasoning_content", None))
print("Answer:", message.content)
```

The answer's message:

```json
{
  "role": "assistant",
  "content": "The letter r appears 3 times in strawberry.",
  "reasoning_content": "Spell it out: s-t-r-a-w-b-e-r-r-y. There is one r after t and two after e, so 3."
}
```

## Request

| Field | Type | Default | Meaning |
|---|---|---|---|
| `reasoning_effort` | string | the model's | `none` turns reasoning off; `low`, `medium` or `high` turn it on at that effort |

## What each model does

minibrain reads how a model reasons from its chat template:

| Models | `none` | `low`, `medium`, `high` | Left out |
|---|---|---|---|
| Qwen3 (not the 2507 Instruct models), Qwen3.5, Qwen3.6, Qwen3.8, Qwen 4, Granite 4.2, GLM-4.5 and later, SmolLM3 | Off | On | Off for the catalogue's Qwen, Granite and GLM bases; otherwise the template's default (SmolLM3 reasons) |
| gpt-oss | 400 | Reasons at that effort | Reasons at its default effort |
| DeepSeek-R1 and its distills, Olmo 3 Think, Qwen3 Thinking 2507 | 400 | 400 | Always reasons |
| Every other model | Accepted, changes nothing | 400 | Does not reason |

A custom model reasons as its base does. One that answers with labels or a JSON schema does not reason: `none` is
accepted and an effort is a 400.

Where the template also takes an effort, minibrain passes on the levels it accepts and leaves the others to the
template's default:

| Models | `low` | `medium` | `high` |
|---|---|---|---|
| Qwen3.8 | `low` | `medium` | `xhigh`, its default |
| Qwen 4 | `low` | `high`, its default | `high` |
| Granite 4.2 | Thinks briefly | Its default | Its default |
| GLM-5.2 | Max | Max | Max, its default |
| Others in the first row | Same as `high` | Same as `high` | Thinks |

Gemma 4 thinks in its own channel tags, which minibrain does not read yet: it serves Gemma 4 without reasoning, and an
effort is a 400.

## Read the reasoning

- Without streaming, the reasoning is in `choices[0].message.reasoning_content` and the answer in `content`.
- With `stream: true`, it arrives as `delta.reasoning_content`, before the answer's `delta.content`
  ([Streaming](streaming.md)).
- Request logs, feedback, scoring and judges see only the answer.
- `/v1/completions` does not split reasoning out: whatever the model writes is in `text`.

:::caution
Reasoning is generated text: it counts towards `max_tokens` and `usage.completion_tokens`. Leave room for it, or the
call can end at `finish_reason: length` before the answer starts.
:::

## Errors

| Status | When | Do |
|---|---|---|
| 400 | An effort on a model that does not reason (`unsupported_value`) | Leave `reasoning_effort` out, or send `none` |
| 400 | `none` on gpt-oss, or any value on a model that always reasons (`unsupported_value`) | Leave it out, or send an effort gpt-oss takes |
| 400 | An effort on a custom model that answers with labels or a JSON schema (`invalid_value`) | Leave it out |

Each message says what the model takes, with `param: reasoning_effort`. Key, model, size and capacity errors are the
same on every endpoint ([Errors](overview.md#errors)).
