---
title: Deployments
description: Put a version live on a pool, call versions by number, scale, move between pools and roll back.
sidebar:
  order: 18
---

A deployment makes one version of a model the answer to its API name, on one pool of machines. Every other version
stays callable by number.

<img class="docs-shot dark:sl-hidden" data-path="/models/banking-support" src="../assets/screenshots/deploy-light.webp" alt="The Deploy dialog for Banking support: version v1, the automatic pool on local, which needs 2.2 of 48 GB, one replica with room for 2, GPU class Always on, and the Deploy v1 button marked">
<img class="docs-shot light:sl-hidden" data-path="/models/banking-support" src="../assets/screenshots/deploy-dark.webp" alt="The Deploy dialog for Banking support: version v1, the automatic pool on local, which needs 2.2 of 48 GB, one replica with room for 2, GPU class Always on, and the Deploy v1 button marked">

## Deploy a version

Needs: the Builder role, and a ready version that meets the model's [deploy rule](evaluation.md#the-deploy-rule).

1. Open the model and click **Deploy**. The dialog picks the best-scoring version.
2. **Pool**: leave **Automatic**, or pick one. Each pool says whether the model fits: "Runs · 2.2 of 24 GB",
   "Too small", "No machine online".
3. **Replicas**: 1 unless you need more.
4. **GPU class**: Always on, Fixed or On demand; the dialog picks one for the pool and says why, and for Fixed and On
   demand what the memory holds ([GPU classes](gpu-classes.md)).
5. Click **Deploy vN**.

The model's status, under its name, reads **Deployed vN on local** once it answers. A version with no score deploys
too, unless the deploy rule needs one.

**Deploy vN** on a version's page, or on an **Evaluations** row, does the same for that version. A base model deploys
the same way under its own API name, from its "…" menu in **Models**.

## Call a version by number

`NAME` calls the live version. `NAME@N` calls version N, deployed or not:

```sh
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "support-triage@1", "messages": [{"role": "user", "content": "I was charged twice"}]}'
```

Pin an app to a version this way, or try a version before deploying it. A model that is not deployed answers its
plain name with `404` and names a version to call instead. Keys and calls: [API overview](../api/overview.md).

## Roll back

Deploy the earlier version: **Versions** › the version › **Deploy vN**. A version that was live before always
deploys again, whatever the deploy rule says. The one it replaces stays callable as `NAME@N`.

## Pools

A pool is a named group of machines. `minibrain serve` is the pool `local`; other machines join one with
`minibrain worker --pool NAME` ([Add machines](../install/machines.md)).

- **Automatic** picks `local` when the model fits there, otherwise the serving pool with the most memory left.
- A worker in the pool runs the model's engine. A worker started with `--no-serve` only runs jobs.
- A model stays on its machines while they are up, and moves only when one goes away.
- Each engine takes a port from its worker's `--engine-ports`. When no machine of the pool has one free, the status
  reads "Waiting for a free port on gpu-01": undeploy a model there or widen the range. The model starts on its own
  once a port frees.
- A model that is not deployed still answers the Playground and `NAME@N`: it loads on first call, takes only free GPU
  memory, never a live model's, and unloads after 15 idle minutes ([Try a base model](playground.md#try-a-base-model)).
- Picking a pool, rather than **Automatic**, pins the model, not only the deployed version. **Pool** in **Deploy**
  shows the pinned pool, or **Automatic** with where an unpinned model runs; picking **Automatic** removes the pin and
  keeps the model where it runs. While it is deployed there, every version tried in the Playground, in a base model's
  **Try** box or called as `NAME@N` on `/v1` loads in that pool only: with no room or no machine there it waits, or
  answers that it cannot start and names the pool; it never runs in another pool. A model on **Automatic**, and a
  model with no deployment, have no pin: a version loaded for trying runs in any pool that takes serving.

## On a CPU

When no online machine of the pool you deploy to has a GPU, and Discover offers a GGUF variant of the base, **Pool**
in **Deploy** adds "Runs faster on a CPU with llama.cpp" with a link to that variant, such as Qwen3 0.6B Q8_0.
llama.cpp runs GGUF weights faster on a CPU than `transformers` runs the full-precision ones. On a CPU the whole model
loads into RAM. When the base is too large for the GPUs of every pool and a GGUF variant fits them, the line reads
"Fits the GPUs of" the pool instead, such as Qwen3.6 35B A3B UD-Q4_K_XL on a 24 GB GPU. llama.cpp serves base models and
prompt-only versions, not trained weights, so a trained version gets no suggestion. To take it:

- A base model: add the variant from Discover and deploy it instead.
- A prompt-only version: **Switch base** to the variant ([Train on a new base](training.md#train-on-a-new-base)), then
  deploy the version made there.

The pool's machines need the `llamacpp` extra ([Add extras](../install/python.md#add-extras)); until one has it, the
line says so.

### Experts in RAM

A GGUF mixture of experts larger than its GPU still runs there: llama.cpp keeps the shared layers and the experts of
as many layers as fit on the GPU, and the experts of the first layers in RAM, as its `--n-cpu-moe` does. Only a few
experts work on each token, so this runs far faster than the CPU alone.

- minibrain picks how many layers keep their experts in RAM: the fewest that let the rest fit 80% of the GPU, at
  weights × 1.2 + 0.5 GB. A GPU shared with other engines gets the share it is granted.
- **Pool** in **Deploy** reads "Runs · experts partly in RAM", and the line under it says how many layers keep their
  experts in RAM.
- The experts in RAM, plus any table the model keeps there, must fit 85% of the machine's RAM. When they do not, or
  the shared layers alone do not fit the GPU, the pool reads **Too small** and says why.

## Replicas

A replica is one copy of the model on its own engine. The **Replicas** row says how many fit in the pool; asking for
more is refused. Change replicas on a live model under **Deployment › Replicas** on its **Settings** tab.

| Machine | Replicas it runs |
|---|---|
| NVIDIA GPUs | One per GPU, or per group of GPUs when the model is larger than one GPU: 8 on an 8-GPU machine, 4 of a model that takes 2 |
| Apple silicon, CPU, AMD or Intel GPUs | One |

- Replicas spread over the pool's machines first, one each, then take further GPUs of the same machines.
- A model larger than one GPU takes 2, 4, 8 or 16 GPUs of one machine per replica, split with tensor parallelism; that
  needs SGLang or vLLM there ([Models larger than one GPU](../install/gpus.md#models-larger-than-one-gpu)).
- A replica whose GPUs are busy waits for them, and the model's status says what holds them.

Start the pool's machines with `--zone` and replicas spread over zones, so losing one zone leaves the model up
([Zones](../install/machines.md#zones)).

## Move to another pool

In **Deploy**, pick another pool and click **Move to POOL**. The old pool keeps serving while the new one starts;
traffic switches once every new engine is ready, and the old engines stop about 10 seconds later.

- A new engine that fails to start, or a pool with no machine online for 5 minutes, rolls the move back. The status
  says why, and the model stays where it was.
- Deploying back to the old pool cancels the move; deploying to a third pool retargets it.
- A pool with less room keeps as many replicas as fit. Replicas cannot change until the move ends.

## Pool use

Each pool is used for **Any** work (the default), **Serving** or **Training**. Admins set it under
**Infrastructure › Machines** › the pool's menu › **Pool settings › Used for**, with an optional one-line
**Description** shown wherever the pool is picked.

| Used for | Deployments | Training and scoring jobs |
|---|---|---|
| Any | Placed here | Run here |
| Serving | Placed here | Never start here |
| Training | Never placed here | Run here |

- **Automatic** skips pools not used for serving; the Deploy dialog and the Train page grey them out and say why.
- Changing the use never stops work in progress: running engines keep serving and running jobs finish.
- A pool with queued jobs held to it keeps taking training until they start or are cancelled.
- Downloads, imports, checks, repairs and exports run on any pool.

## Routing

Gateways spread each model's requests over its replicas. Nothing to configure:

| Rule | What it does |
|---|---|
| Health | Ready replicas first, then loading ones. A failed request or health check takes a replica out for 10 seconds |
| Zone | Among ready replicas, the gateway's own zone first, when machines and gateways run with `--zone` |
| Least busy | New work goes to the replica with the fewest requests in flight |
| Sticky | By adapter (a version's trained weights), so it stays loaded; by prompt prefix for base models, so the engine reuses its KV cache, the prefix it has already read |
| Overflow | A sticky replica with 4 requests in flight hands new ones to a less busy replica |
| Failover | A failed request is tried on another replica at once |

A deployed name goes only to its own pool. `NAME@N` and the Playground use any replica of the base.
[How serving works](../reference/how-serving-works.md) covers gateways and engines.

## Undeploy

**Undeploy**, in the model's header or under **Deployment** on its **Settings** tab, takes the model off its pool.
Calls to its name fail at once; its versions and keys stay, and `NAME@N` still answers.

## Delete a version

**Delete vN**, in a version's "…" menu, removes its adapter, exports, scores and card, and cancels its running jobs.
Its jobs and request logs stay as history. Tick several on **Versions** to delete them together. v0 cannot be deleted:
every version is scored against it.

Deleting the live version undeploys the model first; the button reads **Undeploy and delete vN**. Over the API,
`DELETE /api/models/{name}/versions/{number}` answers `409` for the live version unless you pass `undeploy=true`.
