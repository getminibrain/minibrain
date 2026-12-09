---
title: Train a version
description: Pick a training method, fine-tune a version on a model's data or feedback, follow the run and read what the new version keeps.
sidebar:
  order: 4
---

Training makes a new version of a custom model on one of your machines: usually a LoRA adapter fitted to its
dataset, or with the other methods new full weights, an adapter tuned on corrected answers, or an adapter rewarded by
the model's graders. The new version is then scored the way v0 was, so you can see whether training was worth it.
Nothing that is live changes until you deploy it. This page starts where [Your first model](../get-started/first-model.md) ends: a custom
model with a dataset and a scored v0.

## When to train

Every custom model starts with v0: the base model with the model's instructions and a few examples from its data. v0
has no weights of its own, is scored on the held-out rows as soon as the base is on the install, and can be deployed
as it is. Every trained version
is compared with it. A model started with **No data yet** has a v0 that is not scored until it gets test examples or a
dataset ([Start with no data](evaluation.md#start-with-no-data)).

- Try instructions first. On the Train page, the method **Instructions only** saves new instructions as
  a prompt-only version (**Create vN**), scored at once.
- Train when the best prompt-only version misses the model's [deploy rule](evaluation.md#the-deploy-rule), or breaks
  the contract too often. A trained version on unchanged data is scored on v0's held-out rows, so "+18 vs v0" is what
  the adapter added.
- With fewer than 50 held-out rows the Train page warns that one row moves the score by several points. Add rows to
  the dataset first; its held-out split grows with it.

A run trains on the training split of the dataset version you pick, plus the model's accepted feedback. Held-out and
test rows are never trained on.

## Pick a method

| Method | What it is for | Learns from | Makes |
|---|---|---|---|
| Supervised fine-tuning (SFT) | The usual first step: answer like your examples | The dataset's training rows and accepted feedback | A LoRA adapter on the base |
| Full fine-tuning | Large datasets where an adapter learns too little | The same rows as SFT | New full weights for the version |
| Preference tuning (DPO) | Fixing the kind of answer reviewers keep correcting | Preference pairs from accepted feedback | A LoRA adapter on the base |
| Reinforcement fine-tuning (GRPO) | Raising the score the graders give, when they say what a good answer is | The dataset's prompts, scored by the graders | A LoRA adapter on the base |

- **SFT** shows the model the right answer for each example and trains a small adapter on top of the frozen base. It
  is fast, needs little memory, and every version shares one loaded base when it serves.
- **Full fine-tuning** changes every weight of the base instead. It can learn more from a large dataset, but it needs
  several times the memory of LoRA (the planner counts a gradient and optimiser states for every weight, and refuses
  when the machine cannot hold them), each version stores a full copy of the weights, and it serves on its own
  rather than beside the other versions.
- **DPO** learns from pairs: the answer a reviewer accepted is preferred over the answer the model gave. A pair is
  accepted feedback whose right answer differs from the model's answer, such as a thumbs-down with a correction or a
  thumbs-up fixed in review ([Feedback](feedback.md)). Test examples are left out, so they stay unseen for scoring.
  A run needs at least 20 pairs.
- **GRPO** samples several answers per prompt, scores every answer with the model's graders (label accuracy, JSON
  field match, text similarity, and the judge where one is set) and learns from the better ones. It needs no
  corrected answers, only graders that reward what you want, and it is the slowest method: each step generates and
  scores 2, 4, 8 or 16 answers per prompt.

DPO and GRPO can **Start from** the base or a ready LoRA version, such as the SFT version that is live: the run keeps
training that version's adapter, and the result is still one adapter on the base. Every method is scored on the same
held-out rows and goes live only through the same [deploy rule](evaluation.md#the-deploy-rule).

## Start a run

Training needs the Builder role.

1. Open the model and click **Train** in its header. **Training › Train a model** asks "Train which model?" instead.
   **Train again** in a version's menu on **Versions** starts from that version's settings and data, and **Train from
   vN** on a dataset version starts from that data.
2. The form is four panels beside a **Summary**: **Method**, **Task** (data and instructions), **Training** and
   **Compute**. **Instructions only** trains nothing, so it shows only **Method** and **Task**. **Method**:
   **Supervised (SFT)**, marked **Recommended**, and **Instructions only** for a version without
   training. **More methods** shows **Preference (DPO)**, **Full fine-tuning** and **Reinforcement (GRPO)**, each
   marked **Beta**: they work and are scored like SFT, but their settings and limits may change between releases. It
   opens by itself when one of them is already picked, such as from **Train again**. Each card says what the method
   does and what it needs or costs. DPO shows how many **Preference pairs** the feedback holds and the minimum; GRPO
   shows its **Rewards** (the graders) and **Answers per prompt** with what they cost. Both have **Start from**.
3. **Task**, **Data**: a version of the model's dataset, latest first. With accepted feedback, the row says "This
   run adds N accepted feedback rows to" that version.
4. **Task**, **Instructions**: the system prompt. The new version keeps its own copy, and later versions start from it.
   The box grows with the text; its expand button opens a large editor with **Compare with current**, where **Done**
   keeps the changes and **Cancel** drops them. Below it, its length in the base model's tokens and the base's context
   window, such as "312 of 40,960 tokens"; "–" when the coordinator cannot count them, with the reason on hover.
5. **Training**: a preset card, **Fast**, **Balanced**, **Best** or **Custom**, each with what it sets and how long it
   takes. It starts on **Balanced** for the method; **Train again** starts from that version's settings instead.
   **Show parameters**, at the right of the panel's title, opens every setting
   ([Recipes and memory](training-recipes.md)).
6. **Compute**, **Pool**: **Automatic** lets any machine in a pool used for training take the job. A named pool holds
   the job to that pool and shows its fit and time ("fits 6.1 of 24 GB · ≈ 12 min") in the list. Pools used only for
   serving show "Not used for training".
7. Check the **Summary**: time, pool, GPU-hours, queue ("Starts now" or "N ahead") and the memory the run needs
   against what the machine has.
8. Click **Train vN**.

<img class="dark:sl-hidden" src="../assets/screenshots/train-light.webp" alt="Train version v2 of Banking support: the Method panel with Supervised (SFT) picked, the Task panel with the dataset version and the instructions, and the Training panel on Balanced, beside the Summary: estimated time, pool, GPU-hours, queue and the memory the run needs on the GPU">
<img class="light:sl-hidden" src="../assets/screenshots/train-dark.webp" alt="Train version v2 of Banking support: the Method panel with Supervised (SFT) picked, the Task panel with the dataset version and the instructions, and the Training panel on Balanced, beside the Summary: estimated time, pool, GPU-hours, queue and the memory the run needs on the GPU">

When **Train** is greyed out, its tooltip says why: the base is still downloading, the dataset has too few rows, or
the base is a quantized format that cannot be trained ([Formats](models.md#formats)). When the new version would
change the contract apps rely on, such as the label set of a model that has been live, the page asks you to confirm
it.

Training runs on workers. `minibrain serve` starts one on its own machine, in the pool `local`; GPU machines join
with `minibrain worker` ([Add machines](../install/machines.md)). Only pools used for Any or Training take training
and scoring jobs ([Pool use](deployments.md#pool-use)).

## What a run does

1. **Train vN** creates version N and a training job. The model's dataset cannot change or be deleted while the run
   lasts.
2. A worker takes the job, fetches the dataset version and the base, plans how the run fits its memory and trains.
3. It trains with TRL and PEFT. The prompt is built from the model's instructions and the base's chat template, the
   same way the API builds it ([Same prompt in training and serving](#same-prompt-in-training-and-serving)).
   - SFT and full fine-tuning (`SFTTrainer`): each answer in an example becomes one training row, with the
     conversation before it as the prompt, and the loss is computed on the answer only.
   - DPO (`DPOTrainer`): each pair is the prompt, the accepted answer and the model's answer. The reference is the
     base, or the version the run started from.
   - GRPO (`GRPOTrainer`): each prompt is answered several times at temperature 1, each grader turns every answer into
     a reward, and a judge model, when it is one of the graders, is loaded beside the model to score.
4. The result is stored with the version: a LoRA adapter on every linear layer, or for full fine-tuning the full
   weights with the tokenizer, in the base's precision (bf16 or fp16) even when training ran in 32-bit on a Mac or a
   CPU, each file hashed with SHA-256. The version moves to scoring: it answers the held-out
   rows and the test set, an adapter on the full-precision base and full weights on their own, decoding the way
   serving does ([Evaluation](evaluation.md)).
5. The version is ready. Deploying it is a separate step ([Deployments](deployments.md)).

### Same prompt in training and serving

A model answers best on the prompt it was trained on, so each training row starts with exactly the text the API sends
the engine for the same conversation: the instructions, any examples, the earlier turns and the base's chat template
with its settings, such as thinking off for the bases that switch it. Then comes the answer and the template's end of
turn. The loss is on the answer only.

Some templates lay out a conversation differently when it is the prompt than when it is history:

- Gemma 4 opens an empty thought before the answer only in the prompt. Training keeps it, as serving does.
- Mistral 7B v0.3 and Mistral Nemo show the instructions only in a prompt that ends on the user's turn. Training
  keeps them in the prompt, as serving does.
- DeepSeek-R1 distills and OLMo 3 Think open a thought in the prompt. Training closes it before the answer
  (`</think>`), so the answer comes back as the answer and not as reasoning.

Every base in the catalogue whose template can be downloaded without accepting a licence (Llama 3 and Gemma 2 and 3
need one) is checked in minibrain's tests on each change, on every engine: transformers, MLX, llama.cpp, and the
messages and template settings sent to SGLang and vLLM. A [rebase](models.md#rebase-onto-a-newer-base) runs the same
check on the new base's own template first.

A request that sets `reasoning_effort` on a base that switches thinking, or that sends tools, changes the prompt. A
version trained without them answers a prompt it was not trained on; `tool_choice: none` leaves the tools out of the
prompt on every engine.

### Multimodal bases

Some bases load with their image or audio encoders, such as Gemma 4 and Gemma 3 from 4B up. minibrain trains and
serves them on text: the LoRA adapter covers the linear layers of the language model only, and the encoders stay as
they are. The encoders still load, so the memory plan counts every parameter of the base, not only the language
model's. Requests with images or audio are not taken ([Chat completions](../api/chat-completions.md)).

:::caution
Training Gemma 4 has not yet been checked on an NVIDIA GPU.
:::

## Follow the run

The version page opens on the run. Its **Training** panel shows the progress, step, elapsed time, time left with the
clock time it should be done, what it has used so far (GPU-hours, or its cost when the pool has a price), its GPU
memory against the planner's estimate where the GPU reports it, and where it runs: the pool, the machine and the GPU
it holds. The loss chart takes the rest of the panel ([Compute, memory and cost](#compute-memory-and-cost)).
A finished run adds how long it took, its GPU-hours and its cost. While the job is queued, one line says where it is
closest to starting and why it waits, with a link to the job ([Why a queued job waits](#why-a-queued-job-waits)).

<img class="dark:sl-hidden" src="../assets/screenshots/training-run-light.webp" alt="The Training panel of Travel desk v1: 60 of 60 steps, how long it took, its GPU-hours, cost and machine, and the loss chart with training and held-out loss over the learning rate, its warmup and the epochs, above the version's scores against v0">
<img class="light:sl-hidden" src="../assets/screenshots/training-run-dark.webp" alt="The Training panel of Travel desk v1: 60 of 60 steps, how long it took, its GPU-hours, cost and machine, and the loss chart with training and held-out loss over the learning rate, its warmup and the epochs, above the version's scores against v0">

- The **Loss** chart draws training loss (raw or smoothed) and held-out loss over the learning rate, marking warmup
  and epochs. One line reads the curve: "Held-out loss still falling", "Held-out loss flattened at step N" or
  "Overfitting from step N: fewer epochs or more dropout may help". **Compare with** draws another trained version's
  loss behind it.
- A note under the figures names what changed against the version the run started from, or the live one, such as
  "Changed from Balanced: …" or "Same settings and data as v3".
- **Training** in the sidebar lists every run across your models with its status, score and change, dataset version,
  GPU-hours, duration and method. Search by model or job ID, and filter by model, status and method. Tick runs to
  pause, resume, cancel, retry or delete them together; each is audited.

### Compute, memory and cost

A training job's page has two panels once the run starts:

- **Compute**: where it runs (the pool, the machine and the GPU index, such as "rack · gpu-01 · GPU 2"), the elapsed
  time, the time left, when it should finish, its GPU-hours and its cost. Elapsed time counts every attempt and leaves
  out the time a run spent paused. Time left comes from the step rate the trainer reports, and the finish time and
  the estimated totals follow from it. A finished, failed or cancelled run shows its total time, GPU-hours and cost.
- **GPU memory**: what the run uses now against the training planner's estimate, such as "31.2 GB of 34.0 GB planned",
  with a chart of the last hour. The machine measures it about every 15 seconds on the GPUs the run holds; on a GPU
  shared with a live model, the memory that model holds is left out. Above the estimate the figure turns amber and says
  so, as the run may run out of memory. Once the run finishes, the panel shows the trainer's own peak against the
  estimate. Apple GPUs and the CPU report no memory per GPU, so there is no chart there.

Cost is GPU-hours times the pool's price per GPU-hour under **Settings › Compute › Compute prices**, at the price of
the pool the run ran in. With no price for that pool, the GPU-hours stand on their own. The **Training** list's
GPU-hours column counts every attempt the same way. `GET /api/jobs/{job_id}/usage` returns the same figures.

### Why a queued job waits

A queued job's page lists, under **Where it can start**, each pool that could run it: with **Automatic** every pool
used for training, with a named pool only that one. For each pool it shows the machines with a worker online, the free
GPU memory on the roomiest GPU beside live models and running jobs, the memory the job needs (the planner's smallest
workable run on that machine), the jobs it would take first, and why the job waits there:

| Reason | What it means |
|---|---|
| Would start here next | A worker there is free, the run fits, and no job is ahead; it starts within seconds |
| Waiting for a GPU · 1 job ahead | The run fits, but the workers are busy or other jobs go first |
| Needs 14 GB, 6.0 GB free (live model Fast Orchid v3 holds 8.0 GB) | No GPU there has the room; it names what holds the memory. It starts when that model is undeployed or a running job ends |
| No worker online | No worker of the pool has checked in for two minutes. Start one, or add a machine ([Add machines](../install/machines.md)) |
| No online worker takes this kind of job | The pool's workers were started for other kinds of jobs |
| Used for serving only | The job is pinned to a pool that no longer takes training ([Pool use](deployments.md#pool-use)) |

The progress panel and the version page repeat the line for the pool where the job is closest to starting, such as
"Waiting for a GPU in pool gpu-a100 · 1 job ahead" or "Pool local: needs 14 GB, 6.0 GB free (live model Fast Orchid
v3 holds 8.0 GB)". A job waiting to retry says "Retrying in 40 s". It is worked out when the page asks, from what
workers last reported, so it can lag a check-in behind.

## Pause, cancel and retry

- **Pause**, on the version's **Training** panel or the job page, saves a checkpoint at the current step, stops the
  run and frees its GPU. The version shows **Paused**. A run still waiting in the queue pauses at once.
- **Resume** queues a paused run again on the machine that holds its checkpoint, and it continues from that step. The
  job page and the version say "Resumed from step N". Checkpoints stay on that machine: if it has left its pool, or
  its pool no longer trains, Resume says so, and the way on is to cancel the run and train again.
- Anyone who can cancel a run can pause and resume it, and each is in the audit log. Tick several runs on
  **Training** or **Jobs** to pause or resume them together, or use the MCP tools `pause_job` and `resume_job`.
- **Cancel** stops the run, paused or not. The version then reads **Cancelled**, not Failed, on its page, in **Versions** and in the Models list ("v1 cancelled"). A failed or cancelled version shows a box at the top of its page with the reason, **View logs** and **Retry**.
- **Logs · job #N** in the version's menu on **Versions** opens the job page. Its logs hide library output until
  **Show library output** is on.
- An attempt that fails for a reason worth retrying, such as running out of memory, a crash, a restarted worker or a
  worker that stopped responding, runs again, up to three attempts in all; a resumed run gets three more. Checkpoints
  are saved every 50 steps and at least every 10 minutes, and an attempt on the machine that saved one continues from
  the last one instead of step 1, saying "Resumed from step N". An attempt that stops before its first checkpoint
  starts over.
- A retry of a run with a checkpoint goes back to the machine that holds it, when that machine is online in a pool
  still used for training. It waits there up to 5 minutes, through a worker restart or a busy GPU; the job page says
  "Pool gpu-a100: waiting for gpu-01, where its checkpoint is; any machine in 4 min". After that, or at once when the
  machine is offline or has left its pool, any machine takes it and it starts from step 1.
- An attempt that runs past 24 hours fails and is not retried.

## What a version keeps

| Part | Contents |
|---|---|
| Method | SFT, full fine-tuning, DPO or GRPO, with the pairs count and their SHA-256 (DPO), the rewards (GRPO) and the version it continued |
| Recipe | Adapter type, checkpointing, batch, accumulation, sequence length, rank, alpha, learning rate, warmup, schedule, dropout, weight decay, epochs, max rows, seed, optimiser, precision, device, your overrides, and the planned peak memory against the machine's |
| Run | Rows trained on, time, final training loss, measured peak memory, how many rows were longer than the sequence length, and whether the worker planned again |
| Lineage | Dataset version, base and its content hash, and the version the settings started from |
| Adapter or weights | Its files with their SHA-256 |
| Cost | GPU-hours: wall time × the accelerators used |
| Scores | Held-out and test set scores per grader, p50 and p95 latency, GPU time per 1M tokens |

The version's **Model card** puts this on one page, with a Training section and an Evaluation section against v0 and
the previous version. It downloads as Markdown or JSON, and each version also has an AI bill of materials
([Supply chain](../security/supply-chain.md)).

**Export…** in the version's menu downloads the adapter only, which loads on the same base in minibrain, vLLM or
PEFT, or the merged full model, the base with the adapter folded in, as safetensors. A full fine-tuned version exports
its own weights as they are. Every export carries its SHA-256, and the model card and AI bill of materials say which
method made the version.

A full fine-tuned version serves as its own engine on its own weights, on any engine a base runs on (SGLang, vLLM,
MLX or `transformers`), the way a different base model does: deploying it places that engine on a pool by the memory
its base needs, and calling `name@N` starts it when it is not deployed. Each full version holds a GPU's worth of
memory of its own, where LoRA versions share their base's engine, so keep the full versions you call to the few you
need. Deploying a LoRA version, or rolling back to one, moves the model back to its base's engine
([Engines](../reference/how-serving-works.md#engines)).

## Train on a new base

On the model's **Settings** tab, **Base and copies › Switch base** moves it to another base. New versions are made
on it, starting with a prompt-only version scored at once; then train as above. The live version keeps serving on the
old base until a version on the new base is deployed. Versions made on the old base stay as history and cannot be
deployed. Undeploying or deleting the model then waits for the engines of every base it used, the old one included,
to unload it. A model on a quantized base shows **Move to** its full-precision format instead, which downloads first.
To rebuild many models on a newer base at once and compare each with its live version, use a
[rebase](models.md#rebase-onto-a-newer-base).
