---
title: Distributed
description: The coordinator, gateways and GPU workers on separate machines, which side opens each connection, and failover.
sidebar:
  order: 3
---

A distributed install runs the same processes as [one machine](one-machine.md), each on machines of its own: gateways
and one or more coordinators behind a load balancer, Postgres and an S3-compatible bucket for state, and a worker on
each GPU machine. The steps are in [Deploy in production](../install/production.md).

<iframe data-shape="distributed" src="../diagrams/topology.html" title="minibrain distributed over several machines: point at a box to see what it does and what happens if it stops" loading="lazy" style="width: 100%; height: 960px; border: 0;"></iframe>

Point at a box to see what it does and what happens if it stops, or press its power button to stop it. A box with a
server icon is a machine, a box inside a box is a child process, and a stack means one or more. Coloured boxes are
minibrain; grey ones are yours. An arrow points from the side that opens the connection, as a firewall sees it. Both
layouts, and every failure on one page under **All diagrams**: [open the diagram on its own](../diagrams/topology.html).

## What runs where

```text
$ minibrain coordinator
└─ coordinator
   └─ job       downloads, data

$ minibrain gateway
└─ gateway

$ minibrain worker --pool gpu-a10
└─ worker       one per GPU machine
   ├─ engine    one per base model
   └─ job       one per run
```

| Part | In a distributed install |
|---|---|
| Coordinator | `minibrain coordinator`, on a machine with no GPU needed. It runs the jobs that need the internet or your credentials |
| Gateway | `minibrain gateway`, on as many machines as you need |
| Worker | `minibrain worker --pool …`, one per GPU machine. GPU machines join a pool used for serving, training or both ([Add machines](../install/machines.md)) |
| Engine, job | Started by the workers, and by the coordinator for its own jobs, as on one machine |
| Database | Postgres, highly available |
| Files | An S3-compatible bucket |

Start each process with systemd, Compose, Helm or your own tooling; workers and the coordinator start the rest.
`minibrain coordinator` runs no worker, so engines and GPU jobs run on the worker machines only.

## The load balancer

The load balancer is yours, such as HAProxy, Envoy or a cloud load balancer. It routes by path:

| Path | Goes to |
|---|---|
| `/v1` | The gateways, on port 8100 |
| Everything else: the UI and `/api` | The coordinators, on port 8000 |

- People, apps and scripts use its address: apps add `/v1` ([Base URL](../api/overview.md#base-url)), scripts add
  `/api`.
- Use `/readyz` as the gateways' health check, so the load balancer skips any that are down.
- The coordinator and the gateways serve plain HTTP: TLS ends at the load balancer.

## Connections and ports

Each row starts at the side that opens the connection, as your firewall rules need it.

| Connection | Port |
|---|---|
| Apps and browsers → load balancer | 443 |
| Load balancer → gateways | 8100 |
| Load balancer → coordinators | 8000 |
| Gateways → coordinator | 8000, or 443 through its TLS proxy |
| Coordinator → a gateway | 8100, at `MINIBRAIN_GATEWAY_URL`: Playground calls, model tests, and draining engines before a model stops |
| Gateways → engines | 8300 to 8399, over HTTPS ([Engine TLS](../operate/network.md#engine-tls)), at each worker's `--advertise` address |
| Workers → coordinator | 8000, or 443 through its TLS proxy |
| Workers and engines → bucket | 443 |
| Coordinator → Postgres | 5432 |
| Coordinator → bucket | 443 |

- Nothing connects to a worker. Engines accept connections from gateways only, and reach the coordinator only through
  their worker's Unix socket.
- GPU machines need no internet access and hold none of your credentials.
- Trust zones, TLS and everything that can leave your network: [Network and ports](../operate/network.md).

What each connection carries, and how often: [How the processes talk](architecture.md#how-the-processes-talk).

## When a part fails

| Fails | Effect | Keep it running with |
|---|---|---|
| A coordinator | The UI, `/api` and new jobs wait; gateways, engines and running jobs carry on ([When the coordinator is down](how-serving-works.md#when-the-coordinator-is-down)) | A restart takes seconds and job leases get a grace period. With two or more coordinators on Postgres, another takes over ([More than one coordinator](../install/production.md#more-than-one-coordinator)) |
| The database | The same as the coordinator | Postgres with replication, and backups ([Back up](../install/backup.md#back-up)) |
| The bucket | New jobs, and models not loaded yet, wait | A replicated S3-compatible bucket; machines keep local copies |
| One gateway | Nothing, with two or more: the other gateways take the calls | Copies behind the load balancer |
| One engine | Nothing, with another copy of the model | Gateways send calls to the other copies ([When an engine fails](how-serving-works.md#when-an-engine-fails)) |
| One worker | Its engines and jobs stop. Its jobs run again elsewhere in the pool, and models with a copy elsewhere keep answering | More machines in the pool ([How jobs run](jobs.md)) |

## Add capacity

| Part | Scales by |
|---|---|
| Coordinator | Two or more on Postgres, for failover |
| Gateway | Copies behind the load balancer |
| Worker | More machines per pool |
| Engine | More copies of a busy model, on one machine or several, each on its own GPUs |
| Job | One per run, many at once |

An install serves one region. Within it, start workers and gateways with `--zone` to spread copies across zones
([Zones and regions](../install/production.md#zones-and-regions)).
