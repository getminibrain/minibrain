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

- An uploaded file opens **New dataset** with the file as its source. You can also drop files on **Uploads**. A file
  is stored once; a different file with a name already taken asks whether to **Replace** it (the default) or **Keep
  both**. To refresh a dataset from a newer export, upload it again and **Replace**: the datasets reading it show
  **Update**, which saves their next version ([Dataset versions](#dataset-versions)).
- An upload is at most 10 GiB by default (**Settings › Data › Upload size**, `data.upload_gib` in
  [configuration](../install/configuration.md)). It stops when it passes that size, or when it would leave less than
  1 GB free on the disk that holds uploads.
- UTF-8, UTF-16 with a byte order mark and Windows-1252 text files are read.
- Sources read in place are read again each time a dataset version is saved. A database table tells when it changed
  through its **Updated-at column**; without one, every read counts as new data.
- A database query is one `SELECT` (or `WITH … SELECT`) whose brackets pair up outside its quotes, with no second
  statement, no `INTO`, no row locks and no function that sleeps, locks, reads or writes server files or opens another
  session, such as `pg_read_file`, `dblink_exec`, `load_file` or `sleep`. On MySQL it holds no comments at all;
  PostgreSQL keeps its `#` operators. The database then runs it in a read-only transaction that the server stops after
  30 seconds (`statement_timeout` on PostgreSQL, `MAX_EXECUTION_TIME` on MySQL). Give minibrain its own read-only
  account ([Production checklist](../install/production-checklist.md#data-protection)).
- Delta Lake tables are read from folders on the server only, not from S3: mount the bucket on the server instead.
- A folder source skips hidden files and symbolic links. Each read checks afterwards that no file it read and no folder
  between it and the allowed folder was replaced, moved or turned into a link meanwhile; if one was, the read is
  refused with "the folder changed while it was read" and nothing it read is kept or shown.
- A choice an admin has not set up yet is greyed out and says what is missing.

Two larger demo sets for realistic runs are too big to ship: Demo DBpedia-14 (630,000 rows, 14 labels) and Demo
Amazon reviews (4,000,000 rows, 2 labels). In a checkout of the minibrain repository, `uv run python demo_data/build.py
--large` downloads them from Hugging Face into `demo_data/large/`, and **Add demo data** offers them as **Large sets**
from then on, added as sources. Both are over the row limit of one version, so their datasets save a
[sampled version](#dataset-versions) unless an admin raises the limit.

### Demo data

A new install starts empty. On a fresh install, **Home** opens with **Get started**: **Add the demo model and data**
adds the small sets below and the demo model in one click and opens the model, and **Add data** starts on your own.
An admin's click also accepts the base's licence, named above the button; a Builder whose install lacks the base gets
**Add the demo data** instead. **Dismiss** closes the panel for you on this browser, and it goes by itself once the
install has a dataset or a model. Any time later, **Demo data and model…** in the **+** menu on **Data** or under
**More actions** on **Models** opens **Add demo data and a model**, which asks what to add:

- **Demo sources and datasets**: the small demo datasets below, in a **Demo** folder, each saved as version 1, and the
  **Demo HR policies** documents.
- **Large demo datasets**, once built (above).
- **A demo model**: **Demo card payments**, a classifier on the card payment questions with their 10 labels, on Qwen3 0.6B.
  While the base is not on the install, only an admin can add it: it downloads the base first, and adding it accepts
  the base's licence for the install. Version 0 waits for that download and is scored once it finishes. Each time
  adds another model.

They are ordinary sources and datasets. Their `demo_` file names and the **Demo** folder mark them under **Data**, and each
dataset carries a **Demo** badge where models pick or show it: a folder's list of datasets, **Add model**, a model's
dataset picker and data line, and the **Data** column of **Models**.

| Dataset | Rows | For |
|---|---|---|
| Demo card payments | 1,000 | Labels: 10 card payment intents. The quick demo |
| Demo Banking77 | 13,083 | Labels: 77 similar banking intents, where training pays |
| Demo CLINC150 | 23,850 | Labels: 150 intents plus out of scope |
| Demo invoice fields | 300 | [Extract](extract.md): vendor, number, total, currency, due date and order number from invoice emails |
| Demo reply drafts | 240 | [Rewrite](rewrite.md): support drafts into a bookshop's house style |
| Demo shop questions | 233 | [Text-to-SQL](text-to-sql.md): questions about a garden shop, on the Demo shop database |

It also adds **Demo HR policies**, the source `demo_hr_policies.jsonl`: five short Markdown policies of an
invented bicycle maker (annual leave, sickness, hybrid working, expenses and parental leave), one row each with its
`file`, `title` and `text`. It is not a dataset: it is documents for an [Answer](answer.md) model's index, which reads it with **Index › Add
source › Data source** ([Try the demo documents](answer.md#try-the-demo-documents)).

- The files ship with minibrain, so an air-gapped install can add them too. A set larger than the
  [row limit](#dataset-versions) is left out. Adding again reuses what is there; each addition is audited.
- They delete like your own data: deleting the **Demo** folder deletes the datasets in it, and each source deletes
  under **Sources** once nothing reads it.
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
  another address or over a weaker link. **Test connection** checks the settings before saving, and **Test** checks a
  saved connection. Tests are audited.
- Each endpoint must be allowed by the network policy
  ([What leaves your network](../operate/network.md#what-leaves-your-network)). A host or endpoint written as a
  link-local address such as a cloud metadata service (169.254.169.254), or an unspecified, multicast or reserved
  address, however IPv6 carries it, is refused when saved, tested and used; this machine and private networks are
  allowed.
- Each row says which sources use the connection. A connection a source uses keeps its kind and cannot be deleted
  until those sources are, nor a database connection a [Text-to-SQL](text-to-sql.md) model queries. Model imports
  from a bucket read through a connection too ([Import a model](models.md#import-a-model)).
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
- Changes are tracked by a SHA-256 of the response, so datasets reading it say **Sources changed since vN** when the
  response changes, and **Update** saves the next version. Dataset versions copy the rows, like any source.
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

```python
import os

import httpx

with open("tickets.jsonl", "rb") as rows:
    reply = httpx.post(
        "https://minibrain.example.com/api/sources",
        params={"name_taken": "replace"},
        headers={"Authorization": f"Bearer {os.environ['MINIBRAIN_API_KEY']}"},
        files={"file": ("tickets.jsonl", rows, "application/jsonl")},
        timeout=300,
    )
reply.raise_for_status()
source = reply.json()
print(source["outcome"], source["name"], source["rows"])
```

The answer is the source, with `outcome` `created`, `replaced` or `existing`, its `table` and its `rows`, and an
`error` that says why when its rows cannot be read. An empty file answers 422.

To replace the file on a schedule, run the same command from cron, or from a task in Airflow or any other scheduler:

```text title="crontab"
15 2 * * * cd /srv/exports && ./export-tickets > tickets.jsonl && curl -fsS -X POST "https://minibrain.example.com/api/sources?name_taken=replace" -H "Authorization: Bearer $MINIBRAIN_API_KEY" -F "file=@tickets.jsonl"
```

```python title="dags/tickets_to_minibrain.py"
import os
from datetime import datetime

import httpx
from airflow.decorators import dag, task


@dag(schedule="15 2 * * *", start_date=datetime(2026, 12, 1), catchup=False)
def tickets_to_minibrain():
    @task
    def upload() -> None:
        with open("/srv/exports/tickets.jsonl", "rb") as rows:
            reply = httpx.post(
                "https://minibrain.example.com/api/sources",
                params={"name_taken": "replace"},
                headers={"Authorization": f"Bearer {os.environ['MINIBRAIN_API_KEY']}"},
                files={"file": ("tickets.jsonl", rows, "application/jsonl")},
                timeout=300,
            )
        reply.raise_for_status()

    upload()


tickets_to_minibrain()
```

A replaced file does not train anything by itself: the datasets reading it show **Update**, and a new dataset version
is what the next training run uses ([Dataset versions](#dataset-versions)).

## Find your data

**Data** lists **Datasets**, in their folders, and **Sources**, grouped by kind: **Uploads**, **Folders**, **Object
storage**, **Databases**, **Lakehouse**, **HTTPS JSON** and **Upstream routes**.

- **Search…** above the list looks in names, column names, descriptions and tags.
- A source opens on its facts (rows, columns, size, and a file's encoding), **Schema** with each column's type and how
  many of its values are empty or distinct, a preview of its rows and **Used by datasets**. Its **…** menu renames it
  or edits its description and tags; **Create dataset** starts a dataset on it.
- Every dataset, folder, source and group has its own address: a link opens it, and Cmd- or Ctrl-click opens it in a
  new tab.
- Names are unique, ignoring case: no two sources share a name, nor two datasets or two folders in the same folder.
  A taken name is refused with the next free one, such as `tickets (2).csv`.

## Create a dataset

**New dataset** (from **Add**, or **Create dataset** on a source) is one page: the name and **Create dataset** at the
top; **Auto** and **SQL** as tabs over a bar with everything that shapes the rows; the rows themselves below it; and
**Overview**, **Steps**, **Quality** and **Transcripts** in the panel on the right. The address keeps the tab you are
on (`?mode=sql` or `?mode=auto`), so a reload or a shared link opens it there. To start one from several sources at
once, tick them in a source list and choose **Make a dataset**. Datasets are shared: several models can train on the
same one. **New folder** groups them; drag a dataset onto a folder, or use **Move to…** in its menu. Deleting a folder
deletes the folders and datasets inside it, after a confirm that counts them; it is refused while a model uses a
dataset inside. Deleting a dataset lists the models that train on it, each linked, and is refused while one of their
jobs runs; deleting a source lists the datasets that read it, which go first.

1. Pick the source: the page opens with your sources listed (search them when there are many), or use the first
   button of the bar. Its menu lists every source: click one to use it, or **+** to combine it with the ones in use,
   joined by column name.
2. minibrain proposes what each row is and its columns ([Proposed columns](#proposed-columns)). The next button says
   what each row is: **Pairs** (an input and its answer), **Chats** or **Messages** ([Conversations](#conversations)).
3. For **Pairs**, the two buttons after it are the input and the answer, each showing its column's name. The input's
   menu ticks the columns the model is given, and its **As context** list the columns added below the input as
   numbered sources ([Context columns](#context-columns)). The answer's menu ticks what the model should reply; it
   shows how many values a column has, so a column of a few repeating labels stands out.
4. **Steps** in the right panel lists, in order, what changes the rows: **Rows** (skip rows with no answer, on by
   default, [filters and held-out rows](#filters-and-held-out-rows)), **Labels**, **Text** and **Personal data**
   ([built-in steps](#built-in-steps)). Tick an option to turn it on; its settings show once it is on. The tab counts
   the options that are on.
5. Check the badge beside **Create dataset**, which reads **Ready to train** or how many findings need attention.
   **Overview** shows what the dataset is built from, the verdict and the counts of rows, labels, empty and repeated
   inputs, then **Description** and **Tags**, then each finding under **Needs attention** with its rows and a fix.
   **Quality** lists every check, each with a line on what it looks for, and its tab counts the checks that stop
   training (red) and the warnings (amber).
6. Name the dataset in the title, add a description and tags if you like, and click **Create dataset**. This saves
   version 1.

The rows show as **Records** or a **Table**; the buttons at the bottom of the rows switch between them, expand every
record, and set the records to the full width or a shorter, easier line (the choice is kept). Tags are typed as
chips: Enter or a comma adds one, and the tags already used on other sources and datasets are offered as you type.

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

A plain value is one source titled by the column's name. A list, or a JSON list in a text column, is one source per
item: an item that is an object takes its `title` and its `text`, `content` or `page_content`. Several Context columns
are numbered one after the other, and empty values are left out. Answers that cite the sources as `[1]` are scored on
their citations. To train a model for the passages your own retrieval finds and call it with them, see
[Your own RAG](your-own-rag.md).

**Labels** and parts of **Text** and **Personal data** are clean-up steps that run in the query itself, so the rows
in the middle show them:

| Clean-up step | What it does |
|---|---|
| Several labels | For an input that carries more than one label: keep its most common label, or drop the input |
| Cap per label | Keep at most this many rows of each label |
| Rare labels | Drop labels with fewer rows than this (10 by default) |
| Long inputs | Drop inputs over this many tokens (2,048 by default) |
| Personal data | Mask or drop rows with emails, phone numbers, card numbers, IBANs, street addresses and postcodes |

When you add a model, **Dataset › Choose a dataset › Upload new** uploads a file and makes its dataset in one step
with the proposed columns, when the column names, values or shape back the proposal up. Otherwise the dataset waits for
you to pick them.

### Proposed columns

When you pick a source, minibrain reads up to 200 rows sampled from its first 2,000 and proposes the columns from
their names, types and values. No model is involved, and the same rows always give the same proposal. It picks the
columns for the preset the data looks like:

| Preset | Proposes |
|---|---|
| Classify | The longest text as the input, after a `subject` or `title` column when there is one, and a short column whose values repeat as the answer |
| Extract | A column of JSON objects as the answer, or else the columns whose values appear in the text, as JSON fields |
| Rewrite | Two texts of similar length that share most of their words: the original and its rewrite |
| Text-to-SQL | A column whose values read as SQL as the answer, the questions as the input, and a `schema` or `context` column as context |
| Answer | A question and an answer column, and a column named like `passages`, `contexts`, `documents` or `chunks` as context |
| Chat assistant, Custom | A column of chat turns, rows of turns that make conversations, or a question and an answer column |

For every preset, a `split` column with a value such as `test` holds those rows out. Picking another source proposes
again.

### Filters and held-out rows

- **Filters** keep only the rows where every filter matches: **is**, **is not**, **contains** (any case), **is
  filled**, **is empty**, **is at least** or **is at most** a value. Values compare as the column's type, so
  `created_at is at least 2026-01-01` compares dates and `total is at least 9` compares numbers.
- **Held-out rows** are always [held out](#splits): scored, never trained on. Use them for a `split` column, a time
  period or one customer you want to test on. The usual share is still held out at random from the rest, and the
  [built-in steps](#built-in-steps) keep them held out.

### Conversations

The button after the source says what one row is:

- **Pairs**: one example a row, as above.
- **Chats**: a column of user and assistant messages in OpenAI's chat format. The bar shows one button, the
  conversation column; the last assistant message is the answer.
- **Messages**: a log with a row per message. The bar shows four buttons: the **Conversation** column that groups the
  rows, the **Role** column, the **Text** and the **Order**. The **Role** menu also says which of its values are the
  **User** and the **Assistant**; messages with other values are left out. Each conversation becomes one example,
  answered by its last assistant message.

### From columns to SQL and back

**SQL** at the top opens the DuckDB SQL the columns write in the SQL editor. It runs in the same
locked-down sandbox as SQL you write. While the SQL is still only picked columns, filters, held-out rows and clean-up
steps over whole sources, **Auto** shows it as columns again; otherwise a line under the editor says why it cannot,
such as "it joins tables", and going back to **Auto** drops the SQL you wrote.

### Write SQL

For joins, unions or anything else columns cannot show, switch to **SQL**: DuckDB SQL over your sources that
returns a column named `input` and one named `label`, or a `messages` column. A `split` column whose value is `eval`
holds that row out. Each source is a table named after it: **Sources** in the bar lists them with their columns and
inserts a name at the cursor, **Examples** replaces the query with a worked one, such as a join or a union, and
**Format** and **Run** follow them.
Versions keep only these columns. Queries are read-only and cannot reach other files or the network. They call DuckDB's own functions for
text, numbers, dates, lists and JSON, and only `range`, `generate_series`, `unnest`, `json_each` and `json_tree` in
`FROM`; functions and views that read the server's settings or DuckDB's catalog, such as `current_setting()`,
`duckdb_settings()`, `pg_settings` or `pragma_version()`, file readers and extension functions are refused, and so
is a query nested more than 100 levels deep. For a `tickets` source with `subject`, `body` and `category` columns:

```sql
SELECT subject || ' ' || body AS input, category AS label
FROM tickets
WHERE category IS NOT NULL
```

The editor sits above the rows, with a grip between them to make it taller. It completes table and column names and
DuckDB functions, shows a column's type and values when you hover it, and marks DuckDB's errors on their line. When a
query fails, the rows area shows the error with its line, the end of the bar reads **The query failed**, and the badge
at the top turns red until it runs again. **Format** tidies the query. The rows run as you stop typing on sources under
a million rows; on larger ones, press **Run** (Cmd/Ctrl+Enter). **Auto-run** in the menu beside **Run** turns running as
you type on or off.

### Built-in steps

**Text** and **Personal data** under **Steps** also pick steps that run on the query's rows when a version is saved,
in both **Auto** and **SQL**. They always run in this order, and the version records each one with what it did.

| Step | What it does |
|---|---|
| Strip HTML | Removes tags, scripts and styles and decodes entities such as `&amp;` in every message. Answers that are JSON stay as they are |
| Scrub personal data | For each kind of [personal data](#personal-data): keep it, mask it (`[email address]`), replace it with a fake, or drop the row. Where two kinds overlap, dropping wins over masking or a fake, and a kind you keep never shields another. A cell too slow to check is masked whole as `[personal data]`, or its row dropped when any kind is set to drop |
| Chunk long inputs | Splits an input longer than the size (2,000 characters by default) into pieces, at a paragraph, line, sentence or word where it can, each repeating the last characters of the one before (200 by default). Each piece keeps the row's answer; in a conversation only the last user message is split. It runs after the scrub, so no piece holds part of a value the scrub would have found |
| Remove near duplicates | Drops a row whose input is 90% alike or more (you set the share) to an earlier one, once case and punctuation are ignored. Alike is the share of five-character pieces the two inputs have in common, found with MinHash |

A fake is consistent: the same value always becomes the same fake (a name, an `example.com` address, or digits in the
same shape, with valid check digits for card numbers and IBANs), so a model learns the shape of the data and never
emits placeholder tags. Fakes are keyed by a secret kept in the minibrain home folder, so they cannot be reversed by
trying likely values. A fake is never one of the real values the scrub found in the same data, so no one's real number
stands in for someone else's.

**Transcripts** in the panel on the right shows the effect: what each step did to the first 200 rows, and the first
10 examples after the steps, marked with the steps that changed them. Steps that make more rows than the row limit,
or leave none, stop the version with the reason. Changing the steps counts as a query change: the dataset says "Query changed since vN"
until a version is saved with them.

### Preview

The rows in the middle show the query's first rows as it returns them, before the built-in steps, as **Records** or
as a **Table**; a column's menu in the table can make it the input or the answer. The panel on the right has four
tabs:

- **Overview**: what the dataset is built from, the verdict and counts of the [checks](#data-quality), the dataset's
  description and tags, and the findings that need attention.
- **Steps**: the steps that change the rows, in order.
- **Quality**: every check on the query's rows, what it looks for and its result.
- **Transcripts**: the first 10 examples as a model trains on them, after the built-in steps: the system prompt,
  shown once above them, then each example's user and assistant turns and the answer. **Shown for** picks whose
  system prompt and format to use: a model that trains on the dataset (the first one by name is shown by default) or
  a new model of any preset. Without models, the preset the answers suggest is shown. The same tab on a saved
  version shows its stored rows.

## Dataset versions

A version is a saved copy of the query's rows. Models train and are scored on a version, never on the live sources.

<img class="docs-shot dark:sl-hidden" data-path="/data/datasets/demo-card-payments" src="../assets/screenshots/dataset-light.webp" alt="Data with the dataset Demo card payments open: its version menu at v1 · latest and Train a model, the rows, labels and splits of the version, its data quality, its query, and its first records">
<img class="docs-shot light:sl-hidden" data-path="/data/datasets/demo-card-payments" src="../assets/screenshots/dataset-dark.webp" alt="Data with the dataset Demo card payments open: its version menu at v1 · latest and Train a model, the rows, labels and splits of the version, its data quality, its query, and its first records">

- Saving a changed query (**Edit dataset**, then **Save**) makes the next version. When a source changes, the dataset
  page says "Sources changed since v1" and **Update** saves the next version. Until then, models keep training on the
  version they have. Identical rows are stored once.
- The version menu beside the title (`v2 · latest`) opens any version read-only: its rows, query, checks and the model
  versions that used it. **Compare versions…** (tick two) and a version's **Compare with latest** open a compare
  page: rows before and after, rows per label in each with the change, the query and steps of each side by side,
  and every row added, removed or relabelled, with a search and a filter by kind. Pick either version or swap them
  at the top of the page.
- **Train a model** on a dataset opens **Add model** with it picked. **Train from vN** on a version trains one of
  the models that use the dataset on that version, or starts a **New model…**.
- A dataset a training run is using cannot change or be deleted until the run ends.
- A version holds at most 200,000 rows by default. A larger query offers **Take a random sample of N rows**; the
  version records the sample and its seed, and **Save full version** in the dataset's menu saves every row once the
  limit allows. An admin changes the limit under Settings › Data › Most rows in one version.
- At most two versions save at once; a third waits up to a minute for its turn. Each save may use a quarter of the
  server's memory (at least 1 GiB), half its cores (at least 2) and a quarter of the free disk to spill to (at most
  20 GiB), for 30 seconds a query. Checking a new dataset's query runs within the preview limits. A query that needs
  more stops and says which limit it reached.
- A save reads the rows, runs the steps and checks and stores the file before it writes to the database, so serving,
  machine check-ins and other requests carry on while a large version saves.
- Paging through a version's rows reads only the rows shown: its row count, column types, example and stats are
  worked out once per version.
- A version's rows are one file named by its SHA-256, checked whenever it is read ([What a read
  checks](../operate/encryption.md#what-a-read-checks)). If the file was changed, cut or deleted in storage, the rows
  say so and name it, and **Integrity** on the version's page marks it Damaged. **Verify file** reads the whole file
  now. **Repair** saves it again from the sources, query, sample and steps the version recorded, and keeps it only
  when the rows hash the same. It says why when it cannot: a source is gone, changed or unreachable, the dataset was
  deleted, or the version is the training copy with feedback merged in, which the next training run rebuilds.
- Versions a model version used are kept. Of the rest, the last 5 per dataset are kept and older ones are removed
  with their files (Settings › Data › Version retention).

### When a source's schema changes

Each version records the columns of its sources and their types. When a source's columns change, the dataset page and
the editor compare them with the latest version's and say so in one note:

- **A column the dataset reads is gone.** "The source changed since v1: text is gone and body is new. Use body as the
  input?" When a new column looks like its replacement (the same type, and a similar name or the same values),
  **Use body** reads it instead: on the dataset page it saves the next version at once, in the editor it changes the
  picked columns or the SQL for you to save. Without a likely replacement, the note names the column and what reads
  it: "The input reads text: pick another column for it, or put text back in tickets." No version can be saved while
  the dataset reads a column that is gone; **Update**, **Save** and a model's **Train › Data** refuse with the same
  sentence.
- **A column the dataset reads has another type.** "category was text, now whole numbers: labels may not match
  earlier versions." The next version still saves; check the label balance and compare it with the last one.
- **A new column.** Only listed ("notes is new."); nothing changes until you pick it.

The compare page lists the source columns added, removed or of another type between its two versions, under **How they
were made › Source columns**. When a query names a column its sources do not have, the preview, the saved version and
the training data step say which: "no table the query reads has a column called body; the closest is text".

## Splits

Each version sets rows aside once, at random with a fixed seed, so every model version made from it is scored on the
same rows:

| Split | Size | Used for |
|---|---|---|
| Test set | 10% of rows, at most 50 | A second score on every version; never trained on |
| Held-out | 15% of rows, at most 500 | The main score; never trained on |
| Few-shot | One row per label, up to 10 (3 for free text) | The examples in prompt-only versions such as v0 |
| Training | The rest | What training fits the adapter to |

A version needs at least 10 labelled rows after cleaning (empty and repeated inputs are dropped first). These sizes
are fixed: no setting changes them.

The [golden set](evaluation.md#the-golden-set), the test examples you add to a model, joins the held-out rows of every
version, and so do the [rows you hold out](#filters-and-held-out-rows) in the dataset. How the splits are scored:
[Evaluation](evaluation.md).

## Data quality

Every version runs checks after its built-in steps, shown under **Data quality** on the dataset and on the Training
page. The editor's right panel runs them as you type on the query's rows, before the steps, except train
and test overlap and near duplicates, which need the saved version:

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

- Phone numbers are found written with spaces, dashes, dots or brackets, in groups of up to 8 digits after a national
  0 (`0151 12345678`, `030 12345678`), with a `+` or `00` country code (`+49 15112345678`, `0049 151 12345678`), or
  in one run of digits: a 0 then 9 or 10 digits (`07700900123`, `0612345678`), a German mobile (`015112345678`), a
  US number of 10 digits with a real area code and exchange (`4155550123`), or `00` and a country code with 10 to 13
  digits (`004915112345678`).
- A run of digits that is not shaped like a phone number is not taken for one: a timestamp, a number such as
  `1234567890` whose area code does not exist, a code padded with zeros (`0012345678`), a run inside a longer code
  such as `INV-0612345678`, a date and time, or a decimal. Nor is a 10-digit US-shaped run or a `00` run that follows
  `#` or a word such as order, invoice, ticket, account, ref or ID (`order 4155550123`): that is the reference it
  names. A number after `+` or one that starts with 0 is never taken for a card number.
- IBANs are found in capitals or lower case, with or without spaces, and both are checked the same way: a known
  country code, that country's length and the checksum.

- Your patterns belong to the dataset, so every model on it shares them. Each is a name (letters, digits and
  underscores, such as `EMPLOYEE_ID`) and a regular expression for one value, such as `CUST-\d{6}`. A pattern that
  takes too long on a row stops the version with its name.
- Names and places need a names model: a spaCy English pipeline Presidio runs. Presidio and spaCy come with every
  install; the model does not. An admin downloads it under **Settings › Data › Personal data** › **Download**, as a job
  from Hugging Face into `pii/` in the coordinator's home folder:

  | Model | Size | Finds |
  |---|---|---|
  | `en_core_web_lg` | 620 MB | The most names; Presidio's default and the recommended one |
  | `en_core_web_sm` | 15 MB | Fewer names, faster |

  Until one is there, the badge reads **Not set up** and names and places are not found or scrubbed; the patterns
  still run. minibrain uses `en_core_web_lg` when both are downloaded. `MINIBRAIN_PII_MODEL` names another folder or
  model, and `none` turns names off. Offline, copy the folder across instead
  ([Air-gapped installs](../install/air-gapped.md#carry-the-names-model)). Settings › Data, **Settings › This install
  › Software** and the steps panel say which model is in use.
- Street addresses are found as a house number and one to three capitalised words before Street, Road, Avenue,
  Lane, Drive and the like (`221B Baker Street`, `1600 Pennsylvania Avenue NW`), as French `12 rue de la Paix`, and as
  German `Kaiserstraße 12` or `Berliner Straße 10a`. Postcodes are found in UK (`SW1A 2AA`) and Canadian (`K1A 0B1`)
  form anywhere, as a US ZIP code after a state (`DC 20500`), and as any 4 or 5 digits, or Dutch `1012 AB`, right
  after a street. A bare 5-digit number is not taken for a postcode. A fake keeps the house number's length and the
  kind of street, and a fake postcode its shape. Town and city names are places, found by the names model.
- A version looks for names and places in its first 200,000 characters of input and says how many rows that covered;
  the patterns read every row. Scrubbing names or places reads every row through the model, which takes minutes on
  large datasets. The editor's **Quality** tab uses the patterns only.
- The patterns read a cell in time proportional to its length. A cell they cannot finish within 5 seconds counts as
  personal data and is masked whole (`[personal data]`), so nothing in it is kept unchecked.
- Detection reduces risk and is not a guarantee: it can miss personal data or flag text that is not. Who can open the
  dataset and its models stays the real control.
