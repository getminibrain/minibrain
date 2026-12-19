---
title: GPU classes
description: Always on, Fixed and On demand deployments, and what happens when an On demand model unloads and loads.
sidebar:
  order: 18
---

Each deployment has a GPU class: Always on, Fixed or On demand.

## When an On demand model loads

An On demand model is unloaded only when placement needs its GPUs for other work: another model, a request for an
unloaded model, or a GPU job. Always on and Fixed models are never unloaded.

- Its engines finish the answers they have started, for at most 2 minutes, then stop, and placement gives their GPUs
  to the work that asked. Every copy unloads.
- The model then reads **Unloaded · loads on the next request**, with **in about N s** once it has loaded on request
  before: the time its last load took. It is not down: no Health problem, no notification, no outage in Monitoring.
- A request to it waits while it loads, then gets its answer, streamed or not. Requests that arrive during a load,
  through any gateway, wait for that same load. It loads one copy first and its other replicas once that copy is
  ready.
- A request waits at most the **Wait for a model to load** policy (`load_hold_minutes`, 5 minutes by default, under
  **Settings › Network**). Then the gateway answers 503 with `Retry-After: 30` and an OpenAI error,
  `code: model_load_timeout`, that says what the load waits for. A load that fails answers 503 with
  `code: model_load_failed` and the reason.
- The model's **Activity** has one line for each unload, with the reason, and one for each load, with its time to
  ready. **Monitoring › Loads on request** lists every load with its time to ready and outcome.

```json
{"error": {"message": "support-triage did not finish loading within 5 minutes: it is waiting for a GPU held by an Always on model; try again in 30 s (request 4f0c…)",
           "type": "server_error", "param": null, "code": "model_load_timeout"}}
```

The OpenAI SDKs retry a 503 and honour `Retry-After`. A client timeout shorter than the wait ends the call before the
gateway does: the OpenAI Python SDK waits 10 minutes by default.
