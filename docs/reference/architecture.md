---
title: Architecture
description: The processes minibrain runs, the two ways to lay them out, how they talk, and what happens when one fails.
sidebar:
  order: 1
---

minibrain is one package with one command. The processes are the same on one machine and in a distributed install.

:::note[At a glance]
- You start three kinds of process: the coordinator, gateways and workers. Workers start engines and jobs.
- `minibrain serve` runs them all on one machine; in a distributed install, each runs on its own machines.
- One install serves one region. High availability needs Postgres and two or more coordinators.
:::

## Processes

| Process | Does | One machine | Distributed | Scales by |
|---|---|---|---|---|
| Coordinator | Holds the database and files, serves the UI and `/api`, places engines and jobs on machines and GPUs, and runs the jobs that need the internet or your credentials: downloads, imports, SQL on your databases, reference-model calls | Started by `minibrain serve` | `minibrain coordinator`, on a machine with no GPU needed | Two or more on Postgres, for failover |
| Gateway | Answers `/v1`: checks the API key and sends each call to an engine of that model, skipping engines that fail or stall. On one machine it is also the front door, passing the UI and `/api` to the coordinator | Started by `minibrain serve` | `minibrain gateway` | Copies behind a load balancer |
| Worker | Starts and stops engines and jobs on its machine, on the GPUs the coordinator assigns, and is their one link to the coordinator | Started by `minibrain serve` | `minibrain worker --pool …`, one per GPU machine | More machines per pool |
| Engine | Serves one base model, and every fine-tuned model on it as an adapter, with SGLang, vLLM, MLX, `transformers` or llama.cpp | Started by the worker | The same | More copies, on one machine or several |
| Job | One training or scoring run on GPUs, or one download, import or data task on the coordinator; exits when done | Started by the worker or the coordinator | The same | One per run, many at once |

- `minibrain serve` is a small supervisor: it runs the coordinator, gateway and worker side by side and restarts any
  that stops, so models keep answering while the coordinator restarts.
- Only the coordinator touches the database. Gateways answer from a copy of its configuration.
- Engines and jobs reach the coordinator only through their worker: engines over a Unix socket, jobs through the files
  the worker prepares and the output it collects.

## Why separate processes

- **Gateway apart from the coordinator.** Heavy UI or API work never slows model answers, and a gateway keeps answering
  from its last configuration while the coordinator restarts.
- **A worker on each GPU machine.** The coordinator cannot start processes on another machine. The worker connects out,
  checks in every 10 seconds, and starts what should run there. GPU machines need no internet and hold none of your
  credentials.
- **An engine per base model.** A crash or out-of-memory error stops that model only, and stopping the engine hands
  back its GPU ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)).
- **A process per job.** A failed run leaves everything else running, and cancelling a job stops its process.

## Deployment shapes

Pick **One machine** or **Distributed**, then click a box to see what it does and what happens if it stops, or press
its power button to stop it. A box with a server icon is a machine, a box inside a box is a child process, and a stack
means one or more. Coloured boxes are minibrain; grey ones are yours. An arrow points from the side that opens the
connection, as a firewall sees it. **All diagrams** shows every shape and failure on one page
([open it on its own](../diagrams/topology.html)).

<iframe src="../diagrams/topology.html" title="minibrain architecture: pick a deployment shape, then click a box to see what it does and what happens if it stops" loading="lazy" style="width: 100%; height: 1400px; border: 0;"></iframe>

### One machine

`minibrain serve` runs the coordinator, the gateway and the worker. The gateway is the front door: apps and browsers
use one address. Use it on a laptop, and for production on one machine with several GPUs.

### Distributed

The same processes on separate machines: gateways and one or more coordinators behind a load balancer, Postgres and an
S3 bucket for state, and a worker on each GPU machine. GPU machines join a pool used for serving, training or both
([Add machines](../install/machines.md)).

| | One machine | Distributed |
|---|---|---|
| You run | `minibrain serve` | `minibrain coordinator`, `minibrain gateway` and `minibrain worker --pool …`, each on its own machines |
| Database | SQLite | Postgres, highly available |
| Files | A folder | An S3-compatible bucket |
| In front | Nothing: the gateway is the one address | A load balancer: `/v1` to the gateways, everything else to the coordinators |

Start each process with systemd, Compose, Helm or your own tooling; workers and the coordinator start the rest.

## How the processes talk

| From | To | For | How often |
|---|---|---|---|
| Apps | Gateway | `/v1` requests | Each call |
| Gateway | Engine | Inference and health checks | Each call; HTTP on one machine, HTTPS across machines ([Engine TLS](../operate/network.md#engine-tls)), ports 8300 to 8399 |
| Engine | Worker | Its state, and requests for weights, adapters and its certificate, passed on to the coordinator | Every 10 seconds and when it loads; Unix socket |
| Gateway | Coordinator | Configuration, request logs, upstream route calls, `/v1/feedback`, retrieval, and asking for an engine a call needs; on one machine also the UI and `/api` | Configuration within about a second of a change; logs every 2 seconds |
| Coordinator | Gateway | Playground calls, `POST /api/models/{name}/test`, draining an engine before a model stops | When they happen |
| Worker | Coordinator | Check-in: its machine, engines and jobs; which engines to run; a job to start | Every 10 seconds; a running job never delays it |
| Worker, engine | File store | Model and dataset files: from the bucket on links the coordinator signs, or through the coordinator for a folder | When needed |
| Browsers | Coordinator | The UI and `/api` | Each page and action |
| Coordinator | Database and files | Everything it stores | SQL; a folder or an S3 bucket |

Nothing connects to a worker. Engines accept connections from gateways only, and engines and jobs never connect to the
coordinator directly. Ports and zones: [Network and ports](../operate/network.md).

## When a part fails

| Fails | Effect | Keep it running with |
|---|---|---|
| Coordinator | The UI, `/api` and new jobs wait; gateways, engines and running jobs carry on ([When the coordinator is down](how-serving-works.md#when-the-coordinator-is-down)) | A restart takes seconds and job leases get a grace period; two or more coordinators on Postgres ([More than one coordinator](../install/production.md#more-than-one-coordinator)) |
| Database | The same as the coordinator | Backups ([Back up](../install/backup.md#back-up)); Postgres with replication |
| File storage | New jobs and models not loaded yet wait | A replicated S3-compatible bucket; machines keep local copies |
| One gateway | Nothing, with two or more | Copies behind a load balancer |
| One engine | Nothing, with another copy of the model | Gateways send calls to the other copies ([When an engine fails](how-serving-works.md#when-an-engine-fails)) |
| One worker | Its engines and jobs stop; its jobs run again elsewhere in the pool | More machines in the pool ([How jobs run](jobs.md)) |

## Design decisions

| Decision | What it means |
|---|---|
| One source of truth | One coordinator and one database keep operations simple. Changes need the coordinator; high availability needs Postgres and two or more coordinators |
| The same processes in both shapes | One machine runs exactly what a distributed install runs, so there is one gateway and one worker to build and test |
| One agent per machine | The worker owns everything on its machine, as a node agent does in Kubernetes, Nomad or Slurm. A GPU machine connects out to the coordinator and the file store only and never holds database credentials or your keys |
| Whole GPUs | An engine or a job holds a whole GPU, unless **Settings › Compute › GPU sharing** is on |
| Zones | With `--zone` on workers and gateways, replicas spread across zones and each gateway prefers its own ([Zones](../install/machines.md#zones)). One install serves one region |
| Files by content | Uploads, dataset versions, adapters, checkpoints, results and logs are stored once under their SHA-256 and never changed. Workers keep local copies and check each file's hash |
| Jobs in the database | Leases and retries sit in one table, with no message broker, and work on SQLite. A job that loses its lease is stopped, and each attempt writes its own output |
| Configuration up to a second stale | Gateways never read the database for a request, so while a coordinator answers them a revoked key works for up to a second. A standalone gateway no coordinator answers keeps its saved configuration for at most the **Gateway without coordinator** policy (24 hours by default), then answers 503 |
| HTTP, not gRPC | Check-ins carry a few requests a second and inference is bound by the GPU; HTTP streaming serves both |
| One package for every process | One install and one version on every machine, at the cost of a large install |

## Read next

- [How serving works](how-serving-works.md): the request path and engines.
- [How jobs run](jobs.md): job kinds, states and retries.
- [Add machines](../install/machines.md) and [Network and ports](../operate/network.md).
- [CLI](cli.md): every command and its options.
