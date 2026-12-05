---
title: Labelling
description: Have a reference model answer the rows of a dataset that have no answer, then review its answers on the Feedback page, uncertain ones first.
sidebar:
  order: 11
---

A dataset often has inputs without answers: tickets without a category, documents without the fields filled in.
A reference model can answer them with your model's instructions and answer format. Its answers then wait on the
**Feedback** page, where a person accepts, fixes or rejects each one, and the accepted answers join the model's next
training data like any reviewed feedback ([Feedback](feedback.md)).

Labelling sends rows of your data to the reference model's provider. It needs the Reference models policy, which is
off by default and off with `MINIBRAIN_OFFLINE=1` ([Reference models](reference-models.md#turn-them-on)).

## A teacher inside your network

A strong teacher does not have to mean sending rows outside. Claude running in your own AWS account on Amazon
Bedrock, reached through a VPC endpoint or an on-premises endpoint, labels the rows without them leaving your network:

1. Add it under **Settings › Reference models** with **Amazon Bedrock** as the provider, the region, a Claude model
   ID such as `anthropic.claude-opus-5-5`, the private endpoint as **Endpoint**, and a Bedrock API key or an access
   key ([Claude on Amazon Bedrock](reference-models.md#claude-on-amazon-bedrock)).
2. Tick **Inside your network** when the endpoint is a private one. The Label rows dialog then says the rows stay
   inside your network, and the run keeps that mark ([Inside your network](reference-models.md#inside-your-network)).
3. Label the rows here and review them, train your own model on them, then score the same Claude on the model's
   **Evaluation** tab to see your model's score and its saving at your Bedrock list price.

## Which rows

The rows of the model's dataset whose answer column is empty, read with the dataset's mapping as it is now.

- Each distinct input is sent once; rows whose input is already waiting on the Feedback page or was accepted are
  left out, so a second run sends only new rows.
- A dataset that maps a messages column has nothing to label: its rows are conversations that already end in an
  answer.
- One run sends up to 2,000 rows.

## Start a run

**Feedback › Label rows** (Builder role) asks for:

| Field | What to give |
|---|---|
| Model | The custom model whose dataset, instructions and answer format to use |
| Reference model | The reference model that answers |
| Ask each row | **Once**, or **3 times** to find the rows it is unsure about |
| Rows | How many rows to send, up to 2,000 |

Before anything is sent, the dialog says which provider and address the rows go to and shows an estimate: the number
of requests, the input and output tokens, and the cost at the reference model's list price. The tokens are estimated
from the length of the instructions, the few-shot examples, each input and, where the dataset has some, the answers
it already holds. `POST /api/models/{name}/labelling/estimate` gives the same estimate; `POST /api/models/{name}/labelling`
starts the run.

## What is sent

Each row goes to the provider as version 0's prompt would: the model's instructions, the few-shot examples of its
newest prompt-only version, the answers people corrected (below), and the row as the user message. A label set or
JSON schema is sent as the provider's structured output, as when [scoring a reference model](reference-models.md#score-one).

### Corrections teach the reference model

The answers people corrected go with every row as examples, so the next run answers the way your reviewers do: up to
the 10 most recently reviewed, the newest closest to the row. A correction is accepted feedback whose answer differs
from the one it was given:

- a suggestion from an earlier run that a reviewer fixed before accepting it;
- a Playground or API answer rated down whose correction was accepted.

Suggestions accepted as they were, thumbs-up answers and rejected feedback are not sent, and neither is any input of
the model's test examples, which stay unseen ([The golden set](evaluation.md#the-golden-set)). The dialog says how
many corrections a run sends, the estimate counts their tokens, and the run's `model.label` audit event records the
number.

The run is a background job on the worker on the coordinator's machine, four requests at a time and at most 120 a minute. Rate
limits (429) and server errors are tried again with backoff, after the wait the provider asks for. A refused key, an
unknown model or an account out of credit stops the run with the provider's reason. When more rows fail than 10% of
them, or than three if that is more, the run stops.

## Uncertain rows first

When each row is asked 3 times, the answers are sampled at temperature 1 (Anthropic and Amazon Bedrock take no
temperature setting and sample at 1 anyway) and compared: labels and free text ignoring
case and spacing, JSON by its content. The answer most of them gave is the suggestion, and the share that agreed is
kept with it.

On the Feedback page the suggestions wait in **To review**, from the reference model by name. Rows whose answers
disagreed come first, marked **Answers disagree**, the least agreement first, with a comment such as "Asked 3 times;
2 of the answers matched this one. Other answers: bug". Asked once, no row is marked uncertain. The review screen
shows the reference model's answer as the suggested answer; the model's own answer is empty, because your model was
not asked. For a model that answers with labels, the reference model's answer is also on key 1, next to the label it
is most often confused with ([Suggested labels](feedback.md#suggested-labels)). Its answer for an input also shows
on feedback people send about the same input.

Accepting a suggestion, fixing it or rejecting it works as for any feedback. Accepted answers become the model's
feedback rows and join the data of its next version ([Train the next version](feedback.md#train-the-next-version)).

## What is recorded

Each run is in the audit log twice: `model.label` when a Builder starts it (the reference model, its address, the
dataset, the rows, how many times each is asked, the requests and the estimated cost) and `reference_model.send` when
the key is handed to the job. The first also shows in the model's Activity. Neither holds the rows or the key.

The Feedback page lists the recent runs with their state, the rows labelled and uncertain, and the cost at list price
from the tokens the provider reported. `GET /api/labelling-runs` lists them too.
