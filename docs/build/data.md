---
title: Data
description: Add the rows a model learns from, shape them into a dataset and save the versions models train and are scored on.
sidebar:
  order: 1
---

A model learns from a dataset: rows of text the model reads, each with the answer it should give. You add sources
(files or tables), build a dataset from their columns and save dataset versions. Every training run and every score
uses one saved version, so results can be reproduced. All of it is under **Data** in the sidebar, which needs the
Builder role.

## What a model needs

- A column of text the model reads and a column with the answer it should give: a label such as `billing`, a short
  answer or JSON.
- Or conversations: a `messages` column of user and assistant turns that starts with the user and ends with the
  answer, as in OpenAI's chat format. System messages are skipped.
- At least 10 rows once empty and repeated inputs are removed. Under 100, scores move a lot between versions.
- For a classifier, at least two labels.

```csv title="tickets.csv"
text,label
I was charged twice for the same order,billing
The app crashes when I open settings,bug
Please send my money back,refund
```

```json title="chats.jsonl"
{"messages": [{"role": "user", "content": "Where is my refund?"}, {"role": "assistant", "content": "Refunds reach your card within 5 working days."}]}
```

## Add a source

Open **Data** and click **Add** (the + button, or press N). Each source becomes a table that datasets read.

| Source | Reads | Needs |
|---|---|---|
| Upload file | A CSV, TSV, JSON, JSON Lines or Parquet file | No setup |
| Folder on the server | Every file of one format in a folder on the minibrain server, read in place | An admin allows the folder under Settings › Data › Folder sources |
| Object storage | Parquet, CSV, TSV, JSON or JSON Lines objects under a bucket path or pattern (S3, MinIO, Ceph) | An S3 connection under Settings › Connections |
| Database | A PostgreSQL or MySQL table, or one read-only query | A database connection under Settings › Connections |
| Lakehouse table | An Iceberg table on S3, or a Delta Lake table in a server folder | An S3 connection, or an allowed folder |
| HTTPS JSON | The rows of an `https://` URL that answers with JSON, such as an internal API ([HTTPS JSON](#https-json)) | Its host allowed by the network policy |
| Upstream route calls | The kept inputs and answers of the calls through an upstream route, in a range of time ([Distillation](distillation.md)) | An upstream route that keeps request inputs and answers |

- To refresh a dataset from a newer export, upload the file again and choose **Replace**: the datasets reading it show
  **Update**, which saves their next version ([Dataset versions](#dataset-versions)).
- An upload is at most 10 GiB by default (**Settings › Data › Upload size**, `data.upload_gib` in
  [configuration](../install/configuration.md)). It stops when it passes that size, or when it would leave less than
  1 GB free on the disk that holds uploads.
- UTF-8, UTF-16 with a byte order mark and Windows-1252 text files are read.
- Sources read in place are read again each time a dataset version is saved. A database table tells when it changed
  through its **Updated-at column**; without one, every read counts as new data.
- A database query is one `SELECT` (or `WITH … SELECT`): a second statement, `INTO`, row locks and functions that
  sleep, lock, read or write server files or open another session are refused. The database runs it in a read-only
  transaction that the server stops after 30 seconds. Give minibrain its own read-only account
  ([Production checklist](../install/production-checklist.md#data-protection)).
- Delta Lake tables are read from folders on the server only, not from S3: mount the bucket on the server instead.
- A folder source skips hidden files and symbolic links.

### Demo data

A new install starts empty. **Add the demo model and data** under **Get started** on **Home** adds the small sets below
and the demo model in one click. Any time later, **Demo data and model…** in the **+** menu on **Data** or under
**More actions** on **Models** asks what to add:

- **Demo sources and datasets**: the small demo datasets below, in a **Demo** folder, each saved as version 1, and the
  **Demo HR policies** documents.
- **A demo model**: **Demo card payments**, a classifier on the card payment questions with their 10 labels, on Qwen3
  0.6B. While the base is not on the install, only an admin can add it: it downloads the base first, and adding it
  accepts the base's licence for the install.

| Dataset | Rows | For |
|---|---|---|
| Demo card payments | 1,000 | Labels: 10 card payment intents. The quick demo |
| Demo Banking77 | 13,083 | Labels: 77 similar banking intents, where training pays |
| Demo CLINC150 | 23,850 | Labels: 150 intents plus out of scope |
| Demo invoice fields | 300 | [Extract](extract.md): vendor, number, total, currency, due date and order number from invoice emails |
| Demo reply drafts | 240 | [Rewrite](rewrite.md): support drafts into a bookshop's house style |
| Demo shop questions | 233 | [Text-to-SQL](text-to-sql.md): questions about a garden shop, on the Demo shop database |

It also adds **Demo HR policies**: five short policies of an invented bicycle maker. It is not a dataset: it is
documents for an [Answer](answer.md) model's index ([Try the demo documents](answer.md#try-the-demo-documents)).

- The files ship with minibrain, so an air-gapped install can add them too. Each addition is audited.
- They delete like your own data.
- Through the API, `POST /api/demo-data` with `datasets`, `large`, `model` and `accept_license`.

### Connections

Object storage, database and lakehouse sources read through a named connection, so nobody types a bucket key or a
database password into a source. Admins add them under **Settings › Connections** (**New connection**); Builders pick
them by name.

| Kind | Fields |
|---|---|
| S3-compatible bucket | **Endpoint** (empty for AWS), **Region**, **Bucket** (when set, sources and imports must be in it), **Access key**, **Secret key** and **Path-style addressing** for MinIO and Ceph |
| PostgreSQL, MySQL | **Host**, **Port**, **Database**, **User** (one that can only read) and **Password**, with an **SSL mode** |

- The secret is encrypted on the server and never shown again; typing a new one replaces it. Saving or testing a new
  host, port or endpoint scheme, or a weaker **SSL mode**, asks for the secret again, so a saved secret never goes to
  another address or over a weaker link. Tests are audited.
- Each endpoint must be allowed by the network policy
  ([What leaves your network](../operate/network.md#what-leaves-your-network)). A link-local address such as a cloud
  metadata service (169.254.169.254), or an unspecified, multicast or reserved address, is refused; this machine and
  private networks are allowed.
- A connection cannot be deleted while a source or a [Text-to-SQL](text-to-sql.md) model uses it. Model imports from a
  bucket read through a connection too ([Import a model](models.md#import-a-model)).
- Connections can be set in the `connections:` section of `minibrain.yaml` instead, with the secret in a file or an
  environment variable; those are locked in the UI ([Configuration](../install/configuration.md#example)).
- **DuckDB extensions**, on the same page, lists the readers S3, database, Iceberg and Delta Lake sources need and
  whether each is installed, with the commands to install them online or from a copied folder
  ([Air-gapped installs](../install/air-gapped.md#carry-the-duckdb-extensions)).

### HTTPS JSON

**Add › HTTPS JSON** reads the rows of one URL that answers with JSON, such as an internal API or a report export.

| Field | Holds |
|---|---|
| **URL** | An `https://` address, with its query string: `https://api.example.com/v1/tickets?status=closed`. Plain `http://` and user names or passwords in the URL are refused |
| **JSON path** | The keys to the list of rows, joined by dots, such as `data.items` for `{"data": {"items": [...]}}`. Empty when the response is the list itself. A number picks a list item: `results.0.rows` |
| **Header** and **Header value** | Optional, for an API key or token, such as `Authorization` and `Bearer …`. The value is encrypted on the server like a connection's secret and never shown again; **Replace** types a new one |
| **Name** | Taken from the URL if empty |

- Each item of the list is a row and its keys are the columns, as in a JSON Lines upload; a list of plain values
  becomes one `value` column. A wrong JSON path is refused with the keys found at that level.
- The source is read like a file when a query runs or a dataset version is saved, at most once every 30 seconds: one
  `GET`, which must answer within 30 seconds, with at most 64 MB and at most the row limit of one version
  (Settings › Data). Redirects are refused: give the final URL.
- **No paging and no incremental sync**: minibrain reads the whole response every time and follows no `next` link or
  cursor. For an API that pages, export the rows to a file and upload it
  ([Send rows from a script](#send-rows-from-a-script)), or point the URL at an endpoint that returns them all.
- The host must be allowed by the network policy: with **Allowlist** it must be under **Allowed hosts**, and
  **Offline** (or `MINIBRAIN_OFFLINE=1`) refuses it with that reason. **Settings › Network › Destinations** lists each
  HTTPS JSON source's host and whether it is allowed
  ([What leaves your network](../operate/network.md#what-leaves-your-network)).
- The source's **…** menu has **Change URL and header**. A URL on another host, port or scheme asks for the header
  value again, so a saved value never goes to another address. Adding a source and every change to one are audited,
  without the header value.

### Send rows from a script

A script or scheduler can send rows to minibrain instead: it uploads a CSV or JSON Lines file to the same endpoint as
**Upload file**, `POST /api/sources`, with an API key.

1. An admin or a Builder creates the key under **API keys**: **Models** on **All models**, **Agents (MCP)** set to
   **Builder** ([Create a key with MCP access](../api/mcp.md#create-a-key-with-mcp-access)); a Builder's lasts 90
   days at most. A key for some models only, or with no MCP access, is refused. The upload acts as the person who made
   the key, with the Builder role.
2. The script sends the file as the multipart field `file`. The first upload adds the source, and its table name comes
   from the file name: `tickets.jsonl` becomes `tickets`.
3. Later runs send `name_taken=replace`: the source keeps its id, name and table, so dataset SQL keeps working, and the
   datasets reading it say their sources changed. Content that is already uploaded is not stored twice
   (`outcome: existing`).

```sh
curl -X POST "https://minibrain.example.com/api/sources?name_taken=replace" \
  -H "Authorization: Bearer $MINIBRAIN_API_KEY" \
  -F "file=@tickets.jsonl"
```

The answer is the source, with `outcome` `created`, `replaced` or `existing`, its `table` and its `rows`, and an
`error` that says why when its rows cannot be read. An empty file answers 422.

To replace the file on a schedule, run the same command from cron, or from a task in Airflow or any other scheduler:

```text title="crontab"
15 2 * * * cd /srv/exports && ./export-tickets > tickets.jsonl && curl -fsS -X POST "https://minibrain.example.com/api/sources?name_taken=replace" -H "Authorization: Bearer $MINIBRAIN_API_KEY" -F "file=@tickets.jsonl"
```

A replaced file does not train anything by itself: the datasets reading it show **Update**, and a new dataset version
is what the next training run uses ([Dataset versions](#dataset-versions)).

## Create a dataset

**New dataset** opens from **Add**, or from **Create dataset** on a source. Datasets are shared: several models can
train on the same one, and **New folder** groups them. Deleting a folder deletes the folders and datasets inside it; it
is refused while a model uses a dataset inside. A dataset cannot be deleted while a job of a model that trains on it
runs, and a source only after the datasets that read it.

1. Pick the source. In its menu, **+** combines another source with the ones in use, joined by column name.
2. minibrain proposes what each row is and its columns ([Proposed columns](#proposed-columns)): **Pairs** (an input and
   its answer), **Chats** or **Messages** ([Conversations](#conversations)).
3. For **Pairs**, tick the input columns the model is given, the columns to add **As context**
   ([Context columns](#context-columns)) and the answer the model should reply.
4. Under **Steps** in the right panel, turn on what changes the rows: **Rows** (skip rows with no answer, on by
   default, [filters and held-out rows](#filters-and-held-out-rows)), **Labels**, **Text** and **Personal data**
   ([built-in steps](#built-in-steps)).
5. Check the badge beside **Create dataset**: **Ready to train**, or how many findings need attention. **Overview**
   lists each finding under **Needs attention** with its rows and a fix.
6. Name the dataset and click **Create dataset**. This saves version 1.

Several **Input** columns are read one after the other, a line each. Several **Answer** columns become one JSON
object with a field for each, the answer an [Extract](extract.md) model gives.

### Context columns

A **Context** column holds what the model should read along with the input: the passages a search found, a document,
or a table's schema. Each value is laid out below the input as a numbered source, the way the built-in index lays out
its chunks:

```text
How many days of leave do staff get?

Sources:

[1] Leave policy
Staff get 25 days of paid annual leave each year.
```

Answers that cite the sources as `[1]` are scored on their citations. For the shapes a Context column can take, see
[Passages and good rows](your-own-rag.md#passages-and-good-rows); to train a model for the passages your own retrieval
finds and call it with them, see [Your own RAG](your-own-rag.md).

**Labels** and parts of **Text** and **Personal data** are clean-up steps that run in the query itself, so the rows
in the middle show them:

| Clean-up step | What it does |
|---|---|
| Several labels | For an input that carries more than one label: keep its most common label, or drop the input |
| Cap per label | Keep at most this many rows of each label |
| Rare labels | Drop labels with fewer rows than this (10 by default) |
| Long inputs | Drop inputs over this many tokens (2,048 by default) |
| Personal data | Mask or drop rows with emails, phone numbers, card numbers, IBANs, street addresses and postcodes |

### Proposed columns

When you pick a source, minibrain proposes the columns from their names, types and values, for the preset the data
looks like. No model is involved. For every preset, a `split` column with a value such as `test` holds those rows out.

### Filters and held-out rows

- **Filters** keep only the rows where every filter matches. Values compare as the column's type, so
  `created_at is at least 2026-01-01` compares dates and `total is at least 9` compares numbers.
- **Held-out rows** are always [held out](#splits): scored, never trained on. Use them for a `split` column, a time
  period or one customer you want to test on. The usual share is still held out at random from the rest, and the
  [built-in steps](#built-in-steps) keep them held out.

### Conversations

The button after the source says what one row is:

- **Pairs**: one example a row, as above.
- **Chats**: a column of user and assistant messages in OpenAI's chat format; the last assistant message is the answer.
- **Messages**: a log with a row per message. Pick the **Conversation** column that groups the rows, the **Role**
  column, the **Text** and the **Order**, and which **Role** values are the **User** and the **Assistant**; messages
  with other values are left out. Each conversation becomes one example, answered by its last assistant message.

### From columns to SQL and back

**SQL** at the top opens the DuckDB SQL the columns write. **Auto** shows it as columns again while it is still only
picked columns, filters, held-out rows and clean-up steps over whole sources; otherwise going back to **Auto** drops
the SQL you wrote.

### Write SQL

For joins, unions or anything else columns cannot show, switch to **SQL**: DuckDB SQL over your sources that
returns a column named `input` and one named `label`, or a `messages` column. A `split` column whose value is `eval`
holds that row out. Each source is a table named after it, and **Examples** replaces the query with a worked one, such
as a join or a union. Versions keep only these columns. Queries are read-only and cannot reach other files or the
network. They call DuckDB's own functions for text, numbers, dates, lists and JSON; file readers and extension
functions are refused. For a `tickets` source with `subject`, `body` and `category` columns:

```sql
SELECT subject || ' ' || body AS input, category AS label
FROM tickets
WHERE category IS NOT NULL
```

The rows run as you stop typing on sources under a million rows; on larger ones, press **Run** (Cmd/Ctrl+Enter).

### Built-in steps

**Text** and **Personal data** under **Steps** also pick steps that run on the query's rows when a version is saved,
in both **Auto** and **SQL**. They always run in this order, and the version records each one with what it did.

| Step | What it does |
|---|---|
| Strip HTML | Removes tags, scripts and styles and decodes entities such as `&amp;` in every message. Answers that are JSON stay as they are |
| Scrub personal data | For each kind of [personal data](#personal-data): keep it, mask it (`[email address]`), replace it with a fake, or drop the row |
| Chunk long inputs | Splits an input longer than the size (2,000 characters by default) into pieces, at a paragraph, line, sentence or word where it can, each repeating the last characters of the one before (200 by default). Each piece keeps the row's answer; in a conversation only the last user message is split |
| Remove near duplicates | Drops a row whose input is 90% alike or more (you set the share) to an earlier one, once case and punctuation are ignored |

A fake is consistent: the same value always becomes the same fake (a name, an `example.com` address, or digits in the
same shape), so a model learns the shape of the data and never emits placeholder tags. Fakes are keyed by a secret kept
in the minibrain home folder, so they cannot be reversed by trying likely values.

**Transcripts** in the panel on the right shows what each step did to the first 200 rows. Steps that make more rows
than the row limit, or leave none, stop the version with the reason.

## Dataset versions

A version is a saved copy of the query's rows. Models train and are scored on a version, never on the live sources.

<img class="docs-shot dark:sl-hidden" data-path="/data/datasets/demo-card-payments" src="../assets/screenshots/dataset-light.webp" alt="Data with the dataset Demo card payments open: its version menu at v1 · latest and Train a model, the rows, labels and splits of the version, its data quality, its query, and its first records">
<img class="docs-shot light:sl-hidden" data-path="/data/datasets/demo-card-payments" src="../assets/screenshots/dataset-dark.webp" alt="Data with the dataset Demo card payments open: its version menu at v1 · latest and Train a model, the rows, labels and splits of the version, its data quality, its query, and its first records">

- Saving a changed query (**Edit dataset**, then **Save**) makes the next version. When a source changes, the dataset
  page says "Sources changed since v1" and **Update** saves the next version. Until then, models keep training on the
  version they have. Identical rows are stored once.
- The version menu beside the title (`v2 · latest`) opens any version read-only. **Compare versions…** (tick two) shows
  what changed between them: the rows per label, the query and steps, and every row added, removed or relabelled.
- A dataset a training run is using cannot change or be deleted until the run ends.
- A version holds at most 200,000 rows by default. A larger query offers **Take a random sample of N rows**; the
  version records the sample and its seed, and **Save full version** in the dataset's menu saves every row once the
  limit allows. An admin changes the limit under Settings › Data › Most rows in one version.
- Each save may use a quarter of the server's memory (at least 1 GiB), half its cores (at least 2) and a quarter of
  the free disk to spill to (at most 20 GiB), for 30 seconds a query. A query that needs more stops and says which
  limit it reached.
- A version's file is checked whenever it is read ([What a read
  checks](../operate/encryption.md#what-a-read-checks)). If it was changed, cut or deleted in storage, **Integrity** on
  the version's page marks it Damaged. **Verify file** reads the whole file now, and **Repair** saves it again from the
  sources, query, sample and steps the version recorded.
- Versions a model version used are kept. Of the rest, the last 5 per dataset are kept and older ones are removed
  with their files (Settings › Data › Version retention).

### When a source's schema changes

Each version records the columns of its sources and their types. When a source's columns change, the dataset page and
the editor say so in one note:

- **A column the dataset reads is gone.** No version can be saved until you pick another column or put it back. When a
  new column looks like its replacement, such as `body` for `text`, **Use body** reads it instead.
- **A column the dataset reads has another type.** The next version still saves; check the label balance and compare it
  with the last one.
- **A new column.** Nothing changes until you pick it.

## Splits

Each version sets rows aside once, at random with a fixed seed, so every model version made from it is scored on the
same rows:

| Split | Size | Used for |
|---|---|---|
| Test set | 10% of rows, at most 50 | A second score on every version; never trained on |
| Held-out | 15% of rows, at most 500 | The main score; never trained on |
| Few-shot | One row per label, up to 10 (3 for free text) | The examples in prompt-only versions such as v0 |
| Training | The rest | What training fits the adapter to |

These sizes are fixed: no setting changes them.

The [golden set](evaluation.md#the-golden-set), the test examples you add to a model, joins the held-out rows of every
version, and so do the [rows you hold out](#filters-and-held-out-rows) in the dataset. How the splits are scored:
[Evaluation](evaluation.md).

## Data quality

Every version runs checks after its built-in steps, shown under **Data quality** on the dataset and on the Training
page:

- Stops the version: no row with both an input and an answer, or every row with the same label.
- Stops training: fewer than 10 rows (**Train a model** is greyed out and says why).
- Warns, never blocks: repeated inputs (training keeps the first), the same input with different labels, unbalanced
  labels (one label over 90% of rows, or a label under 10 rows), test or held-out inputs that also appear in training,
  empty or long inputs, possible [personal data](#personal-data), and near-duplicate inputs (90% alike or more to an
  earlier one, checked on the first 10 million characters of input). **Remove near duplicates** in the built-in steps
  drops them.

A warning can be dismissed for one dataset. An admin turns checks off or changes their limits under Settings › Data.

## Personal data

The personal-data check counts the rows with each kind it finds and shows a few rows with the values highlighted, so
you can judge what it found before you choose what **Scrub personal data** does with each kind.

| Kind | Found by |
|---|---|
| Email addresses, phone numbers, card numbers (Luhn-checked), IBANs (checksum-checked), street addresses and postcodes | Patterns, always |
| Your own patterns, such as `CUSTOMER_ID` | A regular expression you add under **Steps › Your patterns** |
| Names and places | Presidio with a names model, a spaCy language model downloaded under **Settings › Data** |

- Phone numbers are found written with spaces, dashes, dots or brackets, with a national 0 or a `+` or `00` country
  code, or in one run of digits. IBANs are found in capitals or lower case, with or without spaces.

- Your patterns belong to the dataset, so every model on it shares them. Each is a name (letters, digits and
  underscores, such as `EMPLOYEE_ID`) and a regular expression for one value, such as `CUST-\d{6}`.
- Names and places need a names model: a spaCy English pipeline, which does not come with the install. An admin
  downloads it under **Settings › Data › Personal data** › **Download**, from Hugging Face into `pii/` in the
  coordinator's home folder:

  | Model | Size | Finds |
  |---|---|---|
  | `en_core_web_lg` | 620 MB | The most names; Presidio's default and the recommended one |
  | `en_core_web_sm` | 15 MB | Fewer names, faster |

  Until one is there, names and places are not found or scrubbed; the patterns still run. minibrain uses
  `en_core_web_lg` when both are downloaded. `MINIBRAIN_PII_MODEL` names another folder or model, and `none` turns names
  off. Offline, copy the folder across instead
  ([Air-gapped installs](../install/air-gapped.md#carry-the-names-model)).
- Street addresses are found as a house number and a street (`221B Baker Street`), as French `12 rue de la Paix` and as
  German `Kaiserstraße 12`. Postcodes are found in UK (`SW1A 2AA`) and Canadian (`K1A 0B1`) form, as a US ZIP code
  after a state, and right after a street. Town and city names are places, found by the names model.
- A version looks for names and places in its first 200,000 characters of input and says how many rows that covered;
  the patterns read every row. Scrubbing names or places reads every row through the model, which takes minutes on
  large datasets. The editor's **Quality** tab uses the patterns only.
- A cell the patterns cannot finish within 5 seconds counts as personal data and is masked whole (`[personal data]`), so
  nothing in it is kept unchecked.
- Detection reduces risk and is not a guarantee: it can miss personal data or flag text that is not. Who can open the
  dataset and its models stays the real control.
