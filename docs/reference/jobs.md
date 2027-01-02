---
title: How jobs run
description: The kinds of job minibrain runs, their states, how workers run them, and when a failed attempt runs again.
sidebar:
  order: 5
---

Every long task is a job: training, scoring, downloads, imports, exports and the rest. A worker or the coordinator runs
it. The API answers with the job's ID at once, and **Jobs** lists every job
([Jobs](../build/monitoring.md#jobs)).

<img class="docs-shot dark:sl-hidden" data-path="/jobs" src="../assets/screenshots/jobs-light.webp" alt="Jobs: training, scoring and download jobs for Card support and Banking support with their status, pool and time">
<img class="docs-shot light:sl-hidden" data-path="/jobs" src="../assets/screenshots/jobs-dark.webp" alt="Jobs: training, scoring and download jobs for Card support and Banking support with their status, pool and time">

## Kinds

| Kind | Shown as | Does | Attempts | An attempt stops after |
|---|---|---|---|---|
| `train` | Train | Trains a new version of a model | 3 | 24 hours |
| `eval` | Score | Answers a version's held-out rows and times them; the coordinator grades the answers | 3 | 4 hours |
| `judge` | Judge | Has the judge model grade answers and keeps each score | 3 | 4 hours |
| `general` | General ability | Scores a version on 600 general questions (instructions, maths, knowledge) to catch skills lost in training; runs after other jobs and makes way for them | 3 | 4 hours |
| `sql` | Run SQL | Runs a text-to-SQL model's queries read-only, for the execution grader | 2 | 4 hours |
| `reference` | Reference score | Has a reference model answer the held-out rows | 2 | 6 hours |
| `label` | Label | Labels rows that have no answer with a reference model | 2 | 12 hours |
| `download` | Download | Fetches a base model's pinned files from Hugging Face or a mirror and checks their hashes | 3 | 12 hours |
| `import` | Import | Copies a base model in from a folder, S3 or Hugging Face | 2 | 6 hours |
| `verify` | Verify | Hashes a base model's files again to find damaged ones | 2 | 6 hours |
| `repair` | Download or import again | Fetches a base model's damaged or missing files again, from where they came | 3 | 12 hours |
| `export` | Export | Merges a version into full weights for download | 2 | 6 hours |
| `catalog_sync` | Catalogue sync | Reads the model catalogue from getminibrain.com, or `MINIBRAIN_CATALOG_URL`. An unreachable address ends the job quietly with the bundled catalogue in use | 2 | 10 minutes |
| `index_sync` | Index sync | Syncs a model's retrieval index with its sources | 2 | 6 hours |
| `names_model` | Names model | Downloads the spaCy model Presidio finds names and places with, for personal data checks ([Personal data](../build/data.md#personal-data)) | 3 | 2 hours |

- Workers run `train`, `eval`, `judge`, `general` and `export`. The coordinator runs every other kind itself, so
  downloads, imports, checks, repairs, syncs, SQL, reference scoring and labelling need no GPU machine.
- `train`, `eval`, `judge`, `general` and `export` need GPU memory on NVIDIA machines: they wait for it, or unload On
  demand models, and never take it from Always on or Fixed ones ([GPU classes](../build/gpu-classes.md#rules)).
- `train`, `eval`, `judge` and `general` run only in pools used for training; `export` runs in any pool
  ([Pool use](../build/deployments.md#pool-use)).

## States

A job is queued, running, succeeded, failed or cancelled. A training run can also be paused.

### Resuming and waiting

- Training resumes from its last checkpoint on the machine that saved it
  ([Pause, cancel and retry](../build/training.md#pause-cancel-and-retry)).
- A queued job's page says, for each pool that could run it, why it waits there
  ([Why a queued job waits](../build/training.md#why-a-queued-job-waits)). `GET /api/jobs/{job_id}` returns the same
  in `wait`.

## When an attempt fails

| Cause | Runs again |
|---|---|
| The worker or coordinator stopped cleanly, as on a restart | Yes, at once, and the attempt does not count |
| The worker crashed or stopped responding | Yes |
| Out of memory, an engine that died, the network, a full disk | Yes |
| Bad input or settings, a schema that does not match, a policy refusal | No |
| The same error twice in a row | No |
| The attempt ran past its kind's limit | No |
| Cancelled | Never |

- A failed job stays failed. Read its error and log, then **Retry**, which queues a new job linked to it, or
  **Delete** it ([Jobs](../build/monitoring.md#jobs)).
