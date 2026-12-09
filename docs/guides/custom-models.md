---
title: Custom models
description: Find, inspect and manage custom models in the UI, from the Models list and the model page to versions, names, copies and deletion.
sidebar:
  order: 3
---

A custom model is a base model with your data, instructions and graders, answering under one API name. Every prompt
change or training run makes a version, and one version is live at a time. To create one, see
[Your first model](../get-started/first-model.md#3-add-the-model); to make versions, [Train a version](training.md).
Viewers can read everything below; changes need the Builder role, and deleting a base model or its files needs Admin.

## The Models list

**Models** lists every model in two groups, **Your models** and **Base models**; a base model's formats share a row.

| Column | Shows |
|---|---|
| **Model** | Avatar, name and base ("On Qwen3 8B"); for a base model, its format and size, or "3 variants · 1 deployed" |
| **Data** | The dataset, the version of it the live version trained on, and "v5 available" when there is newer data |
| **Quality** | The live version's held-out score and its change against v0; hover for live, best and baseline. **Not scored** when no version has a score yet |
| **Requests, 7 days** | The count, its trend against the 7 days before, and a bar per day |
| **Cost / 1M tokens** | GPU time per 1M tokens over 7 days, such as "2.3 GPU-minutes", once 10,000 tokens back it; until then, in grey, the estimate from scoring, or a dash when there is none |
| **p95** | Latency p95 over 7 days |
| **Status** | A deployed model starts with its serving state, the live version and the pool: "Deployed · v3 on local", "Starting · v3", "Waiting for a machine · v3", or in red "Down · Out of memory", which opens the reason, the engine's log and **Retry** on the model's **Monitoring** tab. Work shows under it: "v4 training 40%", "v4 failed", "2% of requests failing". Otherwise Not deployed, Needs data or Update available |

A model's "…" menu has **View details**, **Quick look**, **Try it** and **Connect**; a Builder also gets **Edit**,
**Duplicate**, **Train**, **Switch base**, **Undeploy** and **Delete model and all versions**. **Search** matches
names, API names, bases, tags, versions and formats; `v3` finds version 3. ↑ and ↓ move, Enter opens, Space opens
Quick look or ticks a version, → and ← open and close a model's versions.

### View options

The **View options** button at the right of the header row has three panels, and **Reset to default**:

- **Filter**: **Status** (Deployed, Not deployed, Needs attention, Training, Failed), **Kind** (Custom, Base) and
  **Base model**, each with a count. Active filters show as chips above the list.
- **Sort**: **Needs attention first** (the default: deletes, health problems, failures, runs, downloads and updates),
  **Name**, **Score**, **Requests** or **Recently updated**. The **Model**, **Quality** and **Requests, 7 days**
  headers sort too; a second click goes back to the default.
- **Display**: **Show versions** and **Columns**. Cost / 1M tokens and p95 are off by default; a column the window
  has no room for is hidden and marked "Hidden: not enough room".

Columns fit their content and share the width left over. Drag a column's edge in the header row to resize it, or
double-click the edge to fit its content; Status takes what the others leave and never narrows past its minimum, so
resizing one column never squeezes another. **Reset to default** puts the widths back too.

Filters and sort are in the page address, so a link keeps them; display choices and column widths are remembered by
the browser.

### Versions and formats

With **Show versions** on, a custom model opens into its versions and a base model into its installed formats
([Formats](models.md#formats)), each with a "…" menu; models that need attention, and bases with an update, start
open. Up to five versions show (live, running and better than live first, then the newest), then
**All 12 versions →**; each has its data version, score with "+2.1 vs live" or "misses deploy rule", traffic and
state. A format shows its size, Serve-only or Trainable, its key and whether it is deployed.

Tick rows to act on them. **Compare** takes two versions of one model: score, deploy rule, latency, cost, kind and
status side by side, with **Deploy vN** for the better one. **Delete** (Builder) removes versions, never v0
([Delete a version](deployments.md#delete-a-version)). Formats offer **Deploy**, **Undeploy** (Builder) and **Delete
files** (Admin); with both kinds ticked, only **Delete** fits. When part of a batch fails, the dialog says why.

### Quick look

Click a model's score, pick **Quick look** in its menu, or press Space on its row. The panel follows the focused model:
its status; **Score over versions** with the live version marked (a base model shows its **Variants**); **Requests, 7
days**, **p95**, **Errors** and **Cost / 1M tokens**; the last three requests, each opening in **Monitoring** ›
**Requests**; for a Builder, a **Next step** such as **Deploy v4**, **Train v5** or **Add training data**, and **Deploy
vN** when a ready version beats live; then **Open model** and **Playground**. Esc closes it.

## The model page

The header is the avatar, the name and, under the name, its status line. The description is in **About** on the
Overview, and so is the API name, with a copy button (also in **Use** › **Connect**). A Builder gets **Train**,
**Deploy** and **Undeploy**; everyone gets **Use** (**Playground**, **Connect**).

Everything happening to the model shows in that one line under its name, on every tab:

- Its problems first, in red or amber: a failed engine, a delete or undeploy that failed, missing files, a score that
  drops live. Click one for the reason and what to do (**Engine log**, **Retry**, **Download again**, **Open base
  model**); two or more read "2 problems".
- Work in progress, linked to it: a version training or being scored ("Training v4 · 40% · about 3 min left",
  "Queued v4", "· 1 more"), a delete or undeploy running, or the model's base still on its way ("Downloading Qwen3
  0.6B 4%").
- Its deployment, always last: "Deployed v3 on local", "Deploying v3 on local", "Waiting for a machine in gpu-a10",
  "Waiting for a free port on gpu-7" (hover for the fix), "Down · Out of memory", "Undeploying", "Not deployed".

Entries are never cut short: when they do not fit on one line, the rest go on a second.

A custom model's tabs are **Overview**, **Versions**, [**Evaluation**](evaluation.md#the-evaluation-tab),
[**Index**](answer.md#the-index), [**Monitoring**](monitoring.md#the-models-monitoring-tab), **API keys**, **Activity**
and, for a Builder, **Settings**; a base model's are **Overview**, **Monitoring**, **API keys**, **Activity** and
**Settings**.

### Overview

- **Usage**: Requests, p95 latency, Errors and Cost / 1M tokens over 24h, 7d or 30d, and **Open Monitoring**.
- **About**: task, live version and score, the current version's **Model card**, target, base, data, API name,
  tags, dates, **Live version note** and description. The pencil beside tags opens a dialog where each tag is a chip
  (Enter or a comma adds one); the one beside the description opens a larger text box.
- **Current setup**: what the next version uses (labels, instructions, graders, deploy rule, splits, feedback, test
  examples, safety, pool), its lineage, and the SHA-256 of the live adapter and base weights.
- Beside them: **Activity** (the five latest entries) and **Versions** (the five newest, the live one always among
  them, with "+1.2" against live and **Ready to deploy**). Hovering or tabbing onto a version shows a link to its
  model card; the **Versions** tab lists them all.

<img class="dark:sl-hidden" src="../assets/screenshots/model-overview-light.webp" alt="Travel desk's Overview: deployed with v1 on local; requests, p95 latency, errors and cost over 24 hours; About with its task, live version, model card, target, base, data and replicas; and beside them its latest activity and versions">
<img class="light:sl-hidden" src="../assets/screenshots/model-overview-dark.webp" alt="Travel desk's Overview: deployed with v1 on local; requests, p95 latency, errors and cost over 24 hours; About with its task, live version, model card, target, base, data and replicas; and beside them its latest activity and versions">

### Activity

The **Activity** tab is a table of who did what, newest first, under a row per day: **When** (hover for the exact
time), **Who**, **What** (created or duplicated the model, trained, scored, deployed, undeployed, changed settings,
added keys, reviewed feedback), **Version** and **Details** (the score, the pool a deploy went to, why a run failed,
the version a deploy replaced, and the job). A deleted version reads "v3 (deleted)". Three or more of the same action
by one person on one day fold into one row, such as "Trained 4 versions · best 91.2%"; its arrow opens them.
**Show more** adds 50 rows, up to the latest 200 events; a model with more says "Showing the latest 200 of 1,240
events." An Admin also gets **Audit log**, the [audit log](../security/audit.md) for the model, which keeps every
event; anyone else asks an Admin for older ones. API: `GET /api/models/{name}/activity?limit=N`, up to 200, with
`total`; each event has `what` (the sentence without the version), `version`, `job`, `pool` and `detail`.

### Settings

The **Settings** tab has **General** (**Name**, **Avatar** › **Change**, **Description**, **Tags**; renaming keeps the
API name), **Deployment** while deployed (**Replicas** and [**Undeploy**](deployments.md#undeploy)), **Request
content** ([Kept inputs and answers](monitoring.md#kept-inputs-and-answers)), **Config as code** (**Download
model.yaml**, [Config as code](config-as-code.md)), **Base and copies**
([**Switch base**](training.md#train-on-a-new-base) and [**Duplicate**](#duplicate-a-model)) and **Danger zone**
([**Delete model**](#delete-a-model)).

### Labels for a chat assistant

A model that answers in free text can become a classifier when its data shows labels: 2 to 256 distinct answers, each
one line of up to 100 characters, with at least twice as many rows as answers, such as a model added with **No data
yet** that got its dataset later. A Builder then sees "Answers look like labels: … Restrict answers to these?" above
every tab of the model's page:

- **Restrict answers** makes it a classifier that answers with one of those labels, scored by accuracy and per label,
  and scores a prompt-only version with them. A model that has gone live asks first, as the change can break apps.
- **Keep free text** dismisses the proposal; it returns only with a new dataset version that still has labels.

You can also pick **One of these labels** under **Evaluation** › **How it's scored** › **Answers** (the pencil); the
**Labels** field starts with the labels found ([How it's scored](evaluation.md#how-its-scored)). API:
`GET /api/models/{name}` returns the proposal as `label_proposal` (the labels and the dataset version they came from);
`PUT /api/models/{name}/contract` accepts it and `PUT /api/models/{name}/label-proposal/dismissal` with the
`dataset_version_id` dismisses it.

## Versions

The **Versions** tab lists every version, newest first: **Version** (v0 · Baseline, vN · Prompt, or vN when trained),
**Status**, the main metric, **Data** and **Started**; **Note**, **Training** and **Duration** are in the column picker.
**Started**, **Duration** and **Logs** come from the job that made the version, its training run or, for a prompt-only
version, its scoring, however many jobs the model has run since.

- A ready version that meets the [deploy rule](evaluation.md#the-deploy-rule) shows **Deploy** on its row (Builder).
- A failed one shows **Retry** (Builder): it trains again when training failed, otherwise it is scored again
  ([Pause, cancel and retry](training.md#pause-cancel-and-retry)). One whose job was deleted cannot be retried.
- A failed or cancelled version's page opens with a box that names the step that stopped ("Scoring failed") and the
  reason in full, with **View logs** and **Retry**.
- The "…" menu has **Deploy vN**, **Compare with…**, **Train again**, **Logs · job #N** and **Delete vN**. Tick two
  scored versions for [**Compare vA and vB**](evaluation.md#compare-two-versions), or any for **Delete N**.
- API: `GET /api/models/{name}/versions` (each with `run`, the job that made it), `POST …/versions/{number}/retry`,
  `DELETE …/versions/{number}`.

A version's page keeps one layout in every state, a figure not yet known reading "after training" or "Scoring…":
**Summary** (scores against live and v0; note, base, data, started from, copied from, settings, deploy rule, job,
GPU-hours, `name@N` and SHA-256), **Training** with **Pause**, **Resume** and **Cancel**
([Follow the run](training.md#follow-the-run)), **Evaluation** and [**General ability**](evaluation.md#general-ability).
The version's status sits at the right of **Summary**, the one place it shows: "Queued", "Training · 40% · about
3 min left" with a bar, "Scoring", "Paused", "Failed", "Ready", or, for the live version, its deployment ("Deployed
on local", "Waiting for a free port on gpu-7").

**Evaluation** reads the held-out rows: the scores of the version against the live version, v0 and the best
reference model, each change in points, with the noise check under them; beside them, each check of the
[deploy rule](evaluation.md#the-deploy-rule) with its value, met or not (**Edit** opens the rule); recall by label or
accuracy by field; then **Rows** with **Fixed**, **Broke** and **Wrong**, counted, against the live version (or v0),
and **Where it fails** for the rest. In the header, the **vN** menu lists every version newest first,
with its score and the live one marked; then **Model card**, **Deploy vN** (greyed, with why, when it cannot be
deployed) and "…" with **Try in Playground**, **Compare with…**, **Export…** and **Delete vN**.

A note is one line of up to 200 characters on why a version exists, such as "added 400 refund tickets". A Builder
writes it with the pencil beside **Note** on the version page. It shows there, in the **Note** column and on hover on
**Versions** and **Overview** › **Versions**, as the **Live version note**, and on the model card, and each change is
audited. API: `PUT /api/models/{name}/versions/{number}/note` with `{"note": "…"}`; an empty note clears it.

## Names and avatars

- Names are unique on the install, ignoring case, across custom and base models. **Add model** starts with a
  generated name such as "Amber Albatross"; the dice in the name field, or R, deals another.
- The API name comes from the name: lowercase letters, numbers and dashes, up to 48 characters. When another model, an
  upstream route or a deleted model holds it, the next free suffix is used: `support-triage-2`, then `-3`. **Add
  model** and **Duplicate** show it first, and renaming never changes it. `GET /api/models/name?name=…` previews it;
  `POST /api/models` and `POST /api/models/{name}/duplicate` take an `api_name`, and a taken one answers 409.
- A deleted model's API name stays reserved, so no other model answers to it. A call to it or to `name@N` gets a 404,
  "support-triage was deleted on 2026-11-30", and **Add model** notes "support-triage belonged to a deleted model".
  API: `GET /api/reserved-names/{name}`.

Base models show their publisher's logo; a custom model has an avatar, initials on a random colour at first. Click
it (**Change avatar**), or **Settings** › **General** › **Avatar** › **Change**, to pick a **Style** (Initials,
Planets, Voxel Bot or Pixelbot), a **Shape** (**Shuffle** or R deals more; Initials take one or two **Custom
letters**) and a **Colour**, then **Use avatar**. API: `PUT /api/models/{name}/avatar`.

## Duplicate a model

**Duplicate** in the model's "…" menu, or **Settings** › **Base and copies** › **Duplicate** (Builder), asks for a
name ("Support triage copy"). The copy gets the same base, avatar, answers, instructions, graders, judge, safety
model, deploy rule, description, tags and dataset; its own v0, scored at once; and v1, a copy of the source's live
version (or newest ready one) with its scores and note, sharing its stored files and marked **Copied from**. Nothing
is deployed and no keys are copied. Deleting either model keeps files the other uses. API:
`POST /api/models/{name}/duplicate` with `{"name": "…"}`.

## Delete a model

**Delete model and all versions** in the list's "…" menu, or **Settings** › **Danger zone** › **Delete model**
(Builder; Admin for a base model), lists what goes: every version, data link, score and API key. A live model needs
**Undeploy … first** ticked, which names the model and API name that stop answering, and the button reads **Undeploy
and delete …**. Running jobs are listed under **Cancel this job first** (or **Cancel these N jobs first**), ticked;
their work so far is lost. Deleting a version cancels its running jobs too.

The delete runs in the background, survives a restart and shows on the row and page: "Cancelling 2 jobs", then
"Deleting" while gateways stop routing and engines unload the model after in-flight requests; then its files and
records go and its API name is reserved. If something has not stopped after 10 minutes it fails, saying what it
waited for; **Retry delete** (**Retry undeploy** for an undeploy) in the "…" menu or on the page starts again, or
**Delete again…** when new jobs or models got in the way. Its jobs and request logs stay, under
its name marked "(deleted)", in **Training**, **Jobs**, the job page and **Monitoring** › **Overview** and
**Requests**. API: `DELETE /api/models/{name}` answers 202; a live model needs `undeploy=true` and one with running
jobs `cancel_jobs=true`, or it answers 409.
