---
title: Playground
description: Chat with any of your models or installed bases in the UI, with every setting the API takes, functions to call, saved presets and your recent chats.
sidebar:
  order: 9
---

The Playground is a chat with any model on the install, in the UI. It sends the same request as
`POST /v1/chat/completions`, as the signed-in person instead of with an API key, and shows the code for it. Open
**Playground** in the sidebar; every role can use it.

| To | Where |
|---|---|
| Pick the model | The model picker beside the message box |
| Open the picked model's page | **Open model page**, the icon beside the picker |
| Change what the next request sends | The settings panel on the right |
| Give the model tools to call | **Output** › **Functions** › **Add function** |
| Keep settings under a name | **Presets**, at the top of the settings panel |
| Reopen an earlier chat | **Recent**, on the left |
| Rate an answer or keep it as a test | Under the answer: [Feedback](feedback.md#rate-or-correct-an-answer-in-the-playground), [Save a test example](feedback.md#save-a-test-example) |

## Chat with a model

The picker lists **Your models**, each by its live version ("Support triage · live") and its ready versions
("Support triage · v2"), then **Base models**. Embedding and safety models are not listed. The Playground remembers
the last model picked in your browser.

Under each name the picker says where the model stands. Trying a model never needs a deploy:

| The picker says | It means |
|---|---|
| **Live on gpu** | It is deployed on the pool `gpu` and answers your apps there |
| **Loaded on gpu · unloads after 15 idle min** | An engine runs it on `gpu` for trying; it stops after 15 minutes without a message, or at once with **Unload** |
| **Loaded on gpu** | It runs on `gpu` because a live model uses the same engine, such as a LoRA version beside its live one |
| **Loading on gpu** | Its engine is starting there |
| **Loads on your first message · gpu · 1.2 GB** | No engine runs it yet; your first message starts one on `gpu`, with weights of that size |
| **Can't load now: …** | No pool can run it now, and why, such as no serving machine online or too large for every pool |

<img class="dark:sl-hidden" src="../assets/screenshots/playground-light.webp" alt="The Playground with Policy answers live: a question about carrying leave over, an answer that cites [1], and its Sources opened on the five chunks it was given, the cited one marked, beside recent chats and the settings panel">
<img class="light:sl-hidden" src="../assets/screenshots/playground-dark.webp" alt="The Playground with Policy answers live: a question about carrying leave over, an answer that cites [1], and its Sources opened on the five chunks it was given, the cited one marked, beside recent chats and the settings panel">

- Answers stream in as the model writes them. Reasoning shows apart from the answer, tool calls as cards, and a JSON
  answer as formatted JSON. Stopping an answer keeps what it wrote so far. **New chat** starts over.
- Under each answer: the model, the time it took, tokens in and out, the finish reason, and a copy button.
- A model with an index answers from the documents you may read: those with no access group and those in your
  access groups, every document for an Admin. It lists them under **Sources**
  ([Who sees which documents](answer.md#who-sees-which-documents)).
- An answer a safety model blocks shows **Blocked**, and the block is audited with you as the actor
  ([Safety model](../api/safety.md)).
- Playground calls are not request logs: they do not show under **Monitoring** or count as traffic.
- The Playground answers up to 8 chats at once on its own threads, apart from your apps' `/v1` calls and the rest of
  the UI, so a busy Playground never slows either. A ninth chat says "The Playground is answering 8 calls, as many
  as it takes at once; try again in 5 s". `POST /api/models/{name}/test`, which scripts use to try a model, uses the
  same threads and waits its turn.
- A message to a model whose engine is not up yet waits for it, and the conversation says why in place of
  "Generating…": "Loading Qwen3 0.6B on gpu" (with "fetching weights" while the engine copies them), "Waiting for a
  free GPU on gpu" with what holds each GPU, or "Waiting for a machine in gpu to come online". The line goes away when
  the answer starts. Hover the pool for its machines.
- When no pool can run the model, the line says "Can't load now" and why, with **Deploy…** (the model's deploy
  dialog, for Builders) and **Infrastructure** (for Admins). The message itself fails with the same reason.
- A model loaded only for trying shows **Deploy…** in the page header, to keep it running for your apps. Nothing is
  ever deployed for you.

### Settings

The panel on the right (**…** › **Hide settings** or **Show settings**) holds the settings the API takes, in groups.
A group says how many are set, such as "2 set". **Default** leaves a setting to the model.

| Group | Settings | In the API |
|---|---|---|
| **Behaviour** | **Temperature**, **Reasoning** | [Sampling](../api/chat-completions.md#sampling), [Reasoning](../api/reasoning.md) |
| **Output** | **Max tokens**, **Response format** (**Text**, **JSON object**, **JSON schema**), **Functions** | [Structured output](../api/structured-output.md), [Tool calling](../api/tool-calling.md) |
| **Sampling** | **Top P**, **Top K**, **Min P**, **Presence penalty**, **Frequency penalty**, **Repetition penalty**, **Stop sequences** (up to 4), **Seed** | [Sampling](../api/chat-completions.md#sampling) |

- Custom models answer at temperature 0 by default, the way they were scored.
- **Reasoning** offers what the model's family supports: **Off** and **On**, or an effort such as **Low**, **Medium**
  and **High**. A model that always reasons, or never does, says so.
- A custom model that answers with labels or its own JSON schema locks **Response format** and **Functions**.
- **Sends**, at the foot of the panel, lists what the next request adds to the conversation, or "Model defaults
  only". **Reset all** clears it.
- **View code**, there or in the header's **…** menu, shows that request as curl, Python and JavaScript for `/v1`,
  with the conversation so far. Replace `YOUR_KEY` with a key from **API keys**. Fields the `openai` SDK does not
  know, such as `top_k`, go in `extra_body`.

## Functions

Functions are tools the model may call. **Output** › **Functions** › **Add function** opens a form:

1. **Start from** fills in an example: **Weather**, **Web search** or **Calculator**.
2. **Name**: letters, digits, underscores and dashes, up to 64, and not used by another function in the chat.
3. **Description**: what it does and when to call it, for the model.
4. **Parameters**, in the **Form** tab (each with **Name**, **Type**, **Required** and **Description**, and
   **Add parameter**) or the **JSON** tab (a JSON schema object). The two stay in step; a schema the form cannot show
   opens in **JSON**.

Pasting a whole OpenAI tool definition into **JSON** fills in its name, description and parameters at once.

- The panel lists each function by its signature, such as `get_weather(city, unit)`, with **Edit** and **Delete**.
- **Tool choice** appears once there is a function: **Auto**, **None**, **Required**, or one function by name.
- The Playground runs nothing itself. When the model calls a function, the call shows with its arguments and a
  **Tool result** field: type what the function would return and click **Send result**. Once every call in the
  answer has a result, the model carries on.
- The base's chat template needs a tool-call format minibrain reads: Qwen, Qwen3 Coder, Hermes, Granite 4.2,
  Nemotron 3.5, GLM-4.5 and later, Llama 3.1 and later, Mistral and gpt-oss ([Tool calling](../api/tool-calling.md)).
  Other bases say "This base has no tool-call format minibrain reads in its chat template."

## Presets

A preset keeps every setting in the panel, not the model, under a name. Presets are yours alone.

- With no preset loaded, **Save as preset** names the current settings. **Load it when the Playground opens** makes
  it the default.
- Pick a preset in the list to load it. Change a setting afterwards and **Unsaved changes** appears, with **Revert**
  and **Save**. **No preset** keeps the settings and lets go of the preset.
- The **…** menu beside the list has **Save as new preset**, **Rename**, **Load by default** and **Delete**. Deleting
  leaves the settings on screen.
- Names are unique per person, ignoring case. One preset loads by default at a time; marking another moves it. A
  reopened chat brings its own settings instead.

API: `GET` and `POST /api/playground/presets`, `PUT` and `DELETE /api/playground/presets/{id}`.

## Recent chats

Chats are saved as you go, for you alone, under **Recent** on the left (**…** › **Show recent chats** when hidden).
Each is named after its first message.

- Chats are grouped under **Today**, **Yesterday**, **Previous 7 days** and **Older**, with their model and age.
  **Recent** loads your newest 100; past that, "100 of 340 chats" and **Show more** load the next 100. **Filter
  chats** searches the names and models of the chats loaded, since names are encrypted on the server.
- Click a chat to reopen it with its model, settings and preset, and carry on. Its address,
  `/playground?chat=N`, opens it again.
- A chat's **…** menu has **Rename** and **Delete**. Delete removes the conversation and its settings for good.
- When a chat's model has gone, a notice says so, and answers come from the model now picked.

What is kept, and for how long:

- The name and the conversation are encrypted with the install's master key, each bound to its chat
  ([What is encrypted](../security/encryption.md#what-is-encrypted)). No one else can list or open it, not even an
  Admin.
- A chat with no new message for **Log retention**, 30 days by default, is deleted with the request logs.
- While **Lock for every model** holds request inputs and answers off, no chat is saved, and **Recent** says "Chats
  are not saved: an admin turned off request content for every model (Settings, Request logs)."
  ([Request logs](../security/policies.md#request-logs)).
- A chat over 1,000 turns or about 4 MB is not saved: start a new one.

API: `/api/playground/sessions`; listing takes `limit` (up to 500) and `cursor`, and returns `items`, `next_cursor`
and `total`.

## Try a base model

Any base on the install can be tried before building on it, deployed or not.

- On **Models**, a base's row menu has **Try it** and its quick look has **Playground**; the model's page has
  **Use** › **Playground**. Each opens the Playground on that base. Custom models have the same, and a version has
  **Try in Playground** on its page.
- A model that no engine serves starts one with the first message, which can take a while for a large model, and
  stops it after 15 minutes without requests. Nothing is deployed. The engine starts on the pool **Automatic**
  would deploy it to, among pools with a serving machine online: `local` when it fits there, otherwise the pool
  with the most memory left ([Pools](deployments.md#pools)). A standalone coordinator (`minibrain coordinator`)
  loads it on a GPU pool the same way.
- A model loaded for trying never takes a GPU from a live model: when a live model on the same machine waits for a
  GPU, the one loaded for trying stops and says "Waiting for a free GPU". It starts again when a GPU frees up within
  15 minutes of your last message.
- From a script, `POST /api/models/{name}/test` sends one prompt to a base, `{"text": "…", "max_tokens": 128}` (up to
  1,024), and returns the answer, the latency and the tokens. Any role can call it.
