---
title: Architecture
description: The processes minibrain runs, why each is separate, how they talk, what happens when one fails, and the design choices.
sidebar:
  order: 1
---

minibrain is one package with one command. It runs as a few processes, and the processes are the same on one machine
and in a distributed install.

:::note[At a glance]
- You start three kinds of process: the coordinator, gateways and workers. Workers start engines and jobs.
- `minibrain serve` runs them all on [one machine](one-machine.md); a [distributed](distributed.md) install runs each
  on its own machines.
- One install serves one region. High availability needs Postgres and two or more coordinators.
:::

## Processes

| Process | What it does |
|---|---|
| Supervisor | `minibrain serve` itself, on one machine only. Runs the coordinator, the gateway and the worker side by side, and restarts any that stops |
| Coordinator | Holds the database and files, serves the UI and `/api`, places engines and jobs on machines and GPUs, and runs the jobs that need the internet or your credentials: downloads, imports, SQL on your databases, reference-model calls |
| Gateway | Answers `/v1`: checks the API key and sends each call to an engine of that model, skipping engines that fail or stall. On one machine it is also the front door, passing the UI and `/api` to the coordinator |
| Worker | Starts and stops engines and jobs on its machine, on the GPUs the coordinator assigns, and is their one link to the coordinator |
| Engine | Serves one base model, and every fine-tuned model on it as an adapter, with SGLang, vLLM, MLX, `transformers` or llama.cpp. Started by a worker |
| Job | One training or scoring run on GPUs, started by a worker, or one download, import or data task, started by the coordinator. Exits when done |

- Only the coordinator touches the database. Gateways answer from a copy of its configuration.
- Engines, and the jobs a worker runs, reach the coordinator only through that worker: engines over a Unix socket,
  jobs through the files the worker prepares and the output it collects.
- Which command starts each process: [What minibrain serve starts](one-machine.md#what-minibrain-serve-starts) and
  [What runs where](distributed.md#what-runs-where).

## Why separate processes

- **Gateway apart from the coordinator.** Heavy UI or API work never slows model answers, and a gateway keeps answering
  from its last configuration while the coordinator restarts.
- **A worker on each GPU machine.** The coordinator cannot start processes on another machine. The worker connects out,
  checks in every 10 seconds, and starts what should run there. GPU machines need no internet and hold none of your
  credentials.
- **An engine per base model.** A crash or out-of-memory error stops that model only, and stopping the engine hands
  back its GPU ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)).
- **A process per job.** A failed run leaves everything else running, and cancelling a job stops its process.

## How the processes talk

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
| Whole GPUs | An engine or a job holds a whole GPU, unless **Settings › Compute › GPU sharing** is on |
| Zones | With `--zone` on workers and gateways, replicas spread across zones and each gateway prefers its own ([Zones](../install/machines.md#zones)). One install serves one region |
| Files by content | Uploads, dataset versions, adapters, checkpoints, results and logs are stored once under their SHA-256 and never changed. Workers keep local copies and check each file's hash |
| Jobs in the database | Leases and retries sit in one table, with no message broker, and work on SQLite. A job that loses its lease is stopped, and each attempt writes its own output |
| Configuration up to a second stale | Gateways never read the database for a request, so while a coordinator answers them a revoked key works for up to a second. A standalone gateway no coordinator answers keeps its saved configuration for at most the **Gateway without coordinator** policy (24 hours by default), then answers 503 |
| HTTP, not gRPC | Check-ins carry a few requests a second and inference is bound by the GPU; HTTP streaming serves both |
| One package for every process | One install and one version on every machine, at the cost of a large install |

## Layouts

The same processes run in two layouts. Each page has its diagram, what starts what, the addresses to use and what
happens when a part stops.

<div class="docs-cards not-content">
<a class="docs-card" data-icon="server" href="one-machine.md"><strong>One machine</strong><span><code>minibrain serve</code> on a laptop or one GPU server: SQLite, a folder and one address.</span></a>
<a class="docs-card" data-icon="topology-star-3" href="distributed.md"><strong>Distributed</strong><span>Coordinators, gateways and GPU workers on separate machines, with Postgres, a bucket and a load balancer.</span></a>
</div>

More: [How serving works](how-serving-works.md) for the request path and engines, [How jobs run](jobs.md) for job
kinds, states and retries, and [CLI](cli.md) for every command and its options.
