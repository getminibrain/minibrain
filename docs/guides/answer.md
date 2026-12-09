---
title: Answer
description: Answer questions from your own documents with citations, through a search index per model that syncs incrementally and filters what each caller may read.
sidebar:
  order: 17
---

Answer turns a question into an answer taken from your documents, with the passages it came from: "How many days of
leave do I get?" into "Staff get 25 days of paid annual leave each year [1]", and `[1]` pointing at the leave policy.
It is a preset, like Classify, Extract and Rewrite: it sets the instructions version 0 starts with, the graders and the
rubric, and the results you read. The answer is free text.

What makes it different is the model's **index**: the documents it answers from, split into chunks and searched for
every question. A model learns behaviour and stable knowledge from training; facts that change, need a citation or sit
behind access rules come from the index, which you sync when the documents change, without training again.

## The data

Each row is a question and the answer you expect, with its citations where you have them:

- **Two columns**: the question and the answer. Column names such as `question`, `query` or `input` and `answer`,
  `output` or `label` are picked up by themselves ([Data](data.md)).
- **Chat JSON Lines** (`messages`): the last assistant message is the expected answer.

The rows are the test questions every version is scored on, and what a trained version learns its answers' style
from. Every row needs an answer: a dataset version is saved only from rows with both.

## Add an answerer

1. Open **Models** and click **Add model**, then pick the base and the dataset.
2. **Output**: click **Change**, pick **Answers with citations** (Answer) and click **Done**.
3. Name the model and click **Create model**.

The model gets an index with retrieval on. Version 0 waits until the index has synced once, then it is scored on the
held-out rows. When every row carries its own passages in a Context column, it does not wait: those rows are scored
with their passages ([Your own RAG](your-own-rag.md)). Through the API, `POST /api/models` with
`"preset": "answer"`. Any custom model can have an index: the switch on its **Index** tab turns retrieval on.

### Try the demo documents

**Add demo data** adds **Demo HR policies**: five short Markdown policies of an invented bicycle maker, on annual
leave, sickness, hybrid working, expenses and parental leave ([Demo data](data.md#demo-data)). To try Answer on them:

1. **Add model** with **Dataset › No data yet** and **Output › Change › Answers with citations**.
2. On the model's **Index** tab, click **Add source**, choose **Data source** and pick `demo_hr_policies.jsonl`. Its
   text, title and key columns are filled in; click **Add source**. Each file is one document, titled by its heading.
3. Click **Sync**, then ask in **Try a search** or the Playground: "How many days can I carry over?" or "What is the
   mileage rate?".

Nothing leaves the install: the documents ship with minibrain, so this works offline once the embedding model is on the
install. Through the API, `POST /api/models/<name>/index/sources` with `"kind": "table"`, the source's id, `"text":
"text"`, `"title": "title"` and `"key": "file"`. Their source cannot be deleted while an index reads it.

## The index

The model's **Index** tab (`/models/<name>/index`) has two parts: a summary of the index, then its **Documents**.
The summary opens with its switch: **On** in green when answers use the index, **Off** when the model answers
without it. While it is on, **Only answer from the documents** makes retrieval required. A Builder sets both there;
every label has a short explanation on hover, and the rest of the summary lays out what the index holds and how it
answers:

- **Contents**: its state (**Up to date**, **Out of date** after a source or setting changed, **Syncing** with its
  progress, or **Last sync failed** with the reason), its documents and chunks as of the last sync, and when that was.
- **Sources**: one line each, with its documents, who reads them (**Everyone**, or its access groups) and how many of
  its files could not be read. Hover a line to remove it.
- **Answers**: what each request gets and the embedding model. The gear beside **Try a search** opens **Index
  settings**.

**Try a search**, **Add source** and **Sync** sit at the top right.

<img class="dark:sl-hidden" src="../assets/screenshots/index-light.webp" alt="The Index tab of Policy answers: up to date, one table source with 5 documents in 10 chunks, the top 5 chunks within 2,000 tokens for each request, and the Demo HR policies source, readable by everyone">
<img class="light:sl-hidden" src="../assets/screenshots/index-dark.webp" alt="The Index tab of Policy answers: up to date, one table source with 5 documents in 10 chunks, the top 5 chunks within 2,000 tokens for each request, and the Demo HR policies source, readable by everyone">

**Add source** reads documents from the four below; a choice the install cannot use yet says why, such as no
allowed folder or no S3 connection:

| Source | Reads |
|---|---|
| Upload files | Text, Markdown, reStructuredText or HTML files of up to 5 MB each, and PDF and Word (`.docx`) files of up to 15 MB, stored on this install |
| Server folder | Every such file under a folder the Folder sources policy allows ([Policies](../security/policies.md)), read in place |
| Object storage | Every such object under an `s3://` path, read through an S3 connection ([Data](data.md)) |
| Data source | One document a row of a source on **Data**: a text column, and optionally a title, a key and access groups |

The dialog fills in what it can: a server folder starts at the first allowed folder, a single S3 connection is picked,
and a data source's text, title, key and access columns are guessed from their names; access groups start empty, for
everyone. Hidden files are skipped, and a folder or bucket path holds at most 10,000 documents. A table reads at most
the row limit (Settings › Data).

**Sync** runs an `index_sync` job, which shows on the Jobs page with its progress and can be cancelled:

1. Each source is read. A folder or bucket file whose size and modification time (or ETag) have not changed since the
   last sync is not read again.
2. A document is split into chunks of about 1,200 characters, on paragraph and sentence breaks, with about 200
   characters shared between neighbouring chunks. A chunk never spans two pages of a PDF or two sections of a Word
   file.
3. Only documents whose text changed are embedded again. A sync mirrors its sources: a file deleted from a folder or
   bucket leaves the index. A source that cannot be read keeps its documents and shows its problem.
4. The tab shows the documents, the chunks, the last sync and each file that could not be read, with the reason,
   above **Documents**, which refreshes while the sync runs.
   **Documents** lists the most recently synced first, 50 at a time with more as you scroll, and its search finds any
   document by title, location or source.

The counts are as of the last sync: a file added to or deleted from a folder shows after the next one. Removing a
source removes its documents from the index at once, with no sync. An index holds at most 200,000 chunks. Nothing
syncs on its own: press **Sync** when the documents change.

### PDF and Word files

PDF and Word files are read on this install, with `pypdf` and `python-docx`. Nothing is sent anywhere, so
`MINIBRAIN_OFFLINE=1` changes nothing.

- **PDF**: the text of each page. Each chunk carries its page, and citations name it: "Leave policy.pdf, p. 4" in the
  Playground's sources and in **Try a search**, and `page` in `/v1`
  [citations](../api/chat-completions.md#citations). The title is the PDF's own title, or its file name. The
  **Documents** list shows each PDF's page count.
- **Word** (`.docx`): paragraphs and tables, in order. Each heading starts a new section. The title is the file's own
  title, its first heading, or its file name. Older `.doc` files are not read; save them as `.docx`.

A file that cannot be read fails on its own, with its reason under **Documents**, and the rest of the sync goes on:

| File | Reason shown |
|---|---|
| A scanned PDF, with no text layer | No text in this PDF: scanned pages need OCR, which minibrain does not do yet. |
| A PDF or Word file with a password | This PDF is encrypted (or: This Word file is password-protected): save a copy without a password and index that. |
| A damaged file, or a `.doc` renamed to `.docx` | This PDF (or Word file) cannot be read: it may be damaged. |
| Over 15 MB, or a PDF over 2,000 pages | It is larger than 15 MB, or has more pages than minibrain reads in one file: split it. |

A PDF with some scanned pages is indexed from the pages that have text. Run OCR on scanned PDFs first, for example with
`ocrmypdf`, and index the result.

### The embedding model

Chunks and questions are embedded on this install's CPU by an embedding model from the catalogue, Granite Embedding
30M English by default (Apache 2.0, 384 dimensions), or Granite Embedding 107M Multilingual, 97M Multilingual R2 or
311M Multilingual R2 for other languages. An admin
can download one from **Discover**; the **Download** action asks them to accept its licence first. They can also
import its files. It is never downloaded at request time. When it is missing, the **Index** tab also shows its licence
to an admin, and their **Sync** accepts it, downloads the model first and starts the sync once it is ready; a builder
asks an admin.
Embedding models are not chat bases: they cannot be deployed, picked for a model or chatted with in the Playground.
Removing its download in **Discover** keeps every index's documents and chunks, but search stops until it is
downloaded again or another embedding model is picked; the confirmation names the indexes first
([Remove a download](models.md#remove-a-download)).

With `MINIBRAIN_OFFLINE=1`, everything works once the embedding model's files are on the install
([Air-gapped installs](../install/air-gapped.md)).

## How it answers

For every call, the gateway searches the index with the last user message. The search is hybrid: by meaning, with
the embedding model, and by words, with BM25, the two rankings fused so a chunk that ranks well on both comes first.
The best chunks go into the model's instructions under `Sources:`, numbered `[1]`, `[2]`, and the answer comes back
with them in `citations` ([Chat completions](../api/chat-completions.md#citations)).

The switch at the top of the Index tab turns retrieval on or off. On adds the best chunks to every request; with
**Only answer from the documents** ticked (retrieval **Required**), the model answers only when at least one chunk
matches the question's words or is close in meaning, and otherwise the reply says the documents do not answer it,
without calling the model. **Index settings**, the gear beside **Try a search**, sets:

- **Chunks**: the most chunks a request gets, 5 by default.
- **Token budget**: the most tokens those chunks may take together, 2,000 by default. A chunk that does not fit is
  skipped for a smaller one further down.
- **Embedding model**: one of the downloaded embedding models ([The embedding model](#the-embedding-model)).
  Changing it embeds every document again on the next sync. Until then search and answers keep using the model the
  documents were embedded with, and the setting shows **Sync to use it**.

**Try a search** opens a dialog that shows the chunks a question gets, best first, as you or as someone in given access
groups within what you read: each with its document and page, the question's words marked in its text, and how well
it matched (hover it for the meaning and word scores; 1.00 is first on both).

A gateway on another machine asks the coordinator for the chunks. While the coordinator is unreachable, a model with retrieval **On** answers
without them and one with retrieval **Required** answers 503.

## Who sees which documents

A source can put its documents in **access groups**, such as `hr`; a table can also take each row's groups from a
column, separated by commas. One rule decides who reads a document:

- A document with no access group is open to everyone who may call the model.
- A document in access groups is read only by callers in one of them.
- Admins, and keys set to **All documents**, read every document.

Callers get their access groups this way:

- **Accounts**: an admin gives them in Settings › Accounts, **Edit name, role and groups**. With single sign-on or a
  proxy, the groups the identity provider sends count too, so `hr` in the provider reads documents in `hr`.
- **API keys**: **Documents** on the key, **Open documents** or **Access groups** with the groups it reads. A Builder
  gives a key only groups they are in, and a key loses a group its creator leaves.
- **Apps answering for people**: the request's `retrieval.groups` narrows the search to that person's groups. It never
  widens what the key may read.
- **Playground** and **Try a search**: the signed-in person's access groups; admins read every document.
- **Scoring** searches every document, so scores do not depend on who runs them.

Training data never holds the index's documents, so documents in access groups stay in the index only.

## Instructions

Version 0 asks the base to answer from the sources in its instructions, to cite them after each sentence as `[1]` or
`[1, 3]`, to say the documents do not say when they do not answer, and never to answer from memory. It gets no
few-shot examples, so it is not shown answers without sources. A trained version keeps a short instruction.

## How it's scored

Scoring searches the index for every held-out question as it was at that moment, and keeps the chunks with the scoring
job, so a later sync does not change a version's score. Score the version again after a sync that matters.

| Grader | Scores |
|---|---|
| Judge model | Once a judge model is set: 1 to 5 against the groundedness rubric, seeing the chunks the answer had, with a one-sentence reason; the main score |
| Text similarity | Word overlap with the expected answer (token F1); the main score while there is no judge |
| Citations | `cited`: share of answers that cite at least one chunk they were given. `citation_support`: share of cited chunks that hold at least half of the words of the sentences citing them |

The rubric asks three things of each answer, equally:

- **Grounded**: every claim is backed by the sources and nothing comes from elsewhere; when the sources do not answer
  the question, the answer says so.
- **Correct**: it agrees with the reference answer on every fact that matters.
- **Cites**: each claim names its source as `[n]`, and each cited source supports it.

## Read the results

**Evaluations › version** shows **Answers and their sources**: each held-out question, the chunks the index gave it,
the version's answer with its scores and the judge's reason, and the expected answer, lowest scores first. A cited
chunk is marked **supports** when it holds the words of the sentences citing it. `GET
/api/models/<name>/versions/<n>/answers` returns the same, with `sources` on each answer.

## Training

A trained version learns from the questions and answers of the dataset, without the chunks; it is served and scored
with them. Training teaches the answers' tone, length and format, and the index keeps supplying the facts. Rows whose
passages are in a Context column train with those passages, and a call whose message carries passages answers from
them instead of the index ([Your own RAG](your-own-rag.md)).

## API

| Call | Does |
|---|---|
| `GET /api/models/<name>/index` | The index: retrieval, sources, documents, chunks, last sync, problems |
| `PUT /api/models/<name>/index` | Retrieval, chunks, token budget and embedding model |
| `POST /api/models/<name>/index/sources` | Add a folder, bucket or table source |
| `POST /api/models/<name>/index/files` | Upload documents, with access groups |
| `DELETE /api/models/<name>/index/sources/<id>` | Remove a source |
| `POST /api/models/<name>/index/sync` | Sync the index |
| `GET /api/models/<name>/index/documents` | The documents in the index, a page at a time: `q`, `limit` (up to 200), `cursor`; returns `items`, `next_cursor` and `total` |
| `POST /api/models/<name>/index/search` | Try a search, as anyone or as some groups |
| `PUT /api/keys/<id>/documents` | The access groups a key reads |
| `PATCH /api/accounts/<id>` | An account's access groups, with `access_groups` |

Changes to the index, to a key's documents and to an account's access groups are in the audit log.
