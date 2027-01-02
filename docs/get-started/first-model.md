---
title: Your first model
description: Build a classifier on your own data, score it, train it, deploy it and call it from Python.
sidebar:
  order: 4
---

This walkthrough builds a classifier that sorts support messages into labels such as `billing`, `bug` and `refund`,
then calls it from Python. An extractor, a rewriter or a chat assistant takes the same steps; only the **Output** in
step 3 changes.

Needs:

- minibrain running ([Quickstart](quickstart.md)) at `http://127.0.0.1:8000`, the default.
- A CSV with a text column and a label column, at least 10 rows. Under 100 rows the scores are rough.
- A machine that can train the base you pick: an NVIDIA, AMD or Intel GPU, Apple silicon, or a CPU for the smallest
  bases.

<div class="docs-sections">

## Create the admin

Open the one-time setup link `minibrain serve` prints and create the admin account
([First admin](../install/first-admin.md)).

## Add data

A dataset is rows of text the model reads, each with the answer it should give. Save this as `tickets.csv` and add
rows until it has at least 10, or use your own file:

```csv
text,label
I was charged twice for the same order,billing
The app crashes when I open settings,bug
Please send my money back,refund
```

Step 3 uploads it. Columns named like `text` and `label` (or `question`, `message`, `intent`, `category`, `answer`)
are picked as the input and the answer. To read rows from a database or a bucket, or to edit the dataset first:
[Data](../build/data.md).

Each dataset version sets aside held-out rows, 15% and at most 500, that no version trains on. Every version is scored
on them, so scores stay comparable.

## Add the model

Needs: the Builder role. Downloading a base needs the Admin role.

1. Open **Models** and click **Add model**.
2. **Base model**: click **Pick a base model** and pick one. **Trains on your compute** narrows the list.
3. Keep a format marked **Trainable**. For a base not on the install, tick
   **I accept the … licence for this install**.
4. **Name**: such as `Support triage`. The API name under it, `support-triage`, is what apps call. It never changes.
5. **Dataset**: click **Choose a dataset › Upload new** and drop `tickets.csv`.
6. **Output**: **Labels** is suggested, with the labels found in the data. Keep it.
7. **Instructions**: keep the default, which follows the output and its labels.
8. Click **Create model**.

<img class="docs-shot dark:sl-hidden" data-path="/models/new" src="../assets/screenshots/add-model-light.webp" alt="Add model with the name Card questions, Demo card payments as the dataset, Labels suggested as the output with the ten labels found in the data, and the task's default instructions, beside the memory and storage the model needs in local, above the Create model button, marked">
<img class="docs-shot light:sl-hidden" data-path="/models/new" src="../assets/screenshots/add-model-dark.webp" alt="Add model with the name Card questions, Demo card payments as the dataset, Labels suggested as the output with the ten labels found in the data, and the task's default instructions, beside the memory and storage the model needs in local, above the Create model button, marked">

The output decides the task and how it is scored:

| Output | Makes | Guide |
|---|---|---|
| Labels | A classifier, scored by label accuracy | This page |
| JSON fields | An extractor that pulls fields out of text | [Extract](../build/extract.md) |
| Rewritten text | A rewriter that puts text in your house style | [Rewrite](../build/rewrite.md) |
| SQL query | A query writer for a database you pick | [Text-to-SQL](../build/text-to-sql.md) |
| Answers with citations | An answerer over your documents | [Answer](../build/answer.md) |
| Free text | A chat assistant | [Evaluation](../build/evaluation.md) |
| Custom JSON | Answers held to your own JSON schema | [Evaluation](../build/evaluation.md) |

No data yet: pick **No data yet** under **Dataset**. v0 is then not scored until you add test examples or a dataset
([Start with no data](../build/evaluation.md#start-with-no-data)).

## Read the baseline

Creating the model makes **v0**: the base with the instructions and a few examples from the data, untrained. It is
scored on the held-out rows as soon as the base is on the install.

- The **Evaluation** tab shows the score under **Scores** and the rows v0 gets wrong under **Where it fails**.
- **Use › Playground** tries it on your own text ([Playground](../build/playground.md)).
- Set **How it's scored › Target** to the score that is good enough, such as 85%
  ([The target score](../build/evaluation.md#the-target-score)).

:::tip
When v0 meets the target, the tab reads **No training needed**: go to step 7 and deploy v0.
:::

## Train version 1

1. Click **Train** in the model header.
2. **Method**: keep **Supervised (SFT)**. It trains a LoRA adapter, a small set of weights on top of the unchanged
   base.
3. **Training**: keep **Balanced**. The **Summary** estimates the time and memory.
4. Click **Train v1**.

When training ends, v1 is scored on the same held-out rows as v0 ([Train a version](../build/training.md)).

## Compare on Evaluations

Open **Evaluations** in the sidebar, click the model's row, then v1. Its headline reads like
`v1 94.0%, meets the 85% target; +38.7 pts vs v0`.

<img class="docs-shot dark:sl-hidden" data-path="/evaluations" src="../assets/screenshots/version-results-light.webp" alt="Card support v1 opened from Evaluations: 94.0%, meets the 85% target, 38.7 points above v0, its cost per 1M tokens and p50 and p95 latency beside v0's, its quality, speed and cost, and each check of the deploy rule, met">
<img class="docs-shot light:sl-hidden" data-path="/evaluations" src="../assets/screenshots/version-results-dark.webp" alt="Card support v1 opened from Evaluations: 94.0%, meets the 85% target, 38.7 points above v0, its cost per 1M tokens and p50 and p95 latency beside v0's, its quality, speed and cost, and each check of the deploy rule, met">

A version deploys only when it passes the model's deploy rule. By default it must score at least as well as the live
version; with nothing live, every scored version passes ([The deploy rule](../build/evaluation.md#the-deploy-rule)).

## Deploy

1. Click **Deploy** in the model header. **Version** picks the best-scoring one: check it reads v1.
2. Leave **Pool** on **Automatic**, **Replicas** at 1 and the **GPU class** it suggests
   ([GPU classes](../build/gpu-classes.md)).
3. Click **Deploy v1**.

The status under the model's name reads **Deployed v1 on local**. `support-triage` now answers with v1, and every
version stays callable by number, such as `support-triage@0` ([Deployments](../build/deployments.md)).

## Create an API key

An API key starts with `mb_` and names the models it may call.

1. Open **Use › Connect** in the model header.
2. Click **Create a key** and copy it: it is shown once.
3. Put it in the environment, with your key in place of `mb_…`:

   ```sh
   export MINIBRAIN_API_KEY=mb_…
   ```

For a key with its own name, several models or an expiry, use **API keys › Create key**
([Create an API key](../api/overview.md#create-an-api-key)).

## Call the model

The endpoint is OpenAI's `/v1/chat/completions`. With the OpenAI Python SDK (`pip install openai`):

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])
reply = client.chat.completions.create(
    model="support-triage",
    messages=[{"role": "user", "content": "I was charged twice for my order"}],
)
print(reply.choices[0].message.content)
```

The answer is one label, such as `billing`. minibrain adds the model's instructions, answers at temperature 0 unless
the request sets one, and holds the answer to the label set.

Errors, streaming, tool calling and the rest: [API overview](../api/overview.md).

## Watch it run

**Monitoring › Requests** lists every `/v1` call ([Monitoring](../build/monitoring.md)).

</div>

## Next

- Improve it: rate or correct answers in the Playground, accept them under **Feedback**, then train again
  ([Feedback](../build/feedback.md)).
- Add GPU machines: [Add machines](../install/machines.md).
- Invite your team: [Accounts and sign-in](../operate/accounts.md).
