---
title: How serving works
description: The request path through gateways and engines, engine failures, and serving while the coordinator is down.
sidebar:
  order: 4
---

Gateways check API keys and route each request; engines run the models. The coordinator publishes the configuration
they use but is not on the request path, so a request never touches the database and serving carries on while the
coordinator restarts.

:::note[At a glance]
- A failed engine shows its reason on the model's status, with its log and **Retry**.
- Each gateway answers at most 64 completions at once by default; one more gets a 503.
:::

## Control and serving planes

<img class="dark:sl-hidden" src="../diagrams/serving-planes.svg" alt="Serving and control planes: apps call /v1 through the load balancer and gateways to engines; the coordinator and its database send gateways a configuration snapshot, take their request logs every 2 seconds, and hear from engines every 10 seconds through their workers">
<img class="light:sl-hidden" src="../diagrams/serving-planes-dark.svg" alt="Serving and control planes: apps call /v1 through the load balancer and gateways to engines; the coordinator and its database send gateways a configuration snapshot, take their request logs every 2 seconds, and hear from engines every 10 seconds through their workers">

- The coordinator publishes a versioned snapshot: routes, current versions, API key hashes and expiry, each model's
  engine replicas, and which models keep request inputs.
- Gateways keep the last good snapshot on disk and serve from it
  ([When the coordinator is down](#when-the-coordinator-is-down)).
- Deploying or rolling back a version publishes a new snapshot; gateways pick it up within about a second.

## The request path

<img class="dark:sl-hidden" src="../diagrams/serving-request.svg" alt="The request path: the app posts to a gateway with an API key; the gateway checks the key, picks an engine and calls it with the pool's call token; an engine without the adapter pulls it through its worker; the answer streams back, and the gateway sends request logs every 2 seconds">
<img class="light:sl-hidden" src="../diagrams/serving-request-dark.svg" alt="The request path: the app posts to a gateway with an API key; the gateway checks the key, picks an engine and calls it with the pool's call token; an engine without the adapter pulls it through its worker; the answer streams back, and the gateway sends request logs every 2 seconds">

| Step | Where the gateway finds it |
|---|---|
| API key, scope and expiry | The snapshot in memory (key hashes) |
| Route, version and adapter | The same snapshot |
| Engine replicas for the model | The same snapshot, kept current by engine announcements |
| Which replica | The gateway's own memory: requests in flight, sticky bindings, health checks every 5 seconds |
| Request log and the key's last use | Buffered and sent in batches about every 2 seconds |

- Configuration is up to about a second stale while a coordinator answers the gateway: a revoked key stays valid
  for at most a second. When none answers, a standalone gateway keeps its saved configuration, revoked keys
  included, for at most the **Gateway without coordinator** policy, 24 hours by default, and then answers 503
  until one answers ([Policies](../operate/policies.md#the-policies)). A coordinator that refuses its token
  stops it at once.
- Each gateway, the one in `minibrain serve` included, answers at most `MINIBRAIN_GATEWAY_CONCURRENCY` chat and text
  completions at once (64 by default). One more gets a 503 with `Retry-After` at once
  ([Busy and starting models](../api/overview.md#busy-and-starting-models)). The same limit caps the reference-model
  calls gateways pass to the coordinator.
- The Playground and `POST /api/models/{name}/test` run on 8 threads of their own on the coordinator. A Playground chat
  past the 8 gets a 503 at once; a test waits. Both wait for an engine that is starting, rather than answering 503
  after 5 seconds as `/v1` does.
- To scale out, add gateways behind a load balancer, then engines. GPUs are the bottleneck long before gateways or the
  database. How a gateway picks a replica: [Routing](../build/deployments.md#routing).

## Engines

One engine process serves one base model and every adapter on it. It picks its inference engine at start, from the
machine and the weight format:

| Machine | Weights | Engine |
|---|---|---|
| Linux with NVIDIA or AMD (ROCm), SGLang installed | safetensors | SGLang, adapters loaded at runtime |
| Linux with NVIDIA or AMD (ROCm), vLLM and no SGLang | safetensors | vLLM, runtime LoRA updates |
| Apple silicon with `minibrain[mlx]` | safetensors | MLX, adapters swapped per request |
| Anything else | safetensors | `transformers` with PEFT |
| Any machine with `minibrain[llamacpp]` | GGUF | llama.cpp (Metal, CUDA or CPU); base models only |

- `minibrain worker --engine` overrides the choice for every engine that worker starts.
- SGLang and vLLM pin their own torch and CUDA, so each runs from its own environment: `MINIBRAIN_SGLANG_PYTHON` or
  `MINIBRAIN_VLLM_PYTHON` names its Python ([GPUs](../install/gpus.md#sglang-and-vllm)).
- Engines of different kinds serve side by side: MLX on a Mac and SGLang on a rack can be replicas of one model.
- A full fine-tuned version has its own weights, so it runs as its own engine, named after the version
  (`support-triage@3`). It is placed and given a GPU like any base, and checks its weights' SHA-256 before it loads.
  Deploying a LoRA version moves the model back to its base's engine.
- Workers start and stop engines for the models deployed to their pool. `minibrain serve`'s worker serves the `local`
  pool; a coordinator started alone (`minibrain coordinator`) has no `local` pool for serving.

### GPUs per engine

The coordinator decides which GPUs each engine gets; the worker starts the engine on exactly those, with
`CUDA_VISIBLE_DEVICES` naming them ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)).

- How much of a GPU an engine gets follows its deployment's GPU class: whole GPUs for Always on, a reservation for
  Fixed, its minimum for On demand ([GPU classes](../build/gpu-classes.md)). With GPU sharing off, every engine takes
  whole GPUs.
- A model that fits one GPU takes one. A replica of it runs per GPU, so one machine can hold several copies, each its
  own engine on its own port; copies of one deployment never share a GPU.
- A larger model takes 2, 4, 8 or 16 GPUs of one machine. SGLang starts with `--tp-size N` and vLLM with
  `--tensor-parallel-size N`, splitting every layer over the N GPUs; the engine is still one replica with one address.
  Without SGLang or vLLM such a model does not fit the machine.
- What the coordinator gave out is kept in the database, so every coordinator sharing it agrees. A worker that has not
  checked in for a minute gives its GPUs back.
- An engine whose share changes, such as after a new Fixed size or longest request, restarts on its new share; a new
  GPU class that keeps the same GPUs and size leaves it running. Engines that restart together on one machine stop
  before any of them starts, so none sizes itself from memory another is about to give back.
- A worker runs each engine as a process today. How it starts one on its GPUs is one small part of the worker, so a
  container or a Kubernetes pod can take its place later.

### Engines for trying

A call to a version that is not deployed, a base in the Playground, or a safety model, asks the coordinator for an
engine when no replica serves it anywhere.

- The coordinator places it where **Automatic** would ([Pools](../build/deployments.md#pools)); that pool's worker
  starts it. A `/v1` call gets a 503 after 5 seconds; the Playground and tests wait up to a minute for the engine to
  appear.
- It takes only free GPU memory, never a live model's, gives it up when a live model on the same machine waits for
  room, and stops after 15 idle minutes.
- A model deployed on another pool never starts on the coordinator's machine.

### On demand models

A deployed On demand model that placement unloaded loads again on its next call. The gateway asks the coordinator for
the load and holds the call, and every call that arrives meanwhile, until a copy is ready, up to the **Wait for a model
to load** policy (5 minutes by default); past it the call gets a 503 with `Retry-After: 30`
([When an On demand model loads](../build/gpu-classes.md#when-an-on-demand-model-loads)).

### Which engines are tested

Every change tests each engine's request handling, prompts, sampling, tool calls and structured output against fakes,
and trains and serves small models with `transformers` on CPU. On real hardware, measured on 2 × NVIDIA
A100-SXM4-80GB (driver 580, CUDA 13.4) in December 2026:

| Engine | Run on real hardware |
|---|---|
| `transformers` | Trained on CUDA (LoRA, QLoRA, full fine-tuning, GRPO and DPO) and served versions, on the host and in the CUDA Docker image |
| SGLang 1.0 | Served base and LoRA versions on an A100: 3 × 1,000 requests, 16 at a time, at 109 to 134 requests/s with no memory growth |
| vLLM 0.35.0 | Served LoRA versions and constrained JSON output on an A100, at 160 to 170 requests/s |
| MLX | Apple silicon, by hand |

Serving across several GPUs has run on real GPUs too: a model split over 2 GPUs with tensor parallelism in SGLang and
in vLLM, a replica per GPU, and very large GGUF mixtures of experts with their experts in RAM. Training across several
GPUs with FSDP used more memory than its plan there; the plan now counts FSDP's fp32 copies and gathered layers, and
training across GPUs stays in beta ([Several GPUs](../build/training-recipes.md#several-gpus)).

### Weights on other machines

An engine on another machine pulls adapters from the coordinator and base weights from wherever Storage keeps them,
never from Hugging Face. With a bucket, it reads each file on a link the coordinator signs; with a folder, through the
coordinator. It keeps a working copy under `engines/` in `MINIBRAIN_HOME`, checks every file's size and SHA-256, and
removes copies of models the coordinator no longer has.

While it fetches, **Infrastructure** and **Models** say "Fetching weights" and the engine logs progress every 30
seconds. A `/v1` call meanwhile waits up to 5 seconds, then gets a 503 with `Retry-After: 10` saying how far the fetch
is. A failed fetch says so and loads nothing. A copy larger than the free space on that disk does not start: the
engine reads Disk full until there is room, then copies.

## When an engine fails

minibrain records why and keeps what the engine printed. The reason shows on the model's status ("Down · Out of
memory"), its **Monitoring** tab, the machine's sheet under **Infrastructure › Machines**, and **Home › Health**. Each
has the engine's log and, while the failed engine still runs, **Retry**, which reloads it within about 10 seconds.
**Retry** needs the Builder role.

| Reason | What happened | Do |
|---|---|---|
| Out of memory | The engine ran out of memory loading or answering | Deploy a smaller or quantized base, stop other models on the machine, or use a pool with more memory |
| Stopped by the system | The operating system sent SIGKILL, most often for lack of memory | As for out of memory |
| Weights missing | A weight file is missing or unreadable on that machine | **Download again** on the base model's page, then **Retry** |
| Could not fetch weights | The machine could not copy the weights | Check it reaches the coordinator or bucket, then **Retry** |
| Disk full | The machine has no disk space for the weights; the message says how much more the copy needs and where | Free space there: the copy goes on by itself within 15 seconds, keeping the files it has, or **Retry** |
| Port in use | Another process listens on the engine's port | Stop it, or restart minibrain on that machine, then **Retry** |
| Can't run here | A package or engine is missing, or the engine's certificate was refused; the message names it | Install it there, or deploy to another pool |
| Did not start in time | Still loading after 30 minutes | A slow disk or a model too large: deploy a smaller base or to a faster pool. If it finishes later, it serves |
| Stopped responding | No sign of life for 2 minutes, so minibrain stopped it | Nothing: it starts again. If it repeats, read the log's last lines |
| Crashed | The process exited with another code or signal | Read the log, fix the cause, then **Retry** |

### What is kept

- minibrain keeps the exit code or signal, one line saying what happened, and the last 50 lines printed; the last line
  that names a cause decides the reason. It keeps the last 5 failures per model and pool, for 7 days.
- The whole output is the engine's log, up to 1 MB plus the 1 MB before it, under `worker/engine-logs/` in the
  machine's `MINIBRAIN_HOME`. It goes to the coordinator on failure; `GET /api/compute/engines/{engine_id}/log` reads
  it.

### Restarts and health checks

- An engine whose process exits starts again after 1 to 30 seconds, reading "Restarting after a failure" meanwhile. One
  that cannot load its model stays failed until **Retry**, so a model that does not fit is not loaded again and again.
- An SGLang or vLLM server that exits twice before it is ready fails its engine with the reason from its last lines,
  such as "Out of memory" for a KV cache with no room, instead of restarting while the model reads as loading. Out of
  memory at start never falls back to `transformers`, which would not keep to the engine's GPU share.
- Engines that share a GPU start one at a time: one waits until the other is ready or has failed, so SGLang and vLLM
  never size themselves while another engine is still taking memory on that GPU.
- Every engine marks a file every 5 seconds; its worker stops it after 2 minutes without a mark.
- Stopping an engine ends its SGLang or vLLM server and every process under it, whether the engine is loading,
  restarting or serving. Each of them carries its worker's mark, and before a worker starts an engine it ends any marked
  process no running engine of its own owns, such as one left by an engine that was killed, so a GPU is never held by
  an engine that is gone. A stop during loading is logged as a stop, never as a failure or a fall back to
  `transformers`.
- Before an SGLang or vLLM engine says it is ready, it sends its server one short call, so any work the server does
  on its first call happens while the model still reads as loading. It writes how long that took to its log and to
  the output of `minibrain serve` or `minibrain worker`, such as
  `minibrain: SGLang answered its first call for qwen3-0.6b in 0.3 s`.
- A gateway stops sending to an engine that refuses connections, or that has not started a streamed answer within 60
  seconds, and tries another replica; the engine gets calls again once its health check passes. A stream silent for 60
  seconds ends with an error, so a stuck engine never holds a caller.
- A model whose engines all failed is one problem under **Health**: "Support triage v3 · Out of memory".

## When the coordinator is down

| Part | Does |
|---|---|
| UI, `/api`, new jobs, deploys, API key changes | Wait for the coordinator |
| The gateway, worker and engines of `minibrain serve` | Keep running while the supervisor restarts the coordinator; the gateway answers from its last configuration |
| Standalone gateways | Serve from their saved configuration; keep up to 10,000 request log entries and send them when the coordinator is back, in batches of at most 500 entries and about 16 MiB |
| Upstream routes, `/v1/feedback`, retrieval | Need the coordinator: routes answer 502, feedback 503; a model that must search its documents answers 503 with `Retry-After`, one that may answer without them does |
| Engines on other machines | Keep serving; an adapter not loaded yet waits |
| On demand models that are unloaded | Cannot load: a call to one gets a 503 at once |
| Workers on other machines | Keep running their jobs, retry the coordinator at most every 30 seconds, and send the jobs' events later |
| Jobs the coordinator runs: downloads, imports, SQL, reference models | Stop with it and are retried |
| Jobs on `minibrain serve`'s worker | Keep running, and send their events when the coordinator is back |

## An engine joins

<img class="dark:sl-hidden" src="../diagrams/serving-engine-joins.svg" alt="An engine joins: on another machine it first gets a certificate from the coordinator; it announces itself, gets its pool's call token, gateways get a snapshot with it, it fetches and checks its weights, then announces every 10 seconds; after 30 seconds without one it leaves routing">
<img class="light:sl-hidden" src="../diagrams/serving-engine-joins-dark.svg" alt="An engine joins: on another machine it first gets a certificate from the coordinator; it announces itself, gets its pool's call token, gateways get a snapshot with it, it fetches and checks its weights, then announces every 10 seconds; after 30 seconds without one it leaves routing">

An engine that has not heard from the coordinator yet answers 503. The call token and the certificate:
[Engines answer only gateways](../operate/network.md#engines-answer-only-gateways) and
[Engine TLS](../operate/network.md#engine-tls). How machines join: [Add machines](../install/machines.md).
