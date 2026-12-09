---
title: Your own RAG
description: Train a model to answer from the passages your own retrieval finds, cite them, and call it with those passages over the OpenAI-compatible API.
sidebar:
  order: 18
---

Many teams already have retrieval: LangChain, LlamaIndex, Elasticsearch or a vector database finds the passages that
match a question, and a model writes the answer from them. This pattern is called RAG, retrieval-augmented generation.
minibrain can be the model in that pipeline. You keep your retrieval; minibrain trains a model to answer from passages
like yours, scores how well it cites them, and serves it behind `/v1`.

## Built-in index or your own pipeline

minibrain also has its own retrieval: each model can have an index of documents it searches for every question
([Answer](answer.md)). Pick one:

| | Built-in index | Your own pipeline |
|---|---|---|
| Who finds the passages | minibrain, from the documents on the model's **Index** tab | Your app, before each call |
| What your app sends | The question | The question with its passages, in one message |
| Good when | You do not have retrieval yet, or want access groups per document in one place | Your search is already tuned, the documents live elsewhere, or you rank, filter and check access your own way |
| Training | Learns the answers' tone and format; the chunks are added when it answers | Learns from the passages themselves: answering from what it is given, citing it, and saying so when nothing answers |

The two number their sources the same way and score citations the same way, so you can start with one and add the
other.

## Shape the dataset

Each row is one question, the passages your retrieval found for it, and the answer you want, citing the passages by
their numbers:

```json
{"question": "How many days of leave do staff get?", "passages": [{"title": "Leave policy", "text": "Staff get 25 days of paid annual leave each year."}, {"title": "Holiday calendar", "text": "The office closes between Christmas and New Year."}], "answer": "Staff get 25 days of paid annual leave each year [1]."}
```

The passages can come in any of these shapes:

| Shape | Example | Each passage is titled |
|---|---|---|
| A list of objects | `[{"title": "Leave policy", "text": "…"}]` | By its `title`; the text is in `text`, `content` or `page_content` |
| A list of texts | `["Staff get 25 days…", "The office closes…"]` | By the column's name |
| One text | `Staff get 25 days…` | By the column's name |
| Several columns | `policy`, `faq`: one passage each | By each column's name |

In a CSV file, a passages column holds the list as JSON text. Empty passages are left out.

A few habits make the model better:

- **Use what your pipeline really returns**, in its order, wrong passages included. The model learns to pick the one
  that answers and leave the others alone.
- **Cite inside the sentence**: "Staff get 25 days of paid annual leave each year [1]." `[1]` is the first passage in
  the list, `[2]` the second. Cite several as `[1, 3]`.
- **Keep some rows that nothing answers**, with an answer such as "The documents do not say." The model learns to say
  so instead of making something up.

Then:

1. **Data › Add › Upload file** adds the file.
2. **New dataset**: under **Pick columns**, set the question to **Input**, the passages to **Context** and the answer to
   **Answer**. Columns named `passages`, `contexts`, `documents` or `chunks` are proposed as **Context** by themselves
   ([Data](data.md#context-columns)).
3. **Models › Add model**: pick the dataset and, under **Output › Change**, **Answers with citations** (Answer). Its
   instructions already ask for answers from the sources in the message, cited as `[n]`.

Version 0 is scored at once: when every row carries its own passages, scoring does not wait for the model's index.
The Answer preset turns retrieval on; if you will not add documents to the index, turn it off with the switch on the
**Index** tab.

### How the passages go into the prompt

The question comes first, then a blank line, `Sources:` and each passage numbered, with a blank line between them:

```text
How many days of leave do staff get?

Sources:

[1] Leave policy
Staff get 25 days of paid annual leave each year.

[2] Holiday calendar
The office closes between Christmas and New Year.
```

This is the user message. minibrain adds the model's instructions, the system prompt, in front of it. The built-in
index uses the same `Sources:` block, in the system prompt instead, so citations read the same way.

## What the version page shows

A version whose data carries passages has a **Prompt layout** section on its page (**Models › model › Versions ›
version**). It shows how that version read its passages in training:

- **Where they go and how they are marked**: in the user message after the question, the `Sources:` line, `[n] title`
  then the text, a blank line between passages.
- **In training**: how many passages a message carried, and, for people who may read rows, the most common titles.
- **User message**: the layout with placeholders such as `<question>` and `<passage 1>`.
- **System prompt, added by minibrain**: the instructions the version was trained and scored with.
- **POST /v1/chat/completions**: a request body to copy that sends passages the same way.

It is built from the version's own dataset version with the same code the trainer uses, not written by hand, so it
matches what the model saw.

When the layout differs from the version before, a note says how:

- **The message layout changed**: update how your app lays out passages before you deploy this version.
- **The system prompt or the example conversations changed**: nothing to do. minibrain adds them to every call.

`GET /api/models/<name>/versions/<n>/prompt-layout` returns the same.

## Call it with your passages

Lay the passages out as in training and send them in the last user message. `my_retriever` stands for your own
retrieval, returning each passage's `title` and `text`:

```python
import os

from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key=os.environ["MINIBRAIN_API_KEY"])


def with_passages(question: str, passages: list[dict[str, str]]) -> str:
    numbered = [f"[{number}] {passage['title']}\n{passage['text']}" for number, passage in enumerate(passages, start=1)]
    return "\n\n".join([question, "Sources:", *numbered])


passages = my_retriever.search("How many days of leave do staff get?")
reply = client.chat.completions.create(
    model="handbook",
    messages=[{"role": "user", "content": with_passages("How many days of leave do staff get?", passages)}],
)
print(reply.choices[0].message.content)
for citation in reply.model_extra["citations"]:
    print(citation["index"], citation["title"], citation["cited"])
```

With LangChain or LlamaIndex, point their OpenAI client at minibrain's `/v1` and make their prompt template produce
this message.

- **Keep the layout**: the same `Sources:` line, numbers from 1 with no gaps, the title on the number's line and the
  text below it. Send about as many passages as the version saw in training.
- **No system message**: the model's own instructions are added for you; a `system` message you send is dropped
  ([Chat completions](../api/chat-completions.md#messages)).
- **Citations come back**: the answer carries `citations`, each passage you sent with its `index`, `title`, `text` and
  `cited`, whether the answer cites it. `document` is empty, `chunk` and `score` are 0. A streamed answer carries them
  on its last chunk.
- **Your passages win**: when the message carries passages, the model's index is not searched for that call.
- `handbook` calls the live version; `handbook@2` calls version 2, whose layout its own page shows.

## How citations are scored

Every version is scored on the held-out rows with each row's own passages, by the same Citations grader as answers
from the built-in index:

| Score | Means |
|---|---|
| `cited` | The share of answers that cite at least one passage they were given |
| `citation_support` | For each answer, the share of the passages it cites that back the sentence citing them, averaged over all answers; an answer that cites nothing counts as 0 |

A cited passage backs its sentence when it holds at least half of the sentence's words of four or more letters, and
its numbers. It is a check on words, not on meaning: it catches a citation of the wrong passage, not every wrong claim.
A judge model, once one is set, reads the question with its passages and the answer, and scores how grounded it is
([Evaluation](evaluation.md)).

- A citation belongs to the sentence it is in. In "each year. [1]" the `[1]` stands alone and backs nothing, so put it
  before the full stop.
- A number with no passage, such as `[7]` when there were two, is ignored.
- A row that carries passages keeps them even when the model also has an index; only rows without passages are
  searched.

**Evaluations › version › Answers and their sources** lists each held-out question with its passages, the version's
answer and the expected one, lowest scores first. A cited passage is marked **Cited, supports** or **Cited,
unsupported**.

## Training

A trained version learns from the same messages, passages included. It learns to answer from what it is given, to
cite it and to say when the passages do not answer, so it fits your pipeline better than the base model with
instructions alone. Compare the versions on **Evaluations** before you deploy one.

## API

| Call | Does |
|---|---|
| `POST /api/datasets` | A dataset whose mapping names the passages under `context` |
| `GET /api/models/<name>/versions/<n>/prompt-layout` | The version's prompt layout, a request body and how it changed |
| `GET /api/models/<name>/versions/<n>/answers` | Each held-out answer with its passages and citation checks |
| `POST /v1/chat/completions` | The answer, with `citations` for the passages the message carried |
