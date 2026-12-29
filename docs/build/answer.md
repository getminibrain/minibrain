---
title: Answer
description: Answer questions from your own documents with citations, from a search index per model that filters by access group.
sidebar:
  order: 4
---

Answer turns a question into an answer taken from your documents, with the passages it came from: "How many days of
leave do I get?" into "Staff get 25 days of paid annual leave each year [1]", with `[1]` pointing at the leave policy.
The model's **index** holds the documents, split into chunks and searched for every question. Facts that change, need
a citation or sit behind access rules come from the index, which you sync when the documents change, without training
again.

:::note[At a glance]
- Add the documents on the model's **Index** tab, then click **Sync**.
- Nothing syncs on its own. An index holds at most 200,000 chunks.
:::

<img class="docs-shot dark:sl-hidden" data-path="/models/policy-answers/index" src="../assets/screenshots/index-light.webp" alt="The Index tab of Policy answers: up to date, one table source with 5 documents in 10 chunks, the top 5 chunks within 2,000 tokens for each request, and the Demo HR policies source, readable by everyone">
<img class="docs-shot light:sl-hidden" data-path="/models/policy-answers/index" src="../assets/screenshots/index-dark.webp" alt="The Index tab of Policy answers: up to date, one table source with 5 documents in 10 chunks, the top 5 chunks within 2,000 tokens for each request, and the Demo HR policies source, readable by everyone">

## Add an answerer

Needs: the Builder role, and a dataset of questions with the answers you expect, or none yet.

1. Open **Models › Add model** and pick the base and the dataset.
2. Under **Output**, click **Change**, pick **Answers with citations** and click **Done**.
3. Name the model and click **Create model**.
4. On the model's **Index** tab, click **Add source** and pick the documents ([The index](#the-index)).
5. Click **Sync**.

Version 0 is scored on the held-out rows once the index has synced; rows that carry their own passages in a Context
column are scored at once ([Your own RAG](your-own-rag.md)). Through the API: `POST /api/models` with
`"preset": "answer"`. Any custom model can have an index: the switch on its **Index** tab turns retrieval on.

### Try the demo documents

**Add demo data** adds **Demo HR policies**: five short Markdown policies of an invented bicycle maker, on annual
leave, sick leave, hybrid working, expenses and parental leave ([Demo data](data.md#demo-data)).

1. **Add model** with **Dataset › No data yet** and **Output › Answers with citations**.
2. On **Index**, **Add source › Data source**, pick `demo_hr_policies.jsonl` and click **Add source**. Each file is
   one document, titled by its heading.
3. Click **Sync**, then ask in **Try a search** or the Playground: "How many days can I carry over?".

The documents ship with minibrain, so this works offline once the embedding model is on the install.

## The data

Each row is a question and the answer you expect, with its citations where you have them, in one of two shapes
([Data](data.md)):

- Two columns. Names such as `question` and `answer` are picked up on their own.
- Chat JSON Lines, whose last assistant message is the answer.

Every row needs an answer. The rows are the questions every version is scored on, and a trained version learns the
style of its answers from them.

## The index

**Add source** reads documents from one of four places:

| Source | Reads |
|---|---|
| **Upload files** | Text, Markdown, reStructuredText or HTML up to 5 MB each; PDF and Word (`.docx`) up to 15 MB. Stored on this install |
| **Server folder** | Every such file under a folder the Folder sources policy allows ([Policies](../operate/policies.md)), read in place |
| **Object storage** | Every such object under an `s3://` path, through an S3 connection ([Data](data.md)) |
| **Data source** | One document per row of a source on **Data**: a text column, and optionally title, key and access columns |

**Sync** runs an `index_sync` job, shown on **Jobs** and cancellable:

1. Each source is read. A folder or bucket file whose size and modification time (or ETag) have not changed is not
   read again.
2. Each document is split into chunks of about 1,200 characters, on paragraph and sentence breaks, with about 200
   characters shared between neighbours. A chunk never spans two PDF pages or two sections of a Word file.
3. Only documents whose text changed are embedded again. A file deleted from a folder or bucket leaves the index.
4. The tab shows the documents, chunks, last sync and each file that could not be read, with the reason.

The summary's status reads **Up to date**, **Out of date** after a source or setting changed, **Syncing**, or **Last
sync failed** with the reason. Nothing syncs on its own: click **Sync** when the documents change.

:::caution
Removing a source removes its documents from the index at once, with no sync.
:::

### PDF and Word files

PDF and Word files are read on this install, with `pypdf` and `python-docx`; nothing is sent anywhere.

- **PDF**: the text of each page. Each chunk keeps its page, and citations name it, as "Leave policy.pdf, p. 4" and
  `page` on [`/v1` citations](../api/chat-completions.md#citations). The title is the PDF's own title or its file name.
- **Word** (`.docx`): paragraphs and tables, in order; each heading starts a new section. The title is the file's own
  title, its first heading or its file name. Save older `.doc` files as `.docx`.

A file that cannot be read fails on its own, with its reason under **Documents**, and the sync goes on:

| File | Fix |
|---|---|
| A scanned PDF with no text layer | Run OCR first, such as `ocrmypdf`, and index the result. Pages with text in a partly scanned PDF are indexed |
| A PDF or Word file with a password | Save a copy without one |
| A damaged file, or a `.doc` renamed `.docx` | Save it again as `.docx` or PDF |
| Over 15 MB, or a PDF over 2,000 pages | Split it |
| Over 20 million characters of text, more than 120 seconds to read, or more than 2 GiB of memory to read on Linux | Split it |

PDF and Word files are read in a separate process, one file at a time, so a file that takes too long or too much
memory stops only that process. A file that failed is not read again on the next sync until it changes; its reason
stays under **Documents**.

### The embedding model

An embedding model turns chunks and questions into vectors, so search can match by meaning. It runs on this
install's CPU and comes from the catalogue: Granite Embedding 30M English by default, or Granite Embedding 107M
Multilingual, 97M Multilingual R2 or 311M Multilingual R2 for other languages. It is never downloaded at request
time.

- An Admin downloads it from **Discover**, accepting its licence, or imports its files. When it is missing, an Admin's
  **Sync** on the **Index** tab accepts the licence and downloads it first; a Builder asks an Admin.
- Embedding models cannot be deployed, picked as a base or used in the Playground.
- Removing its download keeps every index's chunks, but search stops until it is back or another is picked
  ([Remove a download](models.md#remove-a-download)).
- With `MINIBRAIN_OFFLINE=1` everything works once its files are on the install
  ([Air-gapped installs](../install/air-gapped.md)).

## How it answers

For every call, the gateway searches the index with the last user message. The search is hybrid: by meaning, with
the embedding model, and by words, with BM25, a keyword ranking. The two rankings are fused, so a chunk that ranks
well on both comes first. The best chunks go into the model's instructions under `Sources:`, numbered `[1]`, `[2]`,
and come back in `citations` ([Citations](../api/chat-completions.md#citations)).

| Setting | Default | Does |
|---|---|---|
| Switch at the top of **Index** | On for Answer | **Off**: the model answers without the index |
| **Only answer from the documents** | Off | With no chunk that matches the question's words or meaning, the reply says the documents do not answer it, without calling the model |
| **Index settings › Chunks** | 5 | The most chunks a request gets, up to 20 |
| **Index settings › Token budget** | 2,000 | The most tokens those chunks take together, up to 32,000. A chunk that does not fit is skipped for a smaller one |
| **Index settings › Embedding model** | Granite Embedding 30M English | Changing it embeds every document again on the next sync; until then the old one is used and the setting shows **Sync to use it** |

**Index settings** is the gear beside **Try a search**. **Try a search** shows the chunks a question gets, best first,
as you or as someone in given access groups: each with its document and page, the question's words marked, and its
score (1.00 is first by meaning and by words).

A gateway on another machine asks the coordinator for the chunks. While the coordinator is unreachable, a model with
retrieval on answers without them, and one that only answers from the documents answers 503.

## Who sees which documents

A source can put its documents in **access groups**, such as `hr`; a table can also take each row's groups from a
column, separated by commas.

- A document with no access group is open to everyone who may call the model.
- A document in access groups is read only by callers in one of them.
- Admins, and keys set to **All documents**, read every document.

| Caller | Access groups |
|---|---|
| Account | **Access groups** on the person, set by an Admin under **Settings › Accounts**, plus the groups the identity provider sends with single sign-on or a proxy |
| API key | **Documents** on the key: **Open documents**, or **Access groups**. A Builder gives a key only groups they are in; a key loses a group its creator leaves, and **All documents** when its creator stops being an Admin |
| App answering for a person | The request's `retrieval.groups` narrows the key's groups to that person's; it never widens them |
| Playground and **Try a search** | The signed-in person's groups; Admins read every document |
| Scoring | Every document, so scores do not depend on who runs them. The answers and chunks it kept show only to people and keys that read every document in the index |

What the model wrote from its documents follows the same rule. For a model whose index has a document in an access
group, its kept inputs and answers (Monitoring › Requests, feedback, live scoring and failure modes), its scored
answers, its jobs' results, the test examples in its model file and a reference model's suggested label show only to
people who read every document in the index, and only they send a failure mode to review; others see that content is
kept, as a Viewer does. The index remembers the access groups of documents that left it, when a source is removed, a
sync drops a document or a document's groups change, so that content stays with the people in those groups too.

The index's own pages follow it too. **Documents** lists only the documents you read, a source in access groups you
are not in shows without its path, files or columns, and only an Admin or someone who reads all of a source's
documents removes it.

Training data never holds the index's documents, so documents in access groups stay in the index only.

## How it's scored

Version 0 asks the base to answer from the sources in its instructions, cite them after each sentence as `[1]` or
`[1, 3]`, say when the documents do not answer, and never answer from memory. It gets no example rows in its prompt.

Scoring searches the index for each held-out question and keeps the chunks with the job, so a later sync does not
change a version's score. Score the version again after a sync that matters.

| Grader | Scores |
|---|---|
| Judge model | Once one is set: 1 to 5 against the rubric, seeing the chunks the answer had; the main score |
| Text similarity | Word overlap with the expected answer (token F1); the main score while there is no judge |
| Citations | `cited`: share of answers citing a chunk they were given. `citation_support`: share of cited chunks holding at least half the words of the sentences citing them |

The rubric weighs three things equally: **Grounded** (every claim backed by the sources, or says they do not
answer), **Correct** (agrees with the reference on every fact that matters) and **Cites** (each claim names a source
that supports it). [Evaluation](evaluation.md) covers judges and rubrics.

## Read the results

**Evaluations** › a version › **Answers and their sources** lists each held-out question, the chunks it got, the
version's answer with its scores and the judge's reason, and the expected answer, lowest scores first. A cited chunk
reads **Cited, supports** or **Cited, unsupported**. `GET /api/models/{name}/versions/{number}/answers` returns the
same. Both need every document in the index: a Builder outside one of its access groups, or a key that cannot read
them all, gets 403.

## Training

A trained version learns from the dataset's questions and answers, without the chunks. It is served and scored
with them. So training teaches tone, length and format, and the index keeps supplying the facts. Rows with passages
in a Context column train with them ([Your own RAG](your-own-rag.md)).

## API

| Call | Does |
|---|---|
| `GET /api/models/{name}/index` | The index: retrieval, sources, documents, chunks, last sync, problems |
| `PUT /api/models/{name}/index` | `retrieval` (`off`, `on`, `required`), `top_k`, `context_tokens`, `embedder` |
| `POST /api/models/{name}/index/sources` | Add a folder, bucket or table source |
| `POST /api/models/{name}/index/files` | Upload documents, with access groups |
| `DELETE /api/models/{name}/index/sources/{source_id}` | Remove a source |
| `POST /api/models/{name}/index/sync` | Sync |
| `GET /api/models/{name}/index/documents` | The documents, a page at a time: `q`, `limit` (up to 200), `cursor` |
| `POST /api/models/{name}/index/search` | Try a search, as anyone or as some groups |
| `PUT /api/keys/{key_id}/documents` | The access groups a key reads |
| `PATCH /api/accounts/{account_id}` | An account's `access_groups` |

Changes to an index, a key's documents and an account's groups are in the audit log.

## Limits

- An index holds at most 200,000 chunks.
- A folder or bucket path holds at most 10,000 documents; hidden files are skipped.
- A table source reads at most **Settings › Data › Most rows in one version** rows.
- Counts are as of the last sync: a file added to a folder shows after the next one.
- A source that cannot be read keeps its documents and shows its problem.
- A data source cannot be deleted while an index reads it.
