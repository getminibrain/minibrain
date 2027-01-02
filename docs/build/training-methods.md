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
2. **Method**: pick **Instructions only**.
3. **Task**: pick the **Data** version and edit **Instructions**.
4. Click **Create vN**.

The version is scored on the held-out rows, against v0 or the live version.

```sh
curl -s http://127.0.0.1:8000/api/models/support-triage/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "prompt", "instructions": "Answer with one label from the list, and nothing else."}'
```

An empty `instructions` restores the task's default instructions.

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

- **Settings**: the presets, the general mix and the memory plan are in [Recipes and memory](training-recipes.md).
- **Serving**: the adapter loads on the base's engine, and every LoRA version of every model on that base shares the
  one loaded base.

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

`strategy` is `lora` or `qlora`; left out, the planner picks. Full fine-tuning takes no `strategy`.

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

Needs: the Builder role; the same data as SFT; a machine whose largest GPU holds roughly four times the weights in bf16,
or several NVIDIA GPUs of one machine that hold them together, in beta
([Several GPUs](training-recipes.md#several-gpus)). On Apple GPUs and CPUs even a 0.6B base does not fit a 16 GB Mac.

1. Open the model and click **Train**.
2. **Method**: open **More methods** and pick **Full fine-tuning**.
3. **Task**: pick the **Data** version and check the **Instructions**.
4. **Training**: pick a preset.
5. **Compute › Pool**: **Automatic**, or a named pool.
6. Check the **Summary**, then click **Train vN**.

```sh
curl -s http://127.0.0.1:8000/api/models/support-triage/versions \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"kind": "lora", "method": "full", "learning_rate": 1e-5, "epochs": 2}'
```

`kind` stays `lora` for every trained version; `method` decides what trains.

- **Storage**: each version keeps a full copy of the weights. **Export…** downloads them
  ([What a version keeps](training.md#what-a-version-keeps)).
- **Serving**: the version runs as its own engine, named after it (`support-triage@3`), placed and given a GPU like a
  base, and holding that memory alone. Deploying a LoRA version moves the model back to its base's engine
  ([Engines](../reference/how-serving-works.md#engines)).
- DPO and GRPO cannot continue a full fine-tuned version: it has no adapter.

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

- Test examples stay out, unseen for scoring.
- A run needs at least 20 pairs. **Max rows** caps how many it reads.

DPO trains on the pairs only, not on the dataset's rows. The dataset still gives the held-out rows that score the
version, so it needs at least 10 rows.

### Collect pairs

1. Get corrections, in the **Playground**
   ([Rate or correct an answer](feedback.md#rate-or-correct-an-answer-in-the-playground)) or from an app
   ([Send feedback on an answer](../api/chat-completions.md#send-feedback-on-an-answer)).
2. Review them on **Feedback**, and accept each or edit it ([Review feedback](feedback.md#review-feedback)).
3. The Train page counts them on **Preference pairs**. `GET /api/models/{name}/feedback/pairs`, with a signed-in
   session, returns `pairs`, `min_pairs` and `refusal`.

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

A [rebase](models.md#rebase-onto-a-newer-base) does not rebuild a version that continued another: rebuild the one it
started from, then continue it by hand.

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
- **Answers per prompt**: 2, 4, 8 or 16, 4 by default.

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

- **Scoring**: by the same graders that rewarded it. Read its **Mistakes** too: a version can learn what a grader
  rewards without giving better answers.
- A rebase does not rebuild a version that continued another.

Learn more: [GRPO Trainer](https://huggingface.co/docs/trl/grpo_trainer) in the TRL docs, and the paper that
introduced GRPO, DeepSeekMath, [Shao et al., 2024](https://arxiv.org/abs/2402.03300).
