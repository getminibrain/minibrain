---
title: Text completions
description: Continue a raw prompt without the chat template with POST /v1/completions, for code completion and base models.
sidebar:
  order: 3
---

`POST /v1/completions` is OpenAI's legacy Completions API. The prompt goes to the model as it is, without the chat
template, and the answer is the text that follows it. Use it for code completion, for base models not tuned for chat,
and for tools that still call this API.

```sh
curl http://127.0.0.1:8000/v1/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen3-0.6b", "prompt": "def fibonacci(n):", "max_tokens": 64, "stop": ["\n\n"]}'
```

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.completions.create(model="qwen3-0.6b", prompt="def fibonacci(n):", max_tokens=64, stop=["\n\n"])
print(reply.choices[0].text)
```

The answer:

```json
{
  "id": "cmpl-0d4e7a9c2b1f4e8d9a6c3b5e7f1a2d4c",
  "object": "text_completion",
  "created": 1763640000,
  "model": "qwen3-0.6b",
  "choices": [
    {
      "index": 0,
      "text": "\n    if n < 2:\n        return n\n    return fibonacci(n - 1) + fibonacci(n - 2)",
      "logprobs": null,
      "finish_reason": "stop"
    }
  ],
  "usage": {"prompt_tokens": 5, "completion_tokens": 27, "total_tokens": 32}
}
```

## Request

| Field | Type | Default | Meaning |
|---|---|---|---|
| `model` | string | required | An API name ([Name the model](overview.md#name-the-model)); not an upstream route |
| `prompt` | string, or array of one string | required | The text to continue. Token ids are a 400 |
| `max_tokens` | integer | 16 | The most tokens to answer with, as in OpenAI's API. Raise it for more than a line |
| `stream` | boolean | `false` | Send the text as server-sent events ([Stream the text](#stream-the-text)) |
| `safety` | object | none | Extension: check the call with a safety model ([Safety model](safety.md)) |
| sampling | | the model's | `temperature`, `top_p`, `top_k`, `min_p`, `presence_penalty`, `frequency_penalty`, `repetition_penalty`, `seed` and `stop`, as on [chat](chat-completions.md#sampling) |
| `n`, `best_of` | integer | 1 | Only 1 |
| `user` | string | none | Accepted and ignored |

`logprobs`, `echo: true`, `suffix` and `logit_bias` are a 400 with `code: unsupported_parameter`.

The prompt gets only the model's start-of-text token in front, where it has one. The answer is plain text: reasoning
is not split out and tool calls are not read.

The prompt is sent as written, so control tokens in it, such as `<|im_end|>`, act as control tokens. Do not put text
from your users or documents into a raw prompt; send it as chat messages, where it is read as text
([Text in prompts](../operate/security.md#text-in-prompts)).

## Response

| Field | Holds |
|---|---|
| `id` | `cmpl-…`, the **Response ID** on **Monitoring › Requests** |
| `choices[0].text` | The text that follows the prompt; empty when a safety model blocked the call |
| `choices[0].finish_reason` | `stop` (the text ended or reached a `stop` text), `length` (cut by `max_tokens`) or `content_filter` |
| `usage` | `prompt_tokens`, `completion_tokens`, `total_tokens` |
| `safety` | The safety model's verdict, when one checked the call |

## Custom models

A custom model answers with its version's trained adapter, but without its instructions, examples, contract or index:
the prompt is all it reads. An untrained version, such as v0, answers as its base model. It answers at temperature 0
unless the request sets one.

## Stream the text

With `"stream": true` the text arrives as `text_completion` chunks, each with the next piece in `choices[0].text`. The
last chunk has an empty `text`, the `finish_reason` and the `usage`, then `data: [DONE]` ends the stream.
`stream_options: {"include_usage": true}` moves the usage to a chunk of its own, as on chat:

```python
stream = client.completions.create(model="qwen3-0.6b", prompt="def fibonacci(n):", max_tokens=64, stream=True)
for chunk in stream:
    if chunk.choices:
        print(chunk.choices[0].text, end="", flush=True)
print()
```

Errors during a stream behave as on chat ([Errors during a stream](streaming.md#errors-during-a-stream)).

## Logs and safety

Text completions share chat's keys, model names, request log and safety model. **Monitoring › Requests** shows them
as **Completion** in the **Endpoint** column.

## Errors

| Status | When | Do |
|---|---|---|
| 400 | `prompt` is empty, holds more than one text or token ids; an unsupported field is set; `model` is an upstream route (`unsupported_model`) | Send one text; use `/v1/chat/completions` for routes |

Key, model, size and capacity errors are the same on every endpoint ([Errors](overview.md#errors)).
