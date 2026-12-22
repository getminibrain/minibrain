---
title: Chat completions
description: Send a conversation to a model with POST /v1/chat/completions, set sampling, read citations and send feedback.
sidebar:
  order: 2
---

`POST /v1/chat/completions` answers a conversation. Request and response follow OpenAI's Chat Completions API, so any
OpenAI client calls it ([API overview](overview.md)).

:::note[At a glance]
- Send `model` and `messages`; the answer is in `choices[0].message.content`.
- A custom model drops your `system` and `developer` messages.
- A custom model answers at temperature 0 unless the request sets one.
:::

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "support-triage",
    "messages": [{"role": "user", "content": "I was charged twice for my order"}],
    "max_tokens": 20
  }'
```

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="support-triage",
    messages=[{"role": "user", "content": "I was charged twice for my order"}],
    max_tokens=20,
)
print(reply.choices[0].message.content)
```

The answer:

```json
{
  "id": "chatcmpl-5f0c2a1e9b7d4c3a8e6f1d2b3c4a5e6f",
  "object": "chat.completion",
  "created": 1763640000,
  "model": "support-triage",
  "choices": [
    {"index": 0, "message": {"role": "assistant", "content": "billing"}, "finish_reason": "stop"}
  ],
  "usage": {"prompt_tokens": 61, "completion_tokens": 2, "total_tokens": 63}
}
```

## Request

| Field | Type | Default | Meaning |
|---|---|---|---|
| `model` | string | required | An API name ([Name the model](overview.md#name-the-model)) |
| `messages` | array | required | The conversation ([Messages](#messages)) |
| `stream` | boolean | `false` | Send the answer as server-sent events ([Streaming](streaming.md)) |
| `response_format` | object | `{"type": "text"}` | Ask for JSON ([Structured output](structured-output.md)) |
| `tools`, `tool_choice`, `parallel_tool_calls` | | none, `auto`, `true` | Let the model call functions ([Tool calling](tool-calling.md)) |
| `reasoning_effort` | string | the model's | `none`, `low`, `medium` or `high` ([Reasoning](reasoning.md)); an upstream route also passes on `minimal` and `xhigh` |
| `safety` | object | none | Extension: check the call with a safety model ([Safety model](safety.md)) |
| `retrieval` | object | none | Extension: `{"groups": [...]}` narrows the documents searched ([Citations](#citations)) |
| `max_tokens`, `max_completion_tokens`, sampling | | | [Sampling](#sampling) |

## Messages

`messages` takes `system`, `developer` (read as `system`), `user`, `assistant` and `tool` messages. Content is a
string, or a list of `{"type": "text", "text": "…"}` parts, which are joined. Any other part, such as an image, is a
400 that names it in `param`, such as `messages[0].content[1]`.

- A base model reads every message, through its own chat template.
- A custom model reads its own instructions first. An untrained version such as v0 then reads its few-shot examples,
  a few rows of its data placed in the prompt. Then come your `user`, `assistant` and `tool` messages. Your `system`
  and `developer` messages are dropped. The last message must be a `user` message with text, or a `tool` result
  (400, `param: messages`, otherwise).
- A custom model that answers with labels or a JSON schema always answers that way
  ([Models with a contract](structured-output.md#models-with-a-contract)).
- Text is read as text. A control token of the model written in a message, such as `<|im_end|>`, gets an invisible
  zero-width space after its first character, so it cannot end the turn or start another
  ([Text in prompts](../operate/security.md#text-in-prompts)).

## Sampling

A field left out is not sent, so the model's own default applies, which can differ by engine. A custom model answers
at temperature 0 unless the request sets one, as its scores were measured.

| Field | Range | Default | Meaning |
|---|---|---|---|
| `temperature` | 0 to 2 | the model's; 0 for custom models | 0 picks the likeliest token every time; higher is more varied |
| `top_p` | above 0, up to 1 | the model's | Sample from the likeliest tokens whose probabilities add up to `top_p` |
| `top_k` | 1 or more | the model's | Sample from the `k` likeliest tokens. Extension |
| `min_p` | 0 to 1 | the model's | Drop tokens less likely than `min_p` times the likeliest. Extension |
| `presence_penalty` | -2 to 2 | the model's | Above 0 favours tokens that have not appeared yet |
| `frequency_penalty` | -2 to 2 | the model's | Above 0 lowers a token's odds the more often it has appeared |
| `repetition_penalty` | above 0, up to 2 | the model's | Above 1 discourages repeating any token seen so far. Extension |
| `seed` | integer | none | Same seed and inputs sample the same way, as far as the engine allows |
| `max_tokens` | 1 or more | the context limit | The most tokens to answer with |
| `max_completion_tokens` | 1 or more | the context limit | Same as `max_tokens`; wins when both are set |
| `stop` | up to 4 texts of at most 1,000 characters | none | Each ends the answer where it appears and is not returned |
| `n` | 1 | 1 | One answer per request |

The extensions are the ones vLLM and SGLang share. With the Python SDK they go in `extra_body`:

```python
reply = client.chat.completions.create(
    model="qwen3-0.6b",
    messages=[{"role": "user", "content": "Name three rivers in Europe."}],
    temperature=0.7,
    seed=42,
    extra_body={"top_k": 20, "min_p": 0.05},
)
```

GGUF models run with a 4,096-token context, shared by the prompt and the answer. With GPU sharing on, a Fixed or On
demand deployment's **Longest request** sets the context instead, on llama.cpp, SGLang and vLLM
([GPU classes](../build/gpu-classes.md)).

## Response

| Field | Holds |
|---|---|
| `id` | `chatcmpl-…`, the **Response ID** on **Monitoring › Requests**. Send it with feedback |
| `model` | The name you sent |
| `choices[0].message.content` | The answer; `null` when the model only calls tools or the call was blocked |
| `choices[0].message.reasoning_content` | The model's reasoning, when it reasons ([Reasoning](reasoning.md)) |
| `choices[0].message.tool_calls` | The functions it calls ([Tool calling](tool-calling.md)) |
| `choices[0].message.refusal` | Why a safety model blocked the call ([Safety model](safety.md)) |
| `choices[0].finish_reason` | `stop`, `length` (cut by `max_tokens`), `tool_calls` or `content_filter` |
| `usage` | `prompt_tokens` (the whole prompt the model read), `completion_tokens`, `total_tokens` |
| `safety` | The safety model's verdict, when one checked the call |
| `citations` | The chunks or passages the model was given, for a model with retrieval on or passages in the message ([Citations](#citations)) |

## Citations

A custom model with retrieval on (the Answer preset, or the switch on its **Index** tab) searches its index with the
last user message before it answers. The best chunks, within the index's chunk count and token budget, go into the
model's instructions under `Sources:`, numbered `[1]`, `[2]`, and come back in `citations`
([How it answers](../build/answer.md#how-it-answers)):

```json
{
  "id": "chatcmpl-8a1d0c4b2e7f4a9c8d6e5f4a3b2c1d0e",
  "object": "chat.completion",
  "created": 1763640000,
  "model": "handbook",
  "choices": [
    {
      "index": 0,
      "message": {"role": "assistant", "content": "Staff get 25 days of paid annual leave each year [1]."},
      "finish_reason": "stop"
    }
  ],
  "usage": {"prompt_tokens": 412, "completion_tokens": 16, "total_tokens": 428},
  "citations": [
    {
      "index": 1,
      "document": "policies/Leave policy.pdf",
      "title": "Leave policy",
      "page": 4,
      "chunk": 412,
      "score": 1.0,
      "cited": true,
      "text": "Staff get 25 days of paid annual leave each year. Five unused days carry over."
    }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `index` | integer | The number the answer cites it by |
| `document` | string | A file's path in its folder, an `s3://` path, an uploaded file's name, or a table and row key |
| `title` | string | The document's title |
| `page` | integer or `null` | The PDF page, from 1; `null` for every other document |
| `chunk` | integer | The chunk's id in the model's index |
| `score` | number | Its hybrid search rank, 1 when it ranked first by meaning and by words |
| `cited` | boolean | The answer cites it, as `[1]` or `[1, 2]` |
| `text` | string | The chunk the model was given |

A streamed answer carries `citations` on the chunk with `finish_reason`.

The caller gets only the chunks its key may read
([Who sees which documents](../build/answer.md#who-sees-which-documents)). An app answering for a person narrows the
search to that person's groups; this never widens what the key reads:

```json
{
  "model": "handbook",
  "messages": [{"role": "user", "content": "What does band 3 pay?"}],
  "retrieval": {"groups": ["hr"]}
}
```

When retrieval is required and no chunk matches, the model is not called. The answer is "The documents I can search
do not answer this.", with `finish_reason: stop` and empty `citations`.

### Your own passages

A custom model answers from passages your own retrieval found when the last user message carries them: the question,
a blank line, `Sources:`, then each passage numbered from `[1]`, its title on the number's line and its text below,
a blank line between passages:

```json
{
  "model": "handbook",
  "messages": [
    {
      "role": "user",
      "content": "How many days of leave do staff get?\n\nSources:\n\n[1] Leave policy\nStaff get 25 days of paid annual leave each year.\n\n[2] Holiday calendar\nThe office closes between Christmas and New Year."
    }
  ]
}
```

The model's index is not searched for that call. `citations` lists your passages, with `document` empty and `chunk`
and `score` 0. A message that does not follow the layout exactly is read as plain text
([Your own RAG](../build/your-own-rag.md)).

## Send feedback on an answer

`POST /v1/feedback` rates or corrects an answer from a custom model. It waits on the **Feedback** page for review;
accepted answers join the model's next training data ([Feedback](../build/feedback.md)).

```sh
curl http://127.0.0.1:8000/v1/feedback \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "support-triage",
    "response_id": "chatcmpl-5f0c2a1e9b7d4c3a8e6f1d2b3c4a5e6f",
    "rating": "down",
    "correction": "refund",
    "input": "Please send my money back, I was charged twice"
  }'
```

```json
{"id": 42, "object": "feedback", "status": "pending"}
```

| Field | Type | Default | Meaning |
|---|---|---|---|
| `model` | string | required | The name the answer came from |
| `response_id` | string | required | The answer's `id` |
| `rating` | string | required | `up` or `down` |
| `correction` | string | none | The right answer; only with `down` |
| `input` | string | from the log | The user message the model answered. Required unless the model keeps request inputs and answers |
| `output` | string | from the log | The answer your app received |
| `comment` | string | none | A note for the reviewer, up to 2,000 characters |

- Feedback on the same `response_id` replaces the one this key sent that still waits for review.
- A `response_id` counts only for the key that made the call. To any other key it reads as unknown: its kept input and
  answer are not used, and nothing that key did not send is replaced.

## Errors

| Status | When | Do |
|---|---|---|
| 400 | A field is out of range, a message part is not text, the last message is not `user` or `tool`, or the engine cannot honour a field (`unsupported_parameter`) | Fix the field `param` names |
| 400 | The prompt and answer are longer than the deployment's **Longest request** (`param: messages`, `unsupported_parameter`) | Shorten the conversation or lower `max_tokens`; a Builder can raise **Longest request** |
| 422 | The answer does not match `response_format` or the model's schema | [Structured output](structured-output.md#how-the-answer-is-checked) |
| 422 | Feedback without `input` on a model that does not keep inputs, a `correction` with `up`, or feedback for a base model or upstream route | Send `input`, or rate `down` |
| 503 | Retrieval is required and the index cannot be searched; `Retry-After: 10` | Retry |

Key, model, size and capacity errors are the same on every endpoint ([Errors](overview.md#errors)).
