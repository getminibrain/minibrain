---
title: Metrics
description: Scrape minibrain's Prometheus metrics and chart them with the Grafana dashboard.
sidebar:
  order: 1
---

minibrain serves Prometheus metrics on `/metrics`: requests, errors, latency and tokens per model, queued jobs,
workers online and the problems Health shows. The endpoint stays off until you say who may scrape it.

minibrain has three outputs for your own monitoring, each off until you turn it on, and none of them ever carries a
prompt, an answer or an API key:

- Prometheus metrics on `/metrics`, on this page.
- [OpenTelemetry export](opentelemetry.md): a span per `/v1` request and the same metrics, pushed to your collector.
- [JSON logs](logs.md) on standard output.

**Settings › This install** shows which are on, under Observability. Inside minibrain, **Monitoring › Overview** shows
the same traffic from the request logs: requests per minute, error rate, p50 and p95 latency and tokens per model.

## Turn on /metrics

Name the addresses allowed to scrape, a scrape token, or both, in `minibrain.yaml`:

```yaml title="minibrain.yaml"
metrics:
  addresses: [10.0.4.0/24, 10.0.9.15]
  token_file: /run/secrets/metrics-token
```

Or set them in the environment, which wins over the file:

| Variable | Instead of |
|---|---|
| `MINIBRAIN_METRICS_ADDRESSES` | `metrics.addresses`, comma separated addresses or networks |
| `MINIBRAIN_METRICS_TOKEN` | `metrics.token_file` |

Restart the coordinator for the change to apply. **Settings › This install** then reads Prometheus **On**.

- With neither set, `/metrics` answers 404. With both, a scrape needs the token and an allowed address.
- The scraper sends the token as `Authorization: Bearer <token>`. A wrong or missing token gets a 401; another address
  gets a 403. `/metrics` needs no user session.
- The token needs at least 16 characters. A token written in `minibrain.yaml` itself (`metrics.token`) stops the coordinator at
  start: keep it in a file or the environment.
- The address checked is the connection's, or the forwarded one when the request comes through a trusted proxy
  (`auth.proxy.addresses`).
- Gateways serve the `/v1` metrics (requests, errors, latency and tokens); the coordinator serves queued jobs, workers
  online and problems. Scrape both. With `minibrain serve`, both answer on the one address: the coordinator on
  `/metrics` and the gateway on `/gateway/metrics`. A gateway machine serves its own on `/metrics`.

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

With `minibrain serve`, point the `minibrain-gateways` job at the same address as `minibrain`, with
`metrics_path: /gateway/metrics`. The endpoint answers in the Prometheus text format, version 0.0.4.

Alert rules over these metrics, with a runbook for each alert: [Alerts](alerts.md).

## What is exported

The same metrics go out through OpenTelemetry export. On `/metrics`, dots in names and attributes become underscores:
`gen_ai.request.model` is the label `gen_ai_request_model`.

| Prometheus name | OpenTelemetry name | Type | Labels |
|---|---|---|---|
| `gen_ai_client_operation_duration_seconds` | `gen_ai.client.operation.duration` | Histogram | `gen_ai_operation_name`, `gen_ai_provider_name`, `gen_ai_request_model`, `gen_ai_response_model`, `error_type` |
| `gen_ai_client_token_usage` | `gen_ai.client.token.usage` | Histogram | As above, plus `gen_ai_token_type` (`input` or `output`); successful calls only |
| `minibrain_gateway_requests_total` | `minibrain.gateway.requests` | Counter | `http_route`, `http_response_status_code`, `gen_ai_request_model` |
| `minibrain_jobs_queued` | `minibrain.jobs.queued` | Gauge | `minibrain_job_kind`; only kinds with queued jobs |
| `minibrain_jobs_queued_oldest_age_seconds` | `minibrain.jobs.queued.oldest_age` | Gauge | None |
| `minibrain_workers_online` | `minibrain.workers.online` | Gauge | `minibrain_pool` |
| `minibrain_problems` | `minibrain.problems` | Gauge | `minibrain_problem_kind`; every kind, 0 when there is none |
| `minibrain_coordinator_cpu_utilization_ratio` | `minibrain.coordinator.cpu.utilization` | Gauge | None; share of the coordinator's CPU in use, 0 to 1 |
| `minibrain_coordinator_memory_utilization_ratio` | `minibrain.coordinator.memory.utilization` | Gauge | None; share of the coordinator's memory in use, 0 to 1 |
| `minibrain_coordinator_disk_free_bytes` | `minibrain.coordinator.disk.free` | Gauge | None; free space on the disk under the coordinator's home folder |
| `minibrain_coordinator_api_duration_p95_seconds` | `minibrain.coordinator.api.duration.p95` | Gauge | None; p95 of the coordinator's `GET /api` answers over the resource alert window |

- `minibrain_problems` counts what **Home** › **Health** lists, by kind: `model_down` (a live model with no replica
  running), `model_waiting` (a live model waiting for a free engine port), `engine_failed`, `disk_low`, `machine_offline`, `version_mismatch`, `training_failed`, `live_score_gap`,
  `coordinator_short`, `audit_chain_broken` and `siem_behind` ([Health](../guides/monitoring.md#health)).
- The `minibrain_coordinator_*` gauges are what the coordinator's resource alert reads: CPU and memory from the coordinator's own machine every 15
  seconds, the free disk under its home folder, and how long the coordinator took to start answering `GET /api` requests, kept in
  memory ([Resource alerts](../guides/monitoring.md#resource-alerts)). Each coordinator reports its own machine; a gauge is left
  out until it has a reading.
- Histogram buckets follow the OpenTelemetry GenAI conventions: 0.01 to 81.92 seconds, doubling, and 1 to 67,108,864
  tokens, by powers of four.
- The requested model reads `_unknown` when the model does not exist or the key was refused, so random model names
  cannot grow the number of series.
- Each process reports its own `/v1` traffic. The job, worker and problem gauges come from the coordinator's database; with
  several coordinators, each reports them, so take the `max` across instances.

## Import the Grafana dashboard

The repository ships a dashboard over these metrics:
[`docs/grafana/minibrain.json`](https://github.com/getminibrain/minibrain/blob/main/docs/grafana/minibrain.json).

1. Download the file. In Grafana, open **Dashboards › New › Import** and upload it.
2. Pick the Prometheus data source that scrapes minibrain, directly or through an
   [OpenTelemetry collector](opentelemetry.md#example-collector).

It charts requests per minute, error rate, p50 and p95 latency by model, tokens per minute, queued jobs and workers
online. Its `job` variable picks the scrape job.
