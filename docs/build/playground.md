---
title: Playground
description: Chat with any model or base on the install, with every API setting, functions, presets and recent chats.
sidebar:
  order: 17
---

The Playground is a chat with any model on the install, in the UI. It sends the same request as
`POST /v1/chat/completions`, as you rather than with an API key, and shows the code for it. Every role can use it:
open **Playground** in the sidebar.

<img class="docs-shot dark:sl-hidden" data-path="/playground" src="../assets/screenshots/playground-light.webp" alt="The Playground with Policy answers live: a question about carrying leave over, an answer that cites [1], and its Sources opened with the cited chunk marked, between recent chats and the settings panel">
<img class="docs-shot light:sl-hidden" data-path="/playground" src="../assets/screenshots/playground-dark.webp" alt="The Playground with Policy answers live: a question about carrying leave over, an answer that cites [1], and its Sources opened with the cited chunk marked, between recent chats and the settings panel">

## Chat with a model

1. Pick a model in the picker at the foot of the message box: **Your models**, each by its live version and its
   ready versions ("Support triage · v2"), then **Base models**.
2. Type a message and press Enter.

The answer streams in. Under it: the model, the time it took, tokens in and out, the finish reason and a copy button.
**New chat** starts over. Trying a model never needs a deploy; under each name the picker says where it stands:

| The picker says | Means |
|---|---|
| **Live on gpu** | Deployed on the pool `gpu`, answering your apps |
| **Loaded on gpu · unloads after 15 idle min** | Running on `gpu` for trying; it stops after 15 minutes without a message, or at once with **Unload** |
| **Loads on your first message · gpu · 1.2 GB** | Not running; your first message starts it on `gpu` |
| **Loading on gpu** | Its engine is starting |
| **Can't load now: …** | No pool can run it now, and why |

- Reasoning shows apart from the answer, tool calls as cards, and JSON formatted.
- A model with an index answers from the documents you may read and lists them under **Sources**
  ([Who sees which documents](answer.md#who-sees-which-documents)).
- An answer a safety model blocks shows **Blocked** ([Safety model](../api/safety.md)).
- Under a custom model's answer, the thumbs and **Correct it** send feedback
  ([Feedback](feedback.md#rate-or-correct-an-answer-in-the-playground)); **Save as test example** adds it to the
  golden set ([Save a test example](feedback.md#save-a-test-example)).
- Playground calls are not request logs: they do not show under **Monitoring** or count as traffic.
- The Playground answers up to 8 chats at once, apart from your apps' `/v1` calls, so it never slows them.

### Settings

The panel on the right holds what the API takes, in groups. **Default** leaves a setting to the model.

| Group | Settings | API |
|---|---|---|
| **Behaviour** | **Temperature**, **Reasoning** | [Sampling](../api/chat-completions.md#sampling), [Reasoning](../api/reasoning.md) |
| **Output** | **Max tokens**, **Response format** (**Text**, **JSON object**, **JSON schema**), **Functions** | [Structured output](../api/structured-output.md), [Tool calling](../api/tool-calling.md) |
| **Sampling** | **Top P**, **Top K**, **Min P**, **Presence penalty**, **Frequency penalty**, **Repetition penalty**, **Stop sequences** (up to 4), **Seed** | [Sampling](../api/chat-completions.md#sampling) |

- Custom models answer at temperature 0 by default, the way they were scored.
- A custom model that answers with labels or its own JSON schema locks **Response format** and **Functions**. A
  label shows exactly as the model gave it, never formatted as Markdown, so `get_virtual_card` keeps its underscores.
- **Sends**, at the foot of the panel, lists what the next request adds. **Reset all** clears it.
- **View code** shows the request as curl, Python and JavaScript, with the conversation so far. Replace `YOUR_KEY`
  with a key from **API keys**.

## Functions

Functions are tools the model may call. The Playground runs none itself: you type what the function returns.

1. Open **Output › Functions › Add function**.
2. **Start from** an example (**Weather**, **Web search** or **Calculator**), or fill in **Name** (letters, digits,
   underscores and dashes, up to 64), **Description** and **Parameters**, in the **Form** or **JSON** tab. Pasting a
   whole OpenAI tool definition into **JSON** fills in all three.
3. Click **Add function**. **Tool choice** appears: **Auto**, **None**, **Required**, or one function by name.
4. Send a message. When the model calls a function, type its output in **Tool result** and click **Send result**.

The model carries on once every call in its answer has a result. The base's chat template needs a tool-call format
minibrain reads, as Qwen, Llama 3.1 to 3.3 and gpt-oss have. Every family:
[Models that call tools](../api/tool-calling.md#models-that-call-tools).

## Presets

A preset keeps every setting in the panel under a name. It does not keep the model. Presets are yours alone.

- **Save as preset** names the current settings. **Load it when the Playground opens** makes it the default; only
  one preset is the default at a time.
- Pick a preset to load it. A change afterwards shows **Unsaved changes** with **Revert** and **Save**.
- The "…" menu beside the list has **Save as new preset**, **Rename**, **Load by default** and **Delete**.

API: `GET` and `POST /api/playground/presets`, `PUT` and `DELETE /api/playground/presets/{preset_id}`.

## Recent chats

Chats are saved as you go, for you alone, under **Recent** on the left, grouped by day. Click one to reopen it with
its model, settings and preset; `/playground?chat=N` opens it too. Its "…" menu has **Rename** and **Delete**.

- Names and conversations are encrypted with the install's master key. No one else can open them, an Admin included
  ([What is encrypted](../operate/encryption.md#what-is-encrypted)).
- A chat with no new message for **Log retention**, 30 days by default, is deleted with the request logs.
- No chat is saved while an Admin keeps request content off for every model
  ([Request logs](../operate/policies.md#request-logs)).
- A chat over 1,000 turns or about 4 MB is not saved: start a new one.

API: `/api/playground/sessions`; listing takes `limit` (up to 500) and `cursor`.

## Try a base model

Any base on the install can be tried before building on it, deployed or not.

- On **Models**, a base's "…" menu has **Try it**; a model page has **Use › Playground**, and a version page
  **Try in Playground**.
- The first message starts an engine, which can take a while for a large model. The engine stops after 15 idle
  minutes, and nothing is deployed. It starts on the pool **Automatic** would deploy to: `local` when the model fits
  there, otherwise the serving pool with the most memory left ([Pools](deployments.md#pools)).
- A model loaded for trying never takes a GPU from a live model. When a live model needs its GPU, it stops and says
  "Waiting for a free GPU" until one frees up.
- **Deploy…**, in the header, keeps a model running for your apps.

From a script, `POST /api/models/{name}/test` with `{"text": "…", "max_tokens": 128}` (up to 1,024) sends one prompt
and returns the answer, latency and tokens. Any role can call it.
