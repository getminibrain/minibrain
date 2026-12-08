---
title: Config as code
description: Keep each model in a minibrain.yaml in git, and rerun it from CI with minibrain run.
sidebar:
  order: 19
---

A model can live in one file, `minibrain.yaml`, next to the code that calls it. The file says what the model does,
which rows it learns from, how it is scored and the score it must reach. `minibrain run` makes the model match the
file, scores it, trains it when it falls short, and exits with a code a CI job can act on.

This is a model's file. The install's own settings file has the same name and lives in the coordinator's home folder
([Configuration](../install/configuration.md)); `minibrain run` refuses it.

## A model file

```yaml title="models/support-triage/minibrain.yaml"
name: Support triage
task: classify
labels: [account, billing, bug, feature]
instructions: |
  Read the support ticket and answer with the team that handles it.
source:
  sql: |
    SELECT subject || chr(10) || body AS input, category AS label
    FROM tickets WHERE created_at > '2025-01-01'
recipe:
  epochs: 2
target:
  min_score: 0.85
test_examples: tests.jsonl
```

Only `name` and `source` are required. Everything left out takes the same default as **Add model** in the UI.

| Field | Holds |
|---|---|
| `name` | The model's name. Its API name is made from it, as in the UI |
| `api_name` | The API name, when it should not be made from `name`. A file with `api_name` can rename the model |
| `description`, `tags` | As under **Settings › General** |
| `task` | `general` (Chat assistant), `classify`, `extract`, `rewrite`, `sql` (Text-to-SQL) or `custom`, the presets under **Evaluation › How it's scored › Answers** ([How it's scored](evaluation.md#how-its-scored)) |
| `base` | The base model's key, as on the Models page; the install's default when left out |
| `labels` | The labels a `classify` or `custom` model answers with. Left out for `classify`, they come from the data |
| `schema` | The JSON schema an `extract` or `custom` model answers with |
| `database` | The database an `sql` model queries: a connection by name, or a demo database (below) |
| `instructions` | The model's instructions; the task's default when left out |
| `source` | The rows it learns from and is scored on (below) |
| `steps` | Clean-up steps for rows picked as columns (below) |
| `graders`, `judge` | How answers are scored, as under **Evaluation › How it's scored** ([Evaluation](evaluation.md)) |
| `recipe` | Training settings for a run the target needs ([Recipes and memory](training-recipes.md)) |
| `target` | The score a version must reach; it is also the model's deploy rule |
| `test_examples` | The model's golden set, listed in the file or as a JSON Lines file beside it |

### Source

Rows come from the sources on the **Data** page, by their table names, in one of two forms.

As SQL, which returns an `input` and a `label` column (or a `messages` column):

```yaml
source:
  sql: SELECT text AS input, category AS label FROM tickets
```

As tables with columns, with optional clean-up steps:

```yaml
source:
  tables: [tickets]
  input: text
  label: category
  skip_empty: true
steps:
  personal_data: mask
  max_tokens: 2000
  per_label: 5000
```

`tables` with `messages: column` reads chat transcripts, and `user` and `assistant` take templates such as
`"{subject}\n{body}"`. The steps are `personal_data` (`mask` or `drop`), `max_tokens`, `conflicts` (`common` or
`drop`), `rare` and `per_label`, as in the column picker ([Data](data.md)). With SQL, write clean-up into the query.

The rows go into a dataset named after the model, or the one `source.dataset` names. With only `source.dataset`, the
model uses that dataset as it is.

### Database

A Text-to-SQL model ([Text-to-SQL](text-to-sql.md)) names the database its queries run on, and is refused without
one:

```yaml title="models/shop-questions/minibrain.yaml"
name: Shop questions
task: sql
database:
  connection: Warehouse
source:
  dataset: shop-questions
target:
  min_score: 0.8
```

`connection` is a PostgreSQL or MySQL connection's name, as under **Settings › Connections** or in the install's
`minibrain.yaml` under `connections` ([Configuration](../install/configuration.md)); the file names it and never
holds its address or secret. `demo: shop` is the bundled demo shop instead. Give one of the two.

minibrain reads the database's tables and columns when the model is created and when the file names another
database, as **Read the schema again** does in the UI. A file whose connection does not exist, is not a database,
or names an unknown demo is refused with the reason, and nothing is created.

### Target

```yaml
target:
  min_score: 0.85
  required: true
  thresholds: ["macro_f1 >= 0.8"]
  beats_live: true
  general_drop: 0.05
```

`min_score` is the model's [target score](evaluation.md#the-target-score): the score its main metric must reach on the
held-out rows and the golden set, the same value as **Evaluation › How it's scored › Target score**. `required` (on by
default) makes the deploy rule require it, like **Deploy only versions that meet it**. With `metric`, `min_score` is a
threshold on that metric instead of the target. `thresholds` adds more checks on metrics the model's graders produce;
a file whose threshold names any other metric is refused with the ones it can use, before anything changes on a new
model. `beats_live` (on by default) keeps the
deploy rule's check against the live version, and `general_drop` allows general ability at most that far below v0's
([General ability](evaluation.md#general-ability)). The target is the model's deploy rule, so the version
`minibrain run` reaches is one you can deploy.

### Recipe

`recipe` takes the training settings of the API's training run: `method` (`sft`, `full`, `dpo` or `grpo`), `epochs`,
`rank`, `learning_rate`, `max_rows`, `pool` and the rest. `recipe: default` is the default recipe.

### Test examples

```yaml
test_examples:
  - input: I was charged twice this month
    expected: billing
  - messages:
      - {role: user, content: The app closes}
      - {role: assistant, content: "Which version are you on?"}
      - {role: user, content: "4.2, on Android"}
    expected: bug
```

Or `test_examples: tests.jsonl`, one such object per line, in the file's folder. When the file lists test examples,
they are the model's whole golden set ([The golden set](evaluation.md#the-golden-set)): `minibrain run` adds the ones
missing and removes the others. Leave the field out
to keep the test examples saved from the Playground.

### What a file cannot hold

A file is refused, with the reason, when it names something it cannot hold: a `teacher`, the `answer` task or its
`index` and `retrieval` (add an Answer model in the UI), or the steps `strip_html`, `chunk`, `dedupe_near` and
`generate_qa` (`pii_scrub` is written `personal_data: mask`). Unknown fields are refused too, so a misspelt field never
goes unnoticed. A model with no data yet does not export: a file needs its `source`, so pick a dataset first.

## Run it

`minibrain run` calls the coordinator's API with an API key on **All models** whose **Agents (MCP)** role is
**Builder**: an admin creates one on the API keys page ([MCP server](../api/mcp.md#create-a-key-with-mcp-access)). A
file can add a model and pick any dataset, so a key with picked models is refused. It runs on any machine that
reaches the coordinator.

```sh
export MINIBRAIN_URL=https://minibrain.example.com
export MINIBRAIN_API_KEY=mb_…
minibrain run models/support-triage/minibrain.yaml
```

```text
support-triage: trace 4bf92f3577b34da6a3ce929d0e0e4736
support-triage: created support-triage on qwen3-0.6b with the dataset support-triage; test examples: 2 added, 0 removed; target: label_accuracy >= 0.85
support-triage: scoring v0
support-triage: training v1
support-triage: scoring v1
support-triage: v1 meets the target: label_accuracy is 0.91
```

Each run:

1. Creates the model, or changes what differs from the file. A change to the graders or the judge scores every
   version again, as in the UI.
2. Saves a dataset version from the source. Unchanged rows keep the same version.
3. Scores the baseline: version 0 on the first run, and a new prompt-only version after the data, instructions or
   answers change.
4. Stops when the baseline meets the target. Otherwise it trains a version with the recipe and scores it.
5. Exits with a code.

The first line is the run's trace ID: every call the run makes and every job it starts carries it, so it leads to
the coordinator's log lines and the jobs on the Jobs page ([Logs](../observability/logs.md#jobs)).

| Exit code | Means |
|---|---|
| `0` | The target is met, or the file sets no target and the baseline is scored |
| `1` | The trained version misses the target |
| `2` | The file or the coordinator refused it: the reason is printed |
| `3` | A job failed, or `--timeout` passed while the jobs were still running |

Running it again with no changes changes nothing: it finds the versions it scored and trained before and reports the
same result, with no new version and no new job. A failed training run is tried again on the next run. New rows,
accepted feedback or new test examples change the held-out rows, so the next run scores a new baseline and trains when
that misses the target.

A run never deploys. A model never switches base or dataset from a file: switch the base under **Settings › Base and
copies**, or duplicate the model. An answer format that removes labels or fields a live model returns needs
`--breaking` ([Evaluation](evaluation.md)). Options: [CLI](../reference/cli.md#minibrain-run).

## In CI

```yaml title=".github/workflows/models.yml"
name: models
on:
  push:
    paths: ["models/**"]
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pip install minibrain
      - run: minibrain run models/support-triage/minibrain.yaml --timeout 7200
        env:
          MINIBRAIN_URL: ${{ secrets.MINIBRAIN_URL }}
          MINIBRAIN_API_KEY: ${{ secrets.MINIBRAIN_API_KEY }}
```

The job fails when the model misses its target, so a change to the data or the instructions that makes the model worse
does not merge. Training runs on your infrastructure, on the coordinator's workers; the CI machine only waits.

## Export a model

A model made in the UI exports as a file: open the model, then **Settings › Config as code › Download
minibrain.yaml**. The file holds the model's current task, answers, database, instructions, source, steps, graders,
judge, target and test examples, and the recipe of its newest trained version.

The file round-trips: running the downloaded file against the same install reports `no changes`, and downloading again
gives the same file.

```sh
curl -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  "$MINIBRAIN_URL/api/models/support-triage/minibrain.yaml" > models/support-triage/minibrain.yaml
minibrain run models/support-triage/minibrain.yaml
```

```text
support-triage: trace 9b1c7f02d4e84a5f8a1e6c3b2d0f4e7a
support-triage: no changes
support-triage: v1 meets the target: label_accuracy is 0.91
```

## API

| Route | Does |
|---|---|
| `GET /api/models/{name}/minibrain.yaml` | The model as a file |
| `GET /api/models/{name}/file` | The same, as JSON |
| `PUT /api/models/{name}/file` | Creates or changes the model from a file, as JSON; `?breaking=true` confirms a breaking answer format |
| `POST /api/models/{name}/run` | One step of a run: scores the baseline, or trains when it misses the target. Safe to repeat |

Each needs the Builder role, and each change is in the [audit log](../security/audit.md) as if made in the UI.
