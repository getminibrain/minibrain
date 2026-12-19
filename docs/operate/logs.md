---
title: Logs
description: Write minibrain's logs as one JSON object per line, and follow a request or a job across machines.
sidebar:
  order: 12
---

minibrain logs to standard output as plain text. JSON lines give a log collector each event with its fields split out,
including the request and trace IDs that tie a line to an API call.

## Turn on JSON logs

Set the format on every process whose logs you collect:

```sh
MINIBRAIN_LOG_FORMAT=json minibrain serve
```

Or in `minibrain.yaml`:

```yaml title="minibrain.yaml"
logging:
  format: json
```

- `text` (the default) or `json`. Any other value stops minibrain at start with the reason. The environment wins
  over the file.
- It applies to `minibrain serve`, `coordinator`, `gateway`, `worker` and the engines workers start.
- In Docker, pass `-e MINIBRAIN_LOG_FORMAT=json`; the lines come out of `docker logs`.
- **Settings › Observability › Metrics and logs** shows the format in use.

## Fields

```json
{"time": "2026-11-03T12:34:56.789Z", "level": "info", "logger": "uvicorn.access", "message": "10.0.4.7:51022 - \"POST /v1/chat/completions HTTP/1.1\" 200", "request_id": "6f1c…", "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "span_id": "a3ce929d0e0e4736", "response_id": "chatcmpl-…", "client": "10.0.4.7:51022", "method": "POST", "path": "/v1/chat/completions", "http_version": "1.1", "status": 200}
```

| Field | Value |
|---|---|
| `time` | UTC, with milliseconds |
| `level` | `debug`, `info`, `warning`, `error` or `critical` |
| `logger`, `message` | As logged |
| `request_id` | The HTTP request the line belongs to |
| `trace_id` | The request's trace: the same on the gateway, the engine and the coordinator, and on jobs the request started |
| `span_id` | This process's part of the trace |
| `response_id` | The completion ID, once a `/v1/chat/completions` call has answered |
| `client`, `method`, `path`, `http_version`, `status` | On access lines (`logger` is `uvicorn.access`) |
| `exception` | The traceback, when there is one |

Logs never hold a prompt, an answer or an API key.

## Follow a request

Every response carries `X-Request-ID` and `X-Trace-ID` headers, and every JSON line logged while handling it carries the
same values in `request_id` and `trace_id`.

- Your own `X-Request-ID` is kept when it is 1 to 128 letters, digits, `.`, `_`, `:` or `-`; anything else is replaced.
- Under `minibrain serve`, the gateway passes the UI and `/api` on to the coordinator with its own request ID, so the
  response carries one `X-Request-ID` and both processes log it.
- A W3C `traceparent` header, as OpenTelemetry clients send, joins your trace. Without a valid one, each request
  starts a new trace.
- `response_id` (`chatcmpl-…`) is the ID the API returned, the span's `gen_ai.response.id` and the ID in
  **Monitoring › Requests**.

A `/v1` request keeps one `trace_id` through minibrain:

| Where | Lines with the trace ID |
|---|---|
| The gateway that took the call (`minibrain serve` or `minibrain gateway`) | The access line and anything logged while answering |
| The model's engine | One `answered … in … ms` line per answer, with tokens in and out, and anything logged while answering |
| The coordinator's request log | **Monitoring › Requests**: search for the trace ID, or copy it from a request's details |

The gateway passes `traceparent` and `X-Request-ID` to the engine, so engine lines carry the same `request_id`. Each
process logs its own `span_id`.

### Jobs

A job carries the trace of the request that started it: training from the UI, the API, MCP or `minibrain run`, and
the scoring that follows.

- The job's page shows its **Trace ID**; the API returns it as `trace_id`.
- The worker logs `running job N (kind)` and `Job N finished after …` (or failed, cancelled, paused) with it, and passes
  it to the coordinator on every call about the job.
- `minibrain run` sends one `traceparent` for the whole run and prints its trace ID first, so a CI log leads to the
  coordinator's lines and the jobs the run started.
- Jobs minibrain starts on its own schedule have no trace ID.

## Request lines

Each HTTP request writes one access line, at one of two levels:

| Level | Requests |
|---|---|
| DEBUG, dropped unless `uvicorn.access` is set to DEBUG | Successful `GET` under `/api/` (the UI polling), and successful machine calls under `/internal/`, `/healthz` and `/readyz` |
| INFO | Everything else: `POST`, `PUT`, `PATCH`, `DELETE`, every 4xx and 5xx, and `/v1` calls |

`/v1` calls are also kept in the request log under **Monitoring**. Traces and metrics: [OpenTelemetry](opentelemetry.md)
and [Metrics](metrics.md).
