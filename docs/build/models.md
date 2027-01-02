---
title: Base models
description: Pick an open base model from the catalogue or import one, accept its licence, and rebase models onto a newer one.
sidebar:
  order: 9
---

A base model is the open model every version of a custom model builds on: its weights, tokenizer and chat template.
**Discover** lists a reviewed catalogue. An Admin downloads a format from it, or imports a model from Hugging Face,
a bucket or a folder on the server. Bases of any size run, from under a billion parameters to large mixtures of
experts.

:::note[At a glance]
- An Admin clicks **Download** in **Discover** and accepts the model's licence for the install.
- A model larger than one GPU splits across several GPUs of one machine; a GGUF mixture of experts can keep its
  experts in RAM instead ([Models larger than one GPU](#models-larger-than-one-gpu)).
:::

<img class="docs-shot dark:sl-hidden" data-path="/discover" src="../assets/screenshots/discover-light.webp" alt="Discover listing 93 catalogue models, Qwen3.5 9B first, each with its formats, parameters, context length and the memory to run and to train it on the local pool, under the search and Filters">
<img class="docs-shot light:sl-hidden" data-path="/discover" src="../assets/screenshots/discover-dark.webp" alt="Discover listing 93 catalogue models, Qwen3.5 9B first, each with its formats, parameters, context length and the memory to run and to train it on the local pool, under the search and Filters">

## Browse the catalogue

**Discover** lists instruct and chat models from approved publishers: Qwen, Google, Meta, Mistral AI, Microsoft, IBM,
NVIDIA, DeepSeek, OpenAI (gpt-oss), Allen AI, Hugging Face (SmolLM) and Z.ai (GLM). Each has a reviewed licence, an
architecture minibrain's engines serve, and safetensors weights.

| On a row | Means |
|---|---|
| The memory to run | On one GPU, or on each GPU when the model splits across several GPUs of one machine ([Models larger than one GPU](#models-larger-than-one-gpu)) |
| The memory to train | For the machine in the pool that would train it. It is labelled LoRA or QLoRA. LoRA trains a small adapter on top of the base. QLoRA does the same on a 4-bit copy of the base ([Memory planning](training-recipes.md#memory-planning)) |
| Task **Reasoning** | A hybrid reasoning model. Its thinking stays off unless a request asks for it ([Reasoning](../api/reasoning.md)) |
| Task **Tools** | A model whose function calls minibrain reads ([Tool calling](../api/tool-calling.md)) |
| **Offline**, beside the count | minibrain is offline: `MINIBRAIN_OFFLINE=1`, the Offline network policy, or no connection to Hugging Face. The list stays browsable. Downloads stop; importing from a bucket or a folder still works |

[getminibrain.com/models](https://getminibrain.com/models) lists the same estimates for each model, without a pool.

Gemma 4, and Gemma 3 from 4B up, train and serve on text only ([Multimodal bases](training.md#multimodal-bases)).

Qwen 4 (Qwen4 35B A3B) is served by the `transformers` engine until your vLLM or SGLang release supports it, so its
answers come much slower than from vLLM or SGLang. A release that supports Qwen 4 speeds it up with no change on your
side. It needs transformers 5.26 or later, as minibrain installs.

Qwen 4 has no GGUF variant until a llama-cpp-python release reads its tokenizer.

Mixtures of experts, such as Qwen3.6 35B A3B, Gemma 4 26B A4B and gpt-oss-20b, also come as GGUF variants from
Unsloth, pinned and hashed like every catalogue file, which llama.cpp serves on a GPU or on a CPU with enough RAM. On
a GPU too small for the whole model, llama.cpp keeps the experts that do not fit there in RAM
([Experts in RAM](deployments.md#experts-in-ram)). On a pool whose GPUs are too small for the other formats, or with no
GPU, the side sheet marks the variant that runs there **Suggested**.

The catalogue ships with each release. An Admin checks for a newer one under **Settings › Models › Model catalogue**
(**Check for updates**, or **Check every day**). The check reads `https://getminibrain.com/catalog/v2.json`
(`MINIBRAIN_CATALOG_URL` names another), never Hugging Face, and follows the Network policy. Entries that need a newer
minibrain release are left out until you upgrade.

## Models larger than one GPU

A base larger than one GPU splits across 2, 4, 8 or 16 NVIDIA GPUs of one machine, which needs SGLang or vLLM there
([Models larger than one GPU](../install/gpus.md#models-larger-than-one-gpu)). Training one is in beta
([Several GPUs](training-recipes.md#several-gpus)). A GGUF mixture of experts larger than its GPU runs on one GPU with
llama.cpp, with the experts that do not fit there in RAM ([Experts in RAM](deployments.md#experts-in-ram)). Across
several machines is not supported yet.

## Formats

| Format | Example | Use |
|---|---|---|
| Full precision | Full precision · BF16 | Trains and serves. Marked **Trainable** |
| Quantized | Quantized · Q8_0, Quantized · FP8 | Serves only: smaller and faster, slightly less accurate. Marked **Serve only** |

A model on a quantized base gets prompt-only versions: **Train** opens on **Instructions only**. GGUF, llama.cpp's
file format, is quantized too, and serves on llama.cpp.

## Download a catalogue model

Needs: the Admin role.

1. Open **Discover** and click **Download** on the model, or on one format in its side sheet.
2. Tick **I accept the … licence for this install** and click **Download**.

The row reads **Downloading · 42%**, then **Downloaded**. **Add model** downloads a base the same way when you create
a model on it ([Your first model](../get-started/first-model.md#add-the-model)).

- A download is pinned to one repository revision, and every file gets a SHA-256.
- It needs its download size free on the disk that holds model files
  ([Where data lives](../install/data-folder.md)). A download stopped by a full disk resumes from the files written.
- A gated model shows **Needs access from the publisher**: accept its licence on the publisher's page, set
  `HF_TOKEN` on the minibrain server and restart it.

### Remove a download

Needs: the Admin role.

In **Discover**, click **Remove download** (the bin) on the row or in the side sheet.

- The removal is refused while a deployment, custom models built on it, or running jobs use the base.
- For an embedding model, tick **Stop search in N indexes** to go ahead. Downloading the model again gives back its
  API name, and its indexes search again without a sync.

## Import a model

Needs: the Admin role.

1. In **Add model**, click **Pick a base model** (**Change** once one is picked) and open **Your imports**.
2. Pick the source:

   | Source | Enter | Notes |
   |---|---|---|
   | Hugging Face | A model id or link, such as `Qwen/Qwen3-1.7B` | Downloaded at a fixed revision. `MINIBRAIN_HF_ENDPOINT` (or `HF_ENDPOINT`) points at a mirror |
   | S3 or bucket | An `s3://` path to a folder of model files | Read with a connection from **Settings › Connections**, or the server's `AWS_*` credentials |
   | Server folder | An absolute path on the machine running minibrain | Not a path on your own computer |

3. minibrain checks the files and shows the name, size, format, licence and the pools that run the model. Click
   **Import and use**.

The files are copied in, and the original stays as it was.

- The folder must be in Hugging Face format: `config.json` for a causal language model, the tokenizer files, and
  `.safetensors` weights with every shard present.
- Pickle weights (`.bin`, `.pt`, `.pth`, `.pkl`, `.ckpt`) are refused: they can run code when loaded.
- Files that match a catalogue format are checked against its checksums and take its details. Anything else imports
  as not verified.
- A Hugging Face model outside the catalogue can be added to Discover with **Look it up**, only when the Model sources
  policy is Any.

## Licences and policies

Each catalogue model shows its licence and whether commercial use is allowed, allowed with conditions, not allowed or
not reviewed. An import reads its licence from its README.

No download starts until an Admin accepts the model's licence for the install. The base records who accepted it and
when, and its model card and AI bill of materials carry both. Every way to download asks first. Adding the demo model,
and **Sync** on a model's **Index** tab when its embedding model is missing, name the licence and accept it. The API
takes `"accept_license": true` in the body, or answers `409` and nothing downloads.

MCP tools and `minibrain run` never download a base. Admins also set, under **Settings › Models**, the Model sources
policy (approved publishers, any, or imports only) and the Licences policy ([Policies](../operate/policies.md)).

## After it is on the install

- The base is listed under **Models**. Try it in the Playground ([Try a base model](playground.md#try-a-base-model)),
  or deploy it on its own from its "…" menu ([Deployments](deployments.md)).
- **Integrity › Files**, on its **Overview**, lists each file with its SHA-256. An Admin can **Verify files**, and
  **Download again** or **Import again**, which fetch only missing or damaged files.
- When bases have missing files, such as after restoring a backup made without them, **Models** says so with
  **Download missing**.
- An Admin can delete a base with its files. The dialog offers to delete the models built on it too.
- To move one model to another base: [Train on a new base](training.md#train-on-a-new-base).

## Rebase onto a newer base

A rebase rebuilds your custom models on a newer base with the same data and settings, scores each rebuilt version on
the rows of the version it replaces, and lets you deploy only the ones that got better. Nothing goes live on its own.

Needs: the Builder role, and the new base on the install.

1. Open the new base's page and click **Rebase models**, or click **Rebase models** on **Models** and pick the base.
2. Untick the models to leave as they are. Each line says what will be rebuilt, such as "Rebuilds v4 (live) from
   Qwen3 8B · Supervised fine-tuning (SFT)", or why it is skipped.
3. Click **Rebase N models**.

Each model's live version, or newest ready one, is rebuilt as a new version. A prompt-only version becomes a
prompt-only version on the new base.

The rebase page, also under **Models › Rebases**, shows each model's old and new version side by side: score, p50 and
cost per 1M tokens.

**Make vN live** deploys a rebuilt version that passes the model's [deploy rule](evaluation.md#the-deploy-rule).

:::caution
The model then moves to the new base: versions made on the old base stay as history and can no longer be deployed.
:::

A model is skipped, with the reason on its line: for example when the version is trained and the new base serves
only, or when the run fits no machine that trains. A version that continued another with DPO or GRPO, the preference
and reinforcement methods ([Pick a method](training.md#pick-a-method)), is skipped too: rebuild the one it started
from, then continue it by hand.

API: `GET /api/rebases/plan?base=<base>` previews, `POST /api/rebases` with
`{"base_model": "<base>", "models": ["support-triage"]}` starts one (every custom model when `models` is left out),
and `POST /api/models/{name}/versions/{number}/promote` makes a rebuilt version live.
