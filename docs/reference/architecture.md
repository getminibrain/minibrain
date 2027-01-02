---
title: Architecture
description: The parts minibrain runs, why each is separate, how they talk, and what happens when one fails.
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
| Apps → gateway | `/v1` requests |
| Gateway → engine | Inference and health checks. HTTP on one machine, HTTPS across machines ([Engine TLS](../operate/network.md#engine-tls)), on ports 8300 to 8399 |
| Engine → worker | Its state, every 10 seconds, and its requests for weights, adapters and its certificate, which the worker passes on to the coordinator |
| Gateway → coordinator | Configuration, within about a second of a change, and request logs, every 2 seconds. Also upstream route calls, `/v1/feedback`, retrieval, and asking for an engine a call needs. On one machine, the UI and `/api` too |
| Coordinator → gateway | Playground calls, `POST /api/models/{name}/test`, and draining an engine before a model stops |
| Worker → coordinator | The check-in, every 10 seconds: its machine, engines and jobs, which engines to run, and a job to start |
| Worker, engine → file store | Model and dataset files: from the bucket on links the coordinator signs, or through the coordinator for a folder |
| Browsers → coordinator | The UI and `/api` |
| Coordinator → database and files | Everything it stores, over SQL, and in a folder or an S3 bucket |

Nothing connects to a worker. Engines accept connections from gateways only, and engines and jobs never connect to the
coordinator directly. Ports and zones: [Network and ports](../operate/network.md).

## When a part fails

One machine: [When something stops](one-machine.md#when-something-stops). Several machines:
[When a part fails](distributed.md#when-a-part-fails). The coordinator:
[When the coordinator is down](how-serving-works.md#when-the-coordinator-is-down).

More: [How serving works](how-serving-works.md) for the request path and engines, [How jobs run](jobs.md) for job
kinds, states and retries, and [CLI](cli.md) for every command and its options.
