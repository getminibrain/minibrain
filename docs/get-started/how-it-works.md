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

The gateway also sends each call's log back to the coordinator
([Architecture](../reference/architecture.md#how-the-parts-talk)).

| Part | Does |
|---|---|
| Coordinator | Serves the UI and `/api`, keeps the database and the files, places jobs and engines on machines, and runs the jobs that need the internet or your credentials, such as downloads |
| Gateway | Answers `/v1`: checks each call's API key and sends it to an engine of that model |
| Worker | One per machine that trains or serves. Runs the training and scoring jobs it is given, and starts an engine for each model deployed to its pool |
| Engine | Runs one base model with its versions' adapters loaded, and answers the gateway's calls |
| Database | Models, versions, jobs, keys, settings and the audit log: SQLite on one machine, Postgres in production |
| Artifact storage | Base models, uploads, dataset versions, adapters and logs: a folder, or an S3-compatible bucket |

## One machine or many

`minibrain serve` runs the coordinator, a gateway and a worker together on one machine, with SQLite and a folder. The
gateway is the one address, `http://127.0.0.1:8000`, for the UI, `/api` and `/v1`. That is the
[Quickstart](quickstart.md), and it also serves production on one machine with several GPUs
([One machine](../reference/one-machine.md)).

With more machines, each process runs on its own: one or more coordinators on Postgres and a bucket, gateways behind a
load balancer, and `minibrain worker` on each GPU machine, which joins a named group of machines called a pool. GPU
machines only connect out, and hold none of your credentials ([Deploy in production](../install/production.md)).

## The path of a training run

**Train** creates the next version and a training job. A worker in a pool used for training runs it and sends back a
LoRA adapter, a small set of weights trained on top of the base, which stays as it was. The version is then scored on
the held-out rows and reads **Ready** with its score beside v0's. Deploying it is a separate step.

More: [Train a version](../build/training.md#what-a-run-does) and [How jobs run](../reference/jobs.md).

## The path of a request

Your app sends `POST /v1/chat/completions` with an API key to a gateway. The gateway checks the key and picks an
engine of that model, which answers with the base model and the live version's adapter. Models keep answering while
the coordinator restarts.

More: [How serving works](../reference/how-serving-works.md#the-request-path), and what happens when each part fails
on [One machine](../reference/one-machine.md#when-something-stops) or
[Distributed](../reference/distributed.md#when-a-part-fails).
