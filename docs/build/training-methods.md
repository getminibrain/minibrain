---
title: Training methods
description: "Each way to make a version, end to end: instructions only, SFT, QLoRA, full fine-tuning, DPO and GRPO."
sidebar:
  order: 12
---

A method is how a new version learns. Every method starts on the model's **Train** page, runs as a job and is scored
on the same held-out rows as v0, so versions made different ways compare. Starting, following, pausing and retrying a
run work the same for each: [Train a version](training.md).

:::note[At a glance]
- Try **Instructions only** first, then **Supervised (SFT)**. Full fine-tuning, DPO and GRPO are under **More
  methods**, in beta.
- DPO needs 20 corrected answers from feedback. GRPO needs graders that recognise a good answer.
:::

| Method | For | Learns from | Makes | Memory and time vs SFT |
|---|---|---|---|---|
| [Instructions only](#instructions-only) | A first try, and bases that serve only | Nothing: new instructions and a few examples in the prompt | A prompt-only version | No training; scored in about a minute |
| [Supervised (SFT)](#supervised-fine-tuning-sft) | The usual first training: answer like your examples | Training rows and accepted feedback | A LoRA adapter on the base | The reference point |
| [QLoRA](#qlora) | SFT, DPO or GRPO on a base that does not fit otherwise | The same as the method it runs | A LoRA adapter on the base | About a third of the memory for the base; a little slower |
| [Full fine-tuning](#full-fine-tuning), beta | Large datasets where an adapter learns too little | The same rows as SFT | New full weights | Several times the memory; slower |
| [Preference (DPO)](#preference-tuning-dpo), beta | The kind of answer reviewers keep correcting | Preference pairs from accepted feedback, at least 20 | A LoRA adapter | Two answers per row; about 3 times the time per row |
| [Reinforcement (GRPO)](#reinforcement-fine-tuning-grpo), beta | Raising the graders' score when they define a good answer | The dataset's prompts, scored by the graders | A LoRA adapter | About 3 times the time per answer sampled: 12 times at the default 4 |

minibrain trains with Hugging Face's TRL library (its SFT, DPO and GRPO trainers) and PEFT for the adapters.

## Instructions only

Prompting changes what a model is told, not its weights. Clear instructions and a few worked examples in the prompt
often get a base most of the way, at no training cost.

In minibrain this makes a prompt-only version: the unchanged base, the new instructions, and a few examples from the
model's data in every prompt, as v0 has. A trained version keeps the instructions but not the examples. Use it before
any training: when the best prompt-only version already passes the [deploy rule](evaluation.md#the-deploy-rule),
there is nothing to train. On a quantized base it is the only method ([Formats](models.md#formats)).

Needs: the Builder role. To be scored, a dataset of at least 10 rows or test examples
([Start with no data](evaluation.md#start-with-no-data)).

1. Open the model and click **Train**.
2. **Method**: pick **Instructions only**. The page reads **New version vN of** the model.
3. **Task**: pick the **Data** version and edit **Instructions**.
4. Click **Create vN**.

There is no **Training** or **Compute** panel: nothing trains. The version is scored on the held-out rows, against v0
or the live version.

```sh
curl -s http://127.0.0.1:8000/api/models/support-triage/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "prompt", "instructions": "Answer with one label from the list, and nothing else."}'
```

An empty `instructions` restores the task's default instructions. The version serves on the base's engine with no
adapter, like v0.

It does not start, with one of these messages (`…` stands for the part that varies):

```text
… is still being imported or downloaded; try once it is available
The data has … rows after removing empty and repeated inputs; training and scoring need at least 10.
```

Learn more: [Prompt engineering](https://huggingface.co/docs/transformers/main/en/tasks/prompting) in the
Transformers docs.

## Supervised fine-tuning (SFT)

Supervised fine-tuning trains a model on examples of an input and the answer you want, so it learns to answer like
them. LoRA (low-rank adaptation) keeps the base frozen and trains a small adapter of extra weights on top of it,
which needs far less memory and storage than changing the base.

In minibrain SFT always trains a LoRA adapter on every linear layer of the base. It is the default method, marked
**Recommended**, the fastest and the one that needs least memory. Use it when your data holds the right answers and
the best prompt-only version still misses the deploy rule or the target.

Needs: the Builder role; a dataset of at least 10 rows, with 50 held-out rows or more for a score that one row does
not swing; a base in full precision; and a worker in a pool used for training
([Add machines](../install/machines.md)).

1. Open the model and click **Train**.
2. **Method**: keep **Supervised (SFT)**.
3. **Task**: pick the **Data** version and check the **Instructions**. Accepted feedback joins the data.
4. **Training**: pick **Fast**, **Balanced** or **Best**, or **Custom** to set each field.
5. **Compute › Pool**: **Automatic**, or a named pool.
6. Check the **Summary**, then click **Train vN**.

```sh
curl -s http://127.0.0.1:8000/api/models/support-triage/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "lora", "method": "sft", "rank": 16, "learning_rate": 2e-4, "epochs": 2}'
```

`method` defaults to `sft`. A field left out takes the API's own default, not the Balanced preset
([Training API](training-recipes.md#training-api)).

- **Presets**: Balanced is rank 16, learning rate 2e-4 and 2 epochs; Fast and Best change only those
  ([Presets](training-recipes.md#presets)).
- **General mix**: 10% of the rows trained on are everyday chats bundled with minibrain, so the model keeps its plain
  answers; never scored, 0% turns it off ([General instruction mix](training-recipes.md#general-instruction-mix)).
- **Memory and time**: the base in 16-bit on GPUs, 32-bit on CPUs and on Apple GPUs, where it drops to 16-bit when
  32-bit does not fit. The planner picks LoRA or [QLoRA](#qlora), checkpointing and batch to fit the machine
  ([Memory planning](training-recipes.md#memory-planning)).
- **Serving**: the adapter loads on the base's engine, and every LoRA version of every model on that base shares the
  one loaded base.
- **Scoring**: on the held-out rows and the test set. On unchanged data that is v0's rows, so "+18.0 pts vs v0" is
  what training added ([Evaluation](evaluation.md)).

Training refuses to start in these cases, with the message shown on the page (an API call gets `409` with the same
sentence):

| Message, for example | What it means | What to do |
|---|---|---|
| `Qwen3 0.6B GGUF is GGUF, which serves only. Switch to Qwen3 0.6B to train.` | The base is in a format made for serving only, such as GGUF for llama.cpp | Pick the model's own variant, the one in safetensors |
| `The data has 6 rows after removing empty and repeated inputs; training and scoring need at least 10.` | Too few usable rows once empty and repeated inputs are dropped | Add rows to the dataset |
| `Qwen3 0.6B does not fit for training on aarch64, 4 cores in pool local: the smallest plan, LoRA fp32 with checkpointing at 1 row of 96 tokens, needs about 3.6 GB, and aarch64, 4 cores has 3.8 GB of RAM (3.2 GB after 15% headroom). Use a smaller base, shorter examples, or a machine with more memory.` | Even the smallest training plan needs more memory than the machine has. When QLoRA would fit but the machine cannot run it, the message says so; after changed settings, it suggests the defaults | A smaller base, shorter examples, or a machine with more memory |
| `Supervised fine-tuning (SFT) starts from the base; only DPO and GRPO continue a version` | SFT always trains from the base model, not from an earlier version | Train SFT from the base, or use DPO or GRPO to build on a version |

A run whose weights overflow while it trains fails with "Training diverged: some trained weights are no longer
numbers. Lower the learning rate and train again." and saves no version.

Learn more: [SFT Trainer](https://huggingface.co/docs/trl/sft_trainer) in the TRL docs; the
[LoRA conceptual guide](https://huggingface.co/docs/peft/main/en/conceptual_guides/lora) in the PEFT docs and the LoRA
paper, [Hu et al., 2021](https://arxiv.org/abs/2106.09685).

## QLoRA

QLoRA trains the same LoRA adapter while the frozen base is held in 4 bits instead of 16. The base then takes about a
third of the memory, so a larger base fits the same GPU, and the run is a little slower.

In minibrain QLoRA is a setting, not a method of its own: **LoRA type** under **Training › Show parameters ›
Memory**, for SFT, DPO and GRPO. **Automatic** picks the fastest of LoRA and QLoRA that fits, so most runs never set
it. The base is held in 4-bit NF4. The adapter is the same kind as a LoRA run's: it serves and is scored on the
full-precision base like any other LoRA version.

Needs: an NVIDIA, AMD (ROCm) or Intel GPU with bitsandbytes, from the `qlora` extra
([Add extras](../install/python.md#add-extras)); the Docker images include it. Apple GPUs and CPUs cannot run it.

1. Open the model and click **Train**, and pick the method.
2. **Training**: pick **Custom**, then **Show parameters**.
3. **Memory › LoRA type**: pick **QLoRA**. **Automatic (QLoRA)** means the planner already chose it.
4. Check the **Summary**, then click **Train vN**.

```sh
curl -s http://127.0.0.1:8000/api/models/support-triage/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "lora", "method": "sft", "strategy": "qlora"}'
```

`strategy` is `lora` or `qlora`; left out, the planner picks. A machine that cannot run QLoRA names the reason in
the plan:

```text
QLoRA needs bitsandbytes on the worker (minibrain[qlora])
QLoRA needs an NVIDIA GPU
```

The second shows on Apple GPUs and CPUs. Full fine-tuning takes no `strategy`: "Full fine-tuning trains every weight,
so it takes no LoRA or QLoRA strategy".

Learn more: [Making LLMs even more accessible with bitsandbytes, 4-bit quantization and
QLoRA](https://huggingface.co/blog/4bit-transformers-bitsandbytes) on the Hugging Face blog, and the QLoRA paper,
[Dettmers et al., 2023](https://arxiv.org/abs/2305.14314).

## Full fine-tuning

Full fine-tuning updates every weight of the model instead of training an adapter. It can learn more from a large
dataset, and it costs the most: the optimiser keeps state for every weight, and each result is a full copy of the
model.

In minibrain it is in beta, under **More methods**: it works and is scored like SFT, but its settings may change
between releases. It trains on the same rows as SFT and stores new weights in the base's precision, each file with its
SHA-256. Use it when a large dataset still leaves a LoRA version short and the machine has the memory.

Needs: the Builder role; the same data as SFT; a machine whose largest GPU holds the base, a gradient and two
optimiser states for every weight: roughly four times the weights in bf16. Several NVIDIA GPUs of one machine can hold
them together, in beta, at 16 bytes per weight shared out over the GPUs, so a 14B base takes 4 GPUs of 80 GB ([Several
GPUs](training-recipes.md#several-gpus)). On Apple GPUs and CPUs it needs about 16 bytes per weight, so even a 0.6B
base does not fit a 16 GB Mac.

1. Open the model and click **Train**.
2. **Method**: open **More methods** and pick **Full fine-tuning**.
3. **Task**: pick the **Data** version and check the **Instructions**.
4. **Training**: pick a preset. There is no **Adapter** group and no **LoRA type**.
5. **Compute › Pool**: **Automatic**, or a named pool.
6. Read the note in the **Summary**, such as "Full fine-tuning writes a new copy of every weight (1.2 GB) for this
   version, served on its own rather than as an adapter beside the other versions." Then click **Train vN**.

```sh
curl -s http://127.0.0.1:8000/api/models/support-triage/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "lora", "method": "full", "learning_rate": 1e-5, "epochs": 2}'
```

`kind` stays `lora` for every trained version; `method` decides what trains.

- **Presets**: Balanced is learning rate 1e-5 and 2 epochs, far lower than SFT's
  ([Presets](training-recipes.md#presets)).
- **General mix**: the same 10% share of bundled general chats as SFT
  ([General instruction mix](training-recipes.md#general-instruction-mix)).
- **Storage**: each version keeps a full copy of the weights. **Export…** downloads them
  ([What a version keeps](training.md#what-a-version-keeps)).
- **Serving**: the version runs as its own engine, named after it (`support-triage@3`), placed and given a GPU like a
  base, and holding that memory alone. Deploying a LoRA version moves the model back to its base's engine
  ([Engines](../reference/how-serving-works.md#engines)).
- **Scoring**: the same held-out rows and test set as SFT.
- DPO and GRPO cannot continue a full fine-tuned version: it has no adapter.

It does not start, with one of these messages:

```text
… does not fit for training with Full fine-tuning on …: the smallest plan, …, needs about … GB, and … has … of … (… after 15% headroom). Train with LoRA instead (Supervised fine-tuning), which keeps the base frozen, or use a smaller base or a machine with more memory.
Full fine-tuning starts from the base; only DPO and GRPO continue a version
```

Learn more: [Fine-tuning a pretrained model](https://huggingface.co/learn/llm-course/chapter3/1) in the Hugging Face
LLM course.

## Preference tuning (DPO)

DPO (direct preference optimisation) trains on pairs of answers to the same prompt: one preferred, one rejected. It
makes the preferred answer more likely than the rejected one, measured against a fixed reference model, with no
separate reward model.

In minibrain DPO is in beta, under **More methods**, and needs corrected answers first: the pairs come from
feedback, where the answer a reviewer accepted is preferred over the one the model gave. Use it for the kind of answer
reviewers keep correcting, usually after SFT, by continuing the live SFT version.

A pair is accepted feedback whose right answer differs from the model's answer, ignoring case and spacing:

- Feedback accepted as the model's own answer makes no pair, and rejected feedback is left out. Test examples stay
  out too, unseen for scoring.
- When several accepted items share an input, the one reviewed last counts.
- A run needs at least 20 pairs. **Max rows** caps how many it reads.

DPO trains on the pairs only, not on the dataset's rows. The dataset still gives the held-out rows that score the
version, so it needs at least 10 rows.

### Collect pairs

1. Get corrections. In the **Playground**, click **Wrong answer** under an answer, then **Correct it** and give the
   right answer ([Rate or correct an answer](feedback.md#rate-or-correct-an-answer-in-the-playground)). An app sends
   `POST /v1/feedback` with `rating: down` and a `correction`
   ([Send feedback on an answer](../api/chat-completions.md#send-feedback-on-an-answer)).
2. Review them on **Feedback**: **Accept** takes the correction, and **Edit answer** then **Accept edited answer**
   takes your own ([Review feedback](feedback.md#review-feedback)).
3. The Train page counts them on **Preference pairs**, such as "24 pairs from accepted feedback · at least 20 needed".
   `GET /api/models/{name}/feedback/pairs`, with a signed-in session, returns `pairs`, `min_pairs` and `refusal`.

### Train with DPO

Needs: the Builder role, 20 pairs, and a dataset of at least 10 rows.

1. Open the model and click **Train**.
2. **Method**: open **More methods** and pick **Preference (DPO)**.
3. **Start from**: **The base model** trains a new adapter. A ready LoRA version, such as "v3 · SFT" with its held-out
   score, keeps training that version's adapter, and that version becomes the reference.
4. **Task**, **Training** and **Compute** as for SFT. Balanced is rank 16, learning rate 5e-6 and 1 epoch.
5. Check the **Summary**, then click **Train vN**.

```sh
curl -s http://127.0.0.1:8000/api/models/support-triage/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "lora", "method": "dpo", "start_version": 3}'
```

- **Strength**: a beta of 0.1, which sets how far the version may move from its reference. It has no setting.
- **No general mix**: a pair needs a rejected answer, which general chats lack, and the reference keeps the version
  close to where it started ([General instruction mix](training-recipes.md#general-instruction-mix)).
- **Memory and time**: two answers per row, and a copy of the adapter as the reference. The time estimate counts
  about 3 times SFT's work per row.
- **Serving**: a LoRA adapter on the base, as SFT. Continuing a version still makes one adapter.
- **Scoring**: the same held-out rows and test set as every other version.
- The version records the pair count, their SHA-256 and the version it continued. A
  [rebase](models.md#rebase-onto-a-newer-base) does not rebuild a version that continued another: rebuild the one it started from, then continue it by hand.

It does not start, with one of these messages:

```text
DPO needs at least 20 preference pairs and … has … preference pairs: accept corrected answers on the Feedback page, or correct answers in the Playground.
v… cannot be continued: a run continues a ready LoRA version on …, and full fine-tuned or prompt-only versions have no adapter to continue
… has no version …
```

Learn more: [DPO Trainer](https://huggingface.co/docs/trl/dpo_trainer) in the TRL docs, and the DPO paper,
[Rafailov et al., 2023](https://arxiv.org/abs/2305.18290).

## Reinforcement fine-tuning (GRPO)

GRPO (group relative policy optimisation) is reinforcement learning without a learned critic. The model answers each
prompt several times, a reward scores each answer, and the answers above their group's average become more likely,
those below less.

In minibrain GRPO is in beta, under **More methods**, and the rewards are the model's graders. Use GRPO when the
graders define a good answer well, such as JSON field match for an extractor or SQL match for text-to-SQL, and you
want their score higher. It needs no corrected answers, and it is the slowest method.

- **Rewards**: each grader on the model's **Evaluation** tab gives one reward, its main score, except Execution match.
  Change the graders there ([How a version is scored](evaluation.md#how-a-version-is-scored)).
- **The judge**: when Judge model is among the graders, its judge, a base on this install, loads beside the model on
  the training machine and scores each answer against the rubric. Its weights count in the memory plan.
- **Prompts**: the training rows of the dataset version. Each row's answer is what the graders compare with.
- **Answers per prompt**: 2, 4, 8 or 16, 4 by default. Each answer is sampled at temperature 1, up to 256 tokens, or
  fewer when the task's answers are shorter.

Needs: the Builder role, a dataset of at least 10 rows, and at least one grader other than Execution match.

1. Open the model and click **Train**.
2. **Method**: open **More methods** and pick **Reinforcement (GRPO)**.
3. **Rewards** lists the graders that reward answers. **Answers per prompt**: 2, 4, 8 or 16.
4. **Start from**: **The base model**, or a ready LoRA version to keep training.
5. **Task**, **Training** and **Compute** as for SFT. Balanced is rank 16, learning rate 1e-5 and 1 epoch.
6. Check the **Summary**: its time includes the extra answers. Then click **Train vN**.

```sh
curl -s http://127.0.0.1:8000/api/models/support-triage/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "lora", "method": "grpo", "generations": 4, "start_version": 3}'
```

- **Memory and time**: the cache for generating answers, and the judge's weights when it is a reward. A run takes
  about 3 times SFT per answer sampled: 12 times at 4 answers, 48 times at 16.
- **Serving**: a LoRA adapter on the base, as SFT.
- **No general mix**: the graders cannot reward an answer to a general question
  ([General instruction mix](training-recipes.md#general-instruction-mix)).
- **Scoring**: the same held-out rows and test set as every other version, by the same graders that rewarded it.
  Read its **Mistakes** too: a version can learn what a grader rewards without giving better answers.
- The version records its rewards and the version it continued. A rebase does not rebuild a version that continued
  another.

It does not start, with one of these messages:

```text
Reinforcement fine-tuning samples 2, 4, 8, 16 answers per prompt, not …
v… cannot be continued: a run continues a ready LoRA version on …, and full fine-tuned or prompt-only versions have no adapter to continue
```

A run whose model has no grader left to reward with fails with "Reinforcement fine-tuning needs at least one grader
to reward answers with."

Learn more: [GRPO Trainer](https://huggingface.co/docs/trl/grpo_trainer) in the TRL docs, and the paper that
introduced GRPO, DeepSeekMath, [Shao et al., 2024](https://arxiv.org/abs/2402.03300).
