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

The run is a background job on the coordinator. **Feedback** lists recent runs with their state, rows labelled and
unsure, and the cost at list price from the tokens the provider reported. The answers wait in **To review**, with
the reference model's name as their sender. Review them like any feedback
([Review feedback](feedback.md#review-feedback)).

Through the API: `POST /api/models/{name}/labelling/estimate`, then `POST /api/models/{name}/labelling`.
`GET /api/labelling-runs` lists the runs.

## Which rows

A run sends the rows of the model's dataset whose answer column is empty, read with the dataset's mapping as it is
now.

- Each distinct input is sent once. Inputs already waiting on **Feedback**, or accepted, are left out, so a second run
  sends only new rows.
- A dataset that maps a messages column has nothing to label: its conversations already end in an answer.
- A dataset of logged inputs whose answers were left out has every row to label: that is how an open-weight model
  answers your app's calls again ([Re-answer logged inputs](distillation.md#re-answer-logged-inputs)). Its **Label
  rows** button opens the dialog with its model picked.

## What is sent

Each row goes to the provider the way version 0 is prompted: the model's instructions, the few-shot examples (the
example rows in the prompt) of its newest prompt-only version, the corrections below, and the row as the user
message. A label set or JSON schema is
sent as the provider's structured output, as when [scoring a reference model](reference-models.md#score-one).

### Corrections teach the reference model

The answers people corrected go with every row as examples, so the next run answers the way your reviewers do. Up
to 10 go, the most recently reviewed ones, with the newest closest to the row. A correction is accepted feedback
whose answer differs from the one it was given: a labelled suggestion a reviewer fixed, or a Playground or API answer
rated down whose correction was accepted.

Suggestions accepted as they were, thumbs-up answers, rejected feedback and the inputs of the model's test examples
are never sent ([The golden set](evaluation.md#the-golden-set)). The dialog says how many corrections a run sends, and
the estimate counts their tokens.

## Unsure rows first

When each row is asked 3 times, the reference model samples at temperature 1 and its answers are compared: labels
and text ignoring case and spacing, JSON by content. The answer most of them gave is the suggestion, with the share
that agreed.

On **Feedback**, rows whose answers disagreed come first, marked **Answers disagree**, least agreement first, with a
comment such as "Asked 3 times; 2 of the answers matched this one. Other answers: bug". The review screen shows the
reference model's answer as the suggested answer; the model's own answer is empty, since your model was not asked.
For a label model, the reference model's answer is also on key 1 ([Suggested labels](feedback.md#suggested-labels)).

## Provider terms

The accepted answers of a run join your model's training data, so the reference model's terms matter. OpenAI's,
Anthropic's and Google's terms forbid using their models' outputs to train other models, and OpenAI suspends accounts
for it. Claude on Amazon Bedrock is under Anthropic's terms. This is not legal advice: read the agreement your
organisation signed ([Provider terms](distillation.md#provider-terms)).

When the reference model is one of these, the **Label rows** dialog shows a warning under the estimate, and
`POST /api/models/{name}/labelling/estimate` returns it as `terms_warning`. It does not block the run. The **reference**
label in [Suggested labels](feedback.md#suggested-labels) comes from these runs, so the same applies to it.

Label with an open-weight model whose licence allows it, such as gpt-oss (Apache 2.0), DeepSeek (MIT), GLM (MIT) or
Qwen (most sizes Apache 2.0), added as an OpenAI-compatible reference model. The dialog lists these first, under
**Recommended for training data**, and the others under **Terms forbid training on answers**;
`GET /api/reference-models` returns the warning for each as `terms_warning`. A dataset labelled by one of the
restricted providers shows the warning too. Scoring GPT, Claude or Gemini on your
held-out rows trains nothing and is unaffected ([Reference models](reference-models.md#score-one)).

## A teacher inside your network

An open-weight model on a server inside your network, such as gpt-oss-120b on vLLM, labels rows without them leaving
your network:

1. Add it under **Settings › Reference models** with **OpenAI-compatible** as the provider, the server's address as
   **Base URL** and the model's ID ([Reference models](reference-models.md#add-a-reference-model)).
2. Tick **Inside your network**. The dialog then says the rows stay inside your network, and the run keeps that mark
   ([Inside your network](reference-models.md#inside-your-network)).
3. Label, review and train, then score GPT, Claude or Gemini on the model's **Evaluation** tab to compare your model's
   score and cost with them.

## Audit

Each run writes `model.label` when a Builder starts it (the reference model, its address, the dataset, the rows, how
many times each is asked, the requests, the corrections and the estimated cost) and `reference_model.send` when the
key is handed to the job. The first also shows in the model's **Activity**. Neither holds the rows or the key.

## Limits

- One run sends up to 2,000 rows, four requests at a time and at most 120 a minute.
- Rate limits (429) and server errors are retried with backoff, after the wait the provider asks for.
- A refused key, an unknown model or an account out of credit stops the run with the provider's reason. So do failures
  past 10% of the rows, or past 3 when that is more.
- Anthropic and Amazon Bedrock take no temperature setting; they sample at 1 anyway.
