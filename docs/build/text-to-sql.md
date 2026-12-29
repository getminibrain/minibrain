---
title: Text-to-SQL
description: Turn plain questions into one read-only SQL query on your database, scored by running both queries and comparing rows.
sidebar:
  order: 7
---

Text-to-SQL turns a question in plain words into one SQL query on your database: "How much has Ada Brightwell spent
in total?" into a `SELECT` with the joins and the sum it needs. The model, a query writer, is shown your tables and
columns, and is scored by running its query and the expected one and comparing their rows.

<img class="docs-shot dark:sl-hidden" data-path="/models/new" src="../assets/screenshots/sql-database-light.webp" alt="Add model with Demo shop questions as the dataset: SQL query suggested as the output, run read-only on the Demo shop SQLite database">
<img class="docs-shot light:sl-hidden" data-path="/models/new" src="../assets/screenshots/sql-database-dark.webp" alt="Add model with Demo shop questions as the dataset: SQL query suggested as the output, run read-only on the Demo shop SQLite database">

## Add a query writer

Needs: the Builder role, a dataset of questions with the query that answers each, and a database.

1. Open **Models › Add model** and pick the base and the dataset.
2. **Output**: when most of the dataset's answers are SQL, **SQL query** is suggested.
3. In the **Output** card, pick the database its queries run on: a PostgreSQL or MySQL connection from
   **Settings › Connections** ([Data](data.md)), or **Demo shop**. minibrain reads its tables and columns at once; a
   database it cannot reach is refused with the reason.
4. Name the model and click **Create model**.

Version 0, the base with instructions that hold the schema and a few examples from the data, is scored on the
held-out rows as soon as the base is on the install. It can be deployed as it is.

Through the API: `POST /api/models` with `"preset": "sql"` and a `database`, `{"connection_id": 3}` or
`{"demo": "shop"}`. `GET /api/sql-databases` lists the databases on offer. In a model file: `task: sql` with a
`database` ([Config as code](../install/config-as-code.md#database)).

To try it, use the demo data. **Demo shop** is a small SQLite database that ships with minibrain: an invented garden
shop with customers, products, orders and their lines. **Demo shop questions** ([Demo data](data.md#demo-data)) holds
233 questions about it, each with the SQLite query that answers it.

## The database

:::caution
Use a database user that can only read, and only the tables the model needs: minibrain never writes, but the user's
grants are the real control.
:::

A connection a query writer uses cannot be deleted.

The model sees the schema in a compact form, one line per table, with the dialect (PostgreSQL, MySQL or SQLite):

```text
customers(id INTEGER, name TEXT, town TEXT, country TEXT, joined DATE)
orders(id INTEGER, customer_id INTEGER, ordered_on DATE, status TEXT)
```

- Tables the expected queries name come first. A table shows at most 40 columns. Past about 6,000 characters, the
  remaining tables are listed by name only.
- System schemas are left out; for MySQL only the connection's own database is read.
- The schema is read when the database is picked. After the database changes, click the pencil beside **Evaluation ›
  How it's scored › Answers**, then **Read the schema again** (`PUT /api/models/{name}/database`). The next version
  sees it.

Your own instructions (**Add model › Instructions › Edit**, or **Train › Instructions**) replace version 0's: write
`{database}` where the schema belongs and `{dialect}` for its name, or leave them out and the schema is added at the
end.

## The data

Each row is a question and the query that answers it, in one of two shapes:

- Two columns. A column whose values read as SQL is proposed as the answer, and a `schema` or `context` column as
  context ([Context columns](data.md#context-columns)).
- Chat JSON Lines, whose last assistant message is the query.

Write the expected queries in your database's dialect.

## How it's scored

| Grader | Scores |
|---|---|
| Execution match | The main score: both queries run on the database, and a row counts as right when they return the same rows |
| SQL match | The model's query is the expected one, apart from whitespace and case |

Execution match compares results, not SQL, so a different query that returns the same rows is right:

- Rows compare in any order, unless the expected query ends with `ORDER BY`.
- Columns compare by their values, in any order and whatever their names; numbers match to six decimals.
- Each query runs for at most 10 seconds and returns at most 1,000 rows. When both return more, they are compared only
  if the expected query has `ORDER BY`.
- A query that fails, is refused or runs too long scores 0, and keeps its error for the results.

The queries of each scoring run as their own job on the coordinator, after the version answers, so the version shows
**Scoring** until they finish. Reinforcement training (GRPO) rewards every grader but Execution match, since training
never reaches your database.

## Only one read-only SELECT runs

Each query is checked before it reaches the database, and anything but one read-only `SELECT` is refused without
running:

- It starts with `SELECT` or `WITH`, with no second statement after a semicolon.
- Writes and side effects are refused anywhere in it, a `WITH` included: `INSERT`, `UPDATE`, `DELETE`, `MERGE`,
  `INTO`, `CREATE`, `DROP`, `ALTER`, `TRUNCATE`, `GRANT`, `CALL`, `LOCK`, row locks (`FOR UPDATE`, `FOR SHARE`), and
  functions that sleep, lock, read files or reach other sessions, such as `pg_sleep`, `dblink` and `load_file`, called
  by a plain, quoted or bracketed (`[name]`) name.
- Dollar quoting, backslashes inside quotes, `UESCAPE` and comments that run code (`/*! … */`) are refused, so every
  database reads the query as the check did.

Then it runs read-only: PostgreSQL in a read-only transaction with a statement timeout, SQLite on a read-only
connection, MySQL in a read-only transaction with a server time limit (`MAX_EXECUTION_TIME`). Connections pass the network
policy every time.

## Read the results

- **Evaluations** › a version › **Queries**: each held-out question with the expected query beside the version's,
  whether their rows match, each one's row count and the error when one failed. **Not matching** keeps the rows that
  failed or returned other rows, failures first.
- The model's **Evaluation** tab, **Where it fails**: the rows below a full score, and **Changed vs vN** against the
  deployed version.

## Checks on your data

**Evaluation › How it's scored › Expected answers** lists **Expected queries that fail or return nothing**. With the
first scoring on a data version, up to 2,000 of its expected queries run on the database. The check names those that
fail, return no rows or return more rows than can be compared. They teach wrong SQL, and every version scores 0 on
them: fix them or drop the rows. `GET /api/models/{name}/answer-checks` returns the same.

## Serving

Apps call `/v1/chat/completions` with the model's API name and the question as the user message; the answer is the
query. minibrain does not run it: the app runs it on its own connection, which should be read-only too. Picking
another kind of answer under **Evaluation › How it's scored › Answers** moves the model to that preset.
