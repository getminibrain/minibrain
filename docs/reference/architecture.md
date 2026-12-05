---
title: Architecture
description: The roles minibrain runs, the three ways to lay them out, and the design decisions behind them.
sidebar:
  order: 1
---

minibrain is one package with one command. It runs as a few roles: the coordinator, gateways, engines and workers. On one machine
they are one process tree started by `minibrain serve`; in production they run as separate services on many machines.
The code is the same; only where each role runs changes.

## Roles

The coordinator is the control plane. It owns the database, the jobs, the policies and the configuration, and serves the UI and
the API. Gateways and engines are the serving plane: they answer inference requests from a cached copy of the
configuration, so they keep serving while the coordinator restarts. Workers are the batch plane: they run data preparation,
training and evaluation.

Workers and engines talk to the coordinator only over HTTP. A GPU machine elsewhere runs the same program with the coordinator's address,
a token and a pool name.

| Role | Plane | On one machine | As separate services | Scales by |
|---|---|---|---|---|
| The coordinator | Control | `minibrain serve`, the parent process | Its own service; two or more with Postgres | Copies behind a load balancer |
| Gateway | Serving | Inside the coordinator | `minibrain gateway` | Copies behind a load balancer |
| Engine | Serving | A child of the worker, one per model | A child of the worker on each machine of the deployment's pool | Replicas per deployment, across machines |
| Worker | Batch | A child process | `minibrain worker --pool …` on each GPU machine | More machines per pool |
| Training and evaluation | Batch | A child of the worker | The same, on the worker's machine | One per job |

Only the coordinator reads and writes the database. Gateways serve from a configuration snapshot they keep on disk; engines and
workers reach the coordinator over HTTP and hold no database credentials.

## Why separate processes

Each role runs as its own process so that a crash or a restart in one leaves the others running.

- **Gateway apart from the coordinator.** the coordinator restarts for upgrades. A standalone gateway keeps answering `/v1` from its last
  configuration meanwhile. On one machine the gateway runs inside the coordinator, so a restart pauses inference for a few
  seconds.
- **A worker on each GPU machine.** the coordinator cannot start processes on another machine. The worker connects out to the coordinator,
  asks what to run there, and starts it: one engine per deployed model, one child per job.
- **An engine per model.** An engine holds one model in GPU memory with SGLang, vLLM, MLX, transformers or llama.cpp.
  In its own process, a crash or an out-of-memory error stops that model only; undeploying ends the process, which
  hands back all of its GPU memory; and each engine starts on the GPUs it was given.
- **A child per job.** Training and evaluation run as children of the worker for the same reasons. A failed job
  leaves the worker and the engines running.

## Deployment shapes

The three pictures share one layout, so what changes between them is where the machines begin and end. In each one:

- A dashed outline is a machine, a coloured box is a minibrain process, a cylinder is storage and a chip is a GPU.
- Grey boxes are yours, not minibrain's: your apps, browsers and load balancers. A shaded area is a network or a pool.
- An arrow points from the side that opens the connection, which is the direction a firewall sees.
- Colour is the plane: blue control, green serving, amber batch.
- An engine serves one model until it is undeployed; a job is one training or evaluation run and exits when it ends.
  Each holds one GPU of its machine; on a Mac they share its one GPU
  ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)).

### One machine

For trying minibrain and for evaluation. `minibrain serve` runs the coordinator, the gateway, a worker and engines, with SQLite and
a folder for files.

<img class="dark:sl-hidden" src="../diagrams/one-machine.svg" alt="One machine: minibrain serve runs the coordinator with the gateway inside it, a worker, an engine per model and a training job, all on the machine's one GPU, with SQLite and a folder">
<img class="light:sl-hidden" src="../diagrams/one-machine-dark.svg" alt="One machine: minibrain serve runs the coordinator with the gateway inside it, a worker, an engine per model and a training job, all on the machine's one GPU, with SQLite and a folder">

### Local the coordinator, remote GPUs

The coordinator and its gateway run on a laptop or a small VM; workers and engines run on GPU machines that
[join a pool](../install/machines.md). **Infrastructure › Setup** shows this shape once a machine joins.

<img class="dark:sl-hidden" src="../diagrams/local-main-remote-gpus.svg" alt="Local the coordinator, remote GPUs: the coordinator and its gateway on a laptop or small VM with no GPU; on the GPU machine a worker starts an engine per model and a training job, each on its own GPU">
<img class="light:sl-hidden" src="../diagrams/local-main-remote-gpus-dark.svg" alt="Local the coordinator, remote GPUs: the coordinator and its gateway on a laptop or small VM with no GPU; on the GPU machine a worker starts an engine per model and a training job, each on its own GPU">

### Production

Separate services in trust zones: two or more coordinators on Postgres, standalone gateways behind a load balancer, GPU racks
in several pools and S3-compatible storage. Zones and ports: [Network and ports](../security/network.md).

<img class="dark:sl-hidden" src="../diagrams/production.svg" alt="Production: load balancers, gateway and the coordinator machines, Postgres and S3 in the internal network; two GPU pools whose machines each run a worker, engines and jobs on their own GPUs">
<img class="light:sl-hidden" src="../diagrams/production-dark.svg" alt="Production: load balancers, gateway and the coordinator machines, Postgres and S3 in the internal network; two GPU pools whose machines each run a worker, engines and jobs on their own GPUs">

| | One machine | Local the coordinator, remote GPUs | Production |
|---|---|---|---|
| The coordinator | `minibrain serve` | `minibrain serve` on a laptop or small VM | Two or more behind a load balancer |
| Gateways | Inside the coordinator | Inside the coordinator | `minibrain gateway` on several machines behind a load balancer |
| Workers and engines | Child processes, pool `local` | On GPU machines, one pool per rack | GPU racks, several pools |
| Database | SQLite | SQLite | Postgres, highly available |
| Files | A folder | A folder | S3-compatible storage |

You start one worker on each GPU machine, with systemd, Compose, Slurm or your own tooling; the worker starts and stops
the engines.

## How the processes talk

| From | To | For | How often |
|---|---|---|---|
| Apps | Gateway | `/v1` requests | Each call. Requests for one adapter stay on one replica |
| Gateway | Engine | Each request, to an engine of that model | HTTP on the same machine, HTTPS across machines ([Engine TLS](../security/network.md#engine-tls)) |
| Gateway | The coordinator | The configuration snapshot, request logs | A new snapshot within about a second of a change; logs in batches every 2 seconds |
| Worker | The coordinator | Work to do, progress, files | A long poll of up to 25 seconds |
| Engine | The coordinator | Its address and health, model weights | Every 10 seconds |
| Browsers | The coordinator | The UI and `/api` | Each page and action |
| The coordinator | Database and files | Everything it stores | SQL; a folder or an S3 bucket |

Nothing connects to a worker, and engines accept connections from gateways only, the one inside the coordinator included. Ports
and zones: [Network and ports](../security/network.md).

## When a part fails

| Fails | Effect | Keep it running with |
|---|---|---|
| The coordinator | The UI, `/api` and new jobs wait; standalone gateways, engines on other machines and running jobs carry on ([When the coordinator is down](how-serving-works.md#when-the-coordinator-is-down)) | A restart takes seconds and job leases get a grace period; two or more coordinators on Postgres ([More than one coordinator](../install/production.md#more-than-one-coordinator)) |
| Database | The same as the coordinator | Backups ([Back up](../install/data-folder.md#back-up)); Postgres with replication for no downtime |
| Artifact storage | New jobs and adapters not loaded yet wait | A replicated S3-compatible bucket; machines keep local copies |
| One gateway | Nothing, with two or more | Copies behind a load balancer |
| One engine | Nothing, with two or more replicas | Health checks: the gateway sends calls to the other replicas ([When an engine fails](how-serving-works.md#when-an-engine-fails)) |
| One worker | Its jobs run again elsewhere in the pool, or wait | More machines in the pool ([How jobs run](jobs.md)) |

## Design decisions

- One control plane. The coordinator and one database are the single source of truth, which keeps operations simple. Changes
  need the coordinator, and high availability needs Postgres and several coordinators.
- Machines pull from the coordinator over HTTP. GPU machines make only outbound connections and never hold database credentials.
  Files flow through the coordinator, except base weights in a bucket: machines fetch those straight from the bucket on links
  the coordinator signs, so GPU machines must reach the bucket too.
- HTTP, not gRPC. The job channel carries a few requests a second and inference is bound by the GPU; HTTP streaming
  serves both. Messages are larger than with protobuf.
- Files by content. Uploads, dataset versions, adapters, checkpoints, results and logs are stored once under their
  SHA-256 and never changed, in a folder or a bucket. Machines keep local copies and check each file's hash.
- Jobs live in the coordinator's database. Leases and retries sit in one table, with no message broker, and work on SQLite.
  Workers find jobs by polling, so a job can wait up to one poll interval before it starts.
- No coordination service to run. The database coordinates jobs; with several coordinators, a Postgres lock picks the one
  that runs background tasks. High availability depends on Postgres being highly available.
- Configuration up to a second stale. Gateways never read the database for a request, so a revoked API key works for up
  to a second.
- One base model per engine process, with many adapters on it. The lifecycle stays simple; more models mean more
  processes, and more traffic means more replicas.
- One package for every role: one install and one version on every machine, at the cost of a large install.
- A Python gateway, with the same code and models as the coordinator. It needs more replicas than a native proxy would.
- No Compose or Kubernetes requirement. Docker on macOS has no GPU, and `uvx minibrain serve` runs on a laptop.

## Read next

- [How serving works](how-serving-works.md): planes, the request path, engines and the coordinator flows.
- [Add machines](../install/machines.md) and [Machine health](../install/machine-health.md).
- [Network and ports](../security/network.md) and [Policies](../security/policies.md).
- [Base models](../guides/models.md), [Deployments](../guides/deployments.md) and the [API overview](../api/overview.md).
- [How jobs run](jobs.md): job kinds, states and retries.
- [CLI](cli.md): every command and its options.
