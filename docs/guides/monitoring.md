---
title: Monitoring
description: Watch a live model in the UI, from traffic, latency and errors per model and version to single requests, kept inputs and answers, the Health panel and the notifications inbox.
sidebar:
  order: 13
---

Once a model is deployed, minibrain logs every `/v1` call and builds its monitoring pages from those logs. This page
covers what to watch in the UI. To send the same figures to your own tools, see
[Your own monitoring tools](#your-own-monitoring-tools).

| Question | Where to look |
|---|---|
| Is anything wrong right now? | **Home** › **Health** |
| Did my run finish, and does anything need me? | The bell in the sidebar ([Notifications](#notifications)) |
| How far along is the install, and what does each model need next? | **Home** |
| Which jobs run, wait or failed, and why? | **Jobs** |
| How much traffic, how fast, how many errors, across models? | **Monitoring** › **Overview** |
| What happened to one call? | **Monitoring** › **Requests** |
| How does one model behave, version by version? | The model's **Monitoring** tab |
| Are live answers as good as the held-out scores said? | The model's **Monitoring** tab › **Live score** |

**Monitoring** is in the sidebar for every role. The pages update on their own; **Pause** in the header holds them
still and **Resume** starts them again.

## Overview

**Monitoring** › **Overview** shows traffic on the `/v1` API by model. Pick the models and the time range, from
**Last 15 minutes** to **All kept logs**; **Last 24 hours** is the default.

- The strip on top gives **Requests**, **Error rate**, **Latency p50**, **Latency p95**, **Tokens in** and
  **Tokens out** for the range.
- Four charts follow: **Requests per minute**, **Error rate** (the share of requests that ended in a 4xx or 5xx),
  **Latency** (p95 or p50, as measured by the gateway) and **Tokens** (in or out, per bucket). **Requests per minute**
  stacks the models; the other three draw one line per model. Each draws the five busiest models and groups the rest
  as "Other models".
- **Models** lists every model that answered in the range, with its requests, error rate, latency, tokens and last
  request. A row opens that model's requests.
- A call a model refused, such as one sent while it was not deployed, counts under that model as an error. A call to
  a deleted model's name counts under the deleted model, marked deleted.

<img class="dark:sl-hidden" src="../assets/screenshots/monitoring-light.webp" alt="Monitoring › Overview over the last 24 hours: requests, error rate, p50 and p95 latency and tokens for Travel desk and Policy answers, then the requests per minute, error rate, latency and tokens charts">
<img class="light:sl-hidden" src="../assets/screenshots/monitoring-dark.webp" alt="Monitoring › Overview over the last 24 hours: requests, error rate, p50 and p95 latency and tokens for Travel desk and Policy answers, then the requests per minute, error rate, latency and tokens charts">

## Requests

**Monitoring** › **Requests** lists the calls as they arrive, newest first: time, model and version, endpoint, API
key, status, latency and tokens. The model shows by its name and version, such as "Travel desk v1", as on
**Overview**; hover it for the API name apps call, such as `travel-desk@1`. The column picker adds **Finish** and
**Response ID**.

- Filter by **Model**, **Version**, **API key** and **Status** (**OK**, **Client error (4xx)**,
  **Server error (5xx)**), and search by response ID (the `id` an app got back, such as `chatcmpl-…`) or by trace
  ID (the `X-Trace-ID` response header).
- Sorting by another column pauses the live list ("Paused while sorted").
- Click a row for the call's details: the API name to copy, the name it was requested as, the finish reason, the safety model that
  blocked it when one did, the response ID and trace ID to copy, and the feedback sent for it.
- A model that was deleted keeps its requests, marked as deleted.

Request logs are deleted after **Log retention**, 30 by default, under **Settings** › **Security** ›
**Request logs and API keys** ([Request logs](../security/policies.md#request-logs)).

## The model's Monitoring tab

Open a model and its **Monitoring** tab for that model alone, over 24 hours, 7 days or 30 days.

| Section | Shows |
|---|---|
| **… is down: no machine is running it** | While its engines fail: the reason, what happened, the advice, the last lines the engine printed, **View engine log** and **Retry** ([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)) |
| **Traffic** | Requests, latency p95 and p99, error rate and cost per 1M tokens, each with its change against the period before, then four charts: requests, p95 latency, errors and cost. A custom model's charts are drawn by version, with a mark where a version was deployed; deploys close together share one label, such as "v1, v2 deployed" |
| **Live score** | For a custom model: live answers scored by day against the live version's held-out score ([Live scoring](#live-scoring)) |
| **Failure modes** | Low-scoring live answers in groups, while live scoring is on ([Failure modes](#failure-modes)) |
| **Recent requests** | The last 20 calls; **All requests** opens them under **Monitoring** › **Requests** |
| **Latency** | p50, p95 and p99 over time |
| **Errors** | The error rate against the model's usual rate, and each failing status with its count, when it was last seen and a link to those calls in the log |
| **By version** | For a custom model: requests, share, latency, error rate and cost per version, **Live** or **Pinned or earlier**; **No version** holds calls that reached none, such as those refused while it was not deployed |
| **Callers** | The API keys that call the model, with their requests, share and error rate |

- Cost per 1M tokens is shown as GPU time: the time spent answering, per 1M tokens, such as "2.3 GPU-minutes". It
  shows a dash until 10,000 tokens back it, so a few requests are not stretched to 1M tokens; hover the dash to
  see why.
- Calls to `name@N` reach version N whether it is deployed or not, so pinned versions show under **By version**.
- The model's **Overview** has the same four figures under **Usage**, with **Open Monitoring**.

## Kept inputs and answers

Request logs hold no content: only the time, model, version, key, status, latency, token counts, finish reason and
response ID. The request's last user message and the model's answer are kept only for models whose
**Keep request inputs and answers** switch is on. It is off by default.

- Turn it on, as a Builder, on the model's **Settings** tab under **Request content**.
- [Live scoring](#live-scoring) reads them, and needs them on.
- Read them by clicking a request: **Input, the last user message** and **Answer**. A request that got no answer, or
  that came before the switch was on, has none.
- Builders and Admins see them. A Viewer sees that they are kept, not what they hold.
- They are deleted with the request logs, after **Log retention**.
- Base models served directly follow **Request inputs and answers** under **Settings** › **Security**, and
  **Lock for every model** there makes every model follow it.
- They are stored in the database next to the request log, and minibrain does not encrypt the database.

What they are used for, and the lock in detail: [Request logs](../security/policies.md#request-logs).

## Live scoring

Held-out scores say how a version did before it went live; live scoring says how it does now. It is off by default.
On the model's **Monitoring** tab, **Live score** has a menu (Builder role) to score 1%, 5%, 10%, 25% or every live
answer, or none.

- It needs **Keep request inputs and answers**, since nothing else holds the answers: it cannot be turned on without
  it, and it stops sampling while the switch is off.
- Answers are picked by their response ID, at most 200 an hour per model, from chat calls that answered. Only calls
  after it was turned on are picked.
- The live version's graders that need no expected answer score them: the judge with the model's rubric, JSON valid
  for a JSON schema, or in the label set for labels. A free-text model needs a judge
  ([How it's scored](evaluation.md#how-its-scored)).
- Scoring runs in the background on the coordinator, and the judge as its own job on a worker, a batch of at most 50 answers at a
  time. Nothing is added to the `/v1` path. The judge's job keeps the answers only until it ends.
- The section shows the live score over the last 7 days, the live version's held-out score on the same metric, the
  gap between them and the answers waiting, then the live score by day against a line at the held-out score.
- A live score more than 10 points under held out, over at least 20 answers in 7 days, is a Health problem.

Scores are kept with their request logs and deleted with them. Turning it on or off, and the share, is audited as
`model.live_scoring`.

### Failure modes

Live answers that scored below 50% in the last 30 days are grouped by how alike their inputs and reasons are: the
judge's reason, the schema field that broke, or "not one of the labels". Each group needs two answers at least.

- A group is named by the judge when the model has one, from up to five of its answers, otherwise by its most common
  words, such as "refund · amount · order".
- **Failure modes** lists each group with its answers, the last 14 days and when it was last seen. Click a name for
  its newest answers, each with its input, answer, score and reason.
- **Send to review** puts the group's answers in the review queue as thumbs-down from **Live scoring**, skipping
  those already there; an accepted answer becomes a training row ([Feedback](feedback.md)). **Save as test example**
  turns one answer into a test example with the answer it should give; for a model that answers with labels, pick
  it from the [suggested labels](feedback.md#suggested-labels) or search them all.
- Names and answers come from kept content, so Viewers see the groups' sizes only.

## Home

**Home** opens first, for every role. It shows how far the install has come, each model with its next step, the
latest jobs and [Health](#health). Builders add a model from the strip's **Models** step or from **Models**.

### From data to an app

The strip on top counts seven steps on this install. The title line says how many have run, or "Every step has run.
Improve with feedback and new data."

| Step | Counts | Done when |
|---|---|---|
| **Data** | Datasets | There is a dataset |
| **Models** | Custom models | There is a custom model |
| **Trained** | Custom models with a trained version | A trained version is ready |
| **Evaluated** | Versions with a score, v0 included, across custom models | A version has a score |
| **Live** | Custom models serving | A custom model is deployed |
| **Connected** | API keys for custom models | A custom model has a key |
| **Requests** | `/v1` requests in the last 7 days | There are requests, and a custom model has a key |

- A done step has a tick. The first step not done has an arrow and, for Builders, its button: **Add data**,
  **Add model**, **Train**, **Open Evaluation**, **Deploy**, **Create a key** or **Open Monitoring**. The buttons open
  the most recently changed custom model.
- Each count opens its page. Viewers do not see the **Data** step or the buttons.

### Models and jobs

- **Models** lists up to eight: live models first, then the most recently changed custom models. A base model shows
  only while it is deployed. Each row has the base, the state, **Score** (the headline version, with its gain over
  v0, or **Not scored**), **Requests, 7 days** and **p50**. **All models** opens the full list.
- For Builders, **Next step** names the one thing the model needs, such as "Deploy v4", "v4 is better than live,
  deploy it", "Add training data", "Train v5 with 12 new answers", "Train v5 on new data" or "3 feedback rows to
  review", and links to it. It is empty while a job runs on the model.
- **Jobs** shows the six latest jobs, running ones first, with progress. Click one for its page
  ([Jobs](#jobs)). For Builders, **All jobs** opens the list.

## Health

**Home** › **Health** runs a check per area each time it loads and says what it found:

| Area | Checks |
|---|---|
| **Serving** | Live models and their replicas, running or starting |
| **Machines** | Machines online and the minibrain release |
| **Memory** | Memory in use on the coordinator and what holds it, and the fullest other machine |
| **Storage** | Disk in use and free on the coordinator, and the fullest other machine |
| **Training** | Runs running, and finished in the last 24 hours |
| **Audit log** | For admins: the audit chain, and the SIEM when one is set |

A problem replaces its area's line, worst first, in full, with a link to the page that fixes it; a model that is down
links to its **Monitoring** tab. **Show all** lists every
problem.

| Problem | Level | Do |
|---|---|---|
| "Support triage v3 · Out of memory", with what happened under it | Critical | Its engine failed. Follow the advice on the model's page, read **Engine log**, then **Retry** ([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)) |
| "Support triage v3 is down: no machine is running it" | Critical | Start a machine in its pool, or deploy it to another pool |
| "Support triage v3 is waiting for a free port on gpu-01" | Warning | Undeploy another model in its pool, or restart that worker with more `--engine-ports` |
| "Qwen3-8B on gpu-01 · Weights missing" | Critical | One engine failed while another replica of the model still runs; fix it as above |
| "Audit log integrity broken at #…" | Critical, admins | [When the chain breaks](../security/audit.md#when-the-chain-breaks) |
| "Audit events are not reaching the SIEM: …" | Warning, admins | [Send events to a SIEM](../security/audit.md#send-events-to-a-siem) |
| "gpu-01's disk (/data) has only 6.2 GB free" | Warning | Under the **Free disk below** setting, 20 GB by default: free space under **Infrastructure** › **Storage** |
| "gpu-01 runs other library versions than the coordinator: …" | Warning | [Version drift](../install/machine-health.md#version-drift) |
| "Training Support triage v3 failed" | Warning | Open the run, read its logs and retry; shown for 24 hours unless a later run started |
| "gpu-01 is offline" | Warning | Check its worker; after a day admins get **Remove** |
| "Pool local-2 shares studio with pool local: …" | Warning | Two workers run on one machine: [Shared machines](../install/machine-health.md#shared-machines) |
| "coordinator-01 is short of resources: CPU 98% for 7 min; the UI and API may be slow" | Warning | The coordinator's own machine: see [Resource alerts](#resource-alerts) |
| "Support triage scores 18 points lower live than v4 held out" | Warning | Open its **Failure modes** and send them to review ([Live scoring](#live-scoring)) |

Fixes for the machine problems: [Machine health](../install/machine-health.md#troubleshooting). A model's own
problems show in its status, at the right of its tabs ([The model page](custom-models.md#the-model-page)).

## Notifications

The bell at the top of the sidebar, beside the collapse button, shows a dot when something new arrived since you last
opened it (on the collapsed sidebar it sits under the logo). Opening it counts as seeing everything, so the dot goes;
what is new stays tinted while it is open. What still needs someone comes first under **Needs action**, then the rest
by day (**Today**, **Yesterday**, **This week**, **Earlier**). Each notification shows how it went, what happened, what
it is about and how long ago, and its action, such as **Deploy v7**; click it to go there.

Clear what has finished with the **✕** that shows when you hover it, or all of it at once with **Clear all**. Clearing
is yours alone. What needs action cannot be cleared: it leaves by itself once it is fixed, so a cleared warning can
never hide a problem that is still there. Anything not cleared goes after 30 days. The inbox lists everything that
needs action and the newest 50 of the rest; past that, a line under the list says "Showing the newest 51 of 73. Clear
all to see older ones." The gear opens **Settings** › **Preferences** › **Notifications**. With nothing there it says
"You're all caught up." The bell checks for news every 15 seconds.

There are two kinds of notification.

**Needs action** stays until what it is about is fixed, then leaves the inbox by itself. Each comes from the same check
as [Health](#health):

| Notification | Who gets it |
|---|---|
| "minibrain is short of resources: CPU 98% for 7 min on coordinator-01. The UI and API may be slow. Using it: training Fast Orchid v6." | Admins ([Resource alerts](#resource-alerts)) |
| "gpu-01's disk (/data) has only 6.2 GB free" | Admins |
| "gpu-01 is offline" | Admins |
| "Pool local-2 shares studio with pool local, …" | Admins |
| "Audit log integrity broken at #…" | Admins |
| "Support triage v3 is down: no machine is running it", "… is waiting for a free port on gpu-01", "The engine for … failed: …" | Everyone |
| "Support triage v4 beats live, but its deploy rule blocks it: …" | Builders and admins |
| "API key billing expires in 3 days" | Whoever made the key; from 7 days before it expires to 7 days after |
| "24 answers wait for review across 3 models" | Builders and admins |

**Outcomes** tell you how something you started ended. Only the person who started it gets them, and nothing is sent
when a run starts, waits in the queue or makes progress: the pages show that.

| Notification | When |
|---|---|
| "Fast Orchid v7: 91.2%, target 90% met, +3.1 vs live", with **Deploy v7** | Training you started is scored; the target shows when the model has a [target score](evaluation.md#the-target-score), and **Deploy v7** when it passes the deploy rule |
| "Training Fast Orchid v7 failed: CUDA out of memory" | Training you started failed, with the reason |
| "Fast Orchid v3 scored 88.0%, target 90% not met" | Scoring you started is done, such as **Re-score** on a version or v0 when you add a model |
| "Fast Orchid v7 is live", "Fast Orchid is rolled back to v5" | A version you deployed is served by an engine |
| "Fast Orchid v7 is exported and ready to download", "Qwen3 4B is downloaded and ready to use" | An export or a base model download you started is ready; a failed one says why |

Re-scoring every version after the graders change does not send one per version.

**Updates**: the first time the coordinator starts on a newer release, admins get "minibrain is updated to v0.1.3: see what's
new", once per release, which opens **What's new** ([See what's new](../install/upgrades.md#see-whats-new)).

- Read and unread are yours alone: what you read stays unread for others.
- Mute a kind under **Settings** › **Preferences** › **Notifications**, where they sit in three groups: **Building**
  (your training runs, your evaluations, the review queue), **Running** (your deploys, model problems, API keys) and
  **The install** (platform health, your exports and downloads, updates). Muted notifications are still kept, so turning a kind
  back on shows what is open.
- Notifications are kept for 30 days. Nothing about reading or muting is audited.

### Resource alerts

Only the coordinator's own machine raises a resource alert: it serves the UI and the API, so it is the one that makes minibrain
slow. Machines in training and serving pools are meant to run full and never raise one; their load shows on the job
page, under **Infrastructure** and on **Training**.

The coordinator is short of resources when, on the coordinator's machine:

| Signal | Default | Policy |
|---|---|---|
| CPU or memory stays at or above a share | 90% for 5 minutes | `coordinator_busy_percent`, `coordinator_busy_minutes` |
| The disk under the coordinator's home folder has less free space | 20 GB, at once | `coordinator_disk_free_gb`; 0 turns it off |
| The coordinator's own `GET /api` requests take longer at p95 | 1 second over the same 5 minutes | `coordinator_api_p95_ms`; 0 turns it off |

Admins change them under **Settings** › **General** › **Resource alerts**, or lock them in `minibrain.yaml` and the
environment ([Configuration](../install/configuration.md)). The alert names every cause and what runs on the coordinator. It
clears itself once the coordinator recovers; while it lasts it updates the same notification, and if it comes back within an
hour it reopens that one as unread rather than adding another. With several coordinators, each watches its own machine.

To alert from your own monitoring instead, the same readings are Prometheus gauges
([What is exported](../observability/metrics.md#what-is-exported)) with example rules
([MinibrainCoordinatorBusy](../observability/alerts.md#minibraincoordinatorbusy),
[MinibrainCoordinatorSlow](../observability/alerts.md#minibraincoordinatorslow)).

## Jobs

**Jobs** in the sidebar (Builder role) lists every job on the install, newest first: training, scoring, judging,
downloads, imports, exports and the rest. Training runs are also under **Training**
([Follow the run](training.md#follow-the-run)). Job kinds, states and retries: [How jobs run](../reference/jobs.md).

- Columns: **Job**, **Kind** (such as "Training v3", or "Scoring v3 · general ability" for its
  [general ability](evaluation.md#general-ability) score; hover it for what the job does), **Model**, **Status**, **Pool**, **Started**, **Duration**, and
  **Attempt** ("1 of 3") from the column picker. **Status** also reads **Retrying**, **Cancelling**, **Pausing** or
  **Deleting** while that happens; hover **Failed** for the error.
- Search by model or job ID, and filter by **Kind** and **Status**. The page address keeps the filters and the sort.
  Beside the filters, a count such as "3 of 120 jobs" says how many they keep. Every filtered list has one:
  **Training**, **Evaluations**, **Feedback**, **Monitoring** › **Requests**, **API keys**, **Discover** and
  **Settings** › **Audit log**.
- Click a column heading to sort. **Jobs**, **Training**, **Monitoring** › **Requests** and **Settings** ›
  **Audit log** sort on the server, across every row. Data previews and the SQL editor's results sort numbers, dates
  and yes/no values by their type, with empty cells last.

Tick jobs on **Jobs** or **Training** to act on them together (Builder role). Each button counts the jobs it applies
to, and a notice sums up the outcome, such as "Cancelled 3 jobs; 1 had already finished".

| Action | Applies to | Does |
|---|---|---|
| **Retry** | Failed or cancelled jobs whose model still exists | Queues each again as a new job |
| **Pause** | Queued and running training runs | A running run saves a checkpoint, stops and frees its GPU, and shows **Pausing** until then; a queued run is paused at once |
| **Resume** | Paused training runs | Queues each again on the machine that holds its checkpoint, where it continues from that step |
| **Cancel** | Queued and running jobs | Asks first. A running job shows **Cancelling** until its worker stops it |
| **Delete** | Jobs nothing still uses | Removes each with its events, logs and metrics. **Cancel running jobs first**, on by default, stops queued and running ones, which go once stopped. A finished job whose version still exists stays: "Used by Support triage v3. Delete the version first." |

Each job is audited on its own as `job.retry`, `job.pause`, `job.resume`, `job.cancel` or `job.delete`
([Audit log](../security/audit.md)). The API takes `{"ids": [...]}` on `POST /api/jobs/retry`, `/api/jobs/pause`,
`/api/jobs/resume`, `/api/jobs/cancel` and `/api/jobs/delete` (with `"cancel_jobs": true` for running ones) and
answers per job. Pausing a run: [Pause, cancel and retry](training.md#pause-cancel-and-retry).

### The job page

A job's page says what it does, such as "Trains Support triage → v3". Builders get **Pause**, **Resume**,
**Cancel**, **Retry** and **…** › **Delete job**, greyed out with the reason when the job cannot go. Viewers see the
page without the actions or the result.

- The summary gives **Kind**, **Status**, **Attempt**, the pool and machine, the **Device**, the **Duration** and the
  **Trace ID**, which finds the job's lines in the coordinator's and the worker's logs
  ([Follow a request](../observability/logs.md#follow-a-request)). A failure shows "Failed:" with the error.
- Then **Progress**, **Inputs** (what it ran with), **Where it can start** while queued
  ([Why a queued job waits](training.md#why-a-queued-job-waits)), **Loss** for training, **Result** for training and
  scoring, and **Logs**.
- **Logs** opens a finished job on its last line. **Level** picks **All levels**, **Info and above** (the default),
  **Warnings and errors** or **Errors only**; **Search** narrows the lines; **Show library output** adds what the
  libraries printed. **Follow** keeps a running job's newest line in view, **Jump to the first line** and **Jump to
  the last line** move through it, and **Download** saves it as `job-N.log`.

## Your own monitoring tools

The UI shows the present and the kept logs. For alerts, dashboards and longer history, send the same figures to
your own tools:

- [Metrics](../observability/metrics.md): Prometheus metrics on `/metrics`, with a Grafana dashboard.
- [Alerts](../observability/alerts.md): Prometheus alert rules for the same problems Health shows, and more.
- [OpenTelemetry](../observability/opentelemetry.md): a span per `/v1` request and the same metrics, pushed to your
  collector.
- [Logs](../observability/logs.md): JSON lines with a request ID and a trace ID carried across the coordinator, gateways and
  engines, and the response ID that ties a log line to a request in **Monitoring** › **Requests**.

None of the three carries a prompt, an answer or an API key.
