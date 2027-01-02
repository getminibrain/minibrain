---
title: Labelling
description: Have a reference model answer the dataset rows that have no answer, then review its answers, unsure ones first.
sidebar:
  order: 2
---

Labelling has a reference model, such as an open-weight model you reach through an API, answer the rows of a dataset
that have no answer, such as tickets without a category. It answers with your model's instructions and answer format.
Its answers wait on **Feedback**, where a person accepts, fixes or rejects each one, and the accepted ones join the
model's next training data ([Feedback](feedback.md)).

:::caution
Labelling sends rows to the reference model's provider. It needs the Reference models policy, which is off by default
and off with `MINIBRAIN_OFFLINE=1` ([Reference models](reference-models.md#turn-them-on)). Labelled rows become
training data, which OpenAI's, Anthropic's and Google's terms forbid for their models' answers
([Provider terms](#provider-terms)).
:::

## Label rows

Needs: the Builder role, a custom model with a dataset, and a reference model.

1. Open **Feedback** and click **Label rows**.
2. Fill in the dialog:

   | Field | What to give |
   |---|---|
   | **Model** | The custom model whose dataset, instructions and answer format to use |
   | **Reference model** | The model that answers |
   | **Ask each row** | **Once**, or **3 times** to find the rows it is unsure about |
   | **Rows** | How many to send, up to 2,000 |

3. Check where the rows go and the estimate: requests, input and output tokens, and cost at the reference model's
   list price. Click **Start labelling**.

The answers wait in **To review** on **Feedback**, with the reference model's name as their sender. Review them like
any feedback ([Review feedback](feedback.md#review-feedback)).

Through the API: `POST /api/models/{name}/labelling/estimate`, then `POST /api/models/{name}/labelling`.
`GET /api/labelling-runs` lists the runs.

## Which rows

A run sends the rows of the model's dataset whose answer column is empty, read with the dataset's mapping as it is
now.

- Each distinct input is sent once. Inputs already waiting on **Feedback**, or accepted, are left out, so a second run
  sends only new rows.
- A dataset of logged inputs whose answers were left out has every row to label
  ([Re-answer logged inputs](distillation.md#re-answer-logged-inputs)).

## What is sent

Each row goes to the provider the way version 0 is prompted: the model's instructions, the few-shot examples (the
example rows in the prompt) of its newest prompt-only version, the corrections below, and the row as the user
message. A label set or JSON schema is
sent as the provider's structured output, as when [scoring a reference model](reference-models.md#score-one).

### Corrections teach the reference model

The answers people corrected go with every row as examples, so the next run answers the way your reviewers do: up to
10, the most recently reviewed ones. A correction is accepted feedback whose answer differs from the one it was given.

Suggestions accepted as they were, thumbs-up answers, rejected feedback and the inputs of the model's test examples
are never sent ([The golden set](evaluation.md#the-golden-set)).

## Unsure rows first

When each row is asked 3 times, the answer most of them gave is the suggestion, with the share that agreed.

On **Feedback**, rows whose answers disagreed come first, marked **Answers disagree**, least agreement first.

## Provider terms

The accepted answers of a run join your model's training data, so the reference model's terms matter
([Provider terms](distillation.md#provider-terms)). For a reference model from OpenAI, Anthropic or Google, or Claude on
Amazon Bedrock, the **Label rows** dialog shows a warning under the estimate, and
`POST /api/models/{name}/labelling/estimate` returns it as `terms_warning`, as does `GET /api/reference-models` for
each reference model. It does not block the run.

Label with an open-weight model whose licence allows it, such as gpt-oss (Apache 2.0), DeepSeek (MIT), GLM (MIT) or
Qwen (most sizes Apache 2.0), added as an OpenAI-compatible reference model. Scoring GPT, Claude or Gemini on your
held-out rows trains nothing and is unaffected ([Reference models](reference-models.md#score-one)).

## A teacher inside your network

An open-weight model on a server inside your network, such as gpt-oss-120b on vLLM, labels rows without them leaving
your network. Add it as an OpenAI-compatible reference model and tick **Inside your network**
([Inside your network](reference-models.md#inside-your-network)).

## Audit

Each run writes `model.label` when a Builder starts it (the reference model, its address, the dataset, the rows, how
many times each is asked, the requests, the corrections and the estimated cost) and `reference_model.send` when the
key is handed to the job. The first also shows in the model's **Activity**. Neither holds the rows or the key.

## Limits

- One run sends up to 2,000 rows, four requests at a time and at most 120 a minute.
