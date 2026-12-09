---
title: Base models
description: Pick an open model from the catalogue, or import one, to build custom models on.
sidebar:
  order: 2
---

A base model is the open model a custom model is built on: its weights, tokenizer and chat template. minibrain lists a
reviewed catalogue under **Discover**, downloads the format you pick, and imports models from Hugging Face, an
S3-compatible bucket or a folder on the server. Models of any size run, from under a billion parameters to large
mixtures of experts.

## Browse the catalogue

**Discover** lists instruct and chat models from approved publishers (Qwen, Google, Meta, Mistral AI, Microsoft, IBM,
NVIDIA, DeepSeek, OpenAI's gpt-oss, Allen AI, Hugging Face's SmolLM and Z.ai's GLM), with reviewed licences,
architectures minibrain's engines serve and safetensors weights.

- Each row shows parameters, context length, formats, the memory to run and to train it, the download size and the
  licence. Columns can be shown or hidden.
- The memory to train is the least it needs on the pool's machine that would train it, one 512-token row at a time
  with gradient checkpointing, labelled by how it trains: "QLoRA" where that machine's GPU has bitsandbytes
  ([QLoRA](../install/gpus.md#qlora-and-8-bit-optimisers)), else "LoRA", which on a Mac or a CPU holds the base in
  32-bit and so needs several times as much for a larger base. Until a machine that trains in the pool reports its
  memory, it shows the figure for an NVIDIA GPU, labelled "QLoRA, on an NVIDIA GPU". The same figure is under
  **Memory to train** in the model's panel and in **Compare**, and beside each base in Add model's picker.
- Add model's **System requirements** shows the least memory to train across your pools, from a pool that trains it
  when one does, so it agrees with the **Runs and trains** verdict under **Memory**.
- Sort by **Recommended** (for your machines), **Most popular**, **Newest**, size or name. Filter with **Fits your
  compute**, **Latest generation only**, and by task, size, format, publisher, commercial use, licence and access.
- A row opens the model in a side sheet: its details, each format with the memory it needs and the pools that run
  and train it, and its licence. **Download** adds that format's weights to this install; use **Models › Add model**
  when you want to create a custom model on a base.
- Under its name a row says where the model stands on this install: **Downloaded**, **Downloading · 42%**,
  **Removing download…** or **Download failed**. Hovering a row shows its actions as icons: **Download**, **Cancel
  download**, **Open model page** and, for an admin, **Remove download**. The side sheet has the same actions as
  buttons under the name.
- minibrain runs each model on one GPU, so the memory to run a model has to fit on a single GPU, however many GPUs a
  machine has; a GPU machine's memory is its largest GPU's. A model larger than any one GPU in the pool shows "Larger
  than any one GPU on" the pool, and most XL models do not fit one GPU.
- Tick up to 6 models and click **Compare** to see them side by side; the page's link can be shared.
- Offline (`MINIBRAIN_OFFLINE=1`, the Offline network policy, or no connection to Hugging Face), the list stays
  browsable and an **Offline** mark beside the count says why on hover. Only the actions that need the internet say
  so: **Download**, adding a model from Hugging Face and the catalogue check. **Import model** keeps working.
- Older generations stay listed; the **Newer version** column names the model that replaces them.
- Qwen3, Qwen3.5 and later, Granite 4.2 and GLM-4.5 and later are hybrid reasoning models (task **Reasoning**); their
  thinking stays off unless a request asks for it ([Reasoning](../api/reasoning.md)).
- Task **Tools** marks the models whose function calls minibrain reads, from the JSON or XML their template writes
  ([Tool calling](../api/tool-calling.md)).
- Gemma 4 (E2B, E4B, 26B A4B and 31B) is listed for text: it trains and serves on text, and its image and audio
  encoders load but stay as they are ([Multimodal bases](training.md#multimodal-bases)). Its size counts the encoders,
  and its own tool calls and thinking are not read yet, so it shows neither **Tools** nor **Reasoning**.

| Size | Parameters |
|---|---|
| S | Up to 4B |
| M | 7B to 14B |
| L | 24B to 35B, or a small mixture of experts |
| XL | 70B and more |

The catalogue ships with each release. An admin checks for a newer one under Settings › Models › Model catalogue
(**Check for updates**, or **Check every day**). The update reads minibrain's own catalogue,
`https://getminibrain.com/catalog.json` (`MINIBRAIN_CATALOG_URL` names another), not Hugging Face, and follows the
Network policy and `MINIBRAIN_OFFLINE=1` like usage statistics.

- Each entry names the oldest minibrain release that runs it; a check leaves out entries for a newer release and says
  how many, so an install never lists a model it cannot run. They arrive once you upgrade.
- When the address cannot be reached, the check says "The catalogue on getminibrain.com could not be reached" and
  the catalogue bundled with the release stays in use; nothing else changes.

## Formats

| Format | Example | Use |
|---|---|---|
| Full precision | Full precision · BF16 | Trains and serves |
| Quantized | Quantized · Q8_0, Quantized · FP8 | Serves only: smaller and faster, slightly less accurate |

Quantized formats, GGUF included, cannot be fine-tuned. A model built on one gets prompt-only versions, and **Train**
says why; to train, build on the full-precision format. GGUF formats serve on llama.cpp.

## Download a catalogue model

1. To download a base, open it in **Discover** and click **Download** (or choose a format in its side sheet). To
   create a custom model, go to **Models**, click **Add model**, then **Change** in the base model's block (**Pick a
   base model** before one is picked). The **Catalogue** tab puts the models that suit your machines first; **Fits
   your compute** and **Trains on your compute** narrow it.
2. Pick a **Format** in the block: keep a **Trainable** (full-precision) format to train. The line beside it reads
   **Downloads when you create** with the size.
3. At the foot of the block, tick **I accept the … licence for this install**. A base already on the install shows
   **On this install** and asks for no licence: it was accepted when the base was added. A base too large for the
   pool adds an amber line with **Where to run it**, which names the pools that fit and how to add a machine, and
   **Pick a smaller one**.
4. Fill in **Name**, then **Dataset** and **Output** under **Task**
   ([Your first model](../get-started/first-model.md) walks through them) and click **Create model**. The base
   downloads in the background, and v0 is scored once it is here. Until then the model's page, at the right of its
   tabs, and its row in **Models** say so ("Downloading Qwen3 0.6B 4%"), linked to the download job, and **Train** and
   **Deploy** are greyed out.

Downloads are pinned to one repository revision, every file gets a SHA-256, and a download stopped by a full disk
resumes from the files already written. A model needs its download size free on the disk that holds model files.
Base model files are kept where Settings › Storage keeps artifacts ([Where data lives](../install/data-folder.md)).

:::note
A gated model shows **Needs access from the publisher**. Accept its licence on the publisher's page, set `HF_TOKEN`
on the minibrain server and restart it.
:::

### Remove a download

An admin frees a downloaded base's disk space from **Discover**: hover its row and click **Remove download** (the bin),
or open it and click **Remove download** under its name. A confirmation names its size and asks first.

- It is refused while anything needs the base, and the dialog lists what: the base deployed, custom models built on
  it (delete them first) and jobs running on it, an index sync included. Each links to its page.
- For an embedding model, the dialog names the model indexes that search with it. Their documents and chunks stay,
  but search stops until you download the model again or pick another embedding model in the index's settings; tick
  **Stop search in N indexes** to go ahead. The **Index** tab then shows the embedding model as **Not on this
  install**.
- Downloading it again from **Discover** gives it back its old API name, so its indexes search again without a sync.
- `GET /api/models/{name}/removal` returns the same check; `DELETE /api/models/{name}` removes it.

## Import a model

In **Add model**, click **Change** beside the base, open **Your imports** (or paste a path or id into the search)
and pick the **Source**:

| Source | Enter | Notes |
|---|---|---|
| Hugging Face | A model id or link, such as `Qwen/Qwen3-1.7B` | Downloaded at a fixed revision. `MINIBRAIN_HF_ENDPOINT` (or `HF_ENDPOINT`) points at a mirror |
| S3 or bucket | An `s3://` path to a folder of model files | Read with a connection from Settings › Connections, or the server's `AWS_*` credentials. A path under `MINIBRAIN_MODELS_S3_URL` works too; `AWS_ENDPOINT_URL_S3` sets a non-AWS store |
| Server folder | An absolute path on the machine running minibrain | Not a path on your own computer |

minibrain reads and checks the files before copying anything, and shows the name, size, format, licence and the pools
that run it. Click **Import and use**. The files are copied in; the original stays as it was.

- The folder must be in Hugging Face format: `config.json` for a causal language model, the tokenizer files and
  `.safetensors` weights, sharded or not, with every shard present.
- Pickle weights (`.bin`, `.pt`, `.pth`, `.pkl`, `.ckpt`) are refused: they can run code when loaded.
- An import whose revision and files match a catalogue format is checked against the catalogue's checksums and takes
  its details. Anything else imports as not verified.
- A Hugging Face model that is not in the catalogue can be looked up (**Look it up**) and added to Discover, but only
  when an admin sets the Model sources policy to Any. The default, Approved publishers, keeps everyone on the
  catalogue.

## Licences and policies

Each catalogue model shows its licence and whether commercial use is allowed, allowed with conditions, not allowed or
not reviewed. An import reads its licence from its README.

No download starts until an admin accepts the model's licence for the install, and the base records who accepted it
and when; its model card and AI bill of materials carry both. Every way to download asks:

| Where | How it asks |
|---|---|
| Discover | **Download** opens a licence confirmation before the download starts |
| **Models › Add model** | **I accept the … licence for this install**, at the foot of the base model block, ticked before **Create model** |
| **Add demo data** › **A demo model** | Its line names the base, its licence and **Read it**; adding it accepts it |
| A model's **Index** tab, when its embedding model is missing | A line under **Embedding model**; **Sync** accepts it |
| `POST /api/catalog/{catalog_id}/download`, `POST /api/demo-data` with `"model": true`, `POST /api/models/{name}/index/sync` | `"accept_license": true` in the body; without it the call is refused with 409 and nothing is downloaded |

MCP tools and `minibrain run` never download a base: adding a model on a base that is not on the install is refused.
A synced catalogue entry without a licence, licence name and link fails the sync, and the bundled catalogue stays in
use.

Admins control downloads under Settings › Models ([Policies](../security/policies.md)): the Model sources policy
(approved publishers, any, or imports only), the Licences policy (only selected reviewed licences by default) and the
Network policy.

## After it is on the install

- The base appears under **Models** with its formats. Try it in the **Playground**, or deploy it by itself
  ([Deployments](deployments.md)).
- **View files** on its page lists each file with its SHA-256. An admin can **Verify files** there, and
  **Download again**, which fetches only the missing or damaged files from the hub at the pinned revision, **Import
  again** for a base imported from a folder or bucket, or point the model at a new location when files are damaged or
  moved. The job carries the same name in **Jobs**.
- When base models have missing files, such as after restoring a backup made without them, **Models** shows "3 base
  models have missing files" with **Download missing**, and admins get a notification. **Download missing** starts one
  download per base and names the ones it cannot fetch, such as a model imported from a folder.
- An admin can delete a base with its files. The dialog offers to delete the models built on it too, and asks to
  undeploy live ones and cancel running jobs first.
- To move a custom model to another base: [Train on a new base](training.md#train-on-a-new-base).

## Rebase onto a newer base

When a newer open model comes out, a rebase rebuilds your custom models on it with the same data and settings, scores
each rebuilt version on the same rows as the one it replaces, and lets you move only the models that get better.
Nothing goes live on its own. Starting a rebase needs the Builder role; anyone can follow one.

1. Download or import the new base ([Download a catalogue model](#download-a-catalogue-model)).
2. Open the new base's page and click **Rebase models**, or click **Rebase models** on **Models** and pick the base.
3. The dialog lists every custom model with what will happen to it, such as "Rebuilds v4 (live) from Qwen3 8B ·
   Supervised fine-tuning (SFT)", or why it would be skipped. Untick the models to leave as they are, then click
   **Rebase N models**.

For each model, the rebase takes its live version, or its newest ready version when nothing is live, and rebuilds it
on the new base as a new version noted "Rebuilt on <base> from v4 (rebase #N)":

- A trained version trains again from the same dataset version, with the same method and training settings: rank,
  alpha, learning rate, epochs, warmup, schedule, dropout, weight decay, rows and seed. How the run fits in memory is
  planned again for the new base ([Recipes and memory](training-recipes.md)).
- A prompt-only version becomes a prompt-only version on the new base with the model's instructions.

Each rebuild is one training or scoring job, listed on **Jobs** and **Training** like any other run. The new version
is scored on the held-out rows of the version it was rebuilt from, with the model's own graders and judge
([Evaluation](evaluation.md)).

### Follow and compare

The rebase opens on its own page, also listed under **Rebases** on the new base's page and at **Models › Rebases**.
One row per model shows:

- **Rebuilt from** and **New version**: the version rebuilt, its base, and the new one with its method.
- **Status**: Queued, Training (with its progress), Scoring, Passes the rule, Below the rule, Not scored, Live, Failed,
  Cancelled or Skipped. A status links to its job, and a failure or skip shows its reason on hover.
- **Score**, **p50** and **Cost per 1M tokens**: the new version's beside the rebuilt one's, measured the same way.
- **Deploy rule**: whether the new version passes the model's deploy rule against its live version, or **Not scored**
  when nothing measures it.

**Cancel** on a row, or **Cancel all rebuilds** in the header, cancels the running and queued jobs. A failed or
cancelled rebuild has **Retry**.

### Make the winners live

**Make vN live** on a row deploys the rebuilt version, the same way as from the model's page
([Deployments](deployments.md)). It is enabled only when the version passes the model's deploy rule; otherwise its
tooltip says which check failed. Making it live moves the model onto the new base: new versions are made there, and versions made on the old base stay as history
and can no longer be deployed. Models whose rebuilt version scores lower keep serving as before.

### Skipped models

A model is skipped, with the reason, when:

- the version to rebuild already runs on the new base, or the model has no ready version;
- the model is being deleted, or one of its versions is still being rebuilt in another rebase;
- the new base serves only (GGUF, AWQ or FP8) and the version is trained;
- the version is trained and the new base's chat template fails the parity check: it has no template, fails on a
  conversation with instructions, examples or earlier turns, leaves the answer out, or lays out the prompt for
  training otherwise than for serving ([Same prompt in training and serving](training.md#same-prompt-in-training-and-serving));
- the training run does not fit any machine that trains, or the new base fits no pool that serves;
- the version continued another one with DPO or GRPO: rebuild the version it started from, then continue it on the
  new base by hand.

### Audit and API

Every start, cancel and promotion is in the audit log as `rebase.start`, `rebase.cancel` and `rebase.promote`, beside
each new version's `version.create`, each cancelled job's `job.cancel` and the model's `model.base_change`.

From the Management API: `GET /api/rebases/plan?base=<base>` previews a rebase, `POST /api/rebases` with
`{"base_model": "<base>", "models": ["support-triage"]}` starts one (every custom model when `models` is left out),
`GET /api/rebases/{id}` reads it, `POST /api/rebases/{id}/cancel` cancels its rebuilds, and
`POST /api/models/{name}/versions/{number}/promote` makes a rebuilt version live.
