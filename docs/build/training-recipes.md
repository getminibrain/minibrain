---
title: Recipes and memory
description: Training presets and settings, how a run is fitted to a machine's memory, the devices it trains on, and the API.
sidebar:
  order: 13
---

A recipe is a run's settings: the values for LoRA (the small adapter trained on top of the base) and the optimiser,
and a memory plan that fits the run to the machine that trains it. Starting a run: [Train a version](training.md).

:::note[At a glance]
- The presets suit most runs; this page is for changing them.
- A plan stays under 85% of the machine's memory. When nothing fits, the run does not start.
:::

## Presets

The Train page's **Training** panel offers **Fast**, **Balanced** and **Best**, and **Custom** for your own values.

<img class="docs-shot dark:sl-hidden" data-path="/models/banking-support/train" src="../assets/screenshots/train-parameters-light.webp" alt="The Training panel on Balanced with its parameters open: rank, alpha and dropout under Adapter, then the learning rate, warmup, schedule, weight decay and epochs under Optimisation">
<img class="docs-shot light:sl-hidden" data-path="/models/banking-support/train" src="../assets/screenshots/train-parameters-dark.webp" alt="The Training panel on Balanced with its parameters open: rank, alpha and dropout under Adapter, then the learning rate, warmup, schedule, weight decay and epochs under Optimisation">

Each method has its own presets ([Training methods](training-methods.md)). Full fine-tuning, DPO and GRPO are in
beta, so theirs may change between releases. Each cell is the LoRA rank, the learning rate and the epochs:

| Method | Fast | Balanced | Best |
|---|---|---|---|
| Supervised (SFT) | rank 8, 2e-4, 1 epoch | rank 16, 2e-4, 2 epochs | rank 32, 1e-4, 3 epochs |
| Full fine-tuning | 2e-5, 1 epoch | 1e-5, 2 epochs | 1e-5, 3 epochs |
| Preference (DPO) | rank 8, 1e-5, 1 epoch | rank 16, 5e-6, 1 epoch | rank 32, 5e-6, 2 epochs |
| Reinforcement (GRPO) | rank 8, 1e-5, 1 epoch | rank 16, 1e-5, 1 epoch | rank 32, 5e-6, 2 epochs |

Every other field has the same default in every preset: [Training parameters](#training-parameters).

- Full fine-tuning has no adapter, so no rank, alpha, dropout or LoRA type. DPO uses a beta of 0.1. GRPO samples 4
  answers per prompt by default (2, 4, 8 or 16), each up to 256 tokens.
- A model's first run starts on Balanced. Later runs start from its last trained version with the same method: its
  preset when the values match one, otherwise **Custom**.
- **Show parameters** opens every field, grouped as below. Under **Custom** every field is editable.

## Training parameters

**Show parameters** on the **Training** panel lists these fields in six groups. The defaults are the Balanced preset
for supervised training (SFT); Fast and Best change only rank, learning rate and epochs ([Presets](#presets)). Full
fine-tuning trains every weight, so it has no Adapter group and no LoRA type.

Most runs need no change. When a run disappoints, the **Loss** chart on the version page says why, such as
"Overfitting from step N: fewer epochs or more dropout may help" ([Follow the run](training.md#follow-the-run)).
Change one field at a time, and compare the scores.

### Adapter

The adapter (LoRA) is the small set of weights a run trains on top of the base, which stays unchanged.

| Field | Default | Range | What it does | When to change it |
|---|---|---|---|---|
| Rank | 16 | 1 to 64 | How much the adapter can learn. Higher holds more detail and needs more memory | Raise for a large, varied dataset the model still gets wrong; lower for a small one or to save memory. Above 64 the serving engines cannot load it |
| Alpha | 2 × rank | 1 to 512 | How strongly the adapter's changes count against the base | Leave it following rank. Set it only to keep the same strength after changing rank by hand |
| Dropout | 0.05 | 0 to 0.3 | Hides a random part of the adapter's input at each step, so it cannot lean on a few features | Raise to 0.1 or more when held-out loss rises while training loss falls, on a small dataset |

### Optimisation

The optimiser updates the weights a little at each step: one step reads Batch × Accumulation rows.

| Field | Default | Range | What it does | When to change it |
|---|---|---|---|---|
| Learning rate | 2e-4 | 1e-6 to 1e-3, from a list | The size of each update | Lower, such as 1e-4, when the loss jumps around or rises. 1e-3 often diverges with LoRA. Full fine-tuning, DPO and GRPO need far lower rates: their presets set them |
| Warmup | 5% of the steps | 0% to 50% | Ramps the learning rate up from 0 over the first steps, so early, noisy updates stay small | Raise a little when the loss jumps at the start. 0% turns it off |
| Schedule | Cosine | Cosine, Linear, Constant | How the learning rate changes after warmup: cosine eases it down to near 0, linear lowers it in a straight line, constant keeps it fixed | Cosine suits most runs |
| Weight decay | 0 | 0 to 0.2 | Pulls the adapter's weights slightly toward zero at each step | A small value, such as 0.01, when the run overfits |
| Epochs | 2 | 1 to 10 | Passes over the training rows. More fits your data closer | Raise when the loss is still falling at the end. Past 4 the model starts to memorise its rows |
| Max rows | All training rows | 10 to all | How many training rows the run reads | Lower for a quick trial. Under 200 rows is fine for a smoke test, weak for a release |
| General mix | 10% | 0% to 50% | The share of the rows trained on that come from the bundled general instruction set, so the model keeps answering in plain chat ([General instruction mix](#general-instruction-mix)). SFT and full fine-tuning only | Lower, or 0% to turn it off, when the model must only ever answer the task. Raise when a chat model loses its everyday answers after training |
| Batch | Automatic: the largest that fits; 1 on Apple GPUs | Automatic, 1, 2, 4, 8 | Rows the GPU reads at once | Lower when the run runs out of memory. It changes speed and memory; with Accumulation raised to match, the model learns about the same |
| Accumulation | Automatic: 16 rows per step | Automatic, 1, 2, 4, 8, 16, 32 | Batches added up before each update | Raise for steadier, fewer steps; lower for more steps on a small dataset |

### Sequence

| Field | Default | Range | What it does | When to change it |
|---|---|---|---|---|
| Length | Automatic: the longest example, rounded up to 16 tokens | 32 tokens up to the base's context | The longest row the run reads, in tokens. Longer rows are cut, and the cut part is not learned | Lower to save memory when a few rows are far longer than the rest |

### Memory

These fields change how the run fits the machine, not what the model learns ([Memory planning](#memory-planning)).

| Field | Default | Range | What it does | When to change it |
|---|---|---|---|---|
| Machine | Any: the online machine with the fastest plan | Any, or one machine of the pool | The machine the plan fits the run to | Pick one when the pool mixes GPUs and the run should fit a particular one |
| LoRA type | Automatic: the fastest that fits | Automatic, LoRA, QLoRA | LoRA keeps the base in 16-bit on GPUs, 32-bit on CPUs, and on Apple GPUs 32-bit, or 16-bit where that does not fit; QLoRA holds it in 4 bits, in about a third of the memory, a little slower | QLoRA when the base does not fit otherwise. It needs an NVIDIA, AMD or Intel GPU ([QLoRA](training-methods.md#qlora)) |
| Checkpointing | Automatic: off unless needed | Automatic, On, Off | Gradient checkpointing works out intermediate results again instead of storing them: less memory, about 25% slower | On when the run does not fit; Off when it fits and speed matters |

### Evaluation

| Field | Default | Range | What it does | When to change it |
|---|---|---|---|---|
| Score every | Auto: about every tenth of the run | Auto, or 10 to 5,000 steps | How often the run measures held-out loss, on up to 64 held-out rows, for the **Loss** chart. The version's score always uses every held-out row | Lower for a finer chart on a short run; each check costs a little time. Raise on a long run |

### Reproducibility

| Field | Default | Range | What it does | When to change it |
|---|---|---|---|---|
| Seed | 7 | 0 to 2,147,483,647 | Fixes the run's random choices. The same seed, data and settings train the same weights | Change it to check that a better score is not luck: train twice with two seeds and compare |

## General instruction mix

A model trained only on one task can lose some of what its base knew: asked anything else, it answers in the task's
format or worse. SFT and full fine-tuning runs therefore add a small share of everyday questions and answers to the
dataset's rows. DPO and GRPO do not: DPO learns from a chosen and a rejected answer to the same input, and the mix has
no rejected answers; GRPO rewards answers with the model's graders, which cannot score a general question. Both start
from the base or an SFT version at a far lower learning rate, and DPO stays close to its reference, so they forget
little.

| | |
|---|---|
| Set | `general-chat` version 1: 2,798 single-turn English chats, each the best-rated answer to a person's question |
| Source | [OpenAssistant/oasst2](https://huggingface.co/datasets/OpenAssistant/oasst2) at commit `179dd21`, human-written and reviewed |
| Licence | Apache-2.0 ([Third-party notices](../operate/supply-chain.md#third-party-notices)) |
| SHA-256 | `e3fa561232b1017e55a17d44b99c7d78dcfb5fa30769cbb334e2accfcb001984` |
| Where | Bundled with minibrain (`minibrain/tasks/general_mix/general-chat-1.jsonl`, 3.3 MB, about 1.2 MB in the wheel), so it works air-gapped |

The rows were kept when reviewers passed them in English with no spam, personal data or hateful or sexual content
flags, and the answer was the top-ranked one, rated at least 0.5 for quality; answers that name another assistant or
link to a website, and any question that the [general ability](evaluation.md#general-ability) set asks, were left out
(`scripts/build_general_mix.py`).

- **Share**: General mix is the share of all rows trained on, so at 10% a run on 900 dataset rows adds 100 general
  rows (1,000 in all), at most the whole set. 0% turns it off.
- **Sampling**: the run's seed shuffles the set, and the run takes rows in that order. A row whose whole chat is
  longer than the run's sequence length is skipped, so a run on short rows mixes in short chats and may take fewer
  than the share; the job and the version record how many it trained on. The same seed, data and settings take the
  same rows.
- **Prompt**: a general row is the question and the answer in the base's chat template, without the model's
  instructions, so it never teaches the task's answer format.
- **Never scored**: general rows join the training rows only. The held-out rows, the test examples and the held-out
  loss come from your dataset alone.
- **Recorded**: the version's recipe keeps `general_share` and `general_mix` (name, version, SHA-256, source, licence,
  share and rows). The job page shows "N train (M general)", and the model card and the
  [AI bill of materials](../operate/supply-chain.md#ai-bill-of-materials) name the set. A worker on a release with
  another set refuses the run rather than train on different rows.

## Memory planning

Each run plans how the base fits the memory of the machine that trains it. These fields show their automatic choice,
such as "Automatic (QLoRA)", and can be set under **Custom**:

| Setting | Options | Automatic |
|---|---|---|
| LoRA type | LoRA: the base in 16-bit (bf16, or fp16 where the GPU lacks bf16) on GPUs, in 32-bit (fp32) on CPUs, and on Apple GPUs in fp32, or fp16 where that does not fit. QLoRA: the base in 4-bit NF4 | The fastest that fits |
| Checkpointing | Gradient checkpointing: less memory, about 25% slower | Off unless needed |
| Batch | 8, 4, 2 or 1 rows per forward pass; 1 on Apple GPUs | The largest that fits |
| Accumulation | Batches per optimiser step | 16 rows per step |
| Length, in tokens | 32 up to the base's context | The longest training example, rounded up to 16 and capped by the context |
| Machine | One machine of the pool to plan for | The online machine with the fastest plan |

The planner keeps the fastest plan whose estimated peak stays under 85% of the machine's memory: the largest single
GPU, the GPU-usable unified memory on Apple silicon, or RAM on a CPU. The optimiser is 8-bit AdamW where bitsandbytes
is installed (paged on NVIDIA), AdamW otherwise and on several GPUs, where bitsandbytes' 8-bit optimiser does not run
under FSDP.

| Method | What the plan adds |
|---|---|
| Full fine-tuning | A gradient and two optimiser states for every weight: roughly four times the weights in bf16, eight in fp32. Across several GPUs every weight trains in fp32: 16 bytes a weight, shared out over the GPUs |
| DPO | Two answers per row, and a copy of the adapter as the reference |
| GRPO | The cache for generating answers, and the judge's weights when the judge is a reward |

- When nothing fits, the Train page says why, names the smallest plan and its memory, and does not start the run.
  Full fine-tuning that does not fit points to LoRA.
- On a machine with several NVIDIA GPUs, a run that fits no single GPU trains on the fewest of 2, 4 or 8 of them
  that hold it, sharded with FSDP, in beta ([Several GPUs](#several-gpus)).
- The worker checks the plan against its own machine before it trains: it keeps it, plans again what you did not
  override, or fails with the reason when your overrides no longer fit.
- QLoRA needs bitsandbytes on an NVIDIA, AMD or Intel GPU: the `qlora` extra ([Python and uv](../install/python.md)),
  included in the Docker image ([QLoRA](training-methods.md#qlora)).
- On Apple GPUs and CPUs every method runs in fp32 when it fits. Full fine-tuning there needs about 16 bytes per
  weight, so even a 0.6B base does not fit a 16 GB Mac.
- On an Apple GPU, supervised LoRA holds the base in fp16 when fp32 does not fit, and the adapter still trains in
  32-bit: a 16 GB Mac trains Qwen3.5 2B on rows of 2,048 tokens. In our tests on an M1 Pro, fp16 reached the same
  held-out loss as fp32, at the same speed. A step whose gradients overflow is skipped; five in a row restart the run on
  the CPU. Bases with image or audio encoders stay in fp32.
- Quantized bases do not train ([Formats](models.md#formats)).

### Several GPUs

A run trains on several GPUs of one machine only when no plan fits one GPU; a run that fits one never takes more.

:::caution[Beta]
Training on several GPUs is in beta. Its memory plan is calibrated on a few runs on NVIDIA A100s, and a LoRA run on a
mixture of experts without checkpointing used more memory than planned, so a run can still run out of memory where
the Train page says it fits. Serving across several GPUs is not affected.
:::

- FSDP shards the base's weights, the adapter and, for full fine-tuning, the gradients and optimiser states across
  the GPUs, so each GPU holds its share plus the activations of its own rows, four layers gathered at a time, the
  output layer and its gradient whole, and 1 GB for the GPUs' messages. The plan's memory is per GPU, and the Train
  page names it: "LoRA bf16 across 4 GPUs", with a Beta note under the memory gauge; the job's log reads "Training on
  4 GPUs, sharded with FSDP (beta)".
- FSDP keeps an fp32 copy of every weight it trains, so full fine-tuning across GPUs needs 16 bytes a weight (the
  weight, its gradient and two optimiser states, all fp32) shared out over the GPUs: no less in all than on one GPU.
  A 14B base takes 4 GPUs of 80 GB and is refused on 2.
- The planner tries 2, 4 and 8 GPUs, up to what the machine has, with LoRA or full fine-tuning. QLoRA and GRPO stay
  on one GPU, and so do AMD, Intel and Apple GPUs.
- Each step still reads 16 rows: the rows of every GPU count, so accumulation drops as GPUs are added.
- The job takes that many idle GPUs and waits for them, saying how many it needs. The worker starts one training
  process per GPU; only the first reports progress, saves the adapter or weights and its checkpoints, and pausing or
  cancelling stops them all.
- A base too large for every GPU of every machine in the pool is refused with what each GPU would need, the memory
  of each GPU, and, when its smallest plan is on one GPU, what the plan split over the machine's GPUs needs on each:
  "… needs about 84 GB, and A100 has 79 GB of GPU memory on each of its 2 GPUs (67 GB after 15% headroom). Split
  over 2 GPUs, it needs about 118 GB on each." Training across machines is not supported yet.

## Devices

The worker trains on the device PyTorch offers ([GPUs](../install/gpus.md)):

| Machine | Device | Precision | Use |
|---|---|---|---|
| NVIDIA, or AMD through ROCm | `cuda` | bf16, else fp16 | Production; every method, LoRA and QLoRA |
| Intel GPU | `xpu` | bf16, else fp16 | Every method, LoRA and QLoRA |
| Apple silicon | `mps` | fp32; fp16 for supervised LoRA that does not fit in fp32 | Development; one row at a time |
| Any other | `cpu` | fp32 | Small bases and smoke tests |

- On Apple GPUs, a run that fails or stops making steps (15 minutes for the first step, then the longer of 3 minutes
  and ten times the slowest step) restarts on the CPU.
- `MINIBRAIN_TRAIN_DEVICE` forces `cuda`, `xpu`, `mps` or `cpu`, with no fallback.
- A worker runs one GPU job at a time; `minibrain worker --gpus N` runs N.

## Training API

`POST /api/models/{name}/versions` with `"kind": "lora"` starts a run and returns the new version. A script calls it
with an API key whose **Agents (MCP)** is **Builder**, as a bearer token
([Start a training run](../api/management.md#start-a-training-run)). The Train page also reads
`GET /api/models/{name}/training-plan` for the plan: `level` (`fits`, `insufficient`, …), `minutes`, each option's
memory and the defaults. That route needs a signed-in session; a key gets 403.

The body takes `method` (`sft`, the default, `full`, `dpo` or `grpo`) and the fields above: `strategy` (`lora` or
`qlora`), `checkpointing`, `micro_batch`, `grad_accum`, `seq_len`, `rank` (1 to 64), `alpha`, `learning_rate`,
`warmup` (0 to 0.5 of the steps), `scheduler`, `dropout`, `weight_decay`, `epochs`, `max_rows`, `eval_every`, `seed`,
`general_share` (0 to 0.5, SFT and full fine-tuning; 0.1 when left out), `machine` and `pool`; DPO and GRPO also take `start_version`, and GRPO `generations`. It also takes
`dataset_version_id` and `instructions`. [Training methods](training-methods.md) has a call for each method.

:::caution
A field left out takes the API's own default, which is not the Balanced preset: rank 16, learning rate 2e-4 (1e-5 for
full fine-tuning and GRPO, 5e-6 for DPO), 1 epoch, at most 3,000 rows.
:::

When nothing fits, or DPO has too few pairs, it answers `409` with the Train page's sentence. A run that changes the
answers apps rely on answers `409` until sent again with `"breaking": true`.

```python title="train.py"
import os

import requests

BASE = "http://127.0.0.1:8000"
MODEL = "support-triage"
RECIPE = {"rank": 32, "learning_rate": 1e-4, "epochs": 3}
HEADERS = {"Authorization": f"Bearer {os.environ['MINIBRAIN_API_KEY']}"}

run = requests.post(f"{BASE}/api/models/{MODEL}/versions", json={"kind": "lora", **RECIPE}, headers=HEADERS)
run.raise_for_status()
print("Training version", run.json()["number"])
```

These paths can change between releases: pin scripts to a minibrain version
([Management API](../api/management.md)).
