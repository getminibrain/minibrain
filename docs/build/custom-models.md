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

### View options

**View options**, the button at the right of the column headings, filters and sorts the list and, under **Display**,
turns on **Show versions** and picks the columns. Cost / 1M tokens and p95 are off by default.

### Versions and formats

With **Show versions** on, a custom model opens into its versions and a base into its installed
[formats](models.md#formats). Tick rows to act on several: **Compare** two versions of one model, **Delete** versions
(never v0), or **Deploy**, **Undeploy** and **Delete files** for formats.

### Quick look

Press Space on a row, click its score, or pick **Quick look** in its menu. The panel shows the model's score, traffic
and, for a Builder, the next step.

## The model page

The status line under the model's name shows, in order:

1. Problems, in red or amber, such as a failed engine or missing files. Click one for the reason and the fix.
2. Work in progress, such as "Training v4 · 40% · about 3 min left" or "Downloading Qwen3 0.6B 4%".
3. The deployment, such as "Deployed v3 on local", "Waiting for a machine in gpu-a10" or "Not deployed".

### Overview

<img class="docs-shot dark:sl-hidden" data-path="/models/card-support" src="../assets/screenshots/model-overview-light.webp" alt="Card support's Overview: deployed with v1 on local; requests, p95 latency, errors and cost over 24 hours; About with its task, live version, model card, target, base, data, replicas and GPU class; and beside them its latest activity and versions">
<img class="docs-shot light:sl-hidden" data-path="/models/card-support" src="../assets/screenshots/model-overview-dark.webp" alt="Card support's Overview: deployed with v1 on local; requests, p95 latency, errors and cost over 24 hours; About with its task, live version, model card, target, base, data, replicas and GPU class; and beside them its latest activity and versions">

**Overview** shows the model's usage, what it is built from and, under **Current setup**, what the next version uses,
with the SHA-256 of the live weights.

### Activity

The **Activity** tab lists who did what to the model, newest first, up to the latest 200 events. An Admin's **Audit
log** link opens every event ([Audit log](../operate/audit.md)). API: `GET /api/models/{name}/activity?limit=N`.

### Settings

The **Settings** tab holds the model's name, avatar, description and tags, its replicas,
[request content](monitoring.md#kept-inputs-and-answers), **Download model.yaml**
([Config as code](../install/config-as-code.md)) and the buttons to switch base, duplicate and delete.

### Labels for a chat assistant

A free-text model whose data turns out to hold labels can become a classifier. A Builder then sees "Answers look like
labels: … Restrict answers to these?" under the tabs. **Restrict answers** makes it a classifier on those labels and
scores a prompt-only version with them; **Keep free text** dismisses it. The same change is **One of these labels**
under **Evaluation › How it's scored › Answers** ([How it's scored](evaluation.md#how-its-scored)).

## Versions

The **Versions** tab lists every version, newest first: v0 · Baseline, vN · Prompt, or vN when trained.

- A failed version shows **Retry**: it trains again when training failed, otherwise it is scored again.
- Tick two scored versions for [**Compare vA and vB**](evaluation.md#compare-two-versions), or any to delete them.

A version's page shows its scores against live and v0, how it was made, `name@N` and its SHA-256. A failed or
cancelled version opens with the step that stopped, the reason, **View logs** and **Retry**.

A note is one line of up to 200 characters on why a version exists, such as "added 400 refund tickets". The pencil
beside **Note** writes it. API: `PUT /api/models/{name}/versions/{number}/note` with `{"note": "…"}`.

API: `GET /api/models/{name}/versions`, `POST …/versions/{number}/retry`, `DELETE …/versions/{number}`.

## Names and avatars

- Names are unique on the install, ignoring case, across custom and base models.
- The API name comes from the name: lowercase letters, numbers and dashes, up to 48 characters. A taken one gets the
  next free suffix, `support-triage-2`. Renaming never changes it.
- A deleted model's API name stays reserved. Calls to it get `404`, "support-triage was deleted on 2026-11-30".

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

The delete runs in the background. Its jobs and request logs stay, marked "(deleted)". If the delete fails, it says
what it waited for; **Retry delete** starts again.

API: `DELETE /api/models/{name}` answers `202`; a live model needs `undeploy=true` and one with running jobs
`cancel_jobs=true`, or it answers `409`.
