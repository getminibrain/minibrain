---
title: Evaluation
description: How versions are scored, the rule that decides what can be deployed, and where to read and compare scores.
sidebar:
  order: 15
---

Every version of a custom model is scored on rows it never trained on, by the model's graders: checks, such as
Label accuracy, that mark each answer. v0 is scored as soon as there are rows to score it on, and each trained
version when its run ends, so any two versions compare.

:::note[At a glance]
- Read and compare scores on **Evaluations** in the sidebar, or on a model's **Evaluation** tab.
- The scores decide what can be deployed: by default, a version must score at least as well as the live one.
:::

<img class="docs-shot dark:sl-hidden" data-path="/evaluations" src="../assets/screenshots/evaluations-light.webp" alt="The Evaluations page with one row per model: its measure, the live version and its score, and for a model with nothing live its latest candidate's score, deploy rule result, status and Deploy button">
<img class="docs-shot light:sl-hidden" data-path="/evaluations" src="../assets/screenshots/evaluations-dark.webp" alt="The Evaluations page with one row per model: its measure, the live version and its score, and for a model with nothing live its latest candidate's score, deploy rule result, status and Deploy button">

## The Evaluations page

**Evaluations** in the sidebar has one row per model, with the measure its versions are scored by under its name.

- **Live** is the version serving requests, with its score.
- The rest of the row is the latest candidate, the newest version newer than live: **Score** on the held-out rows,
  **vs live**, whether it passes the **Deploy rule**, when it was scored, and its status. **Deploy vN** ends a row whose
  version can go live.
- Click a model to list all its versions. **One row per version** lists every version of every model in one table;
  the column picker adds kind, latency and cost.

Click a version for its details:

| Section | Shows |
|---|---|
| The [headline](#the-headline) | This version, v0 and the best reference model side by side |
| **Quality** | The held-out score, **vs live**, **Data vs live**, **Test set** and **Invalid answers** (outside the labels or schema) |
| **Speed and cost** | **p50** and **p95** latency, **GPU time / 1M tokens** and, when the pool has a price, **Cost / 1M tokens** |
| Graders | Each grader's score, and **Can it go live?** with each check of the deploy rule |
| Per task | Recall and precision per label for a classifier, each field's share right for an extractor, each rewrite, query or answer beside the expected one for the others |
| **Mistakes** | Up to 20 held-out rows it got wrong. Then **Model details**, **Model card** and **Deploy vN** |

Latency is measured on the test set, one request at a time. GPU time per 1M tokens is measured on the held-out rows,
in batches. An Admin sets each pool's price per hour under **Settings › Compute › Compute prices** to turn it into a
cost ([Compute, memory and cost](training.md#compute-memory-and-cost)).

## The Evaluation tab

A model's **Evaluation** tab has:

| Section | Shows |
|---|---|
| **Scores** | Each ready version's main score, with the target and the deploy rule as lines and the live version marked. A hollow dot fails the rule. Above it, the latest headline |
| **Where it fails** | For the version picked: **Wrong** rows, **Changed vs vN** against live, and **By label** or **By field**. Open a row for the conversation and the grader's reason |
| **How it's scored** | What versions are tested on, how they are graded, and the deploy rule ([How it's scored](#how-its-scored)) |
| **Test examples** | The [golden set](#the-golden-set), with **Add test examples** |
| **Reference models** | GPT, Claude, Gemini or another API scored on the same rows ([Reference models](reference-models.md)) |

Scoring a reference model, and judging its answers, trains nothing, so the provider terms that limit training on its
answers do not affect it and no warning shows ([Provider terms](distillation.md#provider-terms)).

## The target score

The target is the score that is good enough: what the main metric should reach on the held-out rows and the golden
set, the model's [test examples](#the-golden-set).

Needs: the Builder role.

1. On the **Evaluation** tab, click the pencil beside **How it's scored › Target**.
2. Enter the score, such as 85%. Keep **Deploy only versions that meet it** on to make the deploy rule require it.
3. Click **Save**. Nothing is re-scored.

- When a prompt-only version, usually v0, meets the target before anything is trained, the model reads "No training
  needed: v0 meets the 85% target", and its next step is **Deploy v0: no training needed**.
- When v0 falls short, the tab names the gap a trained version has to close.
- The target shows on **Scores** as a line, under **About › Target** on the Overview, in notifications for finished
  runs, and on the model card.

API: `PUT /api/models/{name}/target`. In a `model.yaml`: `target.min_score`
([Config as code](../install/config-as-code.md#target)).

## The deploy rule

A version can be deployed only when every part of its model's deploy rule holds:

| Check | Default | Passes when |
|---|---|---|
| At least as good as the deployed version on its main metric | On | Its main score is at least live's. With nothing live, every scored version passes |
| Thresholds (**Add threshold**) | None | A metric the graders produce, such as `label_accuracy` or `macro_f1`, meets its value |
| General ability at most N points below v0 | Off | Its [general ability](#general-ability) is scored and has not dropped more than N points |
| Meets the target | On once a target is set | Its main score reaches the [target](#the-target-score) |

Edit the rule with the pencil beside **How it's scored › Deploy rule**. Changing it does not re-score.

- **Deploy vN** stays greyed out on a version that fails, and its tooltip names the check.
- A version that was live before always deploys again, so a rollback is never blocked
  ([Roll back](deployments.md#roll-back)).
- When the live version was scored on another golden set, the first check fails until you **Score them again**.

:::caution
A version with no score reads **Not scored**, never **Passes**. With the default rule it still deploys while nothing
is live; a threshold, a required target or a general ability check refuses it.
:::

## The golden set

The golden set is a model's test examples: inputs with the answer they should get, checked by a person. 20 to 50 is a
good start; it holds at most 2,000.

Needs: the Builder role.

1. On the **Evaluation** tab, open **Test examples › Add test examples**.
2. Pick one:
   - **Write one…**: a message and the expected answer.
   - **Import a file…**: JSON Lines, a JSON list, CSV or TSV. Each example has an `input` (or `question`, `prompt`,
     or `messages` ending on a user turn) and an expected answer (`expected`, `answer` or `label`).
   - **Pick from the dataset…**: tick rows of the model's dataset version.
   - **Save from the Playground**: **Save as test example** on an answer
     ([Save a test example](feedback.md#save-a-test-example)).

What it guarantees:

- **Every version is scored on it.** Its examples join the held-out rows of every version.
- **No version trains on it.** A run leaves out any dataset row with the same input, ignoring case and spacing, and
  the example rows in a prompt never come from it. A version trained before an example joined may have seen it.
- **It is versioned.** Each change makes a new golden set version, and each version records the one it was scored
  on. When they differ, **How it's scored › Tested on** names the versions to **Score them again**.

Low-scoring live answers can become test examples too ([Failure modes](monitoring.md#failure-modes)).

### Start with no data

Pick **No data yet** under **Dataset** in **Add model**. v0 is then the base with the instructions and the output,
and reads **Not scored**. **Labels** needs at least two labels typed; **JSON fields** needs its schema and **SQL
query** its database.

v0 is scored as soon as it has something to be scored on:

- Test examples, added as above, score it on the golden set.
- A dataset scores it on the held-out rows of the dataset's latest version. **pick a dataset**, on the Overview's
  **Versions** list, opens the picker.

While the model has no data, **Add data** stands where **Train** would be, in the model's header and next to **Data**
under **About**. It opens the model's **Data** page: pick a dataset there, or create one with **New dataset**. Once
the model has a saved dataset version, **Train** on that page and in the header starts training.

Until then v0 can be tried in the Playground and deployed from the **Deploy** dialog, which says "Nothing measures this
version yet".

API: leave out `dataset` in `POST /api/models`. `test_examples` (each an `input` or `messages`, and `expected`) or
`test_examples_text` (a file's text) add a golden set in the same call, and v0 is scored on it at once.

## Compare two versions

On the **Versions** tab, tick two versions and click **Compare vA and vB**, or pick **Compare with…** in a version's
menu. The page shows both versions' scores, general ability, data, settings and recipe, the held-out answers that
differ, and the rows added, removed or relabelled between their data. **Try name@N** opens the Playground on a version;
**Deploy vN** deploys it.

## How a version is scored

A version is scored on rows its dataset version sets aside ([Splits](data.md#splits)) and on the golden set:

- **Held-out rows**, 15% of the rows and at most 500, plus every golden set example, give the main score. Versions on
  the same dataset version and golden set are scored on the same rows.
- The **test set**, 10% and at most 50, gives a second score and the latency figures.

A scoring job answers both with the version's instructions and weights, decoding the way serving does, and holds a
classifier's answers to its labels. On a machine with no GPU it waits until the model fits in RAM beside what already
runs, and a model too large for every machine in the pool is refused with what it needs
([RAM on a machine with no GPU](../install/gpus.md#ram-on-a-machine-with-no-gpu)). The model's graders then score each
answer:

| Grader | Scores | For |
|---|---|---|
| Label accuracy | Share of answers that are the expected label, with macro F1, recall per label and a confusion matrix | Labels |
| Exact match | Share of answers identical to the expected one | Text, JSON or labels |
| JSON valid | Share of answers that parse and match the schema | JSON |
| JSON field match | Share of the schema's fields right, per field; a missing field counts as `null` | JSON |
| Text similarity | Word overlap with the expected answer (token F1) | Text or JSON |
| Judge model | A model on this install scores each answer against a rubric | Text or JSON |
| Execution match | Runs the expected query and the answer read-only on the model's database, and compares the rows | SQL |
| SQL match | Share of answers that are the expected query, apart from whitespace and case | SQL |
| Citations | Share of answers that cite a source they were given, and of citations that hold the cited words | Answers from an index or passages |

Each task starts with its own graders:

| Task | Graders |
|---|---|
| Classify | Label accuracy |
| Extract ([Extract](extract.md)) | JSON field match, JSON valid |
| Rewrite ([Rewrite](rewrite.md)), Chat assistant | Text similarity, plus the judge once a judge model is set |
| Text-to-SQL ([Text-to-SQL](text-to-sql.md)) | Execution match, SQL match |
| Answer ([Answer](answer.md)) | Text similarity, Citations, plus the judge with a groundedness rubric |
| Custom | Exact match and Text similarity for text, JSON valid and JSON field match for JSON, Label accuracy for labels |

## How it's scored

**Evaluation › How it's scored** sums up one model's scoring in groups: **Tested on** (held-out rows, golden set,
dataset, newer data), **Scoring** and **Deploy rule**. Everyone reads it; a Builder edits a row with its pencil.

- **Answers**: the contract, such as one of a set of labels, fields held to a JSON schema, or a SQL query on a
  database.
- **Graders**: the ones that run. The judge, when picked, gives the main score; otherwise the first grader does.
- **Judge** and **Rubric**: any base on this install. The default is the install's judge model
  (**Settings › Models › Judge model**), else the model's own base. A larger base judges better. The picker also
  offers catalogue models suited to judging that fit your machines, under **Recommended, not downloaded**. The judge
  always runs on this install; a reference model is never offered as the judge.

Changing the graders or the judge offers **Save and re-score**: every scored version answers its rows again, one job
each, so versions stay comparable.

## General ability

Training on one task can cost general skills an app still relies on. So every version is also scored on a fixed set
that ships with the release and runs offline:

| Set | From | Rows | Right when |
|---|---|---|---|
| Instruction following | IFEval (Apache-2.0) | 200 | Every instruction in the prompt is followed |
| Maths word problems | GSM8K test split (MIT) | 200 | The final number matches |
| General knowledge | MMLU test split (MIT) | 200 | The letter of the right option |

General ability is the mean of the three. The version answers without the model's instructions, so the score shows
what training did to the model itself. The base is scored once and shared by every model on it; each trained version
is scored as its own `general` job after its task scores. These jobs yield to your training, scoring and deploys.

When no machine has a GPU, these jobs do not start on their own: 600 questions take hours on a CPU. The version's
**General ability** section says so, and **Score general ability (hours on CPU)** starts the run when you want it. A
deploy rule that requires general ability waits for that run.

- A version's page shows **General ability** beside the main score, with the change against its base.
- A drop of more than 5 points, or more than the deploy rule allows, shows **Dropped over N pts**. With 200 questions
  a set, a score moves about 2 points by chance, so a smaller drop is usually noise.
- The set is the same for every install and model, and cannot be changed or turned off. Questions of your own belong
  in the [golden set](#the-golden-set). Its sources and licences:
  [Third-party notices](../operate/supply-chain.md#third-party-notices).

## The headline

One line sums up a scored version: its score against the target, against live (or v0 when nothing else is live), and,
when a [reference model](reference-models.md) was scored, against the best one with cost and p50 latency:

```text
v3 91.2%, meets the 90% target; +3.1 pts vs live v2; −2.2 pts vs GPT-4.1 at 31% of its cost, p50 180 ms against 640 ms
```

Costs are per 1M tokens: your version's measured GPU time at the pool's price, against the reference model's list
price. The headline heads the version page, **Scores** on the Evaluation tab and the version's details on Evaluations,
and is on the model card. `GET /api/models/{name}/versions` returns it as `headline`.
