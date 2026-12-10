---
title: Rewrite
description: Turn drafts, notes and summaries into text in your house style, scored against your own rewrites and by a judge.
sidebar:
  order: 15
---

Rewrite turns a piece of text into the same content in your house style: a support agent's rough draft into a reply
in your voice, call notes into a summary in a set format. The answer is free text, scored against your own rewrites
and, once a judge is set, on whether the facts survive.

## Add a rewriter

Needs: the Builder role, and a dataset of originals with the rewrite you expect from each.

1. Open **Models › Add model** and pick the base and the dataset.
2. **Output**: when the dataset's answers rewrite their inputs (they share most of their words), **Rewritten text** is
   suggested. On any free-text data, click **Change** and pick it.
3. Name the model and click **Create model**.
4. Set a judge model, a model on this install that scores each rewrite against a rubric. Set it under
   **Settings › Models › Judge model** for every model, or under **Evaluation › How it's scored › Judge** for this
   one ([Evaluation](evaluation.md#how-its-scored)). Text similarity alone rewards wording close to yours.

Version 0, the base with instructions and a few examples from the data, is scored on the held-out rows as soon as the
base is on the install. It can be deployed as it is. Through the API: `POST /api/models` with `"preset": "rewrite"`.

To try it, **Demo reply drafts** ([Demo data](data.md#demo-data)) holds 240 invented support drafts, each with the
reply a fictional bookshop would send: a greeting by name, the facts in full sentences and the shop's sign-off.

## The data

Each row is an original and its rewrite, in one of two shapes:

- Two columns. Two texts of similar length that share most of their words are proposed as the input and the answer
  on their own ([Data](data.md#proposed-columns)).
- Chat JSON Lines, whose last assistant message is the rewrite.

The rewrites teach the style, so every one should be in it: the same greeting, structure, tone and sign-off.

## Instructions

Version 0 asks the base to rewrite the input in the house style the examples show, keep every fact, name, number and
date and add none, change only wording, order and format, and answer with the rewritten text only. A trained version
keeps a short instruction, since the style is in its weights. Your own instructions (**Add model › Instructions ›
Edit**, or **Train › Instructions**) replace version 0's: say what the house style is, such as the greeting and
sign-off.

## How it's scored

| Grader | Scores |
|---|---|
| Judge model | Once set: 1 to 5 against the rubric, with a one-sentence reason; the main score |
| Text similarity | Word overlap with the expected rewrite (token F1); the main score while there is no judge |

The judge sees the original, the expected rewrite and the version's. Its rubric, under **Evaluation › How it's scored ›
Rubric**, weighs three things equally:

- **Keeps the facts**: every fact, name, number and date in the original is there; nothing is added or changed.
- **Follows the style**: it reads like the expected rewrite in tone, structure and format.
- **Concise**: no padding, repetition or detail the original does not have.

The deploy rule starts with one check: at least as good as the deployed version on the main score.

## Read the results

- **Evaluations** › a version › **Rewrites**: each held-out original, the expected rewrite and this version's side by
  side, with the scores and the judge's reason. **Mark differences** marks the words the version added and missed.
  The live version's rewrite sits under it; **Worse than live** keeps the rows where this version scores lower.
- The model's **Evaluation** tab, **Where it fails**: the rows below a full score, and **Changed vs vN** against the
  deployed version.

## Checks on your data

**Evaluation › How it's scored › Expected answers** lists **Rewrites that copy their input**: rows of the latest data
version, up to 50,000, whose rewrite is the original again apart from case, spacing and punctuation. They teach the
model to copy: drop them or rewrite them. `GET /api/models/{name}/answer-checks` returns the same.

## Serving

Apps call `/v1/chat/completions` with the model's API name and send the original as the user message. The answer is
free text, so a request can still ask for JSON with `response_format`
([Structured output](../api/structured-output.md)). Picking another kind of answer under **Evaluation › How it's
scored › Answers** moves the model to that preset.
