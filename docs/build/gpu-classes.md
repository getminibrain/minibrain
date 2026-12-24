---
title: GPU classes
description: Always on, Fixed or On demand decides how much GPU memory a deployment gets, whether it unloads to make room, and how it loads again.
sidebar:
  order: 19
---

A deployment's GPU class decides how much GPU memory each of its copies gets and whether it unloads to make room for
other models and jobs. You pick it under **GPU class** in the **Deploy** dialog; on a deployed model, open **Deploy**
again and pick another to change it. A change that keeps its engine's GPUs and size, such as Always on to On demand
with GPU sharing off, keeps the engine running; a new size or longest request restarts that engine only.

| Class | Gets | Sized | Unloaded to make room | Use it for |
|---|---|---|---|---|
| Always on | Whole GPUs, several with tensor parallelism when the model needs them | The whole GPU | Never | Models that must answer fast at any time |
| Fixed | A reservation on a shared GPU | The GB you set, at least its minimum | Never | Steady traffic on a GPU shared with others |
| On demand | A place on any GPU with room | Its minimum | Yes, least recently used first | Models called now and then |

The minimum is the least an engine starts in with room for one request at the deployment's longest request: the
model's weights, the slots SGLang and vLLM keep for 8 adapters of rank 64 (with the embeddings and output layer SGLang
adapts too), an engine overhead of 3.5 GB plus a sixteenth of the weights (the CUDA context, CUDA graphs and
activations), 0.5 GB for the engine's own buffers, and the KV cache of that request. What comes before the KV cache is
never less than weights × 1.2 + 0.5 GB, and the whole never less than 2 GB. The KV cache per token comes from the
model's config: layers × 2 × KV heads × head size × 2 bytes, or 4 bytes for an fp32 model. A Fixed size below the
minimum is refused with the minimum in the error, so a reservation that is accepted always starts: Qwen3 0.6B with a
longest request of 8,192 tokens needs at least 7.3 GB. The longest request, prompt and answer, is the model's context
unless you lower it; a longer request is refused with an error that names the limit. When the minimum fits no GPU of
the pool, the dialog offers the longest request that fits.

The dialog says what a size holds, from the version's training or evaluation data when it has some: for example
"12.0 GB: about 40 requests of a typical 210 tokens at once, or 1 of the longest 32,768. More wait in a queue." SGLang
and vLLM admit requests into the KV cache by their real length and queue the rest. The reservation is all the engine
uses on its GPU:

- vLLM starts with `--gpu-memory-utilization` of reservation ÷ the GPU's memory, since it counts its weights,
  activations, CUDA graphs and KV cache inside that share: 8 GB on an A100 80GB, which CUDA reports as 79.25 GB, is
  0.1009.
- SGLang starts with `--mem-fraction-static` of (reservation − engine overhead) ÷ the GPU memory free when it starts,
  as `nvidia-smi` reports it, since SGLang sizes its weights and KV cache from the free memory and keeps CUDA graphs and
  activations outside that fraction.
- Both start with `--context-length` or `--max-model-len` set to the longest request. llama.cpp takes the longest
  request as its context.
- Engines that share a GPU start one at a time, so none sizes itself while another is still taking memory there. An
  engine waiting for its turn logs "waits for another engine on GPU 0 to finish starting".

API: `POST /api/models/{name}/versions/{number}/promote` and `POST /api/models/{name}/deploy` take `gpu_class`
(`always_on`, `fixed` or `on_demand`), `memory_gb` for Fixed and `longest_request`. Left out, a deployed model keeps
its class and size, and a new one takes the pool's default.

## Rules

- Models on one base in one pool share one engine, and the engine takes the strongest class among them: Always on,
  then Fixed, then On demand. The model page says which model set it. The same base in another pool runs its own
  engine, of its own class.
- No overbooking: an Always on or Fixed deploy that does not fit beside the pool's other Always on and Fixed
  reservations is refused, with what holds the pool. Only On demand models wait and swap.
- A training run reserves its memory plan, and a scoring, judging or export job the model's weights × 1.2 + 0.5 GB.
  Jobs take free memory or unload On demand models, least recently used first, and never take memory from Always on
  or Fixed. A training run looks for room for its whole plan first, unloading if it must, and starts with a smaller
  plan in a GPU's free room only when no GPU can hold it. Otherwise jobs wait, and say what holds each GPU.
- An On demand model unloads another On demand model only when that one was used less recently.
- An On demand model loading for a request is never unloaded before it is ready: a job or model that needs its GPU
  waits for it, and unloads it once the waiting requests have their answers.
- A new deployment is Always on when its pool has a free GPU for it, otherwise On demand; the dialog says why.
- GPU sharing (`gpu_sharing`, off by default) is the Admin's switch: off, Fixed is not offered and On demand models take
  and swap whole GPUs; on, Fixed is offered and On demand models pack onto shared GPUs
  ([Share GPUs](../install/gpus.md#share-gpus)).
- Copies of one deployment never share a GPU.
- On Macs and CPU-only machines the same classes apply to the machine's memory budget: Always on and Fixed reserve
  their memory and are never unloaded ([RAM on a machine with no GPU](../install/gpus.md#ram-on-a-machine-with-no-gpu)).

## When an On demand model loads

An On demand model is unloaded only when placement needs its GPUs for other work: another model, a request for an
unloaded model, or a GPU job. Always on and Fixed models are never unloaded.

- Its engines finish the answers they have started, for at most 2 minutes, then stop, and placement gives their GPUs
  to the work that asked. Every copy unloads.
- The model then reads **Unloaded · loads on the next request**, with **in about N s** once it has loaded on request
  before: the time its last load took. It is not down: no Health problem, no notification, no outage in Monitoring.
- A request to it waits while it loads, then gets its answer, streamed or not. Requests that arrive during a load,
  through any gateway, wait for that same load. It loads one copy first and its other replicas once that copy is
  ready.
- It does not load again while the job or model it was unloaded for still waits for its GPU: a request waits until
  that work has started, then for the load, so a model is never loaded only to be unloaded again. If the wait runs
  out first, the error says what holds the GPU, such as "it is waiting for a GPU held by a training or scoring job".
- A request waits the whole **Wait for a model to load** policy (`load_hold_minutes`, 5 minutes by default, under
  **Settings › Network**), also when a copy it waited for stops before answering; a change to the policy reaches
  requests already waiting within about a second. Then the gateway
  answers 503 with `Retry-After: 30` and an OpenAI error,
  `code: model_load_timeout`, that says what the load waits for. A load that fails answers 503 with
  `code: model_load_failed` and the reason.
- The model's **Activity** has one line for each unload, with the reason, and one for each load, with its time to
  ready. **Loads on request**, on the model's **Monitoring** tab, lists every load with its time to ready and outcome.

```json
{"error": {"message": "support-triage did not finish loading within 5 minutes: it is waiting for a GPU held by an Always on model; try again in 30 s (request 4f0c…)",
           "type": "server_error", "param": null, "code": "model_load_timeout"}}
```

The OpenAI SDKs retry a 503 and honour `Retry-After`. A client timeout shorter than the wait ends the call before the
gateway does: the OpenAI Python SDK waits 10 minutes by default.

## Where to see it

**Infrastructure › Machines › machine** shows each GPU as a bar of what holds it, with each model's class and GB, each
job's GB and the free GB; under the bars, what waits in the pool with the reason, and the latest unloads and loads,
each one line such as "Unloaded Ops classifier, the least recently used on-demand model, to load Card support".

## Example

A machine with two 48 GB GPUs gives out 43.2 GB of each, with GPU sharing on.

| Deployed | Class | Lands on | Holds |
|---|---|---|---|
| Support triage, 8B | Always on | GPU 0, whole | 43.2 GB |
| Card support, 4B | Fixed, 16 GB, longest request 12,288 | GPU 1 | 16.0 GB |
| Ops classifier, 0.6B | On demand | GPU 1, beside Card support | 10.8 GB, its minimum |

GPU 1 has 16.4 GB free. A training run that plans 24 GB does not fit there and never touches GPU 0, so it unloads Ops
classifier, the least recently used on-demand model, and starts with 27.2 GB free. Ops classifier loads again on its
next request, once the run leaves it room.
