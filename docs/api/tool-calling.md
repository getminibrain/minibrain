---
title: Tool calling
description: Let a model call your functions with tools and tool_choice, and send the results back.
sidebar:
  order: 6
---

`/v1/chat/completions` takes OpenAI's `tools`. The model answers with calls to your functions instead of text; your
app runs them, sends the results back in the next request, and the model answers with them in hand.

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3-0.6b",
    "messages": [{"role": "user", "content": "Where is order 1042?"}],
    "tools": [{"type": "function", "function": {
      "name": "get_order_status",
      "description": "Look up the status of an order by its number.",
      "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}
    }}]
  }'
```

The answer's message:

```json
{
  "role": "assistant",
  "content": null,
  "tool_calls": [
    {
      "id": "call_8f2c41d0b6a95e7310c4d2aa",
      "type": "function",
      "function": {"name": "get_order_status", "arguments": "{\"order_id\": \"1042\"}"}
    }
  ]
}
```

`finish_reason` is `tool_calls`. Send the assistant message back, then a `tool` message per call with the call's
`tool_call_id`, and ask again:

```python
import json
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
tools = [
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "Look up the status of an order by its number.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    }
]


def get_order_status(order_id: str) -> dict:
    return {"order_id": order_id, "status": "shipped"}


messages = [{"role": "user", "content": "Where is order 1042?"}]
reply = client.chat.completions.create(model="qwen3-0.6b", messages=messages, tools=tools)
message = reply.choices[0].message
if message.tool_calls:
    messages.append(message.model_dump(exclude_none=True))
    for call in message.tool_calls:
        result = get_order_status(**json.loads(call.function.arguments))
        messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
    reply = client.chat.completions.create(model="qwen3-0.6b", messages=messages, tools=tools)
print(reply.choices[0].message.content)
```

## Request

| Field | Type | Default | Meaning |
|---|---|---|---|
| `tools` | array | none | Up to 128 functions, each with `name`, `description` and `parameters` (a JSON Schema object) |
| `tool_choice` | string or object | `auto` with tools | When the model calls ([Choose when it calls](#choose-when-it-calls)) |
| `parallel_tool_calls` | boolean | `true` | `false` keeps only the first call the model makes |

- Function names are 1 to 64 letters, digits, underscores or dashes, unique within the request.
- `strict` on a function is accepted; the arguments are not constrained to the schema.
- A `tool` message needs the `tool_call_id` of the call it answers.

## Choose when it calls

| `tool_choice` | The model |
|---|---|
| `auto` | Decides whether to call a function or answer in text |
| `none` | Answers in text; the tools are not shown to it |
| `required` | Calls one of the tools |
| `{"type": "function", "function": {"name": "get_order_status"}}` | Calls that function |

A model that reasons ([Reasoning](reasoning.md)) can think before it calls with `auto`. With `required` or a named
function it calls at once, without reasoning first.

## Models that call tools

Tools work with models whose chat template has a tool-call format minibrain reads. The format comes from the model's
own template, so imported models of these families work too:

| Format | Families |
|---|---|
| JSON in `<tool_call>` | Qwen 2.5, Qwen3, Qwen3 2507, Hermes, SmolLM3 |
| XML in `<tool_call>`: `<function=…>` with `<parameter=…>` | Qwen3.5, Qwen3.6, Qwen3.8, Qwen 4, Qwen3 Coder, Granite 4.2 |
| GLM: `<arg_key>` and `<arg_value>` in `<tool_call>` | GLM-4.5, GLM-4.6, GLM-4.7, GLM-5.2 |
| Llama JSON | Llama 3.1, 3.2 and 3.3 |
| `[TOOL_CALLS]` | Mistral 7B v0.3, Mistral Nemo |
| Harmony | gpt-oss |

- The XML formats write each argument as text. minibrain builds the JSON `arguments` from your `parameters`: a
  `string` parameter stays text; others are read as JSON (`3` a number, `true` or `True` a boolean). An argument not
  in the schema is read as JSON when it is valid JSON, as text otherwise.
- A call the model writes in a broken form (invalid JSON, or XML tags that do not close in order) stays in `content`,
  with no `tool_calls`.
- A free-text custom model takes tools, with its own instructions first.

## Streaming

With `stream: true` each call arrives as `delta.tool_calls`, with its `index`, `id`, name and arguments, sent whole
once the model has written it, not argument by argument ([Streaming](streaming.md)).

## Errors

| Status | When | Do |
|---|---|---|
| 400 | The model's template has no tool-call format (`param: tools`) | Use a model from the table above |
| 400 | A custom model answers with labels or a JSON schema (`param: tools`) | Call a free-text model |
| 400 | A bad or repeated function name, `parameters` that is not valid JSON Schema, more than 128 tools | Fix the field `param` names |
| 400 | `tool_choice` without tools, or naming a function not in `tools` | Send the tools, or fix the name |
| 400 | A `tool` message without `tool_call_id` | Add the call's id |
| 400 | `functions` or `function_call`, OpenAI's old names | Send `tools` and `tool_choice` |

Key, model, size and capacity errors are the same on every endpoint ([Errors](overview.md#errors)).
