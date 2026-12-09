---
title: Logs
description: Write minibrain's logs as one JSON object per line for your log collector.
sidebar:
  order: 3
---

minibrain logs to standard output as plain text by default. Switch to JSON lines when a log collector reads them, so
each event arrives with its fields already split out, including the request id that ties a log line to an API call.

## Turn on JSON logs

Set the format in the environment of each process:

```sh
MINIBRAIN_LOG_FORMAT=json minibrain serve
```

Or in `minibrain.yaml`:

```yaml title="minibrain.yaml"
logging:
  format: json
```

- The environment wins over the file. Values are `text` (the default) and `json`; any other value stops the coordinator at start
  with the reason.
- It applies to `minibrain serve`, `minibrain coordinator`, `minibrain gateway`, `minibrain worker` and the engines
  workers start. Set it on every machine whose logs you collect.
- In Docker, pass `-e MINIBRAIN_LOG_FORMAT=json`; the lines then come out of `docker logs` and your container log
  driver.
- **Settings › Observability** shows the format in use under Metrics and logs.

## Fields

Each line is one JSON object:

```json
{"time": "2026-11-03T12:34:56.789Z", "level": "info", "logger": "uvicorn.access", "message": "10.0.4.7:51022 - \"POST /v1/chat/completions HTTP/1.1\" 200", "request_id": "6f1c…", "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "span_id": "a3ce929d0e0e4736", "response_id": "chatcmpl-…", "client": "10.0.4.7:51022", "method": "POST", "path": "/v1/chat/completions", "http_version": "1.1", "status": 200}
```

| Field | Value |
|---|---|
| `time` | UTC, with milliseconds |
| `level` | `debug`, `info`, `warning`, `error` or `critical` |
| `logger`, `message` | As logged |
| `request_id` | The id of the HTTP request the line belongs to |
| `trace_id` | The request's trace, the same on the coordinator, the gateway and the engine, and on the jobs it started |
| `span_id` | This process's part of the trace: the coordinator, a gateway or an engine each log their own |
| `response_id` | The completion id, once a `/v1/chat/completions` call has answered |
| `client`, `method`, `path`, `http_version`, `status` | On access lines (`logger` is `uvicorn.access`) |
| `exception` | The traceback, when there is one |

Logs never hold a prompt, an answer or an API key.

## Follow a request

Every response carries an `X-Request-ID` header and an `X-Trace-ID` header, and every JSON line logged while handling
that request carries the same values in `request_id` and `trace_id`.

- Send your own `X-Request-ID` to use your id instead: 1 to 128 letters, digits, `.`, `_`, `:` or `-`. Anything else is
  replaced with a new id.
- Send a W3C `traceparent` header, as OpenTelemetry clients do, and minibrain joins your trace: `trace_id` is the
  trace ID in it. Without one, or with one that is not valid, each request starts a new trace.
- `response_id` is the completion id (`chatcmpl-…`) the API returned. It is the same id as on the request's
  OpenTelemetry span (`gen_ai.response.id`) and in **Monitoring › Requests**, so you can go from a log line to the
  trace and the request log.

### Across the coordinator, gateways and engines

A `/v1` request keeps one `trace_id` on its way through minibrain:

| Where | Lines with the trace ID |
|---|---|
| The gateway that took the call (`minibrain serve` or `minibrain gateway`) | The access line and anything logged while answering |
| The model's engine, which a worker starts | One `answered … in … ms` line per answer, with the tokens in and out, and anything logged while answering |
| The coordinator's request log | **Monitoring › Requests**: search for the trace ID, or copy it from a request's details |

The gateway passes `traceparent` and `X-Request-ID` on to the engine, so an engine's lines carry the same
`request_id` as well. Each process logs its own `span_id`.

### Jobs

A job carries the trace of the request that started it: training started from the UI, the API, MCP or
`minibrain run`, and the scoring that follows it. The job's page shows its **Trace ID**, and the API returns it as
`trace_id`. The worker that runs the job logs `running job …` and `job … ended` with it, and passes it back to the coordinator
on every call about the job, so the coordinator's lines for those calls carry it too. Jobs minibrain starts on its own schedule
have no trace ID.

`minibrain run` sends one `traceparent` for the whole run and prints its trace ID first, so a CI log leads straight
to the coordinator's lines and the jobs the run started.

Traces and metrics: [OpenTelemetry](opentelemetry.md) and [Metrics](metrics.md).

## Request lines

Each HTTP request writes one access line. Successful reads by the UI (`GET` under `/api/` with a 2xx or 3xx status),
and the machines' own successful calls (check-ins, configuration polls and health checks under `/internal/`,
`/healthz` and `/readyz`), are logged at DEBUG, so polling does not fill the log; they are dropped unless the
`uvicorn.access` logger is set to DEBUG. Other changes (`POST`, `PUT`, `PATCH`, `DELETE`), every 4xx and 5xx, and `/v1`
calls stay at INFO. `/v1` calls are also kept in the request log on the Monitor page.
