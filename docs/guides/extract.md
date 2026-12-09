---
title: Extract
description: Pull JSON fields out of text with a schema you give or one proposed from your data, scored field by field and served as JSON that matches it.
sidebar:
  order: 14
---

Extract turns text into one JSON object whose fields a JSON schema defines: an invoice email into
`{"vendor": "Lark & Finch Stationers", "total": 120.5, "currency": "EUR", "due_date": "2026-12-01"}`, a contract
into its parties and dates, a support message into an order number and a reason. It is a preset, like Classify: it
sets the answers the model gives, the instructions version 0 starts with, the graders, the checks on your data and
the results you read. Every answer an app gets matches the schema.

## The data

Each row is one piece of text and the JSON object you expect from it.

- **Two columns**: the text, and the expected object. The answer column can hold JSON text (a CSV cell or a string
  field) or a nested object (JSON Lines or Parquet); a nested object is written as JSON when the dataset is mapped.
  A column of JSON objects is proposed as the answer by itself; otherwise choose the input and answer columns on the
  dataset ([Data](data.md#proposed-columns)).
- **Fields in several columns**: pick each of them as an **Answer** on the dataset and they become one object with a
  field for each. Columns whose values appear in the text are proposed as fields by themselves.
- **Chat JSON Lines** (`messages`): the last assistant message is the expected object.

Fields the text does not give can be `null` or left out: the two count as the same answer.

To try it, **Demo invoice fields**, in the Demo folder once you add demo data ([Demo data](data.md#demo-data)), holds 300
invented invoice emails, letterheads, reminders and notes, each with its vendor, invoice number, total, currency, due
date and purchase order. Every company and amount in it is fictional.

## Add an extractor

1. Open **Models** and click **Add model**, then pick the base and the dataset.
2. **Output**: when nine in ten of the dataset's answers are JSON objects, **JSON fields** (Extract) is suggested
   with a schema read from up to 200 of them: each field's type, nested objects and arrays, and `required` for the
   fields every answer has. Otherwise click **Change** and pick **JSON fields**. Edit the schema in the Output card: a
   description per field helps the model, and an `enum` holds a field to a list of values.
3. Name the model and click **Create model**.

Version 0 is the base with instructions that hold the schema and a few examples from the data. It is scored on the
held-out rows as soon as the base is on the install, and it can be deployed as it is.

Through the API, `POST /api/models` with `"preset": "extract"` takes the schema in `contract`
(`{"kind": "json", "json_schema": {...}}`). Leave `contract` out to have one proposed from the dataset's answers; when
they are not JSON objects the request is refused with a 409 that says so.

## Instructions

Version 0 asks the base to extract the fields the schema describes, to answer with one JSON object that matches it,
to take every value from the text and never invent one, and to use `null` for a field the text does not give when
the schema allows it. A trained version keeps a shorter instruction that still holds the schema.

Your own instructions (**Add model › Instructions › Edit**, or **Train › Instructions**) replace version 0's;
write `{schema}` where the schema belongs.

## How it's scored

| Grader | Scores |
|---|---|
| JSON field match | The main score: per row, the share of the schema's fields whose value is the expected one; the score is the mean over the held-out rows |
| JSON valid | Share of answers that parse and match the schema |

- Values compare exactly: `"ACME"` and `"Acme"` differ, `120` and `120.0` are the same, and a missing field is the
  same as `null`. An answer that is not a JSON object gets every field wrong.
- The results also give each field's own score and the share of rows with every field right.
- **How it's scored › Graders** adds Exact match, Text similarity or a judge model, like any model
  ([Evaluation](evaluation.md#how-its-scored)).
- The deploy rule starts as "at least as good as the deployed version on JSON field match". **Add threshold** can ask
  for more, such as JSON valid exactly 100%.

Scoring decodes freely, so JSON valid shows how often the model breaks the schema on its own. When it serves, the
engine holds it to the schema where it can (below).

## Read the results

- **Evaluations**, then a version: **Fields** lists each field with the share of held-out rows it gets right and the
  rows it gets wrong, and says how many rows have every field right. **Wrong fields** lists the held-out rows with a
  field wrong, the expected value beside this version's and the live version's; **Every field** shows the fields it
  got right too.
- The model's **Evaluation** tab, **Where it fails**: **Wrong** adds a **Wrong fields** column, and **By field** ranks
  the fields worst first, against the deployed version. Open a row for the text, every field side by side and the
  raw answers.
- Compare two versions on the **Versions** tab to see which rows changed.

## Checks on your data

**How it's scored › Expected answers** checks the expected answers of the model's latest data version (up to
50,000 rows) against the schema:

- **Expected answers that break the schema**: rows whose answer is not a JSON object that matches it, with the
  problem for each, such as `$.total must be number`. A model trained on them learns answers apps cannot use. Fix
  the data, or widen the schema.
- **Fields with values**: how many rows give each field a value. It warns when a field never has one, since no
  version can learn it, and when the answers hold fields the schema leaves out, which are never scored.

`GET /api/models/<name>/answer-checks` returns the same checks.

## Serving

The schema is the model's contract. Apps call `/v1/chat/completions` with the model's API name and send no
`response_format`:

- On SGLang and vLLM the schema is passed as `response_format` with `json_schema`, so the engine can only write
  matching JSON; llama.cpp holds it to a grammar made from the schema.
- On every engine the answer is checked against the schema before it is returned, and one that breaks it is a 422
  ([Structured output](../api/structured-output.md)).

## Change the schema

The pencil beside **Evaluation › How it's scored › Answers** edits the schema. Until a version has gone live every change is
free. After that, adding an optional field is free, while removing, renaming or retyping a field, or making one
required, asks you to confirm a breaking change, because apps rely on it. The next version uses the new schema.
Picking another kind of answer there, labels, rewritten text, a SQL query or free text, moves the model to that
preset.
