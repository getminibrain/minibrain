---
title: Your first model
description: From an empty install to an app calling a model trained on your own data, through the OpenAI-compatible API.
sidebar:
  order: 5
---

This walkthrough builds a classifier that sorts support messages into labels such as `billing`, `bug` and `refund`.
The same steps make an extractor, a rewriter, a query writer, a chat assistant or a model that answers in JSON;
only the Output choice in step 3 changes. Home's **From data to an app** strip follows the same steps and counts what each one has made on the install.

You need:

- minibrain installed and running ([Installation](installation.md)). The commands below use `http://127.0.0.1:8000`, the
  default address.
- A CSV with a column of text and a column of labels, at least 10 rows. Under 100 rows the scores are rough.
- A machine that can train the base model you pick: an NVIDIA, AMD or Intel GPU, Apple silicon, or a CPU for the
  smallest bases.

## 1. Create the admin

On its first start, `minibrain serve` prints a one-time setup link and opens it in the browser:

```text
  minibrain has no admin account yet. Create it with this one-time setup link:

    http://127.0.0.1:8000/setup?token=…
```

1. Open the link. The page says **Welcome**.
2. Enter an email, then a password of at least 12 characters twice.
3. Click **Create admin account**. You are signed in and land on **Home**.

In Docker the link is in the container log: `docker logs minibrain | grep setup`. Lost it:
`minibrain admin setup-link` prints a new one. Every other way to create the first admin:
[First admin](../install/first-admin.md).

## 2. Add data

A model is built on a dataset: rows of text the model reads and the answer it should give. Save this as `tickets.csv`
and add more rows, or use your own file:

```csv
text,label
I was charged twice for the same order,billing
The app crashes when I open settings,bug
Please send my money back,refund
```

1. Open **Data**, click **Add** (the + button, or press N), then **Upload file**. CSV, TSV, JSON, JSON Lines and
   Parquet files work.
2. minibrain opens **New dataset** with the file as its source. Under **Pick columns**, the column list's **Use as**
   says which column is the **Input** the model reads and which is the **Answer** it should give. Columns named like
   `text` and `label` (or `input`, `question`, `intent`, `category`, `answer`) are picked for you; change them there.
3. Check the name, taken from the file, and click **Create dataset**. This saves version 1 of its rows.

Each dataset version sets aside held-out rows (15%, at most 500) that no version ever trains on. Every version of
the model is scored on them, so scores stay comparable.

Other ways in, from the same **Add** menu:

- **Demo data**: **Add demo data** on an empty **Data** page adds the demo datasets to a **Demo** folder, such as
  **Demo travel intents**, 750 travel support messages in 5 intents, enough to try every step. Pick one in **Add
  model** as it is ([Demo data](../guides/data.md#demo-data)).
- **Database**, **Object storage**, **Folder on the server** and **Lakehouse table** read rows in place, through a
  connection or an allowed folder an admin sets up under **Settings › Connections** and **Settings › Data**.

In **Add model**, **Dataset › Choose a dataset › Upload new** uploads a file and makes the dataset in one step.

No data yet? In **Add model**, click **No data yet** in the **Dataset** card; on an install with no datasets it is
picked for you.
v0 is the base with your instructions, **Not scored** until you add test examples or pick a dataset on the model's
**Data** page; either scores it at once ([Start with no data](../guides/evaluation.md#start-with-no-data)).

## 3. Add the model

1. Open **Models** and click **Add model**. The form has two panels: **Model** (the base model and the name) and
   **Task** (the dataset, the output and the instructions). The base model, the dataset, the output and the
   instructions are each a card with what is picked and a button to change it.
2. **Base model**: the open model to build on, in one block. Its top line shows the base's name with its publisher,
   parameters and licence; **Change** opens the picker, which puts the catalogue models that suit your machines
   first, with **Fits your compute** and **Trains on your compute** among its filters. Before any base is picked
   the block says so, with **Pick a base model**.
3. **Format**, in the block: keep a full-precision format, marked **Trainable**; quantized formats are **Serve only**.
   Beside it, the base's state: **On this install**, or **Downloads when you create** with the size, and the base
   then downloads in the background once you create the model
   ([Base models](../guides/models.md#browse-the-catalogue)).
4. **Licence**: at the foot of the block, only while the base still has to download. Tick **I accept the … licence
   for this install**. When the base is too large for the pool, an amber line above it offers **Where to run it**
   and **Pick a smaller one**.
5. **Name**: replace the generated name, for example `Support triage`; the dice in the field, or R, deals another, and
   the avatar left of it changes the avatar. **API name** under it shows the name apps call, `support-triage`. It
   never changes and is never reused.
6. **Dataset**: **Choose a dataset** opens the list, with **Upload new** at its top; pick the dataset from step 2.
   The card then shows its name, rows, version and held-out rows, and **Change** picks another. **No data yet**, in
   the card before a dataset is picked, starts the model without data; it is already picked when the install has no
   datasets.
7. **Output**: what the model answers with, in a card with its preset and a one-line description. It shows from the
   start, on **Free text**; once you pick a dataset it is suggested from the dataset's answers and marked
   **Suggested** (hover it for the reason), unless you already picked one. **Change** opens the seven outputs as
   cards; pick one and click **Done**. For a label column it suggests **Labels** and fills in the labels it found,
   in the card, each one a chip: type a label and press Enter or a comma to add it, paste `a, b, c` to add three,
   click a label's × to remove it. Labels makes a classifier (the Classify preset), scored by label
   accuracy. **JSON fields** makes an extractor that pulls fields out of text, held to a schema
   ([Extract](../guides/extract.md)); **Rewritten text** makes a rewriter that puts text in your house style
   ([Rewrite](../guides/rewrite.md)); **SQL query** makes a query writer that answers questions with SQL on a
   database you pick ([Text-to-SQL](../guides/text-to-sql.md)); **Answers with citations** makes an answerer that
   answers from your documents and cites them ([Answer](../guides/answer.md)); **Free text** makes a chat assistant; **Custom JSON**
   holds every answer to a schema with your own instructions. The schema (JSON fields, Custom JSON) and the database
   (SQL query) are set in the same card. With **No data yet** nothing is suggested: type the labels or the schema, or
   pick the database, the task needs.
8. **Instructions**: what v0 answers with. The card shows the task's default, such as "Classify the input into
   exactly one label from this list", which follows the output, its labels and its schema. **Edit** opens it in a
   box that grows with the text, to change rather than start from empty; its expand button opens a large editor,
   where **Done** keeps the changes and **Cancel** drops them. **Reset to default** goes back to the default. Unedited,
   nothing is stored and the task's default is used.
9. Click **Create model**. The line beside it says what it creates, such as "Creates v0, the untrained baseline,
   scored on 112 held-out rows". The model page opens.

<img class="dark:sl-hidden" src="../assets/screenshots/add-model-light.webp" alt="Add model with Qwen3 0.6B as the base, Demo travel intents as the dataset, Labels as the output with the five labels found in the data, and the name Trip support, beside the memory and storage the base needs on the local pool">
<img class="light:sl-hidden" src="../assets/screenshots/add-model-dark.webp" alt="Add model with Qwen3 0.6B as the base, Demo travel intents as the dataset, Labels as the output with the five labels found in the data, and the name Trip support, beside the memory and storage the base needs on the local pool">

## 4. Read the baseline

Creating the model makes **v0**, the untrained baseline: the base with the preset's instructions and a few examples
from the data. It is scored on the held-out rows as soon as the base is on the install.

- The model's **Evaluation** tab shows the score under **Scores** and the rows v0 gets wrong under **Where it fails**.
- **Use › Playground** in the model header lets you try it on your own text ([Playground](../guides/playground.md)).
- Set **How it's scored › Target** to the score that is good enough, for example 85%. When v0 already meets it,
  the tab says **No training needed**, and Home and the Models list offer **Deploy v0: no training needed**: skip to
  step 7. Otherwise it shows the gap a trained version has to close
  ([The target score](../guides/evaluation.md#the-target-score)).
- Add test examples you care about under **Test examples**: they join the held-out rows of every version and
  no version trains on them ([The golden set](../guides/evaluation.md#the-golden-set)).

## 5. Train version 1

1. Click **Train** in the model header. The page is titled **Train version v1 of Support triage**.
2. **Method**: **Supervised (SFT)** trains a LoRA adapter on the base.
3. **Data** picks the dataset version, the latest by default. **Pool** picks where it trains; **Automatic** is right
   on one machine.
4. **Preset**, under **Training**, starts on **Balanced**. **Fast** and **Best** trade time for quality; **Custom**
   opens every parameter. The **Summary** estimates the time and memory.
5. Click **Train v1**.

The version page follows the run, with the loss on training and held-out rows. When training ends, v1 is scored on
the same held-out rows as v0. **Training** in the sidebar lists every run. When **Train** is greyed out, its tooltip
says why: the base is still downloading, the dataset has too few rows, or the base is quantized.

## 6. Compare on Evaluations

Open **Evaluations** in the sidebar. Each model has one row, with **Label accuracy** under its name: the measure its
**Score** column uses. With nothing live yet, the row shows its latest candidate, v1: its score on the held-out rows,
the change **vs live** and whether it passes the **Deploy rule**.

1. Click the model's row to list v0 and v1 under it.
2. Click v1. The headline sums it up against the target and the baseline, such as
   `v1 92%, meets the 85% target; +28 pts vs v0`, with cost per 1M tokens and p50 and p95 latency side by side,
   above its scores per grader and, under **Mistakes**, up to 20 held-out rows it got wrong.

<img class="dark:sl-hidden" src="../assets/screenshots/version-results-light.webp" alt="Travel desk v1 opened from Evaluations: 90.2%, meets the 85% target, 30.4 points above v0, its cost per 1M tokens and p50 and p95 latency beside v0's, its quality, speed and cost, and each check of the deploy rule, met">
<img class="light:sl-hidden" src="../assets/screenshots/version-results-dark.webp" alt="Travel desk v1 opened from Evaluations: 90.2%, meets the 85% target, 30.4 points above v0, its cost per 1M tokens and p50 and p95 latency beside v0's, its quality, speed and cost, and each check of the deploy rule, met">

Classify's deploy rule passes a version that scores at least as well as the live one on label accuracy; with nothing
live yet, every scored version passes. Change the rule under the model's **Evaluation › How it's scored**. To read
the answers that differ, tick both versions on the model's **Versions** tab and click **Compare v0 and v1**.

## 7. Deploy

1. Click **Deploy** in the model header. The dialog picks the best-scoring version; check that **Version** shows v1.
2. **Pool**: **Automatic** puts it on this machine when it fits. Leave **Replicas** at 1.
3. Click **Deploy v1**.

**Deploy v1** on the Evaluations row does the same with the automatic pool. The model's status, at the right of its
tabs, says **Deploying v1 on local** while the model loads, then **Deployed v1 on local**. From now on `support-triage` is answered by v1, and each version
stays callable by number, such as `support-triage@0`. Pools, replicas and moves:
[Deployments](../guides/deployments.md).

## 8. Create an API key

An API key names the models it may call.

1. In the model header, open **Use › Connect**. Its **API** tab shows the **Base URL**, `http://127.0.0.1:8000/v1`,
   and the **Model**, `support-triage`.
2. Click **Create a key**. The key starts with `mb_` and is shown once: copy it now.
3. The **API** tab has ready snippets with the key filled in: curl, Python, JavaScript, LangChain and more. The
   **Agent (MCP)** tab has the setup for agents such as Claude Code ([MCP server](../api/mcp.md)).
4. The status line at its foot turns green when the first call arrives; **Send test request** sends one from the
   dialog.

For a key with its own name, several models or an expiry, use **Create key** on the model's **API keys** tab or on
the **API keys** page. The examples below read the key from the environment:

```sh
export MINIBRAIN_API_KEY=mb_…
```

## 9. Call the model

The endpoint is OpenAI's `/v1/chat/completions`: any OpenAI client works with the base URL, the key and the API name
as the model. With the OpenAI Python SDK (`pip install openai`):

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

With curl:

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "support-triage",
    "messages": [{"role": "user", "content": "I was charged twice for my order"}]
  }'
```

The answer, in `choices[0].message.content`, is a single label such as `billing`. The model's instructions are applied
for you, it answers at temperature 0 unless the request sets one, and its answers are held to the label set
([Structured output](../api/structured-output.md)). `"model": "support-triage@0"` calls the baseline
instead, deployed or not. `GET /v1/models` lists every name the key can call.

| Status | Means |
|---|---|
| 401 | The key is missing, unknown or expired |
| 403 | The key does not cover this model |
| 404, `support-triage is not deployed` | Deploy it (step 7), or call a version such as `support-triage@1` |

Streaming, sampling, tool calling and reasoning work as in OpenAI's API: [API overview](../api/overview.md).

## 10. Watch it run

**Monitoring › Requests** lists every `/v1` call, newest first, and the model's **Monitoring** tab charts its
requests, latency and errors per version. The audit log under **Settings › Audit log** records the model, the
training run, the deploy and the key. To send metrics and traces to your own tools: [Metrics](../observability/metrics.md).

## Next steps

- Improve it: rate or correct answers in the **Playground**, accept them under **Feedback**, then **Train** again.
  The new version takes the accepted rows, is scored on the same held-out rows and is compared with the live one
  ([Train a version](../guides/training.md)).
- Find, compare and manage your models: [Custom models](../guides/custom-models.md).
- Add GPU machines to train and serve larger models: [Add machines](../install/machines.md).
- Invite your team and set who may do what: [Accounts and sign-in](../security/accounts.md).
- How the pieces fit together: [Architecture](../reference/architecture.md).
