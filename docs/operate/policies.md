---
title: Policies
description: Install-wide rules Admins set in Settings, how to lock them in minibrain.yaml, and what request logs keep.
sidebar:
  order: 3
---

Policies are install-wide rules that Admins set in **Settings**, each on the page it belongs to. The server enforces
each where the action happens, and every change is audited as `policy.update` with who made it and the value before
and after.

## Lock a policy from the file or the environment

A policy set in `minibrain.yaml` under `policy:`, or with `MINIBRAIN_POLICY_<NAME>`, is locked: the UI shows **Set by
config file** or **Set by environment** and cannot change it. The environment wins over the file.

```yaml title="minibrain.yaml"
policy:
  network: allowlist
  allowed_hosts: [hf-mirror.corp.example]
  log_retention_days: 90
  key_expiry_days: 180
  audit_retention_days: 365
```

```sh
MINIBRAIN_POLICY_LOG_RETENTION_DAYS=90 minibrain serve
```

- `MINIBRAIN_OFFLINE=1` locks **Network** to Offline and turns **Reference models** and **Usage statistics** off.
- `auth.default_role` locks **Role for new people**.
- `telemetry: false` and `MINIBRAIN_TELEMETRY=0` lock **Usage statistics** off.
- The `OTEL_EXPORTER_OTLP_*` variables lock the OpenTelemetry fields.
- `minibrain config export` prints the effective settings as `minibrain.yaml`, secrets named but never included
  ([Configuration](../install/configuration.md)).

## The policies

In the order of the Settings sidebar:

| Policy (`name`) | Page | Default | Enforced at |
|---|---|---|---|
| Role for new people (`default_role`) | Sign-in | No role | Single sign-on and proxy people with no mapped group ([Roles](accounts.md#roles)) |
| Sign-in idle timeout (`session_idle_minutes`) | Sign-in | 480 minutes; 0 is off, at most 129,600 (90 days) | Every session ([Sessions](accounts.md#sessions)) |
| Session lifetime (`session_hours`) | Sign-in | 168 hours; 1 to 2,160 | Every session |
| API key expiry (`key_expiry_days`) | Sign-in | 0, never; at most 3,650 | New keys ([API key expiry](#api-key-expiry)) |
| Folder sources (`data_folders`) | Data | Empty: none | Folder sources and Delta Lake tables read only these folders and below ([TLS in DuckDB extensions](network.md#tls-in-duckdb-extensions)) |
| Model sources (`model_sources`) | Models | Approved publishers | Downloads and retries. **Approved publishers** allows every format of a catalogue model from an approved publisher, GGUF variants another account packaged included; **Any model** also allows Add from Hugging Face; **Imports only** allows no download |
| Allowed licences (`licence_mode`, `licences`) | Models | Only selected licences: those reviewed for commercial use | Downloads, retries, Add from Hugging Face |
| Safetensors weights only (`safetensors_only`) | Models | Always on | Downloads: pickle weights, which can run code, are never loaded |
| Reference models (`reference_models`) | Reference models | Off | Adding and testing reference models and upstream routes, every call through a route, and every reference scoring and labelling run, when queued and again when the job gets its key ([Reference models](../build/reference-models.md)) |
| GPU sharing (`gpu_sharing`) | Compute | Off | Off: Fixed is not offered, and models and GPU jobs take whole GPUs. On: Fixed and On demand models share GPUs and training runs reserve their plan beside them ([GPU classes](../build/gpu-classes.md#rules)) |
| Resource alerts (`coordinator_busy_percent`, `coordinator_busy_minutes`, `coordinator_disk_free_gb`, `coordinator_api_p95_ms`) | Compute | 90%, 5 minutes, 20 GB, 1,000 ms | The notification Admins get when the coordinator's machine runs short; 0 turns the disk or API check off ([Resource alerts](../build/monitoring.md#resource-alerts)) |
| OpenTelemetry export (`otel_protocol`, `otel_endpoint`, `otel_headers`, `otel_service_name`, `otel_ca_bundle`) | Observability | Off | Exporters in the coordinator and gateways, within 5 seconds ([OpenTelemetry](opentelemetry.md)) |
| Usage statistics (`usage_statistics`) | Observability | On | The daily send of anonymous counts, which the Network policy must also allow ([Usage statistics](usage-statistics.md)) |
| Install name (`install_name`) | This install | Empty | Shown on the sign-in, setup and password pages before anyone signs in; at most 60 characters |
| Network (`network`) | Network | Open: Allowlist and Offline narrow it | Downloads, S3 imports, catalogue updates, connections, HTTPS JSON sources, reference models, usage statistics and **Send feedback** ([What leaves your network](network.md#what-leaves-your-network)) |
| Allowed hosts (`allowed_hosts`) | Network | Empty | The hosts reached when Network is Allowlist |
| Engine TLS (`engine_tls`) | Network | On | Gateway calls to engines on other machines ([Engine TLS](network.md#engine-tls)) |
| Longest call (`stream_minutes`) | Network | 60 minutes; 1 to 1,440 | Every gateway and the Playground: an answer running longer ends with an error event (`answer_too_long`), its place freed and its generation stopped ([Busy and starting models](../api/overview.md#busy-and-starting-models)) |
| Wait for a model to load (`load_hold_minutes`) | Network | 5 minutes; 1 to 60 | Every gateway: how long a call to an unloaded On demand model waits for it to load before a 503 ([When an On demand model loads](../build/gpu-classes.md#when-an-on-demand-model-loads)) |
| Gateway without coordinator (`gateway_stale_hours`) | Network | 24 hours; 1 to 720 | Standalone gateways: past it without hearing from a coordinator, from the time it last answered or the saved configuration's, `/v1` and `/readyz` answer 503 ([How serving works](../reference/how-serving-works.md)) |
| Master key (`encryption`, `vault_*`, `hsm_*`, `kms_*`) | Encryption | Local key file | Files the coordinator stores ([Encryption at rest](encryption.md), [Key providers](key-providers.md)) |
| SIEM export (`siem_protocol`, `siem_host`, `siem_port`, `siem_ca_bundle`) | Audit log | Off | [Send events to a SIEM](audit.md#send-events-to-a-siem) |
| Audit log retention (`audit_retention_days`) | Audit log | 0, keep all | [Retention](audit.md#retention) |
| Request inputs and answers (`request_bodies`) | Request logs | Off | The switch new models start with ([Request logs](#request-logs)) |
| Lock for every model (`request_bodies_locked`) | Request logs | Off | Every model's switch |
| Log retention (`log_retention_days`) | Request logs | 30 days | Hourly purge of request logs and idle Playground chats |

`hsm_library` is set only in `minibrain.yaml` or `MINIBRAIN_POLICY_HSM_LIBRARY`, never in the UI: the server loads
that file as code.

## Request logs

Every `/v1` call is logged with its time, model, version, API key, status, latency, tokens in and out, finish reason
and response ID, and no content. Monitoring, cost and the **Requests** tab are built from these logs, so they cannot
be turned off; **Log retention** deletes them.

<img class="docs-shot dark:sl-hidden" data-path="/settings/request-logs" src="../assets/screenshots/request-logs-light.webp" alt="Settings › Request logs: whether models keep request inputs and answers, the lock for every model, and log retention">
<img class="docs-shot light:sl-hidden" data-path="/settings/request-logs" src="../assets/screenshots/request-logs-dark.webp" alt="Settings › Request logs: whether models keep request inputs and answers, the lock for every model, and log retention">

A call's input (its last user message) and the answer are kept only for models whose **Keep request inputs and
answers** switch is on, under **Request content** on the model's **Settings** tab. It is off by default.

- Builders change the switch. Each change is audited as `model.request_bodies`, before and after.
- Kept inputs and answers let apps send feedback by response ID alone, feed distillation and live scoring, and show on
  the **Requests** tab to Builders and Admins.
- **Request inputs and answers** is the value new models and upstream routes start with, and the value for base models
  served directly.
- **Lock for every model** makes every model and route follow it; their switches show the value and a change is
  refused with 409. Setting `request_bodies` in `minibrain.yaml` or the environment locks it too, unless
  `request_bodies_locked: false` is set beside it.
- Gateways, standalone ones included, apply a change within a second.
- While the lock holds them off, Playground chats are not saved.

:::caution
Kept inputs and answers are stored in the database next to the request log and deleted with it. The database is not
encrypted by minibrain ([What is encrypted](encryption.md#what-is-encrypted)).
:::

## API key expiry

**API key expiry** sets how many days new keys last; 0 means never. Existing keys keep their expiry. The gateway
answers 401 for an expired key. A Builder's key for all models, or with MCP access, expires within 90 days whatever
the policy ([API overview](../api/overview.md#create-an-api-key)).
