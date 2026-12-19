---
title: How minibrain works
description: The parts of minibrain, one machine or many, and the path of a training run and of a request, in plain words.
sidebar:
  order: 6
---

minibrain is one package that runs as a few processes: a coordinator that holds your data and runs the UI, gateways
that answer your apps, and workers that train and serve models on GPU machines. The same processes run on a laptop and
across a cluster.

## The parts

```mermaid
flowchart TB
    browser["People, in a browser"]
    app["Your apps"]
    subgraph coordinator["Coordinator"]
        ui["UI and /api"]
        jobs["Jobs, placement and configuration"]
    end
    gw["Gateway: answers /v1"]
    subgraph worker["Worker, on each machine that trains or serves"]
        train["Training and scoring jobs"]
        engine["Engines: a base model and its adapters"]
    end
    db[("Database")]
    files[("Artifact storage")]
    browser --> ui
    app -- "/v1 and an API key" --> gw
    jobs -- "jobs, at each check-in" --> train
    jobs -- "configuration" --> gw
    gw --> engine
    jobs --> db
    jobs --> files
    train -. "reads datasets and base weights" .-> files
    engine -. "reads base weights" .-> files
```

Arrows show what goes where. The gateway also sends each call's log back to the coordinator, and
[Architecture](../reference/architecture.md#how-the-parts-talk) shows which side opens each connection.

| Part | Does |
|---|---|
| Coordinator | Serves the UI and `/api`, keeps the database and the files, places jobs and engines on machines, and runs the jobs that need the internet or your credentials, such as downloads |
| Gateway | Answers `/v1`: checks each call's API key and sends it to an engine of that model |
| Worker | One per machine that trains or serves. Checks in every 10 seconds, runs the training and scoring jobs it is given, and starts an engine for each model deployed to its pool |
| Engine | Runs one base model with its versions' adapters loaded, and answers the gateway's calls |
| Database | Models, versions, jobs, keys, settings and the audit log: SQLite on one machine, Postgres in production |
| Artifact storage | Base models, and uploads, dataset versions, adapters and logs, each stored once under its SHA-256: a folder, or an S3-compatible bucket |

## One machine or many

`minibrain serve` runs the coordinator, a gateway and a worker together on one machine, with SQLite and a folder. The
gateway is the one address, `http://127.0.0.1:8000`, for the UI, `/api` and `/v1`. That is the
[Quickstart](quickstart.md), and it also serves production on one machine with several GPUs
([One machine](../reference/one-machine.md)).

With more machines, each process runs on its own: one or more coordinators on Postgres and a bucket, gateways behind a
load balancer, and `minibrain worker` on each GPU machine, which joins a named group of machines called a pool. GPU
machines only connect out, and hold none of your credentials ([Deploy in production](../install/production.md)).

## The path of a training run

1. **Train** on a model, or the API, creates the next version and a training job, kept in the database.
2. At its next check-in, a worker in a pool used for training takes the job. It fetches the dataset version and the
   base model from artifact storage, plans the run to fit its GPU memory, and trains in a process of its own.
3. The worker sends the result to the coordinator, which stores it: a LoRA adapter, a small set of weights trained on
   top of the base, which stays as it was.
4. A scoring job answers the held-out rows, which no version trains on, and the coordinator grades the answers. The
   version reads **Ready** with its score beside v0's.
5. Deploying it is a separate step: the coordinator picks a pool, and a worker there starts an engine at its next
   check-in.

More: [Train a version](../build/training.md#what-a-run-does) and [How jobs run](../reference/jobs.md).

## The path of a request

1. Your app sends `POST /v1/chat/completions` with an API key to a gateway.
2. The gateway checks the key against its copy of the configuration, in memory, and picks an engine of that model. It
   never reads the database for a call.
3. The engine answers with the base model and the live version's adapter, loading the adapter the first time.
4. The gateway sends the answer back and passes the call's log to the coordinator, in batches about every 2 seconds.

A gateway keeps its last configuration on disk, so models keep answering while the coordinator restarts.

An On demand model that was unloaded to make room loads again on the next call: the gateway holds the call until an
engine is ready, up to 5 minutes by default ([GPU classes](../build/gpu-classes.md#when-an-on-demand-model-loads)).

More: [How serving works](../reference/how-serving-works.md#the-request-path), and what happens when each part fails
on [One machine](../reference/one-machine.md#when-something-stops) or
[Distributed](../reference/distributed.md#when-a-part-fails).
