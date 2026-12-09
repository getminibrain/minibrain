---
title: Text-to-SQL
description: Turn questions in plain words into one read-only SQL query on your own database, scored by running the expected query and the model's and comparing their rows.
sidebar:
  order: 16
---

Text-to-SQL turns a question in plain words into one SQL query on your database: "How much has Ada Brightwell spent
in total?" into a `SELECT` with the joins and the sum it needs. It is a preset, like Classify, Extract and Rewrite: it
sets the instructions version 0 starts with, shows the model your tables and columns, scores answers by running them,
checks your data and gives the results view. The answer is free text, one query.

## The database

A query writer belongs to one database, which it is scored on and whose tables it is shown:

- **A PostgreSQL or MySQL connection** from Settings › Connections ([Data](data.md)). minibrain reads the tables and
  columns through it and runs queries on it, always read-only.
- **Demo shop**, a small SQLite database that ships with minibrain: an invented garden shop with customers, products,
  orders and their lines. Every name and amount in it is fictional.

Use a database user that can only read, and only the tables the model needs: minibrain never writes, but the user's
grants are the real control. A connection that a query writer uses cannot be deleted.

## The data

Each row is a question and the query that answers it.

- **Two columns**: the question and the SQL. A column whose values read as SQL is proposed as the answer by
  itself, with the questions as the input and a `schema` or `context` column, if there is one, as context, added
  below the question as a numbered source ([Context columns](data.md#context-columns)); otherwise choose the columns
  on the dataset ([Data](data.md#proposed-columns)).
- **Chat JSON Lines** (`messages`): the last assistant message is the expected query.

Write the expected queries in your database's dialect. To try it, **Demo shop questions**, in the Demo folder once you
add demo data ([Demo data](data.md#demo-data)), holds 233 invented questions about the Demo shop with the SQLite query
that answers each.

## Add a query writer

1. Open **Models** and click **Add model**, then pick the base and the dataset.
2. **Output**: when most of the dataset's answers are SQL queries, **SQL query** (Text-to-SQL) is suggested.
3. **Database**, in the Output card: pick the connection or Demo shop. minibrain reads its tables and columns at once;
   a database it cannot reach is refused with the reason.
4. Name the model and click **Create model**.

Version 0 is the base with instructions that hold the schema and a few examples from the data. It is scored on the
held-out rows as soon as the base is on the install, and it can be deployed as it is.

Through the API, `POST /api/models` with `"preset": "sql"` and a `database`: `{"connection_id": 3}` or
`{"demo": "shop"}`. `GET /api/sql-databases` lists the databases you can pick. In a model file, `task: sql` with a
`database` that names the connection or `demo: shop` ([Config as code](config-as-code.md#database)).

## What the model sees

Version 0's instructions and a trained version's both hold the schema in a compact form, one line per table:

```text
customers(id INTEGER, name TEXT, town TEXT, country TEXT, joined DATE)
orders(id INTEGER, customer_id INTEGER, ordered_on DATE, status TEXT)
```

with the database's dialect (PostgreSQL, MySQL or SQLite). Large schemas are trimmed: the tables the dataset's
expected queries name come first, a table shows at most 40 columns, and once the schema reaches about 6,000
characters the remaining tables are listed by name only. System schemas are left out, and for MySQL only the
connection's own database is read.

The schema is read when the database is picked, not on every request. After the database changes, open
the pencil beside **Evaluation › How it's scored › Answers** and click **Read the schema again**; the next version sees it
(`PUT /api/models/<name>/database`).

Your own instructions (**Add model › Instructions › Edit**, or **Train › Instructions**) replace version 0's;
write `{database}` where the schema belongs and `{dialect}` for its name, or leave them out and the schema is added at
the end. In Add model, **Edit** starts from the default with `{database}` in place.

## How it's scored

| Grader | Scores |
|---|---|
| Execution match | The main score: the expected query and the model's both run on the database, and the row counts as right when they return the same rows |
| SQL match | The model's query is the expected one, apart from whitespace and case |

Execution match compares the results, not the SQL, so a different query that returns the same rows is right:

- Rows are compared in any order, unless the expected query ends with `ORDER BY`; then the order must match too.
- Columns are compared by their values, in any order; names do not matter, and numbers match to six decimals.
- A query that fails to run, is refused or takes too long scores 0, and keeps its error for the results view.
- Each query runs for at most 10 seconds and returns at most 1,000 rows. When both return more, they are compared
  only if the expected query has `ORDER BY`.

The queries of each scoring run as their own job on the coordinator, after the version answers, so the version shows
**Scoring** until they finish. Reinforcement fine-tuning rewards SQL match only, since training never reaches your
database.

## Only one read-only SELECT runs

Before anything reaches the database, each query is checked, and anything but one read-only `SELECT` is refused
without running:

- It must start with `SELECT` or `WITH`, and there is no second statement after a semicolon.
- `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `INTO`, `CREATE`, `DROP`, `ALTER`, `TRUNCATE`, `GRANT`, `CALL`, `LOCK` and
  row locks (`FOR UPDATE`, `FOR SHARE`) are refused anywhere in the query, including inside a `WITH`.
- Functions that sleep, lock, read files or reach other sessions, such as `pg_sleep`, `dblink` and `load_file`, are
  refused.
- Dollar quoting, backslashes inside quotes and comments that run code (`/*! … */`) are refused, so that every
  database reads the query the way the check did.

Then it runs read-only: PostgreSQL in a read-only transaction with a statement timeout, SQLite on a read-only
connection that refuses anything but reading, and MySQL through a read-only attachment, where the database user's
grants are what stops writes. Connections pass the network policy every time, like database sources.

## Read the results

- **Evaluations**, then a version: **Queries** shows each held-out question with the expected query beside the
  version's, whether their rows match, each one's row count and the error when one failed. **Not matching** keeps
  the rows that failed or returned other rows, failures first.
- The model's **Evaluation** tab, **Where it fails**: the rows below a full score, and **Changed vs vN** against the
  deployed version.

## Checks on your data

**How it's scored › Expected answers** lists **Expected queries that fail or return nothing**: every expected
query of the latest data version (up to 2,000) runs on the database with the first scoring on that data, and the
check names the ones that fail, return no rows or return more rows than can be compared, with the reason. They teach
the model wrong SQL and score every version 0, so fix them or drop the rows. `GET /api/models/<name>/answer-checks`
returns the same check.

## Serving

Apps call `/v1/chat/completions` with the model's API name and send the question as the user message; the answer is
the query. minibrain does not run it for them: the app runs it on its own connection, which should be read-only too.

Picking another kind of answer under **Evaluation › How it's scored › Answers**, labels, JSON fields, rewritten text
or free text, moves the model to that preset.
