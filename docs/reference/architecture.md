---
title: Architecture
description: The processes minibrain runs, the two ways to lay them out, and the design decisions behind them.
sidebar:
  order: 1
---

minibrain is one package with one command. You start three kinds of process, the coordinator, gateways and workers;
the worker starts engines and jobs for you. On one machine `minibrain serve` runs them all; distributed, each runs on
its own machines. The processes are the same in both; only where they run changes.

## Processes

| Process | Does | One machine | Distributed | Scales by |
|---|---|---|---|---|
| Coordinator | Holds the database and files, serves the UI and `/api`, decides which machines and GPUs run each engine and job, and runs the jobs that need the internet or your credentials: downloads, imports, SQL on your databases and calls to reference models | Started by `minibrain serve` | `minibrain coordinator`, on a machine that needs no GPU | Two or more on Postgres, for failover |
| Gateway | Answers `/v1`: checks the API key and sends each call to an engine of that model, skipping engines that fail or answer slowly. On one machine it is also the front door, passing the UI and `/api` to the coordinator | Started by `minibrain serve` | `minibrain gateway` | Copies behind a load balancer |
| Worker | Starts and stops the engines and jobs on its machine, on the GPUs the coordinator assigns, and is their one link to the coordinator: it reports their state and passes on their requests for files and certificates | Started by `minibrain serve` | `minibrain worker --pool …`, one per GPU machine | More machines per pool |
| Engine | Serves one base model, and every fine-tuned model built on it as an adapter, with SGLang, vLLM, MLX, transformers or llama.cpp | Started by the worker | The same | More copies, on the same machine or others |
| Job | One training or scoring run on GPUs, or one download, import or data task on the coordinator; it exits when it ends | Started by the worker or the coordinator | The same | One per run, many at once |

On one machine `minibrain serve` is a small supervisor: it runs the coordinator, the gateway and the worker side by
side and restarts any that stops, so models keep answering while the coordinator restarts.

Only the coordinator reads and writes the database. Gateways answer from a copy of its configuration, so they keep
answering while it restarts. Engines and jobs reach the coordinator only through their worker: engines over a Unix
socket the worker opens, jobs through the files the worker prepares and the output it collects.

## Why separate processes

- **Gateway apart from the coordinator.** Heavy UI or API work never slows model answers, and a gateway keeps answering
  `/v1` from its last configuration while the coordinator restarts.
- **A worker on each GPU machine.** The coordinator cannot start processes on another machine. The worker connects out,
  checks in every few seconds, and starts what should run there. GPU machines need no internet and hold none of your
  credentials.
- **An engine per base model.** A crash or an out-of-memory error stops that model only, and stopping the engine hands
  back its GPU ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)).
- **A process per job.** A failed run leaves the worker, the coordinator and the engines running, and cancelling a job
  stops its process.

## Deployment shapes

In each picture a box with a server icon is a machine, drawn as the process you start on it; a box inside a box is its
child process; a stack of boxes means one or more. Coloured boxes are minibrain, grey ones are yours: your apps,
browsers and load balancer. An arrow points from the side that opens the connection, which is the direction a firewall
sees.

### One machine

`minibrain serve` starts the supervisor, which runs the coordinator, the gateway and the worker. The gateway is the
front door: apps and browsers use one address, and the gateway passes the UI and `/api` to the coordinator. For a
laptop, and for production on one machine with several GPUs.

<img class="dark:sl-hidden" src="../diagrams/one-machine.svg" alt="One machine: apps and browsers reach the gateway, which sends inference requests to the worker's engines and passes the UI to the coordinator; the coordinator runs its own download job and keeps SQLite and a folder of files; the worker checks in with the coordinator and runs two engines and a training job on the machine's GPUs">
<img class="light:sl-hidden" src="../diagrams/one-machine-dark.svg" alt="One machine: apps and browsers reach the gateway, which sends inference requests to the worker's engines and passes the UI to the coordinator; the coordinator runs its own download job and keeps SQLite and a folder of files; the worker checks in with the coordinator and runs two engines and a training job on the machine's GPUs">

### Distributed

The same processes on separate machines: gateways and one or more coordinators behind a load balancer, Postgres and an
S3 bucket for the state, and one worker on each GPU machine. GPU machines join a pool used for serving, for training,
or for both ([Add machines](../install/machines.md)).

<img class="dark:sl-hidden" src="../diagrams/distributed.svg" alt="Distributed: a load balancer sends /v1 to gateway machines and the UI to coordinator machines with Postgres and an S3 bucket; worker machines in a serving pool and a serving-and-training pool check in with the coordinator, fetch files from the bucket, and run engines that the gateways send inference requests to">
<img class="light:sl-hidden" src="../diagrams/distributed-dark.svg" alt="Distributed: a load balancer sends /v1 to gateway machines and the UI to coordinator machines with Postgres and an S3 bucket; worker machines in a serving pool and a serving-and-training pool check in with the coordinator, fetch files from the bucket, and run engines that the gateways send inference requests to">

| | One machine | Distributed |
|---|---|---|
| You run | `minibrain serve` | `minibrain coordinator`, `minibrain gateway` and `minibrain worker --pool …`, each on its own machines |
| Database | SQLite | Postgres, highly available |
| Files | A folder | An S3-compatible bucket |
| In front | Nothing: the gateway is the one address | A load balancer: `/v1` to the gateways, everything else to the coordinators |

You start each process with systemd, Compose, Helm or your own tooling; the workers and the coordinator start the rest.

## How the processes talk

| From | To | For | How often |
|---|---|---|---|
| Apps | Gateway | `/v1` requests | Each call |
| Gateway | Engine | Inference requests, to an engine of that model, and health checks | Each call; HTTP on the same machine, HTTPS across machines ([Engine TLS](../security/network.md#engine-tls)), on ports 8300 to 8399 |
| Engine | Worker | Its state, and its requests for weights, adapters and its certificate, which the worker passes to the coordinator | Every 10 seconds, and when it loads; over a Unix socket |
| Gateway | Coordinator | The configuration, request logs, reference-model calls, `/v1/feedback`, retrieval for models that answer from documents, and asking for an engine a call needs; on one machine also the UI and `/api` it passes on | A new configuration within about a second of a change; logs every 2 seconds |
| Coordinator | Gateway | Playground and **Test** calls, and draining an engine before a model stops | When they happen; the gateway passes them to the engine |
| Worker | Coordinator | Its check-in: its machine and its engines and jobs, which engines to run, and a job to start | Every 10 seconds; a running job never delays it |
| Worker, engine | File store | Model and dataset files, from the bucket on links the coordinator signs, or through the coordinator when the files are a folder | When an engine or job needs them |
| Browsers | Coordinator | The UI and `/api` | Each page and action |
| Coordinator | Database and files | Everything it stores | SQL; a folder or an S3 bucket |

Nothing connects to a worker. Engines accept connections from gateways only, and engines and jobs never connect to the
coordinator. Ports and zones: [Network and ports](../security/network.md).

## When a part fails

| Fails | Effect | Keep it running with |
|---|---|---|
| Coordinator | The UI, `/api` and new jobs wait; gateways, engines and running jobs carry on ([When the coordinator is down](how-serving-works.md#when-the-coordinator-is-down)) | A restart takes seconds and job leases get a grace period; two or more coordinators on Postgres ([More than one coordinator](../install/production.md#more-than-one-coordinator)) |
| Database | The same as the coordinator | Backups ([Back up](../install/data-folder.md#back-up)); Postgres with replication for no downtime |
| File storage | New jobs and models not loaded yet wait | A replicated S3-compatible bucket; machines keep local copies |
| One gateway | Nothing, with two or more | Copies behind a load balancer |
| One engine | Nothing, with another copy of the model | The gateway sends calls to the other copies ([When an engine fails](how-serving-works.md#when-an-engine-fails)) |
| One worker | Its engines and jobs stop; its jobs run again elsewhere in the pool | More machines in the pool ([How jobs run](jobs.md)) |

## Design decisions

- One coordinator and one database are the single source of truth, which keeps operations simple. Changes need the
  coordinator, and high availability needs Postgres and two or more coordinators.
- The same processes in both shapes. One machine runs exactly what a distributed install runs, so there is one gateway
  and one worker to build and test.
- One agent per machine. The worker owns everything that runs on its machine, as a node agent does in Kubernetes, Nomad
  or Slurm. A GPU machine connects out to the coordinator and the file store only, and never holds database
  credentials or your keys. Its engines listen on a fixed port range for gateways.
- Whole GPUs. An engine or a job holds a whole GPU; they share one only when GPU sharing is on
  (**Settings** › **General** › **GPUs**).
- Zones. With `--zone` on workers and gateways, a model's replicas spread across zones and each gateway calls engines
  in its own zone first ([Zones](../install/machines.md#zones)). One install serves one region.
- Files by content. Uploads, dataset versions, adapters, checkpoints, results and logs are stored once under their
  SHA-256 and never changed, in a folder or a bucket. Workers keep local copies and check each file's hash.
- Jobs live in the coordinator's database. Leases and retries sit in one table, with no message broker, and work on
  SQLite. A job that loses its lease is stopped, and each attempt writes its own output.
- Configuration up to a second stale. Gateways never read the database for a request, so a revoked API key works for up
  to a second.
- HTTP, not gRPC. The check-in carries a few requests a second and inference is bound by the GPU; HTTP streaming serves
  both.
- One package for every process: one install and one version on every machine, at the cost of a large install.

## Read next

- [How serving works](how-serving-works.md): the request path, engines and the coordinator flows.
- [Add machines](../install/machines.md) and [Machine health](../install/machine-health.md).
- [Network and ports](../security/network.md) and [Policies](../security/policies.md).
- [Base models](../guides/models.md), [Deployments](../guides/deployments.md) and the [API overview](../api/overview.md).
- [How jobs run](jobs.md): job kinds, states and retries.
- [CLI](cli.md): every command and its options.
