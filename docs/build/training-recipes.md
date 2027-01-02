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
- A model's first run starts on Balanced; later runs start from its last trained version with the same method.

## Training parameters

**Show parameters** on the **Training** panel lists these fields in six groups. The defaults are the Balanced preset for
supervised training (SFT); Fast and Best change only rank, learning rate and epochs ([Presets](#presets)).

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
| LoRA type | Automatic: the fastest that fits | Automatic, LoRA, QLoRA | LoRA keeps the base in 16-bit or 32-bit ([Devices](#devices)); QLoRA holds it in 4 bits, in about a third of the memory, a little slower | QLoRA when the base does not fit otherwise. It needs an NVIDIA, AMD or Intel GPU ([QLoRA](training-methods.md#qlora)) |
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
dataset's rows. DPO and GRPO do not: the mix has no rejected answers for DPO to learn from, and GRPO's graders cannot
score a general question.

The set is `general-chat` version 1: 2,798 single-turn English chats from
[OpenAssistant/oasst2](https://huggingface.co/datasets/OpenAssistant/oasst2), human-written and reviewed, with no spam,
personal data or hateful or sexual content flags. Its licence is Apache-2.0
([Third-party notices](../operate/supply-chain.md#third-party-notices)). It is bundled with minibrain, so it works
air-gapped.

- **Share**: General mix is the share of all rows trained on, so at 10% a run on 900 dataset rows adds 100 general
  rows (1,000 in all), at most the whole set. 0% turns it off.
- **Never scored**: general rows join the training rows only. The held-out rows, the test examples and the held-out
  loss come from your dataset alone.
- **Recorded**: the model card and the [AI bill of materials](../operate/supply-chain.md#ai-bill-of-materials) name the
  set, with its SHA-256 `e3fa561232b1017e55a17d44b99c7d78dcfb5fa30769cbb334e2accfcb001984`.

## Memory planning

Each run plans how the base fits the memory of the machine that trains it. LoRA type, Checkpointing, Batch,
Accumulation, Length and Machine ([Training parameters](#training-parameters)) show their automatic choice, such as
"Automatic (QLoRA)", and can be set under **Custom**.

The planner keeps the fastest plan whose estimated peak stays under 85% of the machine's memory: the largest single GPU,
the GPU-usable unified memory on Apple silicon, or RAM on a CPU.

| Method | What the plan adds |
|---|---|
| Full fine-tuning | A gradient and two optimiser states for every weight: roughly four times the weights in bf16, eight in fp32. Across several GPUs every weight trains in fp32: 16 bytes a weight, shared out over the GPUs |
| DPO | Two answers per row, and a copy of the adapter as the reference |
| GRPO | The cache for generating answers, and the judge's weights when the judge is a reward |

- When nothing fits, the Train page says why, names the smallest plan and its memory, and does not start the run.
  Full fine-tuning that does not fit points to LoRA.
- On Apple GPUs and CPUs every method runs in fp32 when it fits. Full fine-tuning there needs about 16 bytes per
  weight, so even a 0.6B base does not fit a 16 GB Mac.
- On an Apple GPU, supervised LoRA holds the base in fp16 when fp32 does not fit: a 16 GB Mac trains Qwen3.5 2B on rows
  of 2,048 tokens.
- Quantized bases do not train ([Formats](models.md#formats)).

### Several GPUs

A run trains on several GPUs of one machine only when no plan fits one GPU; a run that fits one never takes more.

:::caution[Beta]
Training on several GPUs is in beta: a run can still run out of memory where the Train page says it fits. Serving across
several GPUs is not affected.
:::

- The plan's memory is per GPU, and the Train page names the plan, such as "LoRA bf16 across 4 GPUs".
- Full fine-tuning across GPUs takes no less memory in all than on one GPU: a 14B base takes 4 GPUs of 80 GB and is
  refused on 2.
- The planner tries 2, 4 and 8 GPUs, up to what the machine has, with LoRA or full fine-tuning. QLoRA and GRPO stay
  on one GPU, and so do AMD, Intel and Apple GPUs.
- The job takes that many idle GPUs and waits for them, saying how many it needs.
- A base too large for every GPU of every machine in the pool is refused with what each GPU would need. Training across
  machines is not supported yet.

## Devices

The worker trains on the device PyTorch offers ([GPUs](../install/gpus.md)):

| Machine | Device | Precision | Use |
|---|---|---|---|
| NVIDIA, or AMD through ROCm | `cuda` | bf16, else fp16 | Production; every method, LoRA and QLoRA |
| Intel GPU | `xpu` | bf16, else fp16 | Every method, LoRA and QLoRA |
| Apple silicon | `mps` | fp32; fp16 for supervised LoRA that does not fit in fp32 | Development; one row at a time |
| Any other | `cpu` | fp32 | Small bases and smoke tests |

- On Apple GPUs, a run that fails or stops making steps restarts on the CPU.
- `MINIBRAIN_TRAIN_DEVICE` forces `cuda`, `xpu`, `mps` or `cpu`, with no fallback.
- A worker runs one GPU job at a time; `minibrain worker --gpus N` runs N.

## Training API

`POST /api/models/{name}/versions` with `"kind": "lora"` starts a run and returns the new version. A script calls it
with an API key whose **Agents (MCP)** is **Builder**, as a bearer token
([Start a training run](../api/management.md#start-a-training-run)).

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
