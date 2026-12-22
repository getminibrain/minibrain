---
title: Your own RAG
description: Train a model to answer from the passages your own retrieval finds, cite them, and call it over /v1.
sidebar:
  order: 8
---

RAG, retrieval-augmented generation, is a pipeline where your search finds the passages that match a question and a
model writes the answer from them. Keep your retrieval (LangChain, LlamaIndex, Elasticsearch, a vector database) and
let minibrain train the model: it learns to answer from passages like yours, is scored on how well it cites them, and
is served behind `/v1`.

:::note[At a glance]
- Train on rows of question, passages and answer, then send the passages in the last user message.
- The message must keep the `Sources:` layout exactly.
:::

| | Built-in index ([Answer](answer.md)) | Your own pipeline |
|---|---|---|
| Who finds the passages | minibrain, from the model's **Index** tab | Your app, before each call |
| Your app sends | The question | The question with its passages, in one message |
| Good when | You have no retrieval yet, or want access groups per document in one place | Your search is tuned, the documents live elsewhere, or you rank and filter your own way |
| Training | Learns tone and format; the chunks are added when it answers | Learns from the passages: answering from them, citing them, saying when nothing answers |

Both number sources and score citations the same way: start with one and add the other later.

## Train on your passages

Needs: the Builder role.

1. Write a file with one row per question: the question, the passages your retrieval returned for it, and the answer
   citing them by number:

   ```json
   {"question": "How many days of leave do staff get?", "passages": [{"title": "Leave policy", "text": "Staff get 25 days of paid annual leave each year."}, {"title": "Holiday calendar", "text": "The office closes between Christmas and New Year."}], "answer": "Staff get 25 days of paid annual leave each year [1]."}
   ```

2. Upload it under **Data › Add › Upload file**, then click **New dataset**. In the bar, tick the question as the
   input, the passages under **As context** in the same menu, and the answer as the answer. Columns named `passages`, `contexts`,
   `documents` or `chunks` are proposed as **Context** on their own ([Context columns](data.md#context-columns)).
3. Open **Models › Add model** and pick the dataset. Under **Output**, click **Change** and pick **Answers with
   citations**.
4. The Answer preset turns retrieval on. If you will not add documents to the index, turn it off with the switch on
   the **Index** tab.

Version 0 is scored at once: rows that carry their own passages do not wait for the index. Train a version from the
model's **Train** page and compare it with v0 on **Evaluations** before you deploy it.

### Passages and good rows

| Shape of the passages column | Example | Each passage is titled |
|---|---|---|
| A list of objects | `[{"title": "Leave policy", "text": "…"}]` | By `title`; the text is in `text`, `content` or `page_content` |
| A list of texts | `["Staff get 25 days…", "The office closes…"]` | By the column's name |
| One text | `Staff get 25 days…` | By the column's name |
| Several columns | `policy`, `faq`: one passage each | By each column's name |

In a CSV file, a passages column holds the list as JSON text. Empty passages are left out.

- **Use what your pipeline really returns**, in its order, wrong passages included. The model learns to pick the one
  that answers.
- **Cite inside the sentence**: "Staff get 25 days of paid annual leave each year [1]." `[1]` is the first passage,
  `[2]` the second; several are `[1, 3]`.
- **Keep some rows nothing answers**, with an answer such as "The documents do not say." The model learns to say so
  instead of inventing.

### How the passages go into the prompt

The user message is the question, a blank line, `Sources:`, then each passage numbered, its title on the number's
line and its text below, a blank line between them:

```text
How many days of leave do staff get?

Sources:

[1] Leave policy
Staff get 25 days of paid annual leave each year.

[2] Holiday calendar
The office closes between Christmas and New Year.
```

minibrain adds the model's instructions as the system prompt. The built-in index uses the same `Sources:` block, in
the system prompt instead, so citations read the same. A passage is read as text: control tokens written in it cannot
close the prompt or open a turn ([Text in prompts](../operate/security.md#text-in-prompts)).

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

:::caution
**Keep the layout exactly**: the `Sources:` line, numbers from 1 with no gaps, the title on the number's line.
A message that differs is read as plain text, with no passages.
:::

- **Send about as many passages** as the version saw in training.
- **No system message**: the model's instructions are added for you, and a `system` message you send is dropped.
- **Citations come back**: `citations` lists each passage you sent with its `index`, `title`, `text` and `cited`;
  `document` is empty, `chunk` and `score` are 0. A stream carries them on its last chunk
  ([Citations](../api/chat-completions.md#citations)).
- **Your passages win**: the model's index is not searched for that call.
- `handbook` calls the live version; `handbook@2` calls version 2.

## What the version page shows

A version whose data carries passages has a **Prompt layout** section on its page (**Models** › the model ›
**Versions** › the version). It is built from the version's own data by the code the trainer uses, so it matches
what the model saw:

- where the passages go and how they are marked, how many a message carried in training and, for people who may read
  rows, the most common titles;
- **User message**: the layout with placeholders such as `<question>` and `<passage 1>`;
- **System prompt, added by minibrain**: the instructions the version was trained and scored with;
- **POST /v1/chat/completions**: a request body to copy.

When the layout differs from the version before, a note says so. "The message layout changed" means update how your
app lays out passages before you deploy; a changed system prompt or examples needs nothing, since minibrain adds them.
`GET /api/models/{name}/versions/{number}/prompt-layout` returns the same.

## How citations are scored

Every version is scored on the held-out rows with each row's own passages:

| Score | Means |
|---|---|
| `cited` | Share of answers that cite at least one passage they were given |
| `citation_support` | For each answer, the share of passages it cites that back the sentence citing them, averaged over answers; an answer that cites nothing counts 0 |

A cited passage backs its sentence when its title and text hold at least half of the sentence's words of four or more
letters, and its numbers. It is a check on words, not meaning: it catches a citation of the wrong passage, not every
wrong claim. A judge model, once set, scores how grounded the answer is ([Evaluation](evaluation.md)).

- A citation belongs to the sentence it is in. In "each year. [1]" the `[1]` stands alone and backs nothing: put it
  before the full stop.
- A number with no passage, such as `[7]` when there were two, is ignored.
- A row with passages keeps them even when the model has an index; only rows without passages are searched.

**Evaluations** › a version › **Answers and their sources** lists each held-out question with its passages, the
version's answer and the expected one, lowest scores first. Each cited passage is marked **Cited, supports** or
**Cited, unsupported**.

## API

| Call | Does |
|---|---|
| `POST /api/datasets` | A dataset whose mapping names the passages under `context` |
| `GET /api/models/{name}/versions/{number}/prompt-layout` | The version's prompt layout, a request body and how it changed |
| `GET /api/models/{name}/versions/{number}/answers` | Each held-out answer with its passages and citation checks |
| `POST /v1/chat/completions` | The answer, with `citations` for the passages the message carried |
