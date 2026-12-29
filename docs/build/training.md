---
title: Train a version
description: Train a new version of a model on its data or feedback, follow the run, and read what the version keeps.
sidebar:
  order: 11
---

Training makes a new version of a custom model on one of your machines, then scores it the way v0 was scored. Nothing
live changes until you deploy it. This page starts where [Your first model](../get-started/first-model.md) ends: a
model with a dataset and a scored v0.

:::note[At a glance]
- Open the model, click **Train**, keep **Supervised (SFT)** and a preset, and click **Train vN**.
- Needs at least 10 rows. A failed attempt runs again, up to 3 attempts.
:::

<img class="docs-shot dark:sl-hidden" data-path="/models/banking-support/train" src="../assets/screenshots/train-light.webp" alt="Train version v2 of Banking support: the Method panel with Supervised (SFT) picked and the Task panel with the dataset version and the instructions, beside the Summary: estimated time, pool, GPU-hours, queue and the memory the run needs on the GPU">
<img class="docs-shot light:sl-hidden" data-path="/models/banking-support/train" src="../assets/screenshots/train-dark.webp" alt="Train version v2 of Banking support: the Method panel with Supervised (SFT) picked and the Task panel with the dataset version and the instructions, beside the Summary: estimated time, pool, GPU-hours, queue and the memory the run needs on the GPU">

## Start a run

Needs: the Builder role, and a model with a dataset of at least 10 rows.

1. Open the model and click **Train**. The page reads **Train version vN of** the model.
2. **Method**: keep **Supervised (SFT)**, or pick another ([Training methods](training-methods.md)).
3. **Data**: the dataset version to train on, the latest by default. Accepted feedback is added to it.
4. **Instructions**: the system prompt the version keeps. Its length shows in the base's tokens against its context.
5. **Training**: a preset, **Fast**, **Balanced** or **Best**, or **Custom**. **Show parameters** opens every setting
   ([Recipes and memory](training-recipes.md)).
6. **Pool**: **Automatic** lets any pool used for training take the job; a named pool holds it there.
7. Check the **Summary**: time, pool, GPU-hours, queue ("Starts now" or "N ahead") and memory needed against the
   machine's.
8. Click **Train vN**.

The version page opens on the run. **Train again**, in a version's menu on **Versions**, starts from that version's
settings and data; **Train from vN** on a dataset version starts from that data.

- **Train** is greyed out while the base downloads or when the dataset has too few rows; the tooltip says which. While
  the model has no dataset, **Add data** stands in its place and opens the model's **Data** page. On a quantized base
  **Train** opens on **Instructions only** ([Formats](models.md#formats)).
- A run that changes the answers apps rely on, such as the label set of a model that has been live, asks first:
  **Train it anyway**.
- Training runs on workers: `minibrain serve` starts one in the pool `local`, and GPU machines join with
  `minibrain worker` ([Add machines](../install/machines.md)). Only pools used for Any or Training take training jobs
  ([Pool use](deployments.md#pool-use)).

## When to train

v0 is the base with the model's instructions and a few examples from its data, untrained and deployable as it is.
Every trained version is compared with it.

:::tip
Try instructions first: the method **Instructions only** saves new instructions as a prompt-only version
(**Create vN**), scored in a minute ([Instructions only](training-methods.md#instructions-only)).
:::

- Train when the best prompt-only version misses the [deploy rule](evaluation.md#the-deploy-rule) or the target. On
  unchanged data a trained version is scored on v0's rows, so "+18.0 pts vs v0" is what training added.
- With fewer than 50 held-out rows, one row moves the score by several points, and the Train page warns. Add rows
  first.

A run trains on the training split of the dataset version you pick, plus the model's accepted feedback. Held-out rows
and test examples are never trained on.

## Pick a method

| Method | For | Learns from | Makes |
|---|---|---|---|
| Supervised (SFT) | The usual first step: answer like your examples | Training rows and accepted feedback | A LoRA adapter on the base |
| Full fine-tuning, beta | Large datasets where an adapter learns too little | The same rows as SFT | New full weights |
| Preference (DPO), beta | The kind of answer reviewers keep correcting | Preference pairs from accepted feedback, at least 20 | A LoRA adapter |
| Reinforcement (GRPO), beta | Raising the graders' score when they define a good answer | The dataset's prompts, scored by the graders | A LoRA adapter |

SFT is marked **Recommended**. The other three are under **More methods**, marked **Beta**: they work and are scored
like SFT, but their settings may change between releases. DPO and GRPO can **Start from** a ready LoRA version, such
as the live SFT one, and keep training its adapter.

How to run each, end to end: [Instructions only](training-methods.md#instructions-only),
[SFT](training-methods.md#supervised-fine-tuning-sft), [QLoRA](training-methods.md#qlora),
[Full fine-tuning](training-methods.md#full-fine-tuning), [DPO](training-methods.md#preference-tuning-dpo) and
[GRPO](training-methods.md#reinforcement-fine-tuning-grpo).

## What a run does

1. **Train vN** creates version N and a training job. The dataset cannot change or be deleted while the run lasts.
2. A worker takes the job, fetches the dataset version and the base, and plans how the run fits its memory.
3. It trains with Hugging Face's TRL and PEFT libraries. The loss is on the answer only; the prompt is built exactly
   as serving builds it. SFT and full fine-tuning also train on a 10% share of bundled general chats
   ([General instruction mix](training-recipes.md#general-instruction-mix)). DPO's reference is the base, or the version it started from. GRPO answers each prompt at
   temperature 1 and turns each grader's score into a reward.
4. The result is stored with the version, each file hashed with SHA-256: a LoRA adapter on every linear layer, or
   full weights in the base's precision.
5. The version is scored on the held-out rows and the test set ([Evaluation](evaluation.md)), then reads **Ready**.
   Deploying it is a separate step ([Deployments](deployments.md)).

### Same prompt in training and serving

A model answers best on the prompt it was trained on, so each training row starts with exactly the text the API sends
the engine for the same conversation: instructions, examples, earlier turns and the base's chat template with its
settings, such as thinking off. Then come the answer and the template's end of turn. A control token written in a
row's text, such as `<|im_end|>`, stays text in training as in serving
([Text in prompts](../operate/security.md#text-in-prompts)).

Some chat templates lay out a prompt that awaits an answer differently from a finished conversation. Training
follows serving:

- Gemma 4 opens an empty thought before the answer; training keeps it.
- Mistral 7B v0.3 and Mistral Nemo show the instructions only on the last user turn; training keeps them there.
- DeepSeek-R1 distills and Olmo 3 Think open a thought; training closes it with `</think>` before the answer.

minibrain's tests check every catalogue base whose template downloads without a licence (Llama 3 and Gemma 2 and 3
need one) on transformers, MLX, llama.cpp, SGLang and vLLM. A [rebase](models.md#rebase-onto-a-newer-base) runs the
same check on the new base first.

A request that sets `reasoning_effort` on a base that switches thinking, or that sends tools, changes the prompt, so
a version trained without them answers a prompt it was not trained on. `tool_choice: none` leaves the tools out.

### Multimodal bases

Gemma 4, and Gemma 3 from 4B up, load with image or audio encoders. minibrain trains and serves them on text: the
adapter covers the language model's linear layers, and the encoders stay as they are. The encoders still load, so the
memory plan counts them. Requests with images or audio are refused ([Chat completions](../api/chat-completions.md)).

## Follow the run

<img class="docs-shot dark:sl-hidden" data-path="/models/card-support/versions/1" src="../assets/screenshots/training-run-light.webp" alt="The Training panel of Card support v1: supervised fine-tuning on 790 rows, 110 of 110 steps in 4 min, 0.07 GPU-hours and $0.0806 on gpu-01 in local, and the loss chart with training and held-out loss over the learning rate, its warmup and the epochs">
<img class="docs-shot light:sl-hidden" data-path="/models/card-support/versions/1" src="../assets/screenshots/training-run-dark.webp" alt="The Training panel of Card support v1: supervised fine-tuning on 790 rows, 110 of 110 steps in 4 min, 0.07 GPU-hours and $0.0806 on gpu-01 in local, and the loss chart with training and held-out loss over the learning rate, its warmup and the epochs">

The version page's **Training** panel shows the step, elapsed time, time left, GPU-hours or cost so far, GPU memory
against the plan, and where it runs: pool, machine and GPU.

- The **Loss** chart draws training and held-out loss over the learning rate, with warmup and epochs marked. One line
  reads the curve, such as "Overfitting from step N: fewer epochs or more dropout may help". **Compare with** draws
  another version's loss behind it.
- A note names what changed against the version the run started from, such as "Same settings and data as v3".
- **Training** in the sidebar lists every run with its status, score, data, GPU-hours, duration and method. Tick runs
  to pause, resume, cancel, retry or delete them together.

### Compute, memory and cost

A training job's page has two panels once the run starts:

- **Compute**: the pool, machine and GPU (such as "gpu-a10 · gpu-01 · GPU 2"), elapsed time, time left, finish time,
  GPU-hours and cost. Elapsed time counts every attempt and leaves out time paused.
- **GPU memory**: use now against the plan, such as "31.2 GB of 34.0 GB planned", with a chart of the last hour,
  measured about every 15 seconds. Above the plan it turns amber: the run may run out of memory. A run on several
  GPUs shows its fullest GPU, since the plan is per GPU. Apple GPUs and CPUs report no memory per GPU, so they have
  no chart.

Cost is GPU-hours times the pool's price per GPU-hour, set under **Settings › Compute › Compute prices**. With no
price, GPU-hours stand alone. `GET /api/jobs/{job_id}/usage` returns the same figures.

### Why a queued job waits

A queued job's page lists, under **Where it can start**, each pool that could run it, with its online machines, the
free memory on the roomiest GPU, the memory the job needs, the jobs ahead and why it waits:

| Reason | Means |
|---|---|
| Would start here next | A worker is free and the run fits; it starts within seconds |
| Waiting for a GPU · 1 job ahead | The run fits, but workers are busy or other jobs go first |
| Needs 14 GB, 6.0 GB free (live model Fast Orchid v3 holds 8.0 GB) | No GPU has the room. It starts when that model is undeployed or a job ends |
| No worker online | No worker of the pool has checked in for 2 minutes ([Add machines](../install/machines.md)) |
| No online worker takes this kind of job | The pool's workers were started for other kinds of jobs |
| Used for serving only | The pool no longer takes training ([Pool use](deployments.md#pool-use)) |

The version page repeats the line for the closest pool, such as "Waiting for a GPU in pool gpu-a10 · 1 job ahead".

## Pause, cancel and retry

- **Pause**, on the **Training** panel or the job page, saves a checkpoint, stops the run and frees the GPU. A queued
  run pauses at once.
- **Resume** queues it again on the machine that holds its checkpoint, and it continues from that step. If that
  machine has left its pool, cancel and train again.
- **Cancel** stops the run, paused or not. The version reads **Cancelled**.
- A failed or cancelled version's page names the reason, with **View logs** and **Retry**. Job logs hide library
  output until **Show library output** is on.

Each of these is audited; the MCP tools `pause_job` and `resume_job` do the same.

An attempt that fails for a reason worth retrying, such as running out of memory, a crash or a worker that stopped
responding, runs again, up to 3 attempts. An attempt that runs past 24 hours fails and is not retried. A worker that
restarts hands its run back at once, and that attempt does not count
([When the worker stops](../install/machine-health.md#when-the-worker-stops)).

Checkpoints are saved every 50 steps and at least every 10 minutes. A retry continues from the last checkpoint, on
the machine that saved it. When that machine does not take the job within 5 minutes, any machine starts it again
from step 1.

## What a version keeps

| Part | Contents |
|---|---|
| Method | SFT, full fine-tuning, DPO or GRPO, with the pairs (DPO), the rewards (GRPO) and the version it continued |
| Recipe | Every setting, your overrides, the planned peak memory against the machine's, and the general instruction mix's name, version, SHA-256, share and rows ([Recipes and memory](training-recipes.md)) |
| Run | Rows trained on, time, final loss, measured peak memory, and rows longer than the sequence length |
| Lineage | Dataset version, base and its content hash, and the version the settings started from |
| Weights | The adapter or full weights, each file with its SHA-256 |
| Cost | GPU-hours: wall time × the GPUs used |
| Scores | Held-out and test set scores per grader, p50 and p95 latency, GPU time per 1M tokens |

The version's **Model card** puts this on one page, as Markdown or JSON, beside an AI bill of materials
([Supply chain](../operate/supply-chain.md)). Rows per label, and labels with few training rows, are on it only for a
model that picks labels: other models' expected answers are training data and never on the card.

**Export…**, in the version's menu, downloads safetensors files: either the adapter, which loads on the same base in
minibrain, vLLM or PEFT, or the merged model, which is the base with the adapter folded in. A full fine-tuned version
exports its own weights.

## Train on a new base

**Switch base**, under **Base and copies** on the model's **Settings** tab, moves a model to another base. Its next
version there is a prompt-only version, scored at once; train from it as above.

The live version keeps serving on the old base until a version on the new one is deployed. A model on a quantized
base shows **Move to** its full-precision format instead.

:::caution
Once a version on the new base is deployed, versions made on the old base stay as history and cannot be deployed.
:::

To move many models at once and compare each with its live version: [Rebase](models.md#rebase-onto-a-newer-base).
