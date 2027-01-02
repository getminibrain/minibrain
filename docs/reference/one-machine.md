---
title: One machine
description: What minibrain serve starts on one machine, the address people and apps use, and what restarts when a part stops.
sidebar:
  order: 2
---

`minibrain serve` runs all of minibrain on one machine: the coordinator, a gateway and a worker, with SQLite and a
folder. Use it on a laptop, and for production on one machine with several GPUs.

<img class="dark:sl-hidden" src="../diagrams/one-machine.svg" alt="One machine: minibrain serve runs the gateway, the coordinator with its own jobs, SQLite and a folder, and the worker with its engines and training jobs on the machine's GPUs">
<img class="light:sl-hidden" src="../diagrams/one-machine-dark.svg" alt="One machine: minibrain serve runs the gateway, the coordinator with its own jobs, SQLite and a folder, and the worker with its engines and training jobs on the machine's GPUs">

<div class="not-content" style="display: flex; justify-content: center; margin: 1.5rem 0 2rem;">
<a class="docs-card" data-icon="topology-star-3" href="../diagrams/one-machine.html"><strong>Open the interactive diagram</strong></a>
</div>

An arrow points from the side that opens the connection.

## What minibrain serve starts

```text
$ minibrain serve
└─ supervisor
   ├─ coordinator   UI, /api
   │  └─ job        downloads, data
   ├─ gateway       /v1, front door
   └─ worker
      ├─ engine     one per base model
      └─ job        one per run
```

- The worker joins the pool `local`.
- The database is a SQLite file and the files sit in a folder, both in the
  [data folder](../install/data-folder.md).
- Engines listen on `127.0.0.1`, on ports 8300 to 8399, and answer the gateway over plain HTTP.

Every process, what it does and how they talk: [Architecture](architecture.md).

## One address

The gateway is the front door. It answers `/v1` itself and passes everything else, the UI and `/api`, to the
coordinator, so people, apps and scripts use one address:

| Who | Address |
|---|---|
| People, in a browser | `http://127.0.0.1:8000` |
| Apps, with an API key | `http://127.0.0.1:8000/v1` ([Base URL](../api/overview.md#base-url)) |
| Scripts on the management API | `http://127.0.0.1:8000/api` |

- `--host` and `--port` change the address. `minibrain serve` listens on `127.0.0.1`: start it with `--host 0.0.0.0`
  to let other machines in, or put a TLS proxy in front ([CLI](cli.md#minibrain-serve)).
- While the coordinator restarts, the UI and `/api` answer 502 with `Retry-After: 2`, and `/v1` keeps answering.

## When something stops

When the coordinator, the gateway or the worker stops, `minibrain serve` starts it again, after 1 to 30 seconds.

| Stops | What happens |
|---|---|
| The coordinator | The UI, `/api` and new jobs wait until it is back. Models keep answering ([When the coordinator is down](how-serving-works.md#when-the-coordinator-is-down)) |
| The gateway | `/v1`, the UI and `/api` stop until it is back, in a second or two |
| The worker | Its engines and jobs stop until it is back |
| An engine | The models it serves stop answering. Its worker starts it again after 1 to 30 seconds, unless it cannot load its model ([When an engine fails](how-serving-works.md#when-an-engine-fails)) |
| A job | The run is retried, from its last checkpoint if it has one ([When an attempt fails](jobs.md#when-an-attempt-fails)) |
| The database | The UI and new jobs stop. Models keep answering from the last configuration the gateway read |
| File storage | New jobs, and models not loaded yet, wait |
| `minibrain serve` | Everything it started stops. Start it again: queued jobs resume, and running jobs start again from their last checkpoint; a clean stop does not count as an attempt |

## When one machine is enough

One machine is enough while its GPUs hold the models you serve and train. Its one coordinator, on SQLite, has no
standby. Grow it in two steps:

- **More GPUs.** Join other machines to pools of their own with `minibrain worker`; `minibrain serve` keeps running
  here ([Add machines](../install/machines.md)).
- **Failover.** Two or more coordinators share Postgres and a bucket, and each process is started on its own
  ([Distributed](distributed.md)).
