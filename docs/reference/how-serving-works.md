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

Gateways hold the routes, the current versions and API key hashes with their expiry. Deploying or rolling back a
version reaches them within about a second.

## The request path

<img class="dark:sl-hidden" src="../diagrams/serving-request.svg" alt="The request path: the app posts to a gateway with an API key; the gateway checks the key, picks an engine and calls it with the pool's call token; an engine without the adapter pulls it through its worker; the answer streams back, and the gateway sends request logs every 2 seconds">
<img class="light:sl-hidden" src="../diagrams/serving-request-dark.svg" alt="The request path: the app posts to a gateway with an API key; the gateway checks the key, picks an engine and calls it with the pool's call token; an engine without the adapter pulls it through its worker; the answer streams back, and the gateway sends request logs every 2 seconds">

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
- A full fine-tuned version has its own weights, so it runs as its own engine and takes a GPU like any base.
- Workers start and stop engines for the models deployed to their pool. `minibrain serve`'s worker serves the `local`
  pool; a coordinator started alone (`minibrain coordinator`) has no `local` pool for serving.

### GPUs per engine

The coordinator decides which GPUs each engine gets; the worker starts the engine on exactly those, with
`CUDA_VISIBLE_DEVICES` naming them ([Engines and jobs on one machine](../install/gpus.md#engines-and-jobs-on-one-machine)).

- How much of a GPU an engine gets follows its deployment's [GPU class](../build/gpu-classes.md).
- A model that fits one GPU takes one, and each replica of it takes a GPU of its own. A larger model takes 2, 4, 8 or
  16 GPUs of one machine, which needs SGLang or vLLM
  ([Models larger than one GPU](../install/gpus.md#models-larger-than-one-gpu)).

### Engines for trying

A call to a version that is not deployed, a base in the Playground, or a safety model starts an engine when no
replica serves it. The engine takes only free GPU memory and stops after 15 idle minutes
([Try a base model](../build/playground.md#try-a-base-model)).

### Which engines are tested

On real hardware, measured on 2 × NVIDIA A100-SXM4-80GB (driver 580, CUDA 13.4) in December 2026:

| Engine | Run on real hardware |
|---|---|
| `transformers` | Trained on CUDA (LoRA, QLoRA, full fine-tuning, GRPO and DPO) and served versions, on the host and in the CUDA Docker image |
| SGLang 1.0 | Served base and LoRA versions on an A100: 3 × 1,000 requests, 16 at a time, at 109 to 134 requests/s with no memory growth |
| vLLM 0.35.0 | Served LoRA versions and constrained JSON output on an A100, at 160 to 170 requests/s |
| MLX | Apple silicon, by hand |

Serving across several GPUs has run on real GPUs too: a model split over 2 GPUs with tensor parallelism in SGLang and
in vLLM, a replica per GPU, and very large GGUF mixtures of experts with their experts in RAM. Training across GPUs
stays in beta ([Several GPUs](../build/training-recipes.md#several-gpus)).

### Weights on other machines

An engine on another machine pulls adapters from the coordinator and base weights from wherever Storage keeps them,
never from Hugging Face. With a bucket, it reads each file on a link the coordinator signs; with a folder, through the
coordinator. It keeps a working copy under `engines/` in `MINIBRAIN_HOME`, checks every file's size and SHA-256, and
removes copies of models the coordinator no longer has.

A `/v1` call during the fetch waits up to 5 seconds, then gets a 503 with `Retry-After: 10`.

## When an engine fails

The reason shows on the model's status, such as "Down · Out of memory", with the engine's log and **Retry**, which
reloads the engine within about 10 seconds. **Retry** needs the Builder role.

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

The engine's whole output is its log, under `worker/engine-logs/` in the machine's `MINIBRAIN_HOME`. It goes to the
coordinator on failure; `GET /api/compute/engines/{engine_id}/log` reads it.

### Restarts and health checks

- An engine whose process exits starts again after 1 to 30 seconds, reading "Restarting after a failure" meanwhile. One
  that cannot load its model stays failed until **Retry**, so a model that does not fit is not loaded again and again.
- A gateway stops sending to an engine that refuses connections, or that has not started a streamed answer within 60
  seconds, and tries another replica; the engine gets calls again once its health check passes. A stream silent for 60
  seconds ends with an error, so a stuck engine never holds a caller.

## When the coordinator is down

| Part | Does |
|---|---|
| UI, `/api`, new jobs, deploys, API key changes | Wait for the coordinator |
| The gateway, worker and engines of `minibrain serve` | Keep running while the supervisor restarts the coordinator; the gateway answers from its last configuration |
| Standalone gateways | Serve from their saved configuration; keep up to 10,000 request log entries and send them when the coordinator is back |
| Upstream routes, `/v1/feedback`, retrieval | Need the coordinator: routes answer 502, feedback 503; a model that must search its documents answers 503 with `Retry-After`, one that may answer without them does |
| Engines on other machines | Keep serving; an adapter not loaded yet waits |
| On demand models that are unloaded | Cannot load: a call to one gets a 503 at once |
| Workers on other machines | Keep running their jobs, retry the coordinator at most every 30 seconds, and send the jobs' events later |
| Jobs the coordinator runs: downloads, imports, SQL, reference models | Stop with it and are retried |
| Jobs on `minibrain serve`'s worker | Keep running, and send their events when the coordinator is back |
