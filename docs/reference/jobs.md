---
title: How jobs run
description: The kinds of job minibrain runs, the states a job goes through, how workers run it, and when a failed attempt runs again.
sidebar:
  order: 3
---

Every long task in minibrain is a job: training, scoring, downloads, imports, exports and the rest. The coordinator keeps each
job in its database and workers run them. A job is stored before it runs, so the API answers with its ID at once, and
**Jobs** in the sidebar lists every one ([Jobs](../guides/monitoring.md#jobs)).

## Kinds

| Kind | Shown as | Does | Attempts | An attempt stops after |
|---|---|---|---|---|
| `train` | Train | Trains a new version of a model | 3 | 24 hours |
| `eval` | Score | Answers a version's held-out rows and times them; the coordinator grades the answers | 3 | 4 hours |
| `judge` | Judge | Scores answers with the judge model and keeps each score | 3 | 4 hours |
| `general` | Scoring · general ability | Scores a version on 600 general questions (instructions, maths, knowledge) to catch skills lost in training; runs after other jobs and makes way for them | 3 | 4 hours |
| `sql` | Run SQL | Runs a text-to-SQL model's answers read-only, for the execution grader | 2 | 4 hours |
| `reference` | Reference score | Has a reference model answer the held-out rows | 2 | 6 hours |
| `label` | Label | Labels rows that have no answer with a reference model | 2 | 12 hours |
| `download` | Download | Fetches a base model's pinned files from Hugging Face or a mirror | 3 | 12 hours |
| `import` | Import | Copies a base model in from a folder, S3 or Hugging Face | 2 | 6 hours |
| `verify` | Verify | Hashes a base model's files again | 2 | 6 hours |
| `repair` | Download again, or Import again for a base imported from a folder or bucket | Fetches damaged or missing files of a base model again, from where they came from | 3 | 12 hours |
| `export` | Export | Merges a version into full weights for download | 2 | 6 hours |
| `catalog_sync` | Catalogue sync | Reads the model catalogue from getminibrain.com, or the address in `MINIBRAIN_CATALOG_URL`; an address it cannot reach ends the job calmly with the bundled catalogue in use | 2 | 10 minutes |
| `index_sync` | Index sync | Syncs a model's retrieval index from its sources | 2 | 6 hours |

Training, scoring, judging, general ability and export jobs take a GPU on NVIDIA machines
([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)). Training and scoring run only
in pools used for training; downloads, imports, checks and exports run in any pool
([Pool use](../guides/deployments.md#pool-use)).

## States

```mermaid
stateDiagram-v2
    [*] --> queued: submit
    queued --> running: a worker claims it
    queued --> cancelled: cancel
    running --> succeeded: complete
    running --> queued: lease expired or a failure worth retrying, attempts left
    running --> failed: not worth retrying, or attempts used up
    running --> cancelled: cancel
    queued --> paused: pause (training)
    running --> paused: pause (training), checkpoint saved
    running --> queued: makes way (general ability)
    paused --> queued: resume, on the machine with the checkpoint
    paused --> cancelled: cancel
    succeeded --> [*]
    failed --> [*]
    cancelled --> [*]
```

- A free worker asks for work in its check-in and waits up to 10 seconds for a job it can run. It gets the job with a
  lease of 60 seconds and renews it every 15 seconds; each renewal carries the job's progress and brings back a cancel
  or a pause. While the job runs, including while it fetches the base weights and data, the worker keeps checking in.
- A lease that runs out, because the worker stopped or lost the coordinator, puts the job back in the queue while it has
  attempts left. A worker that reports after its lease ran out is turned away, so two workers never finish the same
  job.
- Results count only when the coordinator records them, all at once. Training continues from its last checkpoint on the machine
  that saved it. A retry of a run with a checkpoint waits up to 5 minutes for that machine, when it is online in a
  pool still used for training, then runs on any machine from step 1. Pausing and resuming a run:
  [Pause, cancel and retry](../guides/training.md#pause-cancel-and-retry).
- General ability runs are background work: they queue behind every other job, and one that is running makes way for a
  job left waiting behind it for 30 seconds on the same machine, and for a deployed model whose engine waits for a GPU
  there. It stops, goes back in the queue and carries on from the rows it already answered once the jobs ahead of it
  finish, on that machine; on another machine it starts over. Its page says which job or engine it made way for.
- A queued job's page says, for each pool that could run it, why it waits there
  ([Why a queued job waits](../guides/training.md#why-a-queued-job-waits)). `GET /api/jobs/{job_id}` returns the
  same reasons in its `wait` field.

## When an attempt fails

| Cause | Runs again |
|---|---|
| The worker crashed, restarted or stopped responding | Yes |
| Out of memory, an engine that died, the network, a full disk | Yes |
| Bad input or settings, a schema that does not match, a policy refusal | No |
| The same error twice in a row | No |
| The attempt ran past its kind's limit | No |
| Cancelled | Never |

- An attempt that runs again waits first: 15 to 30 seconds before the second attempt, doubling each time, at most 10
  minutes. The job page says "Retrying in 40 s".
- Each attempt is kept with its worker, times, error and log. **Attempt** on the job page reads "1 of 3".
- A failed job stays failed. Read its error and log, then **Retry**, which queues a new job linked to it, or
  **Delete** it ([Jobs](../guides/monitoring.md#jobs)).
