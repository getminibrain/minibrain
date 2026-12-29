---
title: Custom models
description: "Find and manage custom models: the Models list, the model page, versions, names, copies and deletion."
sidebar:
  order: 10
---

A custom model is a base model with your data, instructions and graders, the checks that score its answers. It
answers under one API name. Each prompt change or training run makes a version, and one version is live at a time.
To create one: [Your first model](../get-started/first-model.md#add-the-model). To make versions:
[Train a version](training.md).

:::note[At a glance]
- Viewers read everything on this page. Changes need the Builder role; deleting a base model needs the Admin role.
- Renaming never changes a model's API name, and a deleted model's API name stays reserved.
:::

## The Models list

**Models** lists **Your models**, then **Base models**, one row each; a base's formats share its row.

<img class="docs-shot dark:sl-hidden" data-path="/models" src="../assets/screenshots/models-list-light.webp" alt="Models: Card support, Policy answers, Invoice fields and Banking support with their state, data, quality and requests over 7 days, above the base models Granite Embedding 30M English and Qwen3 0.6B">
<img class="docs-shot light:sl-hidden" data-path="/models" src="../assets/screenshots/models-list-dark.webp" alt="Models: Card support, Policy answers, Invoice fields and Banking support with their state, data, quality and requests over 7 days, above the base models Granite Embedding 30M English and Qwen3 0.6B">

| Column | Shows |
|---|---|
| **Model** | Avatar, name and base, such as "On Qwen3 8B"; for a base, its formats and how many are deployed |
| **Data** | The dataset, the version the live version trained on, and "v5 available" when there is newer data |
| **Quality** | The live version's held-out score and its change against v0. **Not scored** when nothing has a score |
| **Requests, 7 days** | The count, its trend against the 7 days before, and a bar per day |
| **Cost / 1M tokens** | GPU time per 1M tokens over 7 days, once 10,000 tokens back it; before that, in grey, the estimate from scoring |
| **p95** | Latency p95 over 7 days |
| **Status** | Serving state, live version and pool, such as "Deployed · v3 on local" or "Down · Out of memory", then work under way, such as "v4 training 40%" |

A row's "…" menu has **View details**, **Quick look**, **Try it** and **Connect**; for a Builder also **Edit**,
**Duplicate**, **Train**, **Switch base**, **Undeploy** and **Delete model and all versions**. Search matches names,
API names, bases, tags and versions: `v3` finds version 3.

### View options

**View options**, the button at the right of the column headings, has three groups:

| Group | Options |
|---|---|
| **Filter** | **Status**, **Kind**, **Base model** |
| **Sort** | **Needs attention first** (the default), **Name**, **Score**, **Requests**, **Recently updated** |
| **Display** | **Show versions**, **Columns**. Cost / 1M tokens and p95 are off by default |

Filters and sort are kept in the page address. Display choices and column widths are kept by the browser. **Reset to
default** clears all three.

### Versions and formats

With **Show versions** on, a custom model opens into up to five versions (live, running and better than live first)
and **All N versions →**; a base opens into its installed [formats](models.md#formats). Each row has its own "…"
menu.

Tick rows to act on several: **Compare** two versions of one model, **Delete** versions (never v0), or **Deploy**,
**Undeploy** and **Delete files** for formats.

### Quick look

Press Space on a row, click its score, or pick **Quick look** in its menu. The panel shows the score over versions,
7-day requests, p95, errors and cost, the last three requests and, for a Builder, the next step, such as **Train v5**
or **Deploy v4**. Esc closes it.

## The model page

The header holds the avatar, the name and one status line; a Builder also gets **Train**, **Deploy** and
**Undeploy**, and everyone gets **Use** (**Playground**, **Connect**). The status line shows, in order:

1. Problems, in red or amber, such as a failed engine or missing files. Click one for the reason and the fix.
2. Work in progress, such as "Training v4 · 40% · about 3 min left" or "Downloading Qwen3 0.6B 4%".
3. The deployment, such as "Deployed v3 on local", "Waiting for a machine in gpu-a10" or "Not deployed".

A custom model's tabs are **Overview**, **Versions**, [**Evaluation**](evaluation.md#the-evaluation-tab),
[**Index**](answer.md#the-index), [**Monitoring**](monitoring.md#the-models-monitoring-tab), **API keys**,
**Activity** and, for a Builder, **Settings**.

### Overview

<img class="docs-shot dark:sl-hidden" data-path="/models/card-support" src="../assets/screenshots/model-overview-light.webp" alt="Card support's Overview: deployed with v1 on local; requests, p95 latency, errors and cost over 24 hours; About with its task, live version, model card, target, base, data, replicas and GPU class; and beside them its latest activity and versions">
<img class="docs-shot light:sl-hidden" data-path="/models/card-support" src="../assets/screenshots/model-overview-dark.webp" alt="Card support's Overview: deployed with v1 on local; requests, p95 latency, errors and cost over 24 hours; About with its task, live version, model card, target, base, data, replicas and GPU class; and beside them its latest activity and versions">

| Section | Shows |
|---|---|
| **Usage** | Requests, p95 latency, errors and cost per 1M tokens over 24h, 7d or 30d |
| **About** | Task, live version and score, model card, target, base, data, replicas and [GPU class](gpu-classes.md) while deployed, API name, tags and description. The pencils edit tags and description |
| **Current setup** | What the next version uses: labels, instructions, graders, deploy rule, splits, feedback, test examples, safety and pool, with the SHA-256 of the live weights |
| **Activity**, **Versions** | The five latest events and the five newest versions, the live one always among them |

### Activity

The **Activity** tab lists who did what to the model, newest first: created, trained, scored, deployed, changed
settings, added keys, reviewed feedback. Three or more of the same action by one person on one day fold into one row,
such as "Trained 4 versions · best 91.2%". **Show more** adds 50 rows, up to the latest 200. An Admin's **Audit log**
link opens every event ([Audit log](../operate/audit.md)). API: `GET /api/models/{name}/activity?limit=N`.

### Settings

| Section | Holds |
|---|---|
| **General** | **Name**, **Avatar**, **Description**, **Tags**. Renaming keeps the API name |
| **Deployment** | **Replicas** and [**Undeploy**](deployments.md#undeploy), while deployed |
| **Request content** | Whether requests keep their inputs and answers ([Kept inputs and answers](monitoring.md#kept-inputs-and-answers)) |
| **Config as code** | **Download model.yaml** ([Config as code](../install/config-as-code.md)) |
| **Base and copies** | [**Switch base**](training.md#train-on-a-new-base) and [**Duplicate**](#duplicate-a-model) |
| **Danger zone** | [**Delete model**](#delete-a-model) |

### Labels for a chat assistant

A free-text model whose data turns out to hold labels can become a classifier. Labels here means 2 to 256 distinct
answers, each one line of up to 100 characters, with at least twice as many rows as answers. A Builder then sees
"Answers look like labels: … Restrict answers to these?" under the tabs:

- **Restrict answers** makes it a classifier on those labels and scores a prompt-only version with them. A model that
  has been live asks first, since apps may rely on free text.
- **Keep free text** dismisses it until a new dataset version still has labels.

The same change is **One of these labels** under **Evaluation › How it's scored › Answers**
([How it's scored](evaluation.md#how-its-scored)).

## Versions

The **Versions** tab lists every version, newest first: **Version** (v0 · Baseline, vN · Prompt, or vN when trained),
**Status**, the main score, **Data** and **Started**.

- A ready version that passes the [deploy rule](evaluation.md#the-deploy-rule) shows **Deploy**.
- A failed one shows **Retry**: it trains again when training failed, otherwise it is scored again.
- The "…" menu has **Deploy vN**, **Compare with…**, **Train again**, **Logs · job #N** and **Delete vN**.
- Tick two scored versions for [**Compare vA and vB**](evaluation.md#compare-two-versions), or any to delete them.

A version's page has the model page's header and tabs, with **Versions** selected. The title reads "Card support · v2",
and the status line under it shows the version's own status (Queued, Training, Scoring, Paused, Failed, Ready, or its
deployment for the live one), then how it was made and when. Below come **Summary** (scores against live and v0,
base, data, settings, job, GPU-hours, `name@N` and SHA-256), **Training** ([Follow the run](training.md#follow-the-run)),
**Evaluation** and [**General ability**](evaluation.md#general-ability). A failed or cancelled version opens with the
step that stopped, the reason, **View logs** and **Retry**.

The header's **vN** menu switches versions. Beside it: **Model card**, **Train from vN** (a Builder, trained versions),
**Deploy vN**, and "…" with **Try in Playground**, **Compare with…**, **Export…** and **Delete vN**.

A note is one line of up to 200 characters on why a version exists, such as "added 400 refund tickets". The pencil
beside **Note** writes it; it shows in the **Note** column, as the **Live version note** and on the model card. API:
`PUT /api/models/{name}/versions/{number}/note` with `{"note": "…"}`.

API: `GET /api/models/{name}/versions`, `POST …/versions/{number}/retry`, `DELETE …/versions/{number}`.

## Names and avatars

- Names are unique on the install, ignoring case, across custom and base models. **Add model** starts with a
  generated name such as "Amber Albatross"; the dice in the field, or R, deals another.
- The API name comes from the name: lowercase letters, numbers and dashes, up to 48 characters. A taken one gets the
  next free suffix, `support-triage-2`. Renaming never changes it.
- A deleted model's API name stays reserved. Calls to it get `404`, "support-triage was deleted on 2026-11-30".
- Click a model's avatar, or **General › Avatar › Change** on its **Settings** tab, to pick a style, a shape and a
  colour.

API: `GET /api/models/name?name=…` previews an API name; `POST /api/models` takes an `api_name`, and a taken one
answers `409`.

## Duplicate a model

**Duplicate**, in the row's "…" menu or under **Base and copies** on the model's **Settings** tab, asks for a name.
The copy gets:

- the same base, avatar, answers, instructions, graders, judge, deploy rule, tags and dataset;
- its own v0, scored at once;
- v1, a copy of the source's live version (or its newest ready one) with its scores, marked **Copied from**.

Nothing is deployed and no keys are copied. API: `POST /api/models/{name}/duplicate` with `{"name": "…"}`.

## Delete a model

1. Pick **Delete model and all versions** in the row's "…" menu, or **Danger zone › Delete model** on the model's
   **Settings** tab.
2. The dialog lists every version, data link, score and API key that goes. A live model needs **Undeploy … first**
   ticked; running jobs are listed to cancel, and their work is lost.
3. Click **Delete 1 model**, or **Undeploy and delete 1 model** for a live one.

The delete runs in the background and survives a restart: jobs are cancelled, gateways stop routing, engines unload
the model, then its files and records go. Its jobs and request logs stay, marked "(deleted)". If something has not
stopped after 10 minutes the delete fails, saying what it waited for; **Retry delete** starts again.

API: `DELETE /api/models/{name}` answers `202`; a live model needs `undeploy=true` and one with running jobs
`cancel_jobs=true`, or it answers `409`.
