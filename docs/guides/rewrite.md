---
title: Rewrite
description: Turn drafts, notes and summaries into text in your house style, scored against your own rewrites and by a judge that checks the facts survive.
sidebar:
  order: 15
---

Rewrite turns a piece of text into the same content in your house style: a support agent's rough draft into a reply
in your voice, call notes into a summary in a set format, a technical update into a customer notice. It is a preset,
like Classify and Extract: it sets the instructions version 0 starts with, the graders and the rubric, a check on your
data and the results you read. The answer is free text.

## The data

Each row is an original and the rewrite you expect from it.

- **Two columns**: the original and the rewrite. Two texts of similar length that share most of their words are
  proposed by themselves, named like `draft` and `final` or not; otherwise choose the input and answer columns on
  the dataset ([Data](data.md#proposed-columns)).
- **Chat JSON Lines** (`messages`): the last assistant message is the expected rewrite.

The rewrites teach the style, so they should all be in it: the same greeting, structure, tone and sign-off you want
apps to get.

To try it, **Demo reply drafts**, in the Demo folder once you add demo data ([Demo data](data.md#demo-data)), holds 240
invented support drafts, each with the reply a fictional bookshop would send: a greeting by name, the facts in full
sentences and the shop's sign-off.

## Add a rewriter

1. Open **Models** and click **Add model**, then pick the base and the dataset.
2. **Output**: when the answers in the dataset rewrite their inputs (they share many of their words with them),
   **Rewritten text** (Rewrite) is suggested. On any free-text data, click **Change** and pick it yourself.
3. Name the model and click **Create model**.

Version 0 is the base with instructions to rewrite in the house style the examples show, plus a few examples from the
data. It is scored on the held-out rows as soon as the base is on the install, and it can be deployed as it is.

Through the API, `POST /api/models` with `"preset": "rewrite"`.

## Instructions

Version 0 asks the base to rewrite the input in the house style the examples show, to keep every fact, name, number
and date and add none, to change only the wording, order and format, and to answer with the rewritten text only. A
trained version keeps a short instruction, since the style is in its weights. Your own instructions (**Add model ›
Instructions › Edit**, or **Train › Instructions**) replace version 0's; say what the house style is, such as the
greeting and sign-off.

## How it's scored

| Grader | Scores |
|---|---|
| Judge model | Once a judge model is set: 1 to 5 against the rewrite rubric, with a one-sentence reason; the main score |
| Text similarity | Word overlap with the expected rewrite (token F1); the main score while there is no judge |

The rubric asks three things of each rewrite, equally:

- **Keeps the facts**: every fact, name, number and date in the original is there, and nothing is added or changed.
- **Follows the style**: it reads like the expected rewrite in tone, structure and format.
- **Concise**: no padding, repetition or detail the original does not have.

The judge sees the original, the expected rewrite and the version's. Set the judge under Settings › Models › Judge
model or on the model, and edit the rubric under **How it's scored › Rubric** ([Evaluation](evaluation.md)).
Text similarity alone rewards wording close to yours, so a judge is worth setting for rewriting. The deploy rule
starts as "at least as good as the deployed version on the main score".

## Read the results

- **Evaluations**, then a version: **Rewrites** shows each held-out original, the expected rewrite and this
  version's side by side, with the version's scores and the judge's reason. **Mark differences** marks the words the
  version has that the expected rewrite does not, and the words it missed; the live version's rewrite sits under it,
  and **Worse than live** keeps the rows where this version scores lower.
- The model's **Evaluation** tab, **Where it fails**: the rows below a full score, and **Changed vs vN** against the
  deployed version. Open a row for the original, both rewrites and the scores.

## Checks on your data

**How it's scored › Expected answers** checks the latest data version (up to 50,000 rows) for **Rewrites that
copy their input**: rows whose expected rewrite is the original again, apart from case, spacing and punctuation.
They teach the model to copy; drop them or rewrite them in the house style. `GET /api/models/<name>/answer-checks`
returns the same check.

## Serving

Apps call `/v1/chat/completions` with the model's API name and send the original as the user message. The answer is
free text, so `response_format` can still ask for JSON on a single request ([Structured
output](../api/structured-output.md)).

Picking another kind of answer under **Evaluation › How it's scored › Answers**, labels, JSON fields, a SQL query or
free text over a conversation, moves the model to that preset.
