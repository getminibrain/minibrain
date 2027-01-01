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

- A row shows parameters, context length, formats, the memory to run and to train it, the download size and the
  licence. Click it for the side sheet: each format with the pools that run and train it, and **Download**.
- **Sort**: **Recommended** for your machines, **Most popular**, **Newest**, size or name. **Fits your compute** and
  **Latest generation only** narrow the list; filters cover task, size, format, publisher, commercial use, licence
  and access.
- Tick up to 6 rows and click **Compare** to see them side by side.

| On a row | Means |
|---|---|
| The memory to run | On one GPU, or on each GPU when the model splits across several GPUs of one machine ([Models larger than one GPU](#models-larger-than-one-gpu)) |
| The memory to train | For the machine in the pool that would train it, one 512-token row at a time. It is labelled LoRA or QLoRA. LoRA trains a small adapter on top of the base. QLoRA does the same on a 4-bit copy of the base, and is used where that GPU has bitsandbytes. On a Mac or a CPU, LoRA holds the base in 32-bit ([Memory planning](training-recipes.md#memory-planning)) |
| Task **Reasoning** | A hybrid reasoning model. Its thinking stays off unless a request asks for it ([Reasoning](../api/reasoning.md)) |
| Task **Tools** | A model whose function calls minibrain reads ([Tool calling](../api/tool-calling.md)) |
| **Offline**, beside the count | minibrain is offline: `MINIBRAIN_OFFLINE=1`, the Offline network policy, or no connection to Hugging Face. The list stays browsable. Downloads stop; importing from a bucket or a folder still works |

The bundled catalogue file carries the same estimates under each format's `memory`, without a pool: the memory to
run on an NVIDIA GPU and on a Mac, to train with LoRA and QLoRA on an NVIDIA GPU and with LoRA on a Mac, and for a
GGUF mixture of experts the least GPU memory with every expert in RAM.
[getminibrain.com/models](https://getminibrain.com/models) lists them for each model.

Gemma 4, and Gemma 3 from 4B up, train and serve on text only ([Multimodal bases](training.md#multimodal-bases)).

Qwen 4 (Qwen4 35B A3B) is served by the `transformers` engine until your vLLM or SGLang release supports it, so its
side sheet lists Transformers only and its answers come much slower than from vLLM or SGLang. Where one of those is
installed, minibrain tries it first and falls back to `transformers` when it cannot load the model (unless `--engine`
names one), so a release that supports Qwen 4 speeds it up with no change on your side. It needs transformers 5.26 or
later, as minibrain installs.

Qwen 4 has no GGUF variant: llama-cpp-python 0.3.36, the release minibrain installs, cannot read its tokenizer
(`unknown pre-tokenizer type: 'qwen4'`). The catalogue offers one again once a llama-cpp-python release reads it.

These mixtures of experts also come as GGUF variants from Unsloth, pinned and hashed like every catalogue file, which
llama.cpp serves on a GPU or on a CPU with enough RAM. On a GPU too small for the whole model, llama.cpp keeps the
shared layers and as many experts as fit on the GPU and the rest in RAM
([Experts in RAM](deployments.md#experts-in-ram)). On a pool whose GPUs are too small for the other formats, or with no
GPU, the side sheet marks the variant that runs there **Suggested**.

| Model | GGUF variants |
|---|---|
| Qwen3.6 35B A3B | UD-Q4_K_XL (22 GB), Q8_0 (37 GB) |
| Qwen3.5 122B A10B | UD-Q4_K_XL (77 GB), Q8_0 (130 GB) |
| Qwen3.5 397B A17B | UD-Q4_K_XL (245 GB) |
| Qwen3 Coder Next | UD-Q4_K_XL (50 GB), Q8_0 (85 GB) |
| Qwen3 Coder 30B A3B Instruct | UD-Q4_K_XL (18 GB), Q8_0 (32 GB) |
| Qwen3 235B A22B | UD-Q4_K_XL (134 GB), Q8_0 (250 GB) |
| Gemma 4 26B A4B | UD-Q4_K_XL (17 GB), Q8_0 (27 GB) |
| GLM 4.5 Air | UD-Q4_K_XL (68 GB), Q8_0 (117 GB) |
| GLM 4.7 Flash | UD-Q4_K_XL (18 GB), Q8_0 (32 GB) |
| GLM 4.7 | UD-Q4_K_XL (205 GB), Q8_0 (381 GB) |
| GLM 5.2 | UD-Q4_K_XL (467 GB) |
| gpt-oss-20b | Q8_0 (12 GB) |
| gpt-oss-120b | Q8_0 (63 GB) |

gpt-oss keeps its experts in 4-bit MXFP4 in every GGUF, so its Q8_0 is barely larger than a 4-bit one and is the only
variant listed.

The catalogue ships with each release. An Admin checks for a newer one under **Settings › Models › Model catalogue**
(**Check for updates**, or **Check every day**). The check reads `https://getminibrain.com/catalog/v2.json`
(`MINIBRAIN_CATALOG_URL` names another), never Hugging Face, and follows the Network policy. Entries that need a newer
minibrain release, or that this release cannot read, are left out until you upgrade; the rest still updates, and the
check's log names each one left out.

## Models larger than one GPU

Bases of any size run on one machine. How depends on the model and the machine's GPUs:

| Model | How it runs |
|---|---|
| Fits one GPU | On one GPU. On NVIDIA GPUs each replica takes its own ([Replicas](deployments.md#replicas)) |
| Larger than one GPU | Split across 2, 4, 8 or 16 NVIDIA GPUs of one machine with tensor parallelism, by SGLang or vLLM, which must be installed there ([Models larger than one GPU](../install/gpus.md#models-larger-than-one-gpu)) |
| A GGUF mixture of experts larger than its GPU | On one GPU with llama.cpp, with the experts that do not fit there in RAM ([Experts in RAM](deployments.md#experts-in-ram)) |

- Discover, **Add model** and **Deploy** say how many GPUs a model takes and the memory on each.
- Training a base larger than one GPU shards it across several GPUs of one machine with FSDP. It is in beta
  ([Several GPUs](training-recipes.md#several-gpus)).
- A model larger than every machine of its pool, even across all of a machine's GPUs, is refused with what it needs.
  Across several machines is not supported yet.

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
- When Hugging Face limits requests, the download waits as long as it asks, then continues. A free `HF_TOKEN` on the
  minibrain server raises the limit ([MB-DL-08](../operate/troubleshooting.md#mb-dl-08)).
- A gated model shows **Needs access from the publisher**: accept its licence on the publisher's page, set
  `HF_TOKEN` on the minibrain server and restart it.

### Remove a download

Needs: the Admin role.

In **Discover**, click **Remove download** (the bin) on the row or in the side sheet. The dialog names the size it
frees and asks first.

- The removal is refused while anything uses the base. The dialog lists what does: a deployment, custom models built
  on it, or running jobs.
- For an embedding model, the dialog names the indexes that search with it. Tick **Stop search in N indexes** to go
  ahead. Downloading the model again gives back its API name, and its indexes search again without a sync.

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
when, and its model card and AI bill of materials carry both. Every way to download asks:

| Where | How it asks |
|---|---|
| **Discover › Download** | A licence confirmation |
| **Models › Add model** | **I accept the … licence for this install**, under the base |
| **Home › Get started › Add the demo model and data**, and **Add demo data and a model › A demo model** | Its line names the base and its licence; adding it accepts it |
| A model's **Index** tab, when its embedding model is missing | A line under **Embedding model**; **Sync** accepts it |
| The API | `"accept_license": true` in the body, or `409` and nothing downloads |

MCP tools and `minibrain run` never download a base. Admins also set, under **Settings › Models**, the Model sources
policy (approved publishers, any, or imports only) and the Licences policy ([Policies](../operate/policies.md)). Under
approved publishers, a catalogue model's GGUF variants count as their model's publisher, even when another account
packaged them, such as Unsloth's quantisations of Qwen.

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

Each model's live version, or newest ready one, is rebuilt as a new version, one job each. A trained version trains
again from the same dataset version with the same method and settings; the memory plan is made again for the new
base. A prompt-only version becomes a prompt-only version on the new base.

The rebase page, also under **Models › Rebases**, has one row per model: the version rebuilt and the new one, its
status (Queued, Training, Scoring, **Passes the rule**, **Below the rule**, Live, Failed, Cancelled, Skipped), and
score, p50 and cost per 1M tokens side by side. **Cancel**, **Cancel all rebuilds** and **Retry** act on rebuilds.

**Make vN live** deploys a rebuilt version that passes the model's [deploy rule](evaluation.md#the-deploy-rule).

:::caution
The model then moves to the new base: versions made on the old base stay as history and can no longer be deployed.
:::

A model is skipped, with the reason, when:

- its version already runs on the new base, or it has no ready version;
- it is being deleted, or is being rebuilt in another rebase;
- the version is trained and the new base serves only, or the new base's chat template fails the check that training
  and serving build the same prompt
  ([Same prompt in training and serving](training.md#same-prompt-in-training-and-serving)), or does not finish
  rendering within 120 seconds: the check renders the template in a separate process, as documents are read;
- the run fits no machine that trains, or the base fits no pool that serves;
- the version continued another with DPO or GRPO, the preference and reinforcement methods
  ([Pick a method](training.md#pick-a-method)): rebuild the one it started from, then continue it by hand.

API: `GET /api/rebases/plan?base=<base>` previews, `POST /api/rebases` with
`{"base_model": "<base>", "models": ["support-triage"]}` starts one (every custom model when `models` is left out),
and `POST /api/models/{name}/versions/{number}/promote` makes a rebuilt version live.
