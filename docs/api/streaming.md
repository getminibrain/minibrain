---
title: Streaming
description: Receive an answer token by token as server-sent events with stream set to true.
sidebar:
  order: 4
---

With `"stream": true`, `/v1/chat/completions` sends the answer as server-sent events while the model generates it:
OpenAI's `chat.completion.chunk` events. Stream when a person watches the answer appear.

```sh
curl -N http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen3-0.6b", "stream": true, "messages": [{"role": "user", "content": "Write a haiku about the sea."}]}'
```

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
stream = client.chat.completions.create(
    model="qwen3-0.6b",
    messages=[{"role": "user", "content": "Write a haiku about the sea."}],
    stream=True,
)
for chunk in stream:
    if chunk.choices:
        print(chunk.choices[0].delta.content or "", end="", flush=True)
print()
```

```js title="stream.mjs"
import OpenAI from "openai";

const client = new OpenAI({ baseURL: "http://127.0.0.1:8000/v1", apiKey: process.env.MINIBRAIN_API_KEY });
const stream = await client.chat.completions.create({
  model: "qwen3-0.6b",
  messages: [{ role: "user", content: "Write a haiku about the sea." }],
  stream: true,
});
for await (const chunk of stream) {
  process.stdout.write(chunk.choices[0]?.delta?.content ?? "");
}
```

The stream:

```text
data: {"id": "chatcmpl-9b1e…", "object": "chat.completion.chunk", "created": 1763640000, "model": "qwen3-0.6b", "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Grey"}, "finish_reason": null}]}

data: {"id": "chatcmpl-9b1e…", "object": "chat.completion.chunk", "created": 1763640000, "model": "qwen3-0.6b", "choices": [{"index": 0, "delta": {"content": " waves fold"}, "finish_reason": null}]}

data: {"id": "chatcmpl-9b1e…", "object": "chat.completion.chunk", "created": 1763640000, "model": "qwen3-0.6b", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 17, "completion_tokens": 21, "total_tokens": 38}}

data: [DONE]
```

## The events

Each event is a `data:` line with one chunk. The first delta carries `role: assistant`. The last chunk carries
`finish_reason`, `usage` and, for a model with retrieval on, `citations`. `data: [DONE]` ends the stream.

| Delta field | Holds |
|---|---|
| `content` | The next piece of the answer |
| `reasoning_content` | The next piece of the model's reasoning, apart from the answer ([Reasoning](reasoning.md)) |
| `tool_calls` | A function call with its `index`, sent whole once the model has written it ([Tool calling](tool-calling.md)) |
| `refusal` | Why a safety model blocked the call ([Safety model](safety.md)) |

## Usage in its own chunk

`stream_options: {"include_usage": true}` moves `usage` to an extra chunk after `finish_reason`, with an empty
`choices` list, as OpenAI does. Skip chunks without choices when you read the content:

```python
stream = client.chat.completions.create(
    model="qwen3-0.6b",
    messages=[{"role": "user", "content": "Write a haiku about the sea."}],
    stream=True,
    stream_options={"include_usage": True},
)
for chunk in stream:
    if chunk.choices:
        print(chunk.choices[0].delta.content or "", end="", flush=True)
    elif chunk.usage:
        print(f"\n{chunk.usage.total_tokens} tokens")
```

## Answers that arrive in one piece

These answers are generated in full and checked before anything is sent, then arrive as one content delta and the
closing chunk:

- answers held to `response_format` ([Structured output](structured-output.md));
- answers from a custom model that answers with labels or its own JSON schema;
- answers a safety model checks as well as the request.

A failed check still arrives as an ordinary error status, such as a 422.

## Errors during a stream

| When | What arrives |
|---|---|
| Before the first token | An ordinary error response with its status ([Errors](overview.md#errors)) |
| After it | A `data:` event holding an `error` object, then `data: [DONE]`. The OpenAI SDKs raise it |
| Your client closes the connection | Nothing; the request log records the call with status 499 |
| The answer runs past the **Longest call** policy | An `error` event with `code: answer_too_long`, then `data: [DONE]`; the request log records the call with status 504 |

Text completions stream the same way, as `text_completion` chunks
([Stream the text](text-completions.md#stream-the-text)).
