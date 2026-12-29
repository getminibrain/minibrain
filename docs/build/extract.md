---
title: Extract
description: Pull JSON fields out of text with a schema you give or one read from your data, scored field by field.
sidebar:
  order: 5
---

Extract turns text into one JSON object whose fields a JSON schema defines: an invoice email into
`{"vendor": "Lark & Finch Stationers", "total": 120.5, "currency": "EUR", "due_date": "2026-12-01"}`, a contract into
its parties and dates. The schema is the model's contract: every answer an app gets matches it.

<img class="docs-shot dark:sl-hidden" data-path="/models/new" src="../assets/screenshots/extract-output-light.webp" alt="Add model with Demo invoice fields as the dataset: JSON fields suggested as the output, with a schema of the invoice's fields">
<img class="docs-shot light:sl-hidden" data-path="/models/new" src="../assets/screenshots/extract-output-dark.webp" alt="Add model with Demo invoice fields as the dataset: JSON fields suggested as the output, with a schema of the invoice's fields">

## Add an extractor

Needs: the Builder role, and a dataset of texts with the object you expect from each.

1. Open **Models › Add model** and pick the base and the dataset.
2. **Output**: when nine in ten of the dataset's answers are JSON objects, **JSON fields** is suggested, with a schema
   read from up to 200 of them. The schema holds each field's type, nested objects and arrays, and `required` for
   fields every answer has. Otherwise click **Change** and pick **JSON fields**.
3. Edit the schema in the **Output** card. A `description` per field helps the model; an `enum` holds a field to a
   list of values.
4. Name the model and click **Create model**.

Version 0, the base with instructions that hold the schema and a few examples from the data, is scored on the
held-out rows as soon as the base is on the install. It can be deployed as it is.

Through the API: `POST /api/models` with `"preset": "extract"` and the schema in `contract`
(`{"kind": "json", "json_schema": {...}}`). Without `contract`, one is read from the dataset's answers, or the request
is refused with a 409 when they are not JSON objects.

To try it, **Demo invoice fields** ([Demo data](data.md#demo-data)) holds 300 invented invoice emails, letterheads,
reminders and notes, each with its vendor, invoice number, total, currency, due date and purchase order.

## The data

Each row is a text and the JSON object you expect from it:

- **Two columns**: the text, and the object as JSON text or a nested object (JSON Lines, Parquet). A column of JSON
  objects is proposed as the answer on its own ([Data](data.md#proposed-columns)).
- **Fields in several columns**: pick each as an **Answer** on the dataset and they become one object.
- **Chat JSON Lines**: the last assistant message is the expected object.

A field the text does not give can be `null` or left out: both count as the same answer.

## Instructions

Version 0 asks the base for one JSON object that matches the schema, every value taken from the text and none
invented, and `null` for a field the text does not give when the schema allows it. A trained version keeps a shorter
instruction that still holds the schema. Your own instructions (**Add model › Instructions › Edit**, or **Train ›
Instructions**) replace version 0's: write `{schema}` where the schema belongs.

## How it's scored

| Grader | Scores |
|---|---|
| JSON field match | The main score: per row, the share of the schema's fields with the expected value, averaged over the held-out rows |
| JSON valid | Share of answers that parse and match the schema |

- Values compare exactly: `"ACME"` and `"Acme"` differ, `120` and `120.0` are the same, and a missing field equals
  `null`. An answer that is not a JSON object gets every field wrong.
- The results also give each field's score and the share of rows with every field right.
- **Evaluation › How it's scored › Graders** adds others, such as a judge ([Evaluation](evaluation.md#how-its-scored)).
- The deploy rule starts with one check: at least as good as the deployed version on JSON field match. **Add
  threshold**, under **Deploy rule** on the same panel, asks for more, such as JSON valid at 100%.

Scoring decodes freely, so JSON valid shows how often the model breaks the schema on its own. Serving holds it to the
schema where the engine can.

## Read the results

- **Evaluations** › a version: **Fields** lists each field with the share of held-out rows it gets right. **Wrong
  fields** lists the rows with a field wrong, the expected value beside this version's and the live version's;
  **Every field** shows the right ones too.
- The model's **Evaluation** tab, **Where it fails**: **Wrong** adds a **Wrong fields** column, and **By field** ranks
  fields worst first against the deployed version. Open a row for the text, every field side by side and the raw
  answers.

## Checks on your data

**Evaluation › How it's scored › Expected answers** checks the expected answers of the latest data version, up to
50,000 rows, against the schema:

| Check | Finds | Do |
|---|---|---|
| Expected answers that break the schema | Rows whose answer is not a JSON object that matches it, with the problem, such as `$.total must be number` | Fix the data, or widen the schema |
| Fields with values | How many rows give each field a value; warns on a field that never has one, and on fields the schema leaves out | Add data for the field, or drop it from the schema |

`GET /api/models/{name}/answer-checks` returns the same.

## Serving

Apps call `/v1/chat/completions` with the model's API name and no `response_format`. SGLang and vLLM decode only
matching JSON, llama.cpp holds the answer to a grammar made from the schema, and every engine checks the answer before
it is returned: one that breaks the schema is a 422 ([Structured output](../api/structured-output.md)).

## Change the schema

The pencil beside **Evaluation › How it's scored › Answers** edits the schema. The next version uses it.

- Until a version has gone live, every change is free.
- After that, adding an optional field is free. Removing, renaming or retyping a field, or making one required, asks
  you to confirm a breaking change, since apps rely on it.
- Picking another kind of answer there (labels, rewritten text, a SQL query, free text) moves the model to that preset.
