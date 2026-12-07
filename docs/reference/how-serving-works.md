---
title: How serving works
description: How gateways and engines answer requests, how they get their configuration from the coordinator, and what keeps serving when the coordinator is down.
sidebar:
  order: 2
---

Inference runs on the serving plane: gateways check API keys and route each request, and engines run the models. The coordinator
publishes the configuration they use but is not on the request path, so a request never touches the database and
serving carries on while the coordinator restarts.

## Control and serving planes

```mermaid
flowchart LR
    lb["Load balancer"] --> gw["Gateways"] --> en["Engines"]
    co["The coordinator + database"] -- "config snapshot" --> gw
    gw -- "request logs" --> co
    co -- "Playground, drain" --> gw
    en -- "announce every 10 s, through its worker" --> co
```

- The coordinator publishes a versioned configuration snapshot: routes, current versions, API key hashes and expiry, the engine
  replicas of each model, and which models keep request inputs.
- Gateways keep the last good snapshot on disk and serve from it. A coordinator outage or upgrade pauses the UI and new jobs,
  not inference.
- Promoting or rolling back a version publishes a new snapshot; gateways pick it up within about a second.

## The request path

| Step | Where the gateway finds it |
|---|---|
| API key, scope and expiry | The snapshot in memory (key hashes) |
| Route, version and adapter | The same snapshot |
| Engine replicas for the model | The same snapshot, kept current by engine announcements |
| Which replica | The gateway's own memory: requests in flight, sticky bindings, health checks every 5 seconds |
| Request log and the key's last use | Buffered and written in batches about every 2 seconds |

- Configuration is up to about a second stale: a revoked key stays valid for at most a second.
- Each gateway, the one `minibrain serve` runs included, answers chat and text completions on threads of their own, at
  most `MINIBRAIN_GATEWAY_CONCURRENCY` at once (64 by default). One more gets a 503 with `Retry-After` at once rather
  than waiting ([Errors](../api/overview.md#busy-and-starting-models)). On the coordinator the same limit caps the
  reference-model calls gateways pass to it.
- The Playground and `POST /api/models/{name}/test` run on 8 threads of their own on the coordinator, apart from both `/v1` and the UI. A
  Playground chat past the 8 gets a 503 with `Retry-After` at once, and a Test waits for a thread. Unlike `/v1`,
  they wait for an engine that is starting rather than answering 503 after 5 seconds.
- To scale out, add gateways behind HAProxy, Envoy or a cloud load balancer, then add engines. GPUs are the bottleneck
  long before gateways or the database.
- How a gateway picks among replicas: [Deployments](../guides/deployments.md).

## Engines

One engine process serves one base model with many adapters. It picks its inference engine when it starts, from the
machine's hardware and the model's weight format:

| Machine | Weights | Engine |
|---|---|---|
| Linux with NVIDIA or AMD (ROCm), SGLang installed | safetensors | SGLang, adapters loaded at runtime |
| Linux with NVIDIA or AMD (ROCm), vLLM installed, no SGLang | safetensors | vLLM, with runtime LoRA updates |
| Apple silicon with `minibrain[mlx]` | safetensors | MLX, adapters swapped per request |
| Anything else | safetensors | `transformers` with PEFT |
| Any machine with `minibrain[llamacpp]` | GGUF | llama.cpp (Metal, CUDA or CPU); base models only |

- `minibrain worker --engine` overrides the choice for every engine that worker starts. An automatic choice that fails to load falls back to
  `transformers`.
- A full fine-tuned version has weights of its own rather than an adapter, so it runs as its own engine, named after
  the version (`support-triage@3`), on SGLang, vLLM, MLX or `transformers` like any base. It is placed on a pool by the
  memory its base needs, takes its GPU by the same rules, and starts on the first call when it is not deployed. Its
  engine fetches the version's weights from the coordinator and checks them against their SHA-256 before it loads. Deploying a
  LoRA version, or rolling back to one, moves the model back to its base's engine; the full version's engine stops
  on the pool's machines and, on the coordinator's machine, after 15 idle minutes ([Train a version](../guides/training.md)).
- Engines of different kinds serve side by side: an engine on MLX on a Mac and one on SGLang on a rack can be replicas
  of the same model.
- SGLang and vLLM pin their own torch and CUDA, so each runs from its own environment: point
  `MINIBRAIN_SGLANG_PYTHON` or `MINIBRAIN_VLLM_PYTHON` at its Python. The vLLM engine has not been run on a GPU yet.
- Workers start and stop engines for the models deployed to their pool, the worker `minibrain serve` runs beside the
  coordinator included: it runs the engines for models deployed on the `local` pool. A coordinator started on its own
  (`minibrain coordinator`) has no such worker, so it offers no `local` pool for serving. A call to a model with versions but no
  deployment, to a base in the Playground, or to a safety model, asks the coordinator for an engine when no replica
  serves it anywhere. The coordinator places it on the pool **Automatic** would pick, among pools with a serving
  machine online, and that pool's worker starts it; the call waits up to a minute for it, and the engine stops after
  15 idle minutes. Such an engine takes only a free GPU and gives it up when a live model on the same machine waits
  for one. A model deployed on another pool never starts on the coordinator's machine.

### Which engines are tested

The test suite checks each engine's request handling, prompts, sampling, tool calls and structured output against
fakes on every change. Running for real is narrower:

| Engine | Run on real hardware |
|---|---|
| MLX | Apple silicon, by hand, through `minibrain serve` |
| `transformers` | CPU, in the test suite with small models that are trained and then answer; not yet on an NVIDIA GPU |
| llama.cpp | Not yet on a GPU |
| SGLang | Not yet: it needs an NVIDIA or AMD GPU |
| vLLM | Not yet: it needs an NVIDIA or AMD GPU |

SGLang and vLLM on NVIDIA GPUs, GPU sharing and training on CUDA are the next to be run for real.

### Weights on other machines

An engine on another machine pulls adapters from the coordinator and base weights from wherever Storage keeps them, never from
Hugging Face. With a bucket, the coordinator hands out a signed link per file and the engine reads the bucket directly; with a
folder, it reads the files from the coordinator. It keeps a working copy under `engines/` in `MINIBRAIN_HOME`, checks every file's
size and SHA-256, and removes copies of models the coordinator no longer has.

While it fetches, Infrastructure and the Models list say "Fetching weights" and the engine logs its progress every 30
seconds. A `/v1` call to a model that is still fetching or loading waits up to 5 seconds, then gets a 503 with
`Retry-After: 10` that says how far the fetch is. A fetch that fails says so and loads nothing.

## When an engine fails

When an engine cannot load its model, or its process exits, minibrain records why and keeps what the engine printed.
The same words show wherever the failure does: the model's header ("Down · Out of memory") and the line under
its tabs, its **Monitoring** tab, the machine's sheet under **Infrastructure** › **Machines**, and **Health** on
**Home** and on the model's **Overview**. Each has **View engine log**, and **Retry** (Builder role) while the failed
engine still runs: it restarts within about 10 seconds and loads the model again.

| Reason | What happened | Do |
|---|---|---|
| Out of memory | The engine printed that it ran out of memory while it loaded or answered | Deploy a smaller base or a quantized variant, stop other models on that machine, or deploy to a pool with more memory |
| Stopped by the system | The operating system ended the process with SIGKILL, most often because the machine ran out of memory | As for out of memory |
| Weights missing | A weight file is missing or unreadable on that machine | Repair or download the base model again on its model page, then **Retry** |
| Could not fetch weights | The machine could not copy the weights from the coordinator or the bucket | Check that it reaches them and has disk space, then **Retry** |
| Port in use | Another process listens on the engine's port | Stop that process or restart minibrain on that machine, then **Retry** |
| Can't run here | The machine lacks a package or engine the model needs, or the coordinator refused the engine's certificate; the message names it | Install it there, or deploy to another pool |
| Did not start in time | It was still loading after 30 minutes | A slow disk or a model too large for the machine: deploy a smaller base, or to a faster pool |
| Stopped responding | The process was running but froze: it gave no sign of life for 2 minutes, so minibrain stopped it | Nothing: it starts again by itself. If it keeps happening, read the log for the last thing it printed |
| Crashed | The process exited with another code or signal | Read the log, fix the cause, then **Retry** |

- minibrain keeps the exit code or the signal that stopped the process, one line that says what happened, and the last
  50 lines the engine printed. The reason comes from those lines: the last line that names a cause wins.
- The engine's whole output is its log, up to 1 MB plus the 1 MB before it. Each engine writes it under
  `worker/engine-logs/` in its machine's `MINIBRAIN_HOME` and sends it to the coordinator when it fails. `GET /api/compute/engines/{engine_id}/log` reads it.
- An engine whose process exits starts again on its own after 1 to 30 seconds; while the new one loads, the model reads
  "Restarting after a failure" with the last reason. An engine that cannot load its model stays up and failed until
  **Retry**, so a model that does not fit is not loaded again and again.
- An engine still loading after 30 minutes fails as "Did not start in time"; if it finishes later, it serves after all.
- Every engine marks a file beside its log every 5 seconds, from the moment its process starts. The machine that
  started it watches that file: after 2 minutes without a mark the process is frozen, whether it was loading or
  answering, so it is stopped, fails as "Stopped responding" and starts again like any engine that exits.
- A gateway stops sending to an engine that refuses its connection, or that has not started a streamed answer
  within 60 seconds, and tries another replica; the engine gets calls again once its health check passes. A streamed
  answer that sends nothing for 60 seconds ends with an error, so a stuck engine never holds a caller.
- A model whose engines all failed reads "v3 is down" with the reason ("Support triage v3 is down: out of memory"),
  as one problem under **Health**; its **Monitoring** link opens the reason, the log and **Retry**. minibrain keeps the last 5 failures per model and pool, for 7 days.

## When the coordinator is down

| Part | Does |
|---|---|
| UI, `/api`, new jobs, deploys, API key changes | Wait for the coordinator |
| The gateway, worker and engines of `minibrain serve` | Keep running while its supervisor restarts the coordinator; the gateway answers from its last configuration |
| Standalone gateways (`minibrain gateway`) | Serve from the last configuration they saved; keep up to 10,000 request log entries and send them when the coordinator is back |
| Reference-model routes, `/v1/feedback` and retrieval for models that answer from documents, on every gateway | Need the coordinator: reference-model routes answer 502 and feedback 503; a model that must search its documents answers 503 with `Retry-After`, one that may answer without them does |
| Engines on other machines | Keep serving; an adapter they have not loaded yet waits for the coordinator |
| Workers on other machines | Keep running their jobs, retry the coordinator every 30 seconds at most, and send the jobs' events later |
| Jobs the coordinator runs: downloads, imports, SQL and reference models | Stop with the coordinator and are retried |
| Jobs on the worker `minibrain serve` starts | Keep running, and send their events when the coordinator is back |

## Flows

### An inference request

```mermaid
sequenceDiagram
    participant App
    participant GW as Gateway
    participant EN as Engine
    participant MA as the coordinator
    App->>GW: POST /v1/chat/completions (API key)
    GW->>GW: Check key, pick engine (fewest in flight, sticky by adapter)
    GW->>EN: Generate (model, adapter, call token for the engine's pool)
    opt Adapter not loaded yet
        EN->>MA: Pull adapter, through its worker
    end
    EN-->>GW: Completion
    GW-->>App: Response or stream
    GW-)MA: Request logs, batched every 2 s
```

### Deploying a version

```mermaid
sequenceDiagram
    participant UI as Browser
    participant MA as the coordinator
    participant GW as Gateway
    participant EN as Engine
    UI->>MA: Promote v2
    MA->>MA: Set current version, rebuild snapshot (about 1 s)
    GW->>MA: Wait for a new snapshot
    MA-->>GW: New snapshot
    GW->>EN: Next request uses the v2 adapter
    EN->>MA: Pull adapter, through its worker
```

### A machine joins by approval

```mermaid
sequenceDiagram
    participant WO as Worker (new machine)
    participant MA as the coordinator
    participant AD as Admin
    WO->>MA: Ask to join (host, hardware, pool)
    MA-->>WO: Code K7QM2P
    AD->>MA: Approve into pool gpu
    WO->>MA: Poll every 3 s
    MA-->>WO: Machine credential for pool gpu
    WO->>MA: Register, claim jobs, ask which engines to run
```

The request lasts an hour. The worker saves the credential and reuses it on later starts until the machine is removed.
With the pool's join token the worker skips the approval. Steps: [Add machines](../install/machines.md).

### An engine joins

```mermaid
sequenceDiagram
    participant EN as Engine
    participant MA as the coordinator
    participant GW as Gateway
    Note over EN,MA: Every engine call goes through its worker's Unix socket
    opt On another machine
        EN->>MA: Signing request for its address (key stays on the engine)
        MA-->>EN: Certificate from the coordinator's engine CA, valid 90 days
    end
    EN->>MA: Announce pool, hardware, engine, models, https:// address
    MA-->>EN: Call token for its pool
    MA-->>GW: Snapshot with the new engine
    EN->>EN: Fetch base weights from the bucket or the coordinator, check SHA-256
    loop Every 10 s
        EN->>MA: Announce: alive, loaded adapters, load
    end
    Note over MA,GW: No announcement for 30 s: out of routing
```

Engines answer only gateways; the coordinator reaches them through a gateway. Every call to an engine, its health check
included, carries a call token for the engine's pool: an HMAC-SHA256 of the pool name keyed with the gateway token, so
the coordinator and gateways work it out themselves and an engine learns it from the coordinator's answer to its
announcement. A call without it, or with another pool's, gets 401 and runs nothing; an engine that has not heard from
the coordinator yet answers 503. The token is not the gateway token, so a machine that holds it can call the engines of
its own pool but cannot read the coordinator's configuration or another pool's engines.

Engines on other machines answer over TLS. Each one makes its own key, gets a certificate for the address it
advertises from the coordinator's engine CA, and renews it 30 days before it expires. Gateways hold the CA certificate and the
revoked list from their configuration, and send a prompt only to an engine whose certificate checks out for the address
they connect to. Removing a machine or rotating its pool's join token revokes its engines' certificates. Engines that
listen on localhost, as on the coordinator's own machine, stay on plain HTTP. Details: [Engine TLS](../security/network.md#engine-tls).
