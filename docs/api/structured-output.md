---
title: Structured output
description: Get JSON that matches a schema with response_format, and know what is checked before your app sees it.
sidebar:
  order: 5
---

`response_format` on `/v1/chat/completions` asks for JSON: any JSON object, or JSON that matches a schema you send.
Every JSON answer is checked against the schema before your app sees it.

JSON that matches a schema:

```python
import json
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
schema = {
    "type": "object",
    "properties": {
        "order_id": {"type": "string"},
        "issue": {"type": "string", "enum": ["billing", "bug", "refund", "other"]},
        "urgent": {"type": "boolean"},
    },
    "required": ["order_id", "issue", "urgent"],
    "additionalProperties": False,
}
reply = client.chat.completions.create(
    model="qwen3-0.6b",
    messages=[{"role": "user", "content": "Order 1042 charged me twice, please fix it today."}],
    response_format={"type": "json_schema", "json_schema": {"name": "ticket", "schema": schema}},
)
ticket = json.loads(reply.choices[0].message.content)
print(ticket["issue"], ticket["urgent"])
```

The answer's message:

```json
{"role": "assistant", "content": "{\"order_id\": \"1042\", \"issue\": \"billing\", \"urgent\": true}"}
```

Any JSON object:

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "qwen3-0.6b",
    "messages": [{"role": "user", "content": "Give the capital and population of France as JSON."}],
    "response_format": {"type": "json_object"}
  }'
```

## Request

| `response_format` | Asks for |
|---|---|
| `{"type": "text"}` | Nothing; the default |
| `{"type": "json_object"}` | Any JSON object |
| `{"type": "json_schema", "json_schema": {...}}` | JSON that matches the schema |

| `json_schema` field | Type | Meaning |
|---|---|---|
| `name` | string | 1 to 64 letters, digits, underscores or dashes. Required |
| `schema` | object | A JSON Schema object. Required |
| `strict` | boolean | Accepted; changes nothing. Every answer is constrained, checked, or both |

## Models with a contract

A custom model's answer format is its contract, and it holds whatever the request says:

- A model that answers with labels (Classify) is held to its labels while it decodes, and answers with the bare label,
  such as `billing`.
- A model that answers with its own JSON schema (Extract, or Custom) answers with JSON that matches it, checked as
  below.
- Both refuse `json_object` and `json_schema` with a 400 (`param: response_format`, `code: unsupported_value`).
  `{"type": "text"}` is accepted and changes nothing.

A free-text custom model and a base model take any `response_format`.

## How the answer is checked

SGLang, vLLM and llama.cpp constrain decoding to the schema, so the model can only write matching JSON. MLX and
`transformers` constrain a schema with a finite set of answers, such as an enum or a boolean, and otherwise let the
model write freely. Either way, the answer is checked before it is returned:

- An answer wrapped in a Markdown code fence is unwrapped.
- An answer that is not JSON is a 422 with `code: invalid_json`.
- An answer that does not match the schema is a 422 with `code: schema_mismatch`, naming the first problem:

  ```json
  {
    "error": {
      "message": "The model's answer does not match response_format: $.urgent is required; SGLang, vLLM and llama.cpp constrain decoding; the other engines check the answer afterwards.",
      "type": "invalid_output_error",
      "param": "response_format",
      "code": "schema_mismatch"
    }
  }
  ```

- An answer cut by `max_tokens` (`finish_reason: length`) is returned as it is, unchecked. Raise `max_tokens`.
- An answer that calls tools is not checked.

With `stream: true` the answer is checked first, then sent, so a 422 still arrives as a status
([Answers that arrive in one piece](streaming.md#answers-that-arrive-in-one-piece)).

## Schema keywords

The check covers `type`, `enum`, `const`, `properties`, `required`, `additionalProperties`, `items`, `prefixItems`,
`minItems`, `maxItems`, `minLength`, `maxLength`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`,
`anyOf`, `oneOf`, `allOf`, `not` and local `$ref`.

It does not check `format`, `multipleOf` or `patternProperties`, and does not run `pattern`: a regular expression from
a request could stall the gateway. llama.cpp applies `pattern` while decoding.

The cost of a check is bounded, so a schema cannot stall a gateway or an engine:

- A schema whose `$ref`, `anyOf`, `oneOf`, `allOf` and `not` apply more than 10,000 subschemas to one value, or that
  nests deeper than 64 levels, is refused with a 400 before the model runs. Recursive schemas such as a tree of
  `children` are fine.
- Checking one answer stops after 1,000,000 steps; an answer it cannot finish checking is a 422 that says the schema
  is too complex to check.
- `minLength`, `maxLength`, `minItems`, `maxItems` and `maxProperties` above 100,000, and a `pattern` that repeats
  anything more than 1,000 times (such as `{5000}`), are refused with a 400, as engines turn them into grammars.

## Errors

| Status | When | Do |
|---|---|---|
| 400 | Unknown `type`, missing `json_schema` (`missing_required_parameter`), a bad `name`, or a `schema` that is not valid JSON Schema | Fix the field `param` names |
| 400 | The model answers with labels or its own schema (`unsupported_value`) | Leave `response_format` out |
| 400 | The serving engine cannot compile the schema | Simplify the schema |
| 422 | The answer is not JSON (`invalid_json`) or does not match (`schema_mismatch`) | Retry, describe the fields in the prompt, or serve on an engine that constrains |

Key, model, size and capacity errors are the same on every endpoint ([Errors](overview.md#errors)).
