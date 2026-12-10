---
title: Labelling
description: Have a reference model answer the dataset rows that have no answer, then review its answers, unsure ones first.
sidebar:
  order: 2
---

Labelling has a reference model, a model you rent such as GPT or Claude, answer the rows of a dataset that have no
answer, such as tickets without a category. It answers with your model's instructions and answer format. Its answers
wait on **Feedback**, where a person accepts, fixes or rejects each one, and the accepted ones join the model's next
training data ([Feedback](feedback.md)).

:::caution
Labelling sends rows to the reference model's provider. It needs the Reference models policy, which is off by default
and off with `MINIBRAIN_OFFLINE=1` ([Reference models](reference-models.md#turn-them-on)).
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

## A teacher inside your network

Claude on Amazon Bedrock, in your own AWS account and reached through a VPC or on-premises endpoint, labels rows
without them leaving your network:

1. Add it under **Settings › Reference models** with **Amazon Bedrock** as the provider, the region, a Claude model ID
   such as `anthropic.claude-opus-5-5`, the private endpoint as **Endpoint**, and a Bedrock API key or access key
   ([Claude on Amazon Bedrock](reference-models.md#claude-on-amazon-bedrock)).
2. Tick **Inside your network**. The dialog then says the rows stay inside your network, and the run keeps that mark
   ([Inside your network](reference-models.md#inside-your-network)).
3. Label, review and train, then score the same Claude on the model's **Evaluation** tab to compare your model's score
   and cost with it.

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
