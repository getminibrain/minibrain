---
title: Config as code
description: Keep each model in a model.yaml in git, and rerun it from CI with minibrain run.
sidebar:
  order: 12
---

A model can live in one file, `model.yaml`, next to the code that calls it: what the model does, the rows it learns
from, how it is scored and the score it must reach. `minibrain run` makes the model match the file, scores it, trains
it when it falls short, and exits with a code CI can act on.

:::note[At a glance]
- `minibrain run` exits 0 when the target is met and 1 when the trained version misses it.
- Running again with no changes makes no new version or job.
:::

`model.yaml` is one model. The install's own settings are `minibrain.yaml`
([Configuration](configuration.md)); `minibrain run` refuses that file.

## Run a model file

Needs: an API key on **All models** with **Agents (MCP)** set to **Builder**, created under **API keys**
([Create a key with MCP access](../api/mcp.md#create-a-key-with-mcp-access)). A file can add a model and pick any
dataset, so a key with selected models is refused.

1. Write the file:

   ```yaml title="models/support-triage/model.yaml"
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

2. Run it from any machine that reaches the coordinator:

   ```sh
   export MINIBRAIN_URL=https://minibrain.example.com
   export MINIBRAIN_API_KEY=mb_…
   minibrain run models/support-triage/model.yaml
   ```

The run prints each step:

```text
support-triage: trace 4bf92f3577b34da6a3ce929d0e0e4736
support-triage: created support-triage on qwen3-0.6b with the dataset support-triage; test examples: 2 added, 0 removed; target: label_accuracy >= 0.85
support-triage: scoring v0
support-triage: training v1
support-triage: scoring v1
support-triage: v1 meets the target: label_accuracy is 0.91
```

Each run:

1. Creates the model, or changes what differs from the file. A change to the graders or judge scores every version
   again, as in the UI.
2. Saves a dataset version from the source. Unchanged rows keep the same version.
3. Scores the baseline: v0 on the first run, and a new prompt-only version after the data, instructions or answers
   change.
4. Stops when the baseline meets the target. Otherwise trains a version with the recipe and scores it.
5. Exits with a code.

| Exit code | Means |
|---|---|
| `0` | The target is met, or the file sets no target and the baseline is scored |
| `1` | The trained version misses the target |
| `2` | The file or the coordinator refused it; the reason is printed |
| `3` | A job failed, or `--timeout` passed while jobs were still running |

The first line is the run's trace ID: every call and job of the run carries it
([Logs](../operate/logs.md#jobs)). Running again with no changes reports the same result, with no new version
or job; a failed training run is tried again. New rows, accepted feedback or new test examples change the held-out
rows, so the next run scores a new baseline and trains when that misses the target.

A run never deploys. Options: [CLI](../reference/cli.md#minibrain-run).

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
      - run: minibrain run models/support-triage/model.yaml --timeout 7200
        env:
          MINIBRAIN_URL: ${{ secrets.MINIBRAIN_URL }}
          MINIBRAIN_API_KEY: ${{ secrets.MINIBRAIN_API_KEY }}
```

The job fails when the model misses its target, so a change that makes it worse does not merge. Training runs on the
coordinator's workers; the CI machine only waits.

## Export a model

**Download model.yaml**, under **Config as code** on a model's **Settings** tab, gives the file of a model made in
the UI: task, answers, database, instructions, source, steps, graders, judge, target, test examples, and the recipe
of its newest trained version. The file round-trips: running it against the same install reports `no changes`.

```sh
curl -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  "$MINIBRAIN_URL/api/models/support-triage/model.yaml" > models/support-triage/model.yaml
minibrain run models/support-triage/model.yaml
```

```text
support-triage: trace 9b1c7f02d4e84a5f8a1e6c3b2d0f4e7a
support-triage: no changes
support-triage: v1 meets the target: label_accuracy is 0.91
```

A model with no data yet does not export: a file needs its `source`.

## Reference

Only `name` and `source` are required. Everything left out takes the same default as **Add model**.

| Field | Holds |
|---|---|
| `name` | The model's name; its API name is made from it, as in the UI |
| `api_name` | The API name, when it should not be made from `name`. With it, the file can rename the model |
| `description`, `tags` | As on the model's **Settings** tab |
| `task` | `general` (Chat assistant), `classify`, `extract`, `rewrite`, `sql` (Text-to-SQL) or `custom` ([How it's scored](../build/evaluation.md#how-its-scored)) |
| `base` | The base model's key; the install's default when left out |
| `labels` | The labels of a `classify` or `custom` model; for `classify`, from the data when left out |
| `schema` | The JSON schema of an `extract` or `custom` model |
| `database` | The database of an `sql` model ([Database](#database)) |
| `instructions` | The instructions; the task's default when left out |
| `source` | The rows it learns from and is scored on ([Source](#source)) |
| `steps` | Clean-up steps for rows picked as columns |
| `graders`, `judge` | How answers are scored, as under **Evaluation › How it's scored** ([Evaluation](../build/evaluation.md)) |
| `recipe` | Training settings ([Recipe](#recipe)) |
| `target` | The score a version must reach, and the deploy rule ([Target](#target)) |
| `test_examples` | The golden set ([Test examples](#test-examples)) |

### Source

Rows come from the sources on **Data**, by their table names. As SQL returning `input` and `label` (or `messages`):

```yaml
source:
  sql: SELECT text AS input, category AS label FROM tickets
```

Or as tables with columns, with clean-up steps:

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

- `messages: column` reads chat transcripts; `user` and `assistant` take templates such as `"{subject}\n{body}"`.
- The steps are `personal_data` (`mask` or `drop`), `max_tokens`, `conflicts` (`common` or `drop`), `rare` and
  `per_label`, as in the column picker ([Data](../build/data.md)). With SQL, write clean-up into the query.
- The rows go into a dataset named after the model, or the one `source.dataset` names. With only `source.dataset`,
  the model uses that dataset as it is.

### Database

A Text-to-SQL model ([Text-to-SQL](../build/text-to-sql.md)) names the database its queries run on, and is refused
without one:

```yaml title="models/shop-questions/model.yaml"
name: Shop questions
task: sql
database:
  connection: Warehouse
source:
  dataset: shop-questions
target:
  min_score: 0.8
```

`connection` names a PostgreSQL or MySQL connection, as under **Settings › Connections** or in `minibrain.yaml` under
`connections`; the file never holds its address or secret. `demo: shop` is the bundled demo shop instead. Give one of
the two. The schema is read when the model is created and when the file names another database. A connection that
does not exist or is not a database, or an unknown demo, is refused, and nothing is created.

### Target

```yaml
target:
  min_score: 0.85
  required: true
  thresholds: ["macro_f1 >= 0.8"]
  beats_live: true
  general_drop: 0.05
```

| Key | Default | Does |
|---|---|---|
| `min_score` | none | The model's [target score](../build/evaluation.md#the-target-score): what its main metric must reach on the held-out rows and the golden set |
| `metric` | the main metric | Makes `min_score` a threshold on this metric instead of the target |
| `required` | `true` | The deploy rule requires `min_score`, like **Deploy only versions that meet it** |
| `thresholds` | none | More checks on metrics the model's graders produce. Any other metric is refused, listing the ones it can use |
| `beats_live` | `true` | The deploy rule checks against the live version |
| `general_drop` | none | General ability may fall at most this far below v0's ([General ability](../build/evaluation.md#general-ability)) |

The target is the deploy rule, so the version `minibrain run` reaches is deployable.

### Recipe

`recipe` takes the API's training settings: `method` (`sft`, `full`, `dpo` or `grpo`), `epochs`, `rank`,
`learning_rate`, `max_rows`, `pool` and the rest ([Recipes and memory](../build/training-recipes.md)). `recipe: default`
is the default recipe. `start_version` and `machine` name things on one install and are refused.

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

Or `test_examples: tests.jsonl`, one such object per line, beside the file or in a folder below it; a path that leads
out of the model file's folder is refused. When the file lists test examples, they are
the model's whole golden set ([The golden set](../build/evaluation.md#the-golden-set)): `minibrain run` adds the missing
ones and removes the others. Leave the field out to keep the test examples saved from the Playground.

## API

| Route | Does |
|---|---|
| `GET /api/models/{name}/model.yaml` | The model as a file |
| `GET /api/models/{name}/file` | The same, as JSON |
| `PUT /api/models/{name}/file` | Creates or changes the model from a file, as JSON; `?breaking=true` confirms a breaking answer format |
| `POST /api/models/{name}/run` | One step of a run: scores the baseline, or trains when it misses the target. Safe to repeat |

Each needs the Builder role, and each change is in the [audit log](../operate/audit.md) as if made in the UI.

## Limits

- A file refuses what it cannot hold, with the reason: a `teacher`, the `answer` task or its `index` and `retrieval`
  (add an Answer model in the UI), and the steps `strip_html`, `chunk`, `dedupe_near` and `generate_qa`
  (`pii_scrub` is written `personal_data: mask`). Unknown fields are refused too, so a misspelt field never goes
  unnoticed.
- A model never switches base or dataset from a file: switch the base under **Base and copies** on the model's
  **Settings** tab, or duplicate the model.
- An answer format that removes labels or fields a live model returns needs `--breaking`.
