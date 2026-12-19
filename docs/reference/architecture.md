---
title: Architecture
description: The parts minibrain runs, why each is separate, how they talk, what happens when one fails, and the design choices.
sidebar:
  order: 1
---

minibrain is one package with one command. It runs as a few processes, and the processes are the same on one machine
and in a distributed install.

:::note[At a glance]
- **Three parts.** The **coordinator** holds the database and runs the UI and `/api`. **Gateways** answer `/v1`.
  **Workers**, one per GPU machine, start the engines that serve models and the jobs that train and score them.
- **Two layouts.** `minibrain serve` runs all three on [one machine](one-machine.md); a [distributed](distributed.md)
  install runs each on its own machines, from the same package.
- **Limits.** One install serves one region. High availability needs Postgres and two or more coordinators.
:::

## Layouts

<div class="docs-cards docs-cards-3 not-content">
<a class="docs-card" href="one-machine.md"><img class="docs-card-image dark:sl-hidden" src="../diagrams/layout-one-machine.svg" alt="One machine"><img class="docs-card-image light:sl-hidden" src="../diagrams/layout-one-machine-dark.svg" alt="One machine"><strong>One machine</strong><span><code>minibrain serve</code> runs everything on one machine.</span></a>
<a class="docs-card" href="distributed.md"><img class="docs-card-image dark:sl-hidden" src="../diagrams/layout-distributed.svg" alt="Several machines connected"><img class="docs-card-image light:sl-hidden" src="../diagrams/layout-distributed-dark.svg" alt="Several machines connected"><strong>Distributed</strong><span>Each part on machines of its own, as you grow.</span></a>
<a class="docs-card" href="../diagrams/topology.html"><img class="docs-card-image dark:sl-hidden" src="../diagrams/layout-interactive.svg" alt="A small diagram with a pointer on one part and its power button"><img class="docs-card-image light:sl-hidden" src="../diagrams/layout-interactive-dark.svg" alt="A small diagram with a pointer on one part and its power button"><strong>Interactive diagram</strong><span>Click a part to see what it does, or stop it to see what happens.</span></a>
</div>

## The parts

| Part | What it does | Why it is separate |
|---|---|---|
| **Coordinator** | Holds the database and files, serves the UI and `/api`, places engines and jobs, and runs the jobs that need the internet or your credentials | The one source of truth: only it touches the database |
| **Gateway** | Answers `/v1`: checks the key and sends each call to a healthy engine of that model. On one machine, also the front door | UI and `/api` load never slows model answers, and it keeps answering while the coordinator restarts |
| **Worker** | Starts engines and jobs on its machine's GPUs, one per GPU machine, and is their one link to the coordinator | It connects out, so GPU machines need no internet and hold none of your credentials |
| **Engine** | Serves one base model and every fine-tune of it as an adapter, with SGLang, vLLM, MLX, `transformers` or llama.cpp | A crash stops that model only, and stopping it hands back its GPU |
| **Job** | One training, scoring, export, download, import or data task. Exits when done | A failed run leaves everything else running |
| **Supervisor** | `minibrain serve` on one machine: runs the other three and restarts any that stops | One command starts everything |

Which command starts each part: [What minibrain serve starts](one-machine.md#what-minibrain-serve-starts) and
[What runs where](distributed.md#what-runs-where).

## Two paths

- **Model calls** go from your app to a gateway, then to an engine of that model. The coordinator is not on this path,
  so serving keeps going while it restarts.
- **Everything else**, the UI, `/api`, training and data, goes through the coordinator, which tells workers what to
  run and gateways where each model is.

## How the parts talk

Each row starts at the side that opens the connection.

| Connection | Carries |
|---|---|
| Apps → gateway | `/v1` requests, on each call |
| Gateway → engine | Inference and health checks, on each call. HTTP on one machine, HTTPS across machines ([Engine TLS](../operate/network.md#engine-tls)), on ports 8300 to 8399 |
| Engine → worker | Its state, every 10 seconds, and its requests for weights, adapters and its certificate, which the worker passes on to the coordinator. Over a Unix socket |
| Gateway → coordinator | Configuration, within about a second of a change, and request logs, every 2 seconds. Also upstream route calls, `/v1/feedback`, retrieval, and asking for an engine a call needs. On one machine, the UI and `/api` too |
| Coordinator → gateway | Playground calls, `POST /api/models/{name}/test`, and draining an engine before a model stops, when they happen |
| Worker → coordinator | The check-in, every 10 seconds: its machine, engines and jobs, which engines to run, and a job to start. A running job never delays it |
| Worker, engine → file store | Model and dataset files, when needed: from the bucket on links the coordinator signs, or through the coordinator for a folder |
| Browsers → coordinator | The UI and `/api`, on each page and action |
| Coordinator → database and files | Everything it stores, over SQL, and in a folder or an S3 bucket |

Nothing connects to a worker. Engines accept connections from gateways only, and engines and jobs never connect to the
coordinator directly. Ports and zones: [Network and ports](../operate/network.md).

## When a part fails

Serving does not wait for the coordinator. Gateways answer from their last configuration, and engines and running jobs
carry on while it restarts; the UI, `/api` and new jobs wait
([When the coordinator is down](how-serving-works.md#when-the-coordinator-is-down)). A crash stops one process, and a
failed job runs again ([How jobs run](jobs.md)).

- What restarts on one machine, and how fast: [When something stops](one-machine.md#when-something-stops).
- What keeps answering across machines, and how to keep each part running:
  [When a part fails](distributed.md#when-a-part-fails).

## Design decisions

| Decision | What it means |
|---|---|
| One source of truth | One coordinator and one database keep operations simple. Changes need the coordinator; high availability needs Postgres and two or more coordinators |
| The same processes in both layouts | One machine runs exactly what a distributed install runs, so there is one gateway and one worker to build and test |
| One agent per machine | The worker owns everything on its machine, as a node agent does in Kubernetes, Nomad or Slurm. A GPU machine connects out to the coordinator and the file store only and never holds database credentials or your keys |
| GPU classes | With **Settings › Compute › GPU sharing** off, the default, every engine and job holds whole GPUs. On, an Always on model still does, while Fixed and On demand models and training runs share a GPU ([GPU classes](../build/gpu-classes.md)) |
| Zones | With `--zone` on workers and gateways, replicas spread across zones and each gateway prefers its own ([Zones](../install/machines.md#zones)). One install serves one region |
| Files by content | Uploads, dataset versions, adapters, checkpoints, results and logs are stored once under their SHA-256 and never changed. Workers keep local copies and check each file's hash |
| Jobs in the database | Leases and retries sit in one table, with no message broker, and work on SQLite. A job that loses its lease is stopped, and each attempt writes its own output |
| Configuration up to a second stale | Gateways never read the database for a request, so while a coordinator answers them a revoked key works for up to a second. A standalone gateway no coordinator answers keeps its saved configuration for at most the **Gateway without coordinator** policy (24 hours by default), then answers 503 |
| HTTP between every part | Check-ins carry a few requests a second and inference is bound by the GPU, so plain HTTP with streaming serves both, and TLS between machines |
| One package for every process | One install and one version on every machine, at the cost of a large install |

More: [How serving works](how-serving-works.md) for the request path and engines, [How jobs run](jobs.md) for job
kinds, states and retries, and [CLI](cli.md) for every command and its options.
