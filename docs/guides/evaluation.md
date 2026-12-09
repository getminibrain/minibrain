---
title: Evaluation
description: How every version is scored, the rule that decides what can be deployed, and where to read and compare the results.
sidebar:
  order: 6
---

Every version of a custom model is scored on rows it never trained on, by the model's graders, before it can be
deployed. v0 is scored as soon as the model has rows to score it on, and each trained version when its run ends, the
same way, so versions can be compared. Scores live on the model's **Evaluation** tab and on the **Evaluations** page.

A model can also start with no data at all: v0 is then **Not scored** until you add [test examples](#the-golden-set)
or pick a dataset, and is scored on them as soon as they arrive ([Start with no data](#start-with-no-data)).

## How a version is scored

A version is scored on its model's [golden set](#the-golden-set) and on the rows the dataset version it uses sets
aside ([Splits](data.md#splits)):

- **Held-out rows**, 15% of the rows and at most 500, plus every example of the golden set, give the main score. Every
  version made from the same dataset version and the same golden set is scored on the same rows.
- The **test set**, 10% and at most 50, gives a second score, and the latency figures. A model with no data yet has
  no test set, and its latency is measured on the golden set.

A scoring job answers both with the version's instructions and adapter on the full-precision base, decoding the way
serving does; a classifier's answers are held to its labels. The model's graders then score each answer. When the
data changes between two versions, the Evaluations page says so under **Data vs live**, with a link to compare the
data.

| Grader | Scores | For answers that are |
|---|---|---|
| Label accuracy | Share of answers that are the expected label, with macro F1, recall per label and a confusion matrix | Labels |
| Exact match | Share of answers identical to the expected one | Text, JSON or labels |
| JSON valid | Share of answers that parse and match the schema | JSON |
| JSON field match | Share of the schema's fields the answer gets right, per field; a missing field counts as `null` | JSON |
| Text similarity | Word overlap with the expected answer (token F1) | Text or JSON |
| Judge model | A model on this install scores each answer against a rubric | Text or JSON |
| Execution match | Runs the expected query and the answer on the model's database, read-only, and compares the rows ([Text-to-SQL](text-to-sql.md)) | SQL |
| SQL match | Share of answers that are the expected query, apart from whitespace and case | SQL |
| Citations | Share of answers that cite a source they were given, a chunk from the index or a passage from the row, and of cited sources that hold the words of the sentences citing them ([Answer](answer.md), [Your own RAG](your-own-rag.md)) | Text from a model with an index or passages in its data |

A classifier starts with Label accuracy, an extractor with JSON field match and JSON valid ([Extract](extract.md)), and
a rewriter ([Rewrite](rewrite.md)) and a chat assistant with Text similarity, plus the judge once a judge model is set. A
query writer ([Text-to-SQL](text-to-sql.md)) starts with Execution match and SQL match. An answerer
([Answer](answer.md)) starts with Text similarity and Citations, plus the judge with a groundedness rubric once a judge
model is set. A custom model starts with Exact match and Text similarity for text, JSON valid
and JSON field match for JSON, or Label accuracy for labels.

## How it's scored

The model's **Evaluation** tab has **How it's scored**, one summary in four groups: **Tested on** (the
held-out rows the latest scores used, the [golden set](#the-golden-set), the dataset version and newer data the next
version will be made from), **Expected answers** (the checks on an extractor's, a rewriter's or a query writer's
expected answers), **Scoring** and **Deploy rule**. Everyone reads it; a Builder edits a row with the pencil beside
it, which opens **Answers**, **Graders** (with the judge), **Judge rubric** or **Deploy rule** in a dialog.

- **Answers**: the contract and its preset: one of a set of labels (Classify), fields held to a JSON schema
  (Extract), the input rewritten in your style (Rewrite), a SQL query on your database (Text-to-SQL, with the
  database and its schema), free text (Chat assistant), or a JSON schema with your own instructions (Custom).
- **Graders**: the graders that run, ticked in the **Graders** dialog. The judge, when picked, gives the main score; otherwise the first grader does.
- **Judge** and **Rubric**: any base on this install. It defaults to the install's judge model (Settings ›
  Models › Judge model) or, when none is set, the model's own base. A larger base judges better. Judging runs as
  its own job, and a score is cached per answer, so the same answer is not judged twice. For an admin, both this
  picker and Settings › Models › Judge model end with **Recommended, not downloaded**: catalogue models suited to
  judging (Qwen3.5 9B, Qwen3 14B, phi 4 and Qwen3 8B) that fit a machine of the install and are not on it yet.
  Picking one opens it in Discover to download; once downloaded it is listed with the other bases. The judge always
  runs on this install, so judging sends nothing out: a reference model, Claude on Amazon Bedrock included, is judged
  like a version but is not offered as the judge ([Reference models](reference-models.md#read-the-results)).
- **Deploy rule**: **Target**, **Thresholds**, **Beats live** and **General ability**, edited together in the
  **Deploy rule** dialog: see [The target score](#the-target-score) and below.

Changing the graders or the judge offers **Save and re-score**: every scored version answers its held-out rows again,
one job each, so versions stay comparable.

## The deploy rule

A version can be deployed only when every part of its model's deploy rule holds on its held-out rows:

- **At least as good as the deployed version on its main metric**: on by default. With nothing live yet, every
  scored version passes. When the deployed version was scored on another golden set, the check fails until you
  **Score them again**, since the two scores come from different rows.
- **Add threshold**: a metric, a comparison and a value, such as Label accuracy at least 85%. There are none by
  default. A threshold names a metric the model's graders produce, such as `label_accuracy` or `macro_f1` for Label
  accuracy; one on any other name, such as a latency, is refused with the metrics you can pick, in the UI, the API
  and a model file. A threshold left on a metric the graders no longer produce, after the graders changed, shows a
  warning under it with the metrics to pick instead, its check on each version says so, and **Save** waits until it
  is changed or removed.
- **General ability at most N points below v0**: off by default. When on, a version passes only once its
  [general ability](#general-ability) is scored and has not dropped more than N points below its base's.
- **Meets the target**: on when a [target score](#the-target-score) is set and **Deploy only versions that meet it**
  is on, which it is by default.

Changing the rule does not re-score. A version that was live before can always be deployed again, whatever the rule
says, so a rollback is never blocked ([Deployments](deployments.md#roll-back)). **Deploy vN** stays greyed out on a
version that fails the rule, and its tooltip names the check that failed.

A version with no score shows **Not scored** wherever the rule's status shows (Evaluations, the version's page, the
Versions compare and Rebases), never **Passes**. The default rule still lets it go live while nothing is live, so v0
of a model with no data can be deployed from the model's **Deploy** dialog, which says "Nothing measures this version
yet"; **Evaluations** offers no one-click **Deploy** for it. A threshold, a required target or a general ability check
needs a score, so with one of those set a version with no score is refused, and the reason says to add test examples
or pick a dataset to score it.

## The Evaluation tab

- **Scores**: the main metric of each ready version, with the target and the deploy rule as lines and the deployed
  version marked. A hollow dot does not meet the rule. Above the chart, the [headline](#the-headline) of the latest
  scored version and, when a target is set, whether training is needed.
- **Where it fails**: pick a version at the right, then **Wrong** (held-out rows it does not get fully right),
  **Changed vs vN** (rows whose answer changed against the deployed version), and **By label** for a classifier
  (recall per label, worst first) or **By field** for an extractor (each field's share right, worst first); the count
  of rows shown sits at the right. Open a row for the whole conversation and the grader's reason.
- **How it's scored**: above.
- **Test examples**: the golden set's examples, with **Add test examples** (Builder role).
- **Reference models**: GPT, Claude, Gemini or another API scored on the same rows, when an admin has turned them on
  ([Reference models](reference-models.md)). Until one is scored it is one line: why they are off, or that none is
  scored yet, beside **Score reference models**; the table shows once there is a run.

## The Evaluations page

**Evaluations** in the sidebar has one row per model: its avatar, its name and, under the name, the measure its
versions are scored by, such as Label accuracy or Text similarity. **Live** is the version serving requests and its
score. Collapsed, the rest of the row is the latest candidate: the newest scored version newer than the live one, or
else the newest still in progress. It shows the held-out **Score**, the change **vs live**, whether it passes the
**Deploy rule**, when it was scored and its status: Queued, Training, Scoring, Not deployed or Failed. Click the
model to list each of its versions under it, the live one marked **Live**; the candidate then moves into that list.
**Deploy vN** sits at the end of a row whose version can go live.

<img class="dark:sl-hidden" src="../assets/screenshots/evaluations-light.webp" alt="The Evaluations page with one row per model: its measure, the live version and its score, and for a model with nothing live its latest candidate's score, deploy rule result, status and Deploy button">
<img class="light:sl-hidden" src="../assets/screenshots/evaluations-dark.webp" alt="The Evaluations page with one row per model: its measure, the live version and its score, and for a model with nothing live its latest candidate's score, deploy rule result, status and Deploy button">

Search by model name and filter by model and status with the menus beside the search. **One row per version** lists every version of
every model in one table. The column picker adds the kind, latency and cost.

Click a version for its details:

- The [headline](#the-headline), with this version, v0 and the best reference model side by side, then Status, the held-out score, **vs live**, **Data vs live**, **Test set**,
  **Invalid answers** (answers outside the model's labels or JSON schema), **p50** and **p95** latency, **GPU time / 1M tokens** and,
  when an admin prices the pool, **Cost / 1M tokens**.
- The score of each grader, and **Can it go live?** with each check of the deploy rule, met or not.
- For a classifier, recall and precision per label and the confusion between labels. For an extractor, **Fields**
  (each field's share right) and **Wrong fields** (each wrong field beside the expected value). For a rewriter,
  **Rewrites**: each original beside the expected rewrite and this version's, with the differences marked. For a
  query writer, **Queries**: each question with the expected query beside this version's, whether their rows match,
  the row counts and the error when one failed. For free text, **Answers**: each
  held-out conversation with the expected answer, this version's and the live version's, with their scores and the
  judge's reasons, and a filter for **Worse than live**.
- **Mistakes**: up to 20 held-out rows it got wrong.
- **Model details**, **Model card** and **Deploy vN**.

Latency is measured on the test set, one request at a time. GPU time per 1M tokens is measured on the held-out rows,
in batches, on the machine that scored them; an admin sets each pool's price per hour under Settings › Compute ›
Compute prices to turn it into a cost. The same price gives a training run its cost
([Compute, memory and cost](training.md#compute-memory-and-cost)).

## General ability

Training on one task can cost general skills an app still relies on: following instructions, reasoning, formats.
So every version is also scored on a small fixed set that ships with the release and runs offline:

| Set | From | Rows | Right when |
|---|---|---|---|
| Instruction following | IFEval (Apache-2.0) | 200 | Every instruction in the prompt is followed, checked the IFEval way |
| Maths word problems | GSM8K test split (MIT) | 200 | The final number matches |
| General knowledge | MMLU test split (MIT) | 200 | The letter of the right option, answered held to A to D |

General ability is the mean of the three. The version answers without the model's instructions, with its adapter or
weights loaded, so the score shows what training did to the model itself. The base is scored once, on v0 or another
prompt-only version on it, and shared with every model on the same base; each trained version is scored as its own
`general` job after its task scores. Both run on any worker that scores, and never change what is live. They run
behind your own jobs and deploys: a training or scoring queued while a general run holds the machine starts within a
minute, a deployed model waiting for that GPU starts at the worker's next check-in, and the general run carries on
after it from the rows it already answered ([Jobs](../reference/jobs.md#states)). On an NVIDIA GPU a run answers as many
rows at once as half the free memory holds, up to 64, so it takes minutes rather than half an hour on a large GPU.

- A version's page shows **General ability** beside the main score in its summary, with the change against its base,
  and a **General ability** section with each set, the base's score and the job.
- A drop of more than 5 points against the base, or more than the deploy rule allows when it includes general
  ability, shows **Dropped over N pts** on the version, in **Compare** and on the model card. With 200 questions a
  set, a score moves by about 2 points by chance alone, so a smaller drop is usually noise.
- A version made before this feature, or whose run failed, has **Score general ability** (Builder role).
- The set is the same on every install and for every model, which is what makes scores comparable across versions
  and bases; it cannot be changed or turned off. Questions of your own belong in the model's
  [test examples](#the-golden-set), which every version is scored on too.
- The set is chosen by `scripts/build_general_suite.py` and listed, with its licences, in `THIRD_PARTY_NOTICES.md`
  ([Third-party notices](../security/supply-chain.md#third-party-notices)).
  A new release that changes it marks earlier scores as scored on an earlier set.

## Compare two versions

On the model's **Versions** tab, tick two versions and click **Compare vA and vB**, or use **Compare with…** in a
version's menu. The page shows both versions' scores on the held-out rows, their general ability against each one's base, their data, settings and recipe, the
held-out answers that differ, and the rows added, removed or relabelled between their data. **Try name@N** opens the
Playground on a version, and **Deploy vN** deploys it.

## The golden set

The golden set is a model's test examples: inputs with the answer they should get, checked by a person. It defines
the task, and 20 to 50 examples is a good start. Builders add them on the model's **Evaluation** tab, under **Test
examples › Add test examples**:

- **Write one…**: one message and the expected answer.
- **Import a file…**: paste or choose a file in JSON Lines, a JSON list, CSV or TSV. Each example has an `input` (or
  `question`, `prompt`, or `messages` for a conversation that ends with a user turn) and the expected answer
  (`expected`, `answer` or `label`). Rows that cannot be read are listed with the reason; inputs already in the golden
  set are left as they are.
- **Pick from the dataset…**: search the model's dataset version and tick rows. A model with no data yet has none to
  pick.
- **Save from the Playground**: opens the Playground, where **Save as test example** on an answer adds it.
- Low-scoring live answers can become test examples too: see [Failure modes](monitoring.md#failure-modes).

The **Golden set** row under **How it's scored › Tested on** says how many examples it holds and which version of it the versions were
scored on. A golden set holds at most 2,000 examples.

Remove one with the bin icon on its row. Every change is audited (`feedback.example`, `feedback.example_import`,
`feedback.example_remove`).

What the golden set guarantees:

- **Every version is scored on it.** Its examples join the held-out rows of every version, whichever dataset version
  the version uses.
- **No version trains on it.** A version trained after an example joins leaves out any dataset row with the same
  input, ignoring case and spacing, and few-shot examples never come from it. A version trained before an example
  joined may have seen that input.
- **It is versioned with the model.** Each version records the golden set it was scored on (golden set v1, v2 and so
  on, a new one whenever the examples change). When the examples change, **How it's scored › Tested on** names the versions
  scored on another golden set and offers **Score them again**: one job each, so versions stay comparable. The model
  card records the golden set's version and size.

### Start with no data

In **Add model**, pick **Dataset › No data yet** (already picked on an install with no datasets). The model is
created with its base, its **Output** and its **Instructions**, and v0 is that base with those instructions and that
output format, with no score: nothing has been scored yet, and no scoring job is queued. **Labels** needs at least
two labels typed, since there are no answers to read them from; **JSON fields** needs its schema and **SQL query** its
database, as with data.

- v0 shows **Not scored** on its version page and in its version picker, the **Versions** tab, the model's
  **Overview**, **Evaluations** and **Models**, and its deploy rule status reads **Not scored** too.
- v0 can be tried in the Playground and deployed as it is; the deploy dialog says "Nothing measures this version yet"
  ([The deploy rule](#the-deploy-rule)).
- The **Versions** list on the model's **Overview** says once that nothing measures v0 yet, with links to add test
  examples or pick a dataset.

While v0 has no score, it is scored as soon as there is something to score it on:

- Test examples added under **Test examples › Add test examples** (**Write one…** or **Import a file…**) or
  saved from the Playground score v0 on the golden set.
- A dataset picked under **Dataset** on the model's **Data** page scores v0 on the held-out rows of its latest
  version, and on the golden set when there is one. v0 is then the baseline **Train v1** is compared with.

Through the API, leave out `dataset` in `POST /api/models` to start with no data. `test_examples` (a list of `input`
or `messages`, and `expected`) or `test_examples_text` (the same file formats as Import) add a golden set in the same
call, and v0 is scored on it at once; for a classifier sent with no labels and no dataset, the labels then come from
the examples' expected answers.

## The target score

The target score is what good looks like: the score the model's main metric should reach on the held-out rows and
the golden set. Set it under **How it's scored › Target** (the pencil opens **Deploy rule**), or with `PUT /api/models/{name}/target`; it is audited
as `model.target` and does not re-score.

- When a prompt-only version, v0 usually, meets the target and no version is trained yet, the Evaluation tab and the
  model page say plainly that no training is needed, and why: its score against the target on how many golden
  examples and held-out rows. The model's status says "No training needed: v0 meets the 85% target", its next step
  is **Deploy v0: no training needed** instead of training, and the version's model card records it.
- When v0 falls short, the page names the gap a trained version has to close and links to the Train page, or to the
  Data page when the model has no data yet.
- Until a version is scored, the target cannot be met: with **Deploy only versions that meet it** on, a version with
  no score is not deployed until test examples or a dataset score it.
- The model's **Overview** shows the target under **About › Target**, such as "85% · v1 meets it" or "85% · v0 25.0 pts
  short", and **Current setup › Target score** says whether it is required to deploy.
- On the Evaluation tab, **Scores** draws the target as a line.
- With **Deploy only versions that meet it** on, the default, the deploy rule requires the target: **Deploy vN** stays
  greyed out on a version below it, with the reason. Turn it off to keep the target as a goal only.
- The notification for a finished training run or scoring says whether the version met it, such as "Fast Orchid v7:
  91.2%, target 90% met, +3.1 vs live" ([Notifications](monitoring.md#notifications)).

A model's `model.yaml` holds the same target under `target.min_score` ([Config as code](config-as-code.md#target)).

## The headline

One line sums up a scored version: its score against the target, against the live version (or v0 when nothing else
is live), and, when a [reference model](reference-models.md) was scored on the model, against the best-scoring one with
its cost per 1M tokens and p50 latency beside. For example:

```text
v3 91.2%, meets the 90% target; +3.1 pts vs live v2; −2.2 pts vs GPT-4.1 at 31% of its cost, p50 180 ms against 640 ms
```

Costs are per 1M tokens, prompt and output: measured GPU time, priced per pool when an admin sets prices, against the
reference model's list price. When the version has no price, the reference model's list price is shown on its own.

- On the version page, the line opens **Summary**, with a dot that is green when the target is met. The main score
  beside it shows the change against the target, live and the baseline, and **Evaluation** adds the reference model
  as a column, so score, p50 and p95 latency and cost per 1M tokens sit side by side with live and v0.
- On the **Evaluation** tab it heads **Scores** for the latest scored version, and on the **Evaluations** page a table
  under it puts this version, live, v0 and the reference model side by side.
- The model card records it, and `GET /api/models/{name}/versions` returns it as `headline`.
