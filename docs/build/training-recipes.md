---
title: Recipes and memory
description: Training presets and settings, how a run is fitted to a machine's memory, the devices it trains on, and the API.
sidebar:
  order: 12
---

A recipe is a run's settings: the values for LoRA (the small adapter trained on top of the base) and the optimiser,
and a memory plan that fits the run to the machine that trains it. Starting a run: [Train a version](training.md).

:::note[At a glance]
- The presets suit most runs; this page is for changing them.
- A plan stays under 85% of the machine's memory. When nothing fits, the run does not start.
:::

## Presets

The Train page's **Training** panel offers **Fast**, **Balanced** and **Best**, and **Custom** for your own values.

<img class="dark:sl-hidden" src="../assets/screenshots/train-parameters-light.webp" alt="The Training panel on Balanced with its parameters open: Adapter, Optimisation, Sequence, Memory, Evaluation and Reproducibility">
<img class="light:sl-hidden" src="../assets/screenshots/train-parameters-dark.webp" alt="The Training panel on Balanced with its parameters open: Adapter, Optimisation, Sequence, Memory, Evaluation and Reproducibility">

Each method has its own presets. Each cell is the LoRA rank, the learning rate and the epochs:

| Method | Fast | Balanced | Best |
|---|---|---|---|
| Supervised (SFT) | rank 8, 2e-4, 1 epoch | rank 16, 2e-4, 2 epochs | rank 32, 1e-4, 3 epochs |
| Full fine-tuning | 2e-5, 1 epoch | 1e-5, 2 epochs | 1e-5, 3 epochs |
| Preference (DPO) | rank 8, 1e-5, 1 epoch | rank 16, 5e-6, 1 epoch | rank 32, 5e-6, 2 epochs |
| Reinforcement (GRPO) | rank 8, 1e-5, 1 epoch | rank 16, 1e-5, 1 epoch | rank 32, 5e-6, 2 epochs |

Every preset shares the rest:

| Setting | Default |
|---|---|
| Alpha | 2 × rank |
| Dropout | 0.05 |
| Warmup | 5% of the steps |
| Schedule | Cosine |
| Weight decay | 0 |
| Max rows | All training rows |
| Batch and Accumulation | Automatic: an effective batch of 16 rows |
| Score every | Auto: held-out loss on up to 64 held-out rows, about every tenth of the run |
| Seed | 7 |

- Full fine-tuning has no adapter, so no rank, alpha, dropout or LoRA type. DPO uses a beta of 0.1. GRPO samples 4
  answers per prompt by default (2, 4, 8 or 16), each up to 256 tokens.
- A model's first run starts on Balanced. Later runs start from its last trained version with the same method: its
  preset when the values match one, otherwise **Custom**.
- **Show parameters** opens the groups Adapter, Optimisation, Sequence, Memory, Evaluation and Reproducibility. Under
  **Custom** every field is editable.
- Rank goes up to 64, the largest the serving engines load. The schedule is cosine, linear or constant.
- The same seed, data and settings train the same weights.

## Memory planning

Each run plans how the base fits the memory of the machine that trains it. These fields show their automatic choice,
such as "Automatic (QLoRA)", and can be set under **Custom**:

| Setting | Options | Automatic |
|---|---|---|
| LoRA type | LoRA: the base in 16-bit (bf16, or fp16 where the GPU lacks bf16) on GPUs, in 32-bit (fp32) on Apple GPUs and CPUs. QLoRA: the base in 4-bit NF4 | The fastest that fits |
| Checkpointing | Gradient checkpointing: less memory, about 25% slower | Off unless needed |
| Batch | 8, 4, 2 or 1 rows per forward pass; 1 on Apple GPUs | The largest that fits |
| Accumulation | Batches per optimiser step | 16 rows per step |
| Length, in tokens | 32 up to the base's context | The longest training example, rounded up to 16 and capped by the context |
| Machine | One machine of the pool to plan for | The online machine with the fastest plan |

The planner keeps the fastest plan whose estimated peak stays under 85% of the machine's memory: the largest single
GPU, the GPU-usable unified memory on Apple silicon, or RAM on a CPU. The optimiser is 8-bit AdamW where bitsandbytes
is installed (paged on NVIDIA), AdamW otherwise.

| Method | What the plan adds |
|---|---|
| Full fine-tuning | A gradient and two optimiser states for every weight: roughly four times the weights in bf16, eight in fp32 |
| DPO | Two answers per row, and a copy of the adapter as the reference |
| GRPO | The cache for generating answers, and the judge's weights when the judge is a reward |

- When nothing fits, the Train page says why, names the smallest plan and its memory, and does not start the run.
  Full fine-tuning that does not fit points to LoRA.
- The worker checks the plan against its own machine before it trains: it keeps it, plans again what you did not
  override, or fails with the reason when your overrides no longer fit.
- QLoRA needs bitsandbytes on an NVIDIA, AMD or Intel GPU: the `qlora` extra ([Python and uv](../install/python.md)),
  included in the Docker image.
- On Apple GPUs and CPUs every method runs in fp32 when it fits. Full fine-tuning there needs about 16 bytes per
  weight, so even a 0.6B base does not fit a 16 GB Mac.
- Quantized bases do not train ([Formats](models.md#formats)).

:::caution
The estimates were checked against LoRA runs on Apple silicon and CPU. QLoRA, NVIDIA, full fine-tuning, DPO and GRPO
estimates have not yet been checked against a run on an NVIDIA GPU: leave some headroom there.
:::

## Devices

The worker trains on the device PyTorch offers ([GPUs](../install/gpus.md)):

| Machine | Device | Precision | Use |
|---|---|---|---|
| NVIDIA, or AMD through ROCm | `cuda` | bf16, else fp16 | Production; every method, LoRA and QLoRA |
| Intel GPU | `xpu` | bf16, else fp16 | Every method, LoRA and QLoRA |
| Apple silicon | `mps` | fp32 | Development; one row at a time |
| Any other | `cpu` | fp32 | Small bases and smoke tests |

- On Apple GPUs, a run that fails or stops making steps (15 minutes for the first step, then the longer of 3 minutes
  and ten times the slowest step) restarts on the CPU.
- `MINIBRAIN_TRAIN_DEVICE` forces `cuda`, `xpu`, `mps` or `cpu`, with no fallback.
- A worker runs one GPU job at a time; `minibrain worker --gpus N` runs N.

## Training API

The Train page calls these endpoints. A script calls them with an API key whose **Agents (MCP)** is **Builder**, as a
bearer token ([Create a key with MCP access](../api/mcp.md#create-a-key-with-mcp-access)):

| Endpoint | Does |
|---|---|
| `GET /api/models/{name}/training-plan` | The plan: `level` (`fits`, `insufficient`, …), `minutes`, each option's memory, the defaults, and for DPO and GRPO what the method needs |
| `POST /api/models/{name}/versions` | With `"kind": "lora"`, starts the run and returns the new version |
| `GET /api/models/{name}/feedback/pairs` | Counts the preference pairs a DPO run would train on |

The first two take `method` (`sft`, the default, `full`, `dpo` or `grpo`) and the recipe fields: `strategy` (`lora` or
`qlora`), `checkpointing`, `micro_batch`, `grad_accum`, `seq_len`, `rank` (1 to 64), `alpha`, `learning_rate`,
`warmup` (0 to 0.5 of the steps), `scheduler`, `dropout`, `weight_decay`, `epochs`, `max_rows`, `eval_every`, `seed`,
`machine` and `pool`; DPO and GRPO also take `start_version`, and GRPO `generations`. `POST` also takes
`dataset_version_id` and `instructions`.

:::caution
A field left out takes the API's own default, which is not the Balanced preset: rank 16, learning rate 2e-4 (1e-5 for
full fine-tuning and GRPO, 5e-6 for DPO), 1 epoch, at most 3,000 rows.
:::

When nothing fits, or DPO has too few pairs, `POST` answers `409` with the Train page's sentence. A run that changes
the answers apps rely on answers `409` until sent again with `"breaking": true`.

```python title="train.py"
import os

import requests

BASE = "http://127.0.0.1:8000"
MODEL = "support-triage"
RECIPE = {"rank": 32, "learning_rate": 1e-4, "epochs": 3}
HEADERS = {"Authorization": f"Bearer {os.environ['MINIBRAIN_API_KEY']}"}

plan = requests.get(f"{BASE}/api/models/{MODEL}/training-plan", params=RECIPE, headers=HEADERS)
plan.raise_for_status()
print(plan.json()["level"], plan.json()["minutes"], "minutes")

run = requests.post(f"{BASE}/api/models/{MODEL}/versions", json={"kind": "lora", **RECIPE}, headers=HEADERS)
run.raise_for_status()
print("Training version", run.json()["number"])
```

These paths can change between releases: pin scripts to a minibrain version. **API reference**, in the menu under
your name, lists every endpoint.
