---
title: Metrics
description: Scrape minibrain's Prometheus metrics on /metrics and chart them with the Grafana dashboard.
sidebar:
  order: 10
---

minibrain serves Prometheus metrics on `/metrics`: requests, errors, latency and tokens per model, queued jobs, workers
online and the problems **Health** shows. The endpoint is off until you say who may scrape it.

| Output | Off until | Page |
|---|---|---|
| Prometheus metrics on `/metrics` | `metrics.addresses` or a scrape token is set | This one |
| OpenTelemetry export: a span per `/v1` request and the same metrics | An Admin sets a collector | [OpenTelemetry](opentelemetry.md) |
| JSON logs on standard output | `MINIBRAIN_LOG_FORMAT=json` | [Logs](logs.md) |

None carries a prompt, an answer or an API key. **Settings › Observability** shows which are on. Inside minibrain,
**Monitoring › Overview** charts the same traffic from the request logs.

## Turn on /metrics

1. Name the addresses allowed to scrape, a scrape token, or both:

   ```yaml title="minibrain.yaml"
   metrics:
     addresses: [10.0.4.0/24, 10.0.9.15]
     token_file: /run/secrets/metrics-token
   ```

   Or `MINIBRAIN_METRICS_ADDRESSES` (comma-separated addresses or networks) and `MINIBRAIN_METRICS_TOKEN`, which win
   over the file.
2. Restart the coordinator and gateways.

**Settings › Observability › Metrics and logs** reads Prometheus **On**.

- With neither set, `/metrics` answers 404. With both, a scrape needs the token and an allowed address. It needs no
  user session.
- The token goes as `Authorization: Bearer <token>`: at least 16 characters. A wrong or missing token gets 401, another
  address 403.
- `metrics.token` written in `minibrain.yaml` stops minibrain at start: keep the token in a file or the environment.
- The address checked is the connection's, or the forwarded one from a trusted proxy (`auth.proxy.addresses`).

Gateways serve the `/v1` metrics; the coordinator serves jobs, workers, problems and its own resources. Scrape both:

| Install | Coordinator | Gateway |
|---|---|---|
| `minibrain serve` | `/metrics` | `/gateway/metrics`, on the same address |
| Standalone gateways | `/metrics` on the coordinator | `/metrics` on each gateway, port 8100 |

## Scrape it with Prometheus

```yaml title="prometheus.yml"
scrape_configs:
  - job_name: minibrain
    scheme: https
    metrics_path: /metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/minibrain-token
    static_configs:
      - targets: ["minibrain.internal:443"]
  - job_name: minibrain-gateways
    metrics_path: /metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/minibrain-token
    static_configs:
      - targets: ["gateway-1.internal:8100", "gateway-2.internal:8100"]
```

With `minibrain serve`, point `minibrain-gateways` at the same address with `metrics_path: /gateway/metrics`. The
format is Prometheus text, version 0.0.4. Alert rules with a runbook each: [Alerts](alerts.md).

## What is exported

The same metrics go out through OpenTelemetry. On `/metrics`, dots become underscores: `gen_ai.request.model` is the
label `gen_ai_request_model`.

| Prometheus name | OpenTelemetry name | Type | Labels |
|---|---|---|---|
| `gen_ai_client_operation_duration_seconds` | `gen_ai.client.operation.duration` | Histogram | `gen_ai_operation_name`, `gen_ai_provider_name`, `gen_ai_request_model`, `gen_ai_response_model`, `error_type` (failed calls only) |
| `gen_ai_client_token_usage` | `gen_ai.client.token.usage` | Histogram | As above plus `gen_ai_token_type` (`input`, `output`); successful calls only |
| `minibrain_gateway_requests_total` | `minibrain.gateway.requests` | Counter | `http_route` (the route's template; `_unmatched` for a path no route answered, such as one refused for a missing key), `http_response_status_code`, `gen_ai_request_model` |
| `minibrain_jobs_queued` | `minibrain.jobs.queued` | Gauge | `minibrain_job_kind`; kinds with queued jobs only |
| `minibrain_jobs_queued_oldest_age_seconds` | `minibrain.jobs.queued.oldest_age` | Gauge | None. Age of the oldest job that could run now |
| `minibrain_workers_online` | `minibrain.workers.online` | Gauge | `minibrain_pool`. Workers seen in the last 2 minutes |
| `minibrain_problems` | `minibrain.problems` | Gauge | `minibrain_problem_kind`; every kind, 0 when there is none |
| `minibrain_coordinator_cpu_utilization_ratio` | `minibrain.coordinator.cpu.utilization` | Gauge | None. Share of the coordinator's CPU in use, 0 to 1 |
| `minibrain_coordinator_memory_utilization_ratio` | `minibrain.coordinator.memory.utilization` | Gauge | None. Share of its memory in use, 0 to 1 |
| `minibrain_coordinator_disk_free_bytes` | `minibrain.coordinator.disk.free` | Gauge | None. Free space on the disk under its home folder |
| `minibrain_coordinator_api_duration_p95_seconds` | `minibrain.coordinator.api.duration.p95` | Gauge | None. p95 time to start answering `GET /api`, over the resource alert window |

`minibrain_problem_kind` takes the kinds **Home › Health** lists ([Health](../build/monitoring.md#health)):

| Kind | Means |
|---|---|
| `audit_chain_broken` | The audit log's hash chain has a break |
| `model_down` | A live model has no replica running |
| `engine_failed` | An engine failed |
| `model_waiting` | A live model waits for a free engine port |
| `siem_behind` | Audit events are not reaching the SIEM |
| `coordinator_short` | The coordinator's machine is short of CPU, memory, disk or API speed |
| `disk_low` | A disk minibrain uses is below the free disk threshold |
| `version_mismatch` | A machine runs another minibrain, torch, transformers or peft version than the coordinator |
| `shared_machine` | One machine is in several pools, which can overcommit it |
| `training_failed` | A training job failed |
| `machine_offline` | A machine stopped reporting |
| `live_score_gap` | A model scores lower live than its version did held out |

- The `minibrain_coordinator_*` gauges feed the [resource alert](../build/monitoring.md#resource-alerts). Each
  coordinator reports its own machine; a gauge is left out until it has a reading.
- Duration buckets run from 0.01 to 81.92 seconds, doubling; token buckets from 1 to 67,108,864, by powers of four.
- The requested model reads `_unknown` when it does not exist or the key was refused, so made-up names cannot grow the
  number of series.
- Each process reports its own `/v1` traffic. Job, worker and problem gauges come from the database; with several
  coordinators each reports them, so take the `max` across instances.

## Import the Grafana dashboard

1. Download [`minibrain.json`](https://github.com/getminibrain/minibrain/blob/main/docs/grafana/minibrain.json).
2. In Grafana, open **Dashboards › New › Import** and upload it.
3. Pick the Prometheus data source that scrapes minibrain, directly or through an
   [OpenTelemetry collector](opentelemetry.md#example-collector).

It charts requests per minute, error rate, p50 and p95 latency, tokens per minute, queued jobs and workers online. Its
`job` variable picks the scrape job.
