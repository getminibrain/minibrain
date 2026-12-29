---
title: OpenTelemetry
description: Export a trace span per API request, and minibrain's metrics, to your OpenTelemetry collector over OTLP.
sidebar:
  order: 11
---

minibrain pushes a span for every `/v1` request, and the metrics `/metrics` serves, to your OpenTelemetry collector
over OTLP/HTTP. It is off by default; once on, the collector you name is the only destination.

## Turn on export

Needs: the Admin role.

<img class="docs-shot dark:sl-hidden" data-path="/settings/observability" src="../assets/screenshots/observability-light.webp" alt="Settings › Observability: OpenTelemetry export Off, then the collector endpoint, headers, service name and CA bundle, above Metrics and logs">
<img class="docs-shot light:sl-hidden" data-path="/settings/observability" src="../assets/screenshots/observability-dark.webp" alt="Settings › Observability: OpenTelemetry export Off, then the collector endpoint, headers, service name and CA bundle, above Metrics and logs">

1. Open **Settings › Observability › OpenTelemetry export**.
2. **OpenTelemetry export**: **OTLP over HTTP (protobuf)**.
3. **Collector endpoint**: the receiver's base URL, such as `https://otel-collector.internal:4318`.
4. **Collector headers**, **Service name** and **Collector CA bundle** if your collector needs them.

Changes apply within 5 seconds, without a restart, and are audited. **Settings › Network › Destinations** lists the
traces and metrics URLs.

The same settings in `minibrain.yaml` or the standard OpenTelemetry variables lock them in the UI:

| Setting | `minibrain.yaml`, under `policy:` | Variable | Default |
|---|---|---|---|
| OpenTelemetry export | `otel_protocol: http/protobuf` | `OTEL_EXPORTER_OTLP_PROTOCOL` | `off` |
| Collector endpoint | `otel_endpoint: https://otel-collector.internal:4318` | `OTEL_EXPORTER_OTLP_ENDPOINT` | Empty |
| Collector headers | `otel_headers: {secret_env: COLLECTOR_HEADERS}` or `{secret_file: /run/secrets/otel-headers}` | `OTEL_EXPORTER_OTLP_HEADERS` | Empty |
| Service name | `otel_service_name: minibrain-eu` | `OTEL_SERVICE_NAME` | `minibrain` |
| Collector CA bundle | `otel_ca_bundle: /etc/minibrain/collector-ca.pem` | `OTEL_EXPORTER_OTLP_CERTIFICATE` | System CAs |

| Part | How it works |
|---|---|
| Endpoint | Traces go to `<endpoint>/v1/traces`, metrics to `<endpoint>/v1/metrics`. An endpoint variable turns export on; `OTEL_SDK_DISABLED=true` turns it off |
| Protocol | minibrain exports only OTLP over HTTP with protobuf, not gRPC. Any other protocol leaves export off and logs why |
| Headers | `name=value` pairs separated by commas, URL-decoded as OTLP specifies: `Authorization=Bearer%20<token>`. Values are encrypted at rest and never shown again; the UI and audit log show names only |
| Headers in `minibrain.yaml` | The file never holds header values: `otel_headers` names the variable or file that does. A value written in the file, or a missing variable or file, stops minibrain at start with the reason |
| Proxies and the network policy | The exporter ignores `HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY` and `.netrc`, and follows no redirects. Like the SIEM, the collector is reached whatever the network policy, Offline included |
| Gateways | Gateways send the `/v1` spans and request metrics; the coordinator sends job, worker, problem and resource metrics. Gateways take these settings from the coordinator within a few seconds, so one collector covers every gateway. A gateway's own `minibrain.yaml` or variables win. Gateways keep the headers in their configuration cache, mode 0600 |
| On stop | The last batch is flushed when minibrain stops |

### Other variables

The OpenTelemetry SDK reads these:

| Variable | Does |
|---|---|
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` | Replace the full URL of one signal |
| `OTEL_TRACES_EXPORTER=none`, `OTEL_METRICS_EXPORTER=none` | Drop one signal |
| `OTEL_EXPORTER_OTLP_TIMEOUT` | Export timeout |
| `OTEL_EXPORTER_OTLP_COMPRESSION` | `gzip` |
| `OTEL_EXPORTER_OTLP_CLIENT_CERTIFICATE`, `OTEL_EXPORTER_OTLP_CLIENT_KEY` | Client certificate for mTLS |
| `OTEL_METRIC_EXPORT_INTERVAL` | Milliseconds between metric exports; 60000 by default |
| `OTEL_BSP_*` | Span batching |
| `OTEL_RESOURCE_ATTRIBUTES` | Extra resource attributes |

## Spans

One server span per `/v1` request, following the
[OpenTelemetry GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/). A W3C `traceparent`
header makes it a child of the caller's trace. Its trace ID is the request's `X-Trace-ID` header and the `trace_id` of
its [JSON log lines](logs.md#follow-a-request).

| Attribute | Value |
|---|---|
| Span name | `<operation> <requested model>`, such as `chat support-triage`; otherwise `<method> <route>` |
| `gen_ai.operation.name` | `chat` or `text_completion` |
| `gen_ai.provider.name` | `minibrain` |
| `gen_ai.request.model` | The model as requested, such as `support-triage@3` |
| `gen_ai.response.model` | The version that answered, such as `support-triage@3`, or the base model ID |
| `gen_ai.response.id` | The completion ID (`chatcmpl-…`), as in **Monitoring › Requests** and `/v1/feedback` |
| `gen_ai.request.max_tokens` | The token limit applied |
| `gen_ai.request.temperature`, `top_p`, `top_k`, `presence_penalty`, `frequency_penalty`, `seed`, `stop_sequences` | The sampling fields the request set |
| `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` | Tokens in and out |
| `gen_ai.response.finish_reasons` | Such as `["stop"]` or `["length"]` |
| `error.type` | The OpenAI error code (`invalid_json`, `schema_mismatch`), else the status code (`404`); the exception class when the request crashed |
| `server.address`, `server.port`, `url.scheme` | From the request's `Host` |
| `http.request.method`, `http.route`, `http.response.status_code` | The HTTP side |
| `minibrain.model.slug`, `minibrain.model.version` | The custom model and version |
| `minibrain.upstream_route.id` | The upstream route, for calls through one |
| `minibrain.api_key.id` | The ID of the API key used, never the key |

Spans with a 5xx status or a crash are marked as errors; a crash adds an `exception` event with the exception class
and stack trace, never its message. Every span carries the resource attributes `service.name`,
`service.version` (the minibrain version), `service.instance.id` (host name and a random suffix per process) and
`OTEL_RESOURCE_ATTRIBUTES`. Spans never hold a prompt or an answer.

## Metrics

Export carries the [`/metrics` metrics](metrics.md#what-is-exported) under their OpenTelemetry names.

## Example collector

An [OpenTelemetry Collector](https://opentelemetry.io/docs/collector/) inside your network that receives the export and
passes traces to Tempo and metrics to Prometheus:

```yaml title="otelcol.yaml"
receivers:
  otlp:
    protocols:
      http:
        endpoint: 0.0.0.0:4318
        tls:
          cert_file: /etc/otelcol/tls.crt
          key_file: /etc/otelcol/tls.key
        auth:
          authenticator: bearertokenauth

extensions:
  bearertokenauth:
    token: ${env:MINIBRAIN_COLLECTOR_TOKEN}

processors:
  batch: {}
  memory_limiter:
    check_interval: 1s
    limit_percentage: 80

exporters:
  otlp/tempo:
    endpoint: tempo.internal:4317
  prometheusremotewrite:
    endpoint: https://prometheus.internal/api/v1/write

service:
  extensions: [bearertokenauth]
  pipelines:
    traces:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlp/tempo]
    metrics:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [prometheusremotewrite]
```

minibrain's side, with the token in the environment or entered once under **Collector headers**:

```yaml title="minibrain.yaml"
policy:
  otel_protocol: http/protobuf
  otel_endpoint: https://otel-collector.internal:4318
  otel_ca_bundle: /etc/minibrain/collector-ca.pem
```

```sh
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Bearer%20<token>"
```
