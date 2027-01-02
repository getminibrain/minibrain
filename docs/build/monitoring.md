---
title: Monitoring
description: "Watch live models in the UI: traffic, latency and errors, single requests, live scores, Health, notifications and jobs."
sidebar:
  order: 20
---

minibrain logs every `/v1` call and builds its monitoring pages from those logs. To send the same figures to your own
tools, see [Your own monitoring tools](#your-own-monitoring-tools).

:::note[At a glance]
- The table below names the page for each question.
- Open to every role. Request logs are deleted after 30 days by default.
:::

<img class="docs-shot dark:sl-hidden" data-path="/monitor" src="../assets/screenshots/monitoring-light.webp" alt="Monitoring › Overview over the last 24 hours: requests, error rate, p50 and p95 latency and tokens for Card support and Policy answers, then the requests per minute, error rate, latency and tokens charts">
<img class="docs-shot light:sl-hidden" data-path="/monitor" src="../assets/screenshots/monitoring-dark.webp" alt="Monitoring › Overview over the last 24 hours: requests, error rate, p50 and p95 latency and tokens for Card support and Policy answers, then the requests per minute, error rate, latency and tokens charts">

| Question | Where to look |
|---|---|
| Is anything wrong right now? | **Home › Health** ([Health](#health)) |
| Did my run finish, does anything need me? | The bell in the sidebar ([Notifications](#notifications)) |
| What does each model need next? | **Home** ([Home](#home)) |
| Which jobs run, wait or failed? | **Jobs** ([Jobs](#jobs)) |
| How much traffic, how fast, how many errors? | **Monitoring › Overview** ([Overview](#overview)) |
| What happened to one call? | **Monitoring › Requests** ([Requests](#requests)) |
| How does one model behave, version by version? | The model's **Monitoring** tab |
| Are live answers as good as the held-out scores said? | The model's **Monitoring › Live score** ([Live scoring](#live-scoring)) |

## Overview

**Monitoring › Overview** shows `/v1` traffic by model, for the models and time range you pick, from **Last 15
minutes** to **All kept logs** (default **Last 24 hours**).

- Error rate is the share of 4xx and 5xx. Latency is as the gateway measured it.
- A call a model refused, such as one sent while it was not deployed, counts as that model's error.

## Requests

**Monitoring › Requests** lists calls as they arrive, newest first.

- Search by response ID (the `id` an app got back, `chatcmpl-…`) or trace ID (the `X-Trace-ID` response header).
- Click a row for its details: the finish reason, the safety model that blocked it, its feedback and, when kept, its
  input and answer.

Request logs are deleted after **Settings › Request logs › Log retention**, 30 days by default
([Request logs](../operate/policies.md#request-logs)).

## The model's Monitoring tab

A model's **Monitoring** tab covers that model alone, over 24 hours, 7 days or 30 days.

<img class="docs-shot dark:sl-hidden" data-path="/models/card-support/monitoring" src="../assets/screenshots/model-monitoring-light.webp" alt="Card support's Monitoring tab over 24 hours: 360 requests, p95 94 ms, p99 98 ms, no errors and 30 GPU-minutes per 1M tokens, above their charts">
<img class="docs-shot light:sl-hidden" data-path="/models/card-support/monitoring" src="../assets/screenshots/model-monitoring-dark.webp" alt="Card support's Monitoring tab over 24 hours: 360 requests, p95 94 ms, p99 98 ms, no errors and 30 GPU-minutes per 1M tokens, above their charts">

| Section | Shows |
|---|---|
| **… is down: no machine is running it** | While its engines fail: the reason, the advice, the engine's last lines, **View engine log** and **Retry** ([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)) |
| **Live score** | Live answers scored by day against the live version's held-out score ([Live scoring](#live-scoring)) |
| **Failure modes** | Low-scoring live answers in groups ([Failure modes](#failure-modes)) |

Cost per 1M tokens is GPU time spent answering, such as "2.3 GPU-minutes". It shows a dash until 10,000 tokens back
it.

## Kept inputs and answers

Request logs hold no content: only time, model, version, key, status, latency, tokens, finish reason and response ID.
A call's last user message and the answer are kept only for models whose **Keep request inputs and answers** switch is
on. A Builder sets it under **Request content** on the model's **Settings** tab.

- A new model starts with the install's default, **Settings › Request logs › Request inputs and answers**, which is
  off.
- Click a request to read them, as **Input, the last user message** and **Answer**. Builders and Admins see them; a
  Viewer sees only that they are kept. For a model that answers from an index with documents in access groups, only
  people who read every document in that index see them, here, in feedback and in live scoring
  ([Who sees which documents](answer.md#who-sees-which-documents)).
- [Live scoring](#live-scoring) needs them.

:::caution
Kept inputs and answers are stored next to the request log, unencrypted, and deleted with it.
:::

What they are used for, and how to lock the switch for every model:
[Request logs](../operate/policies.md#request-logs).

## Live scoring

Held-out scores say how a version did before it went live; live scoring says how it does now. On the model's
**Monitoring** tab, **Live score** has a menu, for Builders, to score 1%, 5%, 10%, 25% or 100% of live answers, or
none. It is off by default.

| Part | How it works |
|---|---|
| Needs | **Keep request inputs and answers**: it cannot be turned on without it, and stops while it is off |
| Answers scored | Picked by response ID from chat calls that answered, at most 200 an hour per model, from when it was turned on |
| Graders | The live version's graders that need no expected answer: the judge with the model's rubric, JSON valid for a schema, or "in the label set" for labels. A free-text model needs a judge ([How it's scored](evaluation.md#how-its-scored)) |
| Runs | In the background. Nothing is added to the `/v1` path |
| Health problem | A live score more than 10 points under held out, over at least 20 answers in 7 days |

Scores are deleted with their request logs. Changes are audited as `model.live_scoring`.

### Failure modes

Live answers that scored below 50% in the last 30 days are grouped by how alike their inputs and reasons are.

- **Send to review** puts the group's answers in the review queue as thumbs-down ([Feedback](feedback.md)). **Save as
  test example** turns one into a test example; for a label model, pick from the
  [suggested labels](feedback.md#suggested-labels).
- Viewers see the groups' sizes only, since names and answers come from kept content.

## Home

**Home** opens first, for every role: how far the install has come, each model with its next step, the latest jobs
and [Health](#health).

<img class="docs-shot dark:sl-hidden" src="../assets/screenshots/home-light.webp" alt="Home: the seven steps from data to an app, all done, and Card support, Policy answers, Invoice fields and Banking support with their state, score, requests and next step">
<img class="docs-shot light:sl-hidden" src="../assets/screenshots/home-dark.webp" alt="Home: the seven steps from data to an app, all done, and Card support, Policy answers, Invoice fields and Banking support with their state, score, requests and next step">

## Health

**Home › Health** checks each area every time it loads: **Serving**, **Machines**, **Memory**, **Storage**,
**Training** and, for Admins, **Audit log** (the chain, and the SIEM when one is set). Each problem links to the page
that fixes it.

Machine fixes: [Machine health](../install/machine-health.md#troubleshooting). A model's own problems also show in its
status, under its name ([The model page](custom-models.md#the-model-page)).

### MB-SERVE-15

```text
Support triage v3 · Out of memory
```

**Level:** Critical.

**Fix:** Follow the advice on the model's page, read the engine log, then **Retry**
([When an engine fails](../reference/how-serving-works.md#when-an-engine-fails)).

### MB-SERVE-16

```text
Support triage v3 is down: no machine is running it
```

**Level:** Critical.

**Fix:** Start a machine in its pool, or deploy it to another.

### MB-SERVE-17

```text
Support triage v3 is waiting for a free port on gpu-01
```

**Level:** Warning.

**Fix:** Undeploy a model in its pool, or widen that worker's `--engine-ports`.

### MB-SERVE-20

```text
Qwen3-8B on gpu-01 · Weights missing
```

**Level:** Critical.

**Fix:** One engine failed while another replica runs; fix it as above.

### MB-AUDIT-01

```text
Audit log integrity broken at #…
```

**Level:** Critical, Admins.

**Fix:** [When the chain breaks](../operate/audit.md#when-the-chain-breaks).

### MB-AUDIT-02

```text
Audit events are not reaching the SIEM: …
```

**Level:** Warning, Admins.

**Fix:** [Send events to a SIEM](../operate/audit.md#send-events-to-a-siem).

### MB-MACH-07

```text
gpu-01's disk (/data) has only 6.2 GB free
```

**Level:** Warning.

**Fix:** Free space under **Infrastructure › Storage**. The threshold is **Free disk below**, 20 GB by default
([Resource alerts](#resource-alerts)).

### MB-MACH-06

```text
gpu-01 runs other library versions than the coordinator: …
```

**Level:** Warning.

**Fix:** [Version drift](../install/machine-health.md#version-drift).

### MB-TRAIN-05

```text
Training Support triage v3 failed
```

**Level:** Warning.

**Fix:** Open the run, read its logs and retry. Shown for 24 hours unless a later run started.

### MB-MACH-04

```text
gpu-01 is offline
```

**Level:** Warning.

**Fix:** Check its worker; after a day Admins get **Remove**.

### MB-MACH-11

```text
Pool local-2 shares studio with pool local: …
```

**Level:** Warning.

**Fix:** [Shared machines](../install/machine-health.md#shared-machines).

### MB-MACH-26

```text
coordinator-01 is short of resources: CPU 98% for 7 min
```

**Level:** Warning.

**Fix:** [Resource alerts](#resource-alerts).

### MB-EVAL-07

```text
Support triage scores 18 points lower live than v4 held out
```

**Level:** Warning.

**Fix:** Open its **Failure modes** and send them to review ([Live scoring](#live-scoring)).

## Notifications

The bell at the top of the sidebar lists what needs action first, then the rest by day.

- **Needs action** comes from the same checks as [Health](#health) and leaves on its own once fixed; it cannot be
  cleared, so it never hides a live problem.
- Outcomes tell the person who started something how it ended: training scored or failed, scoring done, a deploy
  live, an export or download ready. Nothing is sent when a run starts or makes progress.

| Needs action | Who gets it |
|---|---|
| Resource alerts, low disk, offline machines, shared machines, a broken audit chain | Admins |
| A model down, waiting for a port, or an engine that failed | Everyone |
| "Support triage v4 beats live, but its deploy rule blocks it: …" | Builders and Admins |
| "24 answers wait for review across 3 models" | Builders and Admins |
| "API key billing expires in 3 days" | The key's creator, from 7 days before expiry to 7 days after |

- Mute a kind under **Settings › Preferences › Notifications**, in three groups: **Building**, **Running** and **The
  install**. Muted notifications are still kept.
- Notifications are kept 30 days, except one that still needs action, which stays until it is resolved.

### Resource alerts

Only the coordinator's own machine raises a resource alert: it serves the UI and the API. Machines in training and
serving pools are meant to run full and never raise one.

| Signal | Default | Policy |
|---|---|---|
| CPU or memory at or above a share | 90% for 5 minutes | `coordinator_busy_percent`, `coordinator_busy_minutes` |
| Free disk below, on the disks the coordinator uses | 20 GB, at once; 0 turns it off | `coordinator_disk_free_gb` |
| The coordinator's own `GET /api` p95 above | 1,000 ms over the same 5 minutes; 0 turns it off | `coordinator_api_p95_ms` |

Admins set them under **Settings › Compute › Resource alerts**, or lock them in `minibrain.yaml` and the environment
([Configuration](../install/configuration.md)). The alert clears itself once the coordinator recovers. **Free disk
below** also raises a Health warning for each joined machine's disks.

To alert from your own monitoring instead, the same readings are Prometheus gauges
([What is exported](../operate/metrics.md#what-is-exported)) with example rules
([MinibrainCoordinatorBusy](../operate/alerts.md#minibraincoordinatorbusy),
[MinibrainCoordinatorSlow](../operate/alerts.md#minibraincoordinatorslow)).

## Jobs

**Jobs** lists every job on the install, newest first: training, scoring, judging, downloads, imports, exports and
the rest. It needs the Builder role. Kinds, states and retries: [How jobs run](../reference/jobs.md).

Tick jobs on **Jobs** or **Training** to retry, pause, resume, cancel or delete them together
([Pause, cancel and retry](training.md#pause-cancel-and-retry)). **Delete** removes each job with its events, logs and
metrics; **Cancel running jobs first**, on by default, stops them first. A job whose version still exists stays.

Jobs that only an Admin starts, such as downloads and imports, are retried, cancelled and deleted only by an Admin.

Each is audited per job as `job.retry`, `job.pause`, `job.resume`, `job.cancel` or `job.delete`. The API takes
`{"ids": [...]}` on `POST /api/jobs/retry`, `/pause`, `/resume`, `/cancel` and `/delete` (with `"cancel_jobs": true`)
and answers per job.

### The job page

A job's page gives its **Trace ID**, which finds the job's lines in the coordinator's and worker's logs
([Follow a request](../operate/logs.md#follow-a-request)), and its **Logs**, which **Download** saves as `job-N.log`.

## Your own monitoring tools

For alerts, dashboards and longer history, send the same figures to your own tools:

- [Metrics](../operate/metrics.md): Prometheus metrics on `/metrics`, with a Grafana dashboard.
- [Alerts](../operate/alerts.md): Prometheus rules for the problems Health shows, and more.
- [OpenTelemetry](../operate/opentelemetry.md): a span per `/v1` request and the same metrics, pushed to your
  collector.
- [Logs](../operate/logs.md): JSON lines with request, trace and response IDs across the coordinator, gateways
  and engines.

None of them carries a prompt, an answer or an API key.
