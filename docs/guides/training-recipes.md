---
title: Recipes and memory
description: Training presets and settings, how a run is fitted to a machine's memory, the devices it trains on, and the training API.
sidebar:
  order: 5
---

Every run has a recipe: the method, the LoRA and optimiser settings, and a memory plan that fits it to the machine
that trains it.
The presets cover most runs; this page is for when you want to change them. How to start a run:
[Train a version](training.md).

## Presets

The Train page's **Preset**, in its **Training** panel, offers three presets and **Custom**:

| Preset | Rank | Learning rate | Epochs |
|---|---|---|---|
| Fast | 8 | 2e-4 | 1 |
| Balanced | 16 | 2e-4 | 2 |
| Best | 32 | 1e-4 | 3 |
| Custom | Your values | Your values | Your values |

All presets share the rest of the recipe:

| Setting | Default |
|---|---|
| Alpha | 2 × rank |
| Dropout | 0.05 |
| Warmup | 5% of the steps |
| Schedule | Cosine |
| Weight decay | 0 |
| Max rows | All training rows |
| Batch and Accumulation | Automatic: an effective batch of 16 rows |
| Score every, in steps | Automatic: held-out loss on up to 64 held-out rows, about every tenth of the run |
| Seed | 7 |

Each method has its own presets, with the learning rates that suit it ([Pick a method](training.md#pick-a-method)):

| Method | Fast | Balanced | Best |
|---|---|---|---|
| Supervised fine-tuning (SFT) | rank 8, 2e-4, 1 epoch | rank 16, 2e-4, 2 epochs | rank 32, 1e-4, 3 epochs |
| Full fine-tuning | 2e-5, 1 epoch | 1e-5, 2 epochs | 1e-5, 3 epochs |
| Preference tuning (DPO) | rank 8, 1e-5, 1 epoch | rank 16, 5e-6, 1 epoch | rank 32, 5e-6, 2 epochs |
| Reinforcement fine-tuning (GRPO) | rank 8, 1e-5, 1 epoch | rank 16, 1e-5, 1 epoch | rank 32, 5e-6, 2 epochs |

Full fine-tuning has no adapter, so it has no rank, alpha, dropout or LoRA type. DPO uses a beta of 0.1. GRPO samples
4 answers per prompt by default (2, 4, 8 or 16), at temperature 1, each of up to 256 tokens or the task's answer
length when that is shorter.

- A model's first run starts from Balanced. Later runs start from its last trained version with the same method: its
  preset when the values match one, otherwise Custom with its values.
- **Show parameters** opens the groups Adapter, Optimisation, Sequence, Memory, Evaluation and Reproducibility. Fields
  can be edited under Custom; the selector then shows "N changed · Reset". Its last line links to this page and to
  [Splits](data.md#splits).
- Rank goes up to 64, the largest rank the serving engines load. The schedule is cosine, linear or constant.
- The same seed, data and settings train the same weights.

## Memory planning

Each run picks how the base fits the memory of the machine that trains it. The fields below show their automatic
choice, such as "Automatic (QLoRA)", and can be overridden under Custom.

| Setting | Options | Automatic |
|---|---|---|
| LoRA type | LoRA: the base in bf16 on GPUs (fp16 where the GPU lacks bf16), fp32 on the Apple GPU and CPU. QLoRA: the base in 4-bit NF4 with double quantisation, bf16 compute | The fastest that fits |
| Checkpointing | Off, or On: gradient checkpointing, less memory and about 25% slower | Off unless it is needed |
| Batch | 8, 4, 2 or 1 rows per forward pass; 1 on the Apple GPU | The largest that fits |
| Accumulation | Batches per optimiser step | 16 rows per step |
| Length, in tokens | 32 up to the base's context | The longest training example, rounded up to 16 tokens and capped by the context |
| Optimiser | Not a field | Where bitsandbytes is installed, paged 8-bit AdamW on NVIDIA and 8-bit AdamW on AMD and Intel GPUs; AdamW otherwise |

The planner estimates each option's peak memory and keeps the fastest one under 85% of the machine's memory: the
largest single GPU, the GPU-usable unified memory on Apple silicon, or RAM on a CPU. It counts the weights, the adapter
with its gradients and optimiser states, the activations, the logits for the loss, and a share for the runtime and
fragmentation. Each method adds its own parts:

| Method | What the plan adds |
|---|---|
| Full fine-tuning | A gradient and two optimiser states for every weight, in place of the adapter (8-bit states where bitsandbytes is installed): roughly four times the weights in bf16, eight times in fp32 |
| DPO | Two answers per row through the model, and a copy of the adapter as the reference |
| GRPO | The cache for generating a batch of answers, and the judge model's weights when the judge is a reward |

- Full fine-tuning that does not fit is refused, with LoRA as the way out. When it fits, the plan notes that it
  writes a new copy of every weight for the version, and warns when it needs more than 90% of the usable memory.
- The time estimate grows with the method: DPO about three times SFT on the same rows, GRPO about three times per
  answer sampled per prompt.

- The plan goes to the online machine with the fastest option, from the hardware each worker reports. **Machine**
  (under Memory) plans for one machine of the pool instead. When no worker has reported yet, the worker that takes
  the job plans on its own.
- When nothing fits, the Train page says why under **Pool** and in the **Summary**, naming the smallest plan, the
  memory it needs and what the machine has, and does not start the run.
- The worker checks the plan against its own machine before it trains. It keeps the plan when it fits, plans again
  whatever you did not override when it does not, and fails with the reason when your overrides no longer fit.
- QLoRA needs bitsandbytes on an NVIDIA, AMD or Intel GPU: the `qlora` extra ([Python and uv](../install/python.md)),
  included in the Docker image. On the Apple GPU or a CPU the plan says "QLoRA needs an NVIDIA GPU".
- On the Apple GPU and the CPU every method runs when it fits, in fp32. Full fine-tuning in fp32 needs about 16 bytes
  per weight before activations, so even a 0.6B base does not fit a 16 GB Mac; the plan says so and names LoRA.
- Quantized bases serve but do not train ([Formats](models.md#formats)).

:::caution
The estimates were checked against LoRA runs on Apple silicon and CPU. QLoRA, the NVIDIA estimates and the full
fine-tuning, DPO and GRPO estimates have not yet been checked against a run on an NVIDIA GPU, so leave some headroom
there.
:::

## Devices

The worker trains on the device PyTorch offers ([GPUs](../install/gpus.md)):

| Machine | Device | Precision | Use |
|---|---|---|---|
| NVIDIA, or AMD through ROCm | `cuda` | bf16, else fp16 | Production; every method, LoRA and QLoRA |
| Intel GPU | `xpu` | bf16, else fp16 | Every method, LoRA and QLoRA |
| Apple silicon | `mps` | fp32 | Development; one row at a time |
| Any other | `cpu` | fp32 | Small bases and smoke tests |

- On the Apple GPU, a run that fails or stops making steps (15 minutes for the first step, then the longer of 3
  minutes and ten times the slowest step so far) starts again on the CPU and stays there.
- `MINIBRAIN_TRAIN_DEVICE` forces `cuda`, `xpu`, `mps` or `cpu`, with no fallback.
- A worker runs one GPU job (training, scoring, judging or exporting) at a time; `minibrain worker --gpus N` lets it
  run N.

## Training API

The Train page calls these endpoints, which a script can call too:

- `GET /api/models/{name}/training-plan` returns the plan, each option's memory by part, the defaults, and for DPO and
  GRPO `method_facts`: the pairs and their minimum, the rewards, the answers per prompt, the judge, the versions a run
  can start from, and why the method cannot run when it cannot.
- `POST /api/models/{name}/versions` with `"kind": "lora"` starts the run and returns the new version with its
  `method` and `method_label`. It also takes `dataset_version_id`, `from_version` (the version the settings started
  from) and `instructions`. When nothing fits, or DPO has too few pairs, it answers 409 with the same sentence the
  Train page shows. A run that changes the answers apps rely on (the output contract) of a model that has been live
  answers 409 until it is sent again with `"breaking": true`, as **Train it anyway** does on the Train page.
- `GET /api/models/{name}/feedback/pairs` counts the preference pairs a DPO run would train on.

Both take `method` (`sft`, the default, `full`, `dpo` or `grpo`), `start_version` (DPO and GRPO: a ready LoRA version
to continue), `generations` (GRPO: 2, 4, 8 or 16), and the recipe fields `strategy` (`lora` or `qlora`; only
`full`, or none, with full fine-tuning), `checkpointing`, `micro_batch`, `grad_accum`, `seq_len`,
`rank` (1 to 64), `alpha`, `learning_rate`, `warmup` (a share of the steps, 0 to 0.5), `scheduler` (`cosine`, `linear`
or `constant`), `dropout`, `weight_decay`, `epochs`, `max_rows`, `eval_every` (steps), `seed`, `machine` and `pool`. A
field left out takes its default: rank 16, learning rate 2e-4 (1e-5 for full fine-tuning and GRPO, 5e-6 for DPO), one
epoch, at most 3,000 rows, and the rest as in [Presets](#presets).

Starting a run also takes an API key with **Agents (MCP)** set to **Builder**, as a bearer token
(`POST /api/models/{name}/versions`, [MCP server](../api/mcp.md#create-a-key-with-mcp-access)); the training plan and
the pairs count need a signed-in session. Sign in with a password account, then send the session cookie with every
call and the returned `csrf_token` as `X-CSRF-Token` on every POST, PUT, PATCH and DELETE. The account needs the
Builder role.

```python title="train.py"
import os

import requests

BASE = "http://127.0.0.1:8000"
MODEL = "support-triage"
RECIPE = {"rank": 32, "learning_rate": 1e-4, "epochs": 3}

session = requests.Session()
signed_in = session.post(
    f"{BASE}/api/auth/login",
    json={"email": os.environ["MINIBRAIN_EMAIL"], "password": os.environ["MINIBRAIN_PASSWORD"]},
)
signed_in.raise_for_status()
session.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]

plan = session.get(f"{BASE}/api/models/{MODEL}/training-plan", params=RECIPE)
plan.raise_for_status()
print(plan.json()["level"], plan.json()["minutes"], "minutes")

run = session.post(f"{BASE}/api/models/{MODEL}/versions", json={"kind": "lora", **RECIPE})
run.raise_for_status()
print("Training version", run.json()["number"])
```

These paths can change between releases: pin scripts to a minibrain version. Every endpoint is listed under **API
reference** in minibrain's account menu.
