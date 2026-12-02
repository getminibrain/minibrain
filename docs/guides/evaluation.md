---
title: Evaluation
description: How every version is scored, the rule that decides what can be deployed, and where to read and compare the results.
sidebar:
  order: 5
---

Every version of a custom model is scored on rows it never trained on, by the model's graders, before it can be
deployed. v0 is scored as soon as the model exists, and each trained version when its run ends, the same way, so
versions can be compared. Scores live on the model's **Evaluation** tab and on the **Evaluations** page.

## How a version is scored

The dataset version a model uses sets two groups of rows aside ([Splits](data.md#splits)):

- **Held-out rows**, 15% of the rows and at most 500, give the main score. Every version made from the same dataset
  version is scored on the same rows.
- The **test set**, 10% and at most 50, gives a second score, and the latency figures.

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

The model's **Evaluation** tab ends with **How it's scored** (Builder role):

- **Answers**: the contract and its preset: one of a set of labels (Classify), fields held to a JSON schema
  (Extract), the input rewritten in your style (Rewrite), a SQL query on your database (Text-to-SQL, with the
  database and its schema), free text (Chat assistant), or a JSON schema with your own instructions (Custom).
- **Graders**: tick the graders to run. The judge, when picked, gives the main score; otherwise the first grader does.
- **Judge** and **Judge rubric**: any base on this install. It defaults to the install's judge model (Settings ›
  General › Judge model) or, when none is set, the model's own base. A larger base judges better. Judging runs as
  its own job, and a score is cached per answer, so the same answer is not judged twice. For an admin, both this
  picker and Settings › General › Judge model end with **Recommended, not downloaded**: catalogue models suited to
  judging (Qwen3.5 9B, Qwen3 14B, phi 4 and Qwen3 8B) that fit a machine of the install and are not on it yet.
  Picking one opens it in Discover to download; once downloaded it is listed with the other bases. The judge always
  runs on this install, so judging sends nothing out: a reference model, Claude on Amazon Bedrock included, is judged
  like a version but is not offered as the judge ([Reference models](reference-models.md#read-the-results)).
- **Deploy rule**: see below.

Changing the graders or the judge offers **Save and re-score**: every scored version answers its held-out rows again,
one job each, so versions stay comparable.

## The deploy rule

A version can be deployed only when every part of its model's deploy rule holds on its held-out rows:

- **At least as good as the deployed version on its main metric**: on by default. With nothing live yet, every
  scored version passes.
- **Add threshold**: a metric, a comparison and a value, such as Label accuracy at least 85%. There are none by
  default.
- **General ability at most N points below v0**: off by default. When on, a version passes only once its
  [general ability](#general-ability) is scored and has not dropped more than N points below its base's.

Changing the rule does not re-score. A version that was live before can always be deployed again, whatever the rule
says, so a rollback is never blocked ([Deployments](deployments.md#roll-back)). **Deploy vN** stays greyed out on a
version that fails the rule, and its tooltip names the check that failed.

## The Evaluation tab

- **Scores**: the main metric of each ready version, with the deploy rule as a line and the deployed version marked.
  A hollow dot does not meet the rule.
- **Reference models**: GPT, Claude, Gemini or another API scored on the same rows, when an admin has turned them on
  ([Reference models](reference-models.md)).
- **Where it fails**: pick a version, then **Wrong** (held-out rows it does not get fully right), **Changed vs vN**
  (rows whose answer changed against the deployed version), and **By label** for a classifier (recall per label, worst
  first) or **By field** for an extractor (each field's share right, worst first). Open a row for the whole
  conversation and the grader's reason.
- **What it's tested on**: how many held-out rows the latest scores used, the dataset version, newer data the next
  version will be made from, the model's test examples and, for an extractor, a rewriter or a query writer, the
  checks on its expected answers.
- **How it's scored**: above.

## The Evaluations page

**Evaluations** in the sidebar has one row per model: its avatar, its name and, under the name, the measure its
versions are scored by, such as Label accuracy or Text similarity. **Live** is the version serving requests and its
score. Collapsed, the rest of the row is the latest candidate: the newest scored version newer than the live one, or
else the newest still in progress. It shows the held-out **Score**, the change **vs live**, whether it passes the
**Deploy rule**, when it was scored and its status: Queued, Training, Scoring, Not deployed or Failed. Click the
model to list each of its versions under it, the live one marked **Live**; the candidate then moves into that list.
**Deploy vN** sits at the end of a row whose version can go live.

Search by model name and filter by status and model under **Filters**. **One row per version** lists every version of
every model in one table. The column picker adds the kind, latency and cost.

Click a version for its details:

- A headline such as `v0 64% → v1 92%`, then Status, the held-out score, **vs live**, **Data vs live**, **Test set**,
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
in batches, on the machine that scored them; an admin sets each pool's price per hour under Settings › General ›
Compute prices to turn it into a cost.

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
`general` job after its task scores. Both run on any worker that scores, and never change what is live.

- A version's page shows **General ability** beside the main score in its summary, with the change against its base,
  and a **General ability** section with each set, the base's score and the job.
- A drop of more than 2 points against the base, or more than the deploy rule allows when it includes general
  ability, shows **Dropped over N pts** on the version, in **Compare** and on the model card.
- A version made before this feature, or whose run failed, has **Score general ability** (Builder role).
- The set is chosen by `scripts/build_general_suite.py` and listed, with its licences, in `THIRD_PARTY_NOTICES.md`.
  A new release that changes it marks earlier scores as scored on an earlier set.

## Compare two versions

On the model's **Versions** tab, tick two versions and click **Compare vA and vB**, or use **Compare with…** in a
version's menu. The page shows both versions' scores on the held-out rows, their general ability against each one's base, their data, settings and recipe, the
held-out answers that differ, and the rows added, removed or relabelled between their data. **Try name@N** opens the
Playground on a version, and **Deploy vN** deploys it.

## Test examples

Test examples are inputs with the answer they should get. Add one under **What it's tested on › Add test example**
(a message and the expected answer), or with **Save as test example** on an answer in the Playground. Each joins the
held-out rows of the next version's data, so the next version is scored on it and never trains on it. The dataset's
**Used by** list shows how many each model adds.

Low-scoring live answers can become test examples too: see [Failure modes](monitoring.md#failure-modes).
