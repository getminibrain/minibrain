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
| Change what the next request sends | The settings panel on the right |
| Give the model tools to call | **Output** › **Functions** › **Add function** |
| Keep settings under a name | **Presets**, at the top of the settings panel |
| Reopen an earlier chat | **Recent**, on the left |
| Rate an answer or keep it as a test | Under the answer: [Feedback](feedback.md#rate-or-correct-an-answer-in-the-playground), [Save a test example](feedback.md#save-a-test-example) |

## Chat with a model

The picker lists **Your models**, each by its live version ("Support triage · live") and its ready versions
("Support triage · v2"), then **Base models**, marked **Deployed** or **Installed, not deployed**. Embedding and safety
models are not listed. The Playground remembers the last model picked in your browser.

<img class="dark:sl-hidden" src="../assets/screenshots/playground-light.webp" alt="The Playground with Policy answers live: a question about carrying leave over, an answer that cites [1], and its Sources opened on the five chunks it was given, the cited one marked, beside recent chats and the settings panel">
<img class="light:sl-hidden" src="../assets/screenshots/playground-dark.webp" alt="The Playground with Policy answers live: a question about carrying leave over, an answer that cites [1], and its Sources opened on the five chunks it was given, the cited one marked, beside recent chats and the settings panel">

- Answers stream in as the model writes them. Reasoning shows apart from the answer, tool calls as cards, and a JSON
  answer as formatted JSON. Stopping an answer keeps what it wrote so far. **New chat** starts over.
- Under each answer: the model, the time it took, tokens in and out, the finish reason, and a copy button.
- A model with an index answers from the documents your groups may see, every document for an Admin, and lists them
  under **Sources** ([Who sees which documents](answer.md#who-sees-which-documents)).
- An answer a safety model blocks shows **Blocked**, and the block is audited with you as the actor
  ([Safety model](../api/safety.md)).
- Playground calls are not request logs: they do not show under **Monitoring** or count as traffic.
- The Playground answers up to 8 chats at once on its own threads, apart from your apps' `/v1` calls and the rest of
  the UI, so a busy Playground never slows either. A ninth chat says "The Playground is answering 8 calls, as many
  as it takes at once; try again in 5 s". A chat with a model whose engine is starting waits for it to start. The
  `POST /api/models/{name}/test`, which scripts use to try a model, uses the same threads and waits its turn.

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
  are not saved: an admin turned off request content for every model (Settings, Security)."
  ([Request logs](../security/policies.md#request-logs)).
- A chat over 1,000 turns or about 4 MB is not saved: start a new one.

API: `/api/playground/sessions`; listing takes `limit` (up to 500) and `cursor`, and returns `items`, `next_cursor`
and `total`.

## Try a base model

Any base on the install can be tried before building on it, deployed or not.

- On **Models**, a base's row menu has **Try it** and its quick look has **Playground**; the model's page has
  **Use** › **Playground**. Each opens the Playground on that base. Custom models have the same, and a version has
  **Try in Playground** on its page.
- Under `minibrain serve`, a base that no engine serves starts one on the `local` pool with the first message, which can
  take a while for a large model, and stops it after 15 minutes without requests. Nothing is deployed. A standalone
  coordinator starts none: the base needs a running replica in some pool.
- From a script, `POST /api/models/{name}/test` sends one prompt to a base, `{"text": "…", "max_tokens": 128}` (up to
  1,024), and returns the answer, the latency and the tokens. Any role can call it.
