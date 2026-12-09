---
title: Policies
description: The install-wide rules admins set in Settings, how to lock them from the settings file, and what request logs keep.
sidebar:
  order: 2
---

Policies are install-wide rules that admins set in **Settings**, each on the page it belongs to: which hosts minibrain
may reach, which models it may download, how long sessions and logs last, and where audit events, traces and keys go.
The server enforces each one where the action happens, and every change is written to the audit log with who made it and
the value before and after (`policy.update`).

## Lock a policy from the file or the environment

Set a policy in `minibrain.yaml` under `policy:`, or with `MINIBRAIN_POLICY_<NAME>` (the name in capitals, such as
`MINIBRAIN_POLICY_LOG_RETENTION_DAYS`), and it is locked in the UI, which shows **Set by config file** or
**Set by environment**. The environment wins over the file. Policies set neither way stay editable in Settings.

```yaml title="minibrain.yaml"
policy:
  network: allowlist
  allowed_hosts: [hf-mirror.corp.example]
  log_retention_days: 90
  key_expiry_days: 180
  audit_retention_days: 365
```

`MINIBRAIN_OFFLINE=1` forces the Network policy to Offline and Reference models to off, and `auth.default_role` locks
Role for new people.
`minibrain config export` prints the effective settings as `minibrain.yaml`, with secrets named but never included.
More on the file: [Configuration](../install/configuration.md).

## The policies

<img class="dark:sl-hidden" src="../assets/screenshots/security-light.webp" alt="Settings › Network: the Network policy at Open, Allowed hosts, Engine TLS on, and the hosts this install reaches with whether each is allowed">
<img class="light:sl-hidden" src="../assets/screenshots/security-dark.webp" alt="Settings › Network: the Network policy at Open, Allowed hosts, Engine TLS on, and the hosts this install reaches with whether each is allowed">

In the order the Settings sidebar shows their pages:

| Policy (name) | Page | Values | Enforced at |
|---|---|---|---|
| GPU sharing (`gpu_sharing`) | Settings › Compute | Off (default) or on | Engines and training, scoring, judging and export jobs on NVIDIA GPUs: off, each takes a whole idle GPU; on, it shares the GPU with the most room when its model fits ([GPUs](../install/gpus.md#engines-and-jobs-on-one-machine)) |
| Resource alerts (`coordinator_busy_percent`, `coordinator_busy_minutes`, `coordinator_disk_free_gb`, `coordinator_api_p95_ms`) | Settings › Compute | 90%, 5 minutes, 20 GB, 1,000 ms; 0 turns the disk or the API check off | The notification admins get when the coordinator's own machine is short of resources; the free disk value is also where Health warns about any disk minibrain uses ([Resource alerts](../guides/monitoring.md#resource-alerts)) |
| OpenTelemetry export, endpoint, headers, service name, CA bundle (`otel_*`) | Settings › Observability | Off (default) or OTLP over HTTP; also `OTEL_EXPORTER_OTLP_*` | Exporters in the coordinator and gateways, within 5 seconds; header values are stored encrypted and never shown again ([OpenTelemetry](../observability/opentelemetry.md)) |
| Usage statistics (`usage_statistics`) | Settings › Observability | On (default) or off; `MINIBRAIN_TELEMETRY=0`, `telemetry: false` in `minibrain.yaml` and `MINIBRAIN_OFFLINE=1` force it off | The once-a-day send of anonymous usage counts from the coordinator, which also needs the network policy to allow `getminibrain.com` ([Usage statistics](../observability/usage-statistics.md)) |
| Install name (`install_name`) | Settings › This install | Empty (default), or up to 60 characters such as `Acme · production` | The sign-in, setup and password pages show it under the logo and in the tab title, before anyone signs in, so keep secrets out of it |
| Role for new people (`default_role`) | Settings › Sign-in | No role (default), Viewer, Builder or Admin | Single sign-on and proxy people with no mapped group ([Roles](accounts.md#roles)) |
| Sign-in idle timeout, minutes (`session_idle_minutes`) | Settings › Sign-in | 480; 0 turns it off | Every session ([Sessions](accounts.md#sessions)) |
| Session lifetime, hours (`session_hours`) | Settings › Sign-in | 168, from 1 to 2,160 | Every session |
| API key expiry, days (`key_expiry_days`) | Settings › Sign-in | 0, never (default) | New keys ([below](#api-key-expiry)) |
| Model sources (`model_sources`) | Settings › Models | Approved publishers (default), Any model or Imports only | Download and retry; Add from Hugging Face is offered only with Any model |
| Allowed licences (`licence_mode`, `licences`) | Settings › Models | Only selected licences (default: those reviewed for commercial use), or Any licence, including unreviewed ones | Download, retry, Add from Hugging Face |
| Safetensors weights only (`safetensors_only`) | Settings › Models | Always on | The download file filter: pickle weights, which can run code, are never loaded |
| Reference models (`reference_models`) | Settings › Reference models | Off (default) or on; `MINIBRAIN_OFFLINE=1` forces it off | Adding, changing and testing reference models, adding and changing upstream routes and every call through one, and every reference scoring and labelling run when it is queued and again when its key is handed to the job ([Reference models](../guides/reference-models.md), [Labelling](../guides/labelling.md)) |
| Folder sources (`data_folders`) | Settings › Data | Server folders; empty allows none | Folder sources and Delta Lake tables read only these folders and what is under them ([why](network.md#tls-in-duckdb-extensions)) |
| Network (`network`) | Settings › Network | Open (default), Allowlist or Offline | Model downloads and retries, S3 imports, catalogue updates, Add from Hugging Face, connections to buckets and databases, HTTPS JSON sources, DuckDB extension installs from a URL ([what leaves your network](network.md#what-leaves-your-network)) |
| Allowed hosts (`allowed_hosts`) | Settings › Network | Host names, such as your Hugging Face mirror; the field is disabled, and the list kept, unless Network is Allowlist | The same, when Network is Allowlist |
| Engine TLS (`engine_tls`) | Settings › Network | On (default) or off | Certificates for engines on other machines, and every gateway call to them: while it is on, gateways send nothing to such an engine over plain HTTP ([Engine TLS](network.md#engine-tls)) |
| Master key and provider settings (`encryption`, `vault_*`, `hsm_*`, `kms_*`) | Settings › Encryption | Local key file (default), HashiCorp Vault Transit, PKCS#11 HSM, AWS KMS or Off | The files the coordinator keeps for you, such as uploads, dataset versions, adapters and job logs ([Encryption at rest](encryption.md), [Key providers](key-providers.md)) |
| SIEM export, host, port, CA bundle (`siem_*`) | Settings › Audit log | Off (default), TLS, TCP or UDP | [Send events to a SIEM](audit.md#send-events-to-a-siem) |
| Audit log retention, days (`audit_retention_days`) | Settings › Audit log | 0 keeps every event (default) | [Retention](audit.md#retention) |
| Request inputs and answers (`request_bodies`) | Settings › Request logs | Off (default) or on | The value new models start with ([below](#request-logs)) |
| Lock for every model (`request_bodies_locked`) | Settings › Request logs | Off (default) or on | Every model's switch |
| Log retention, days (`log_retention_days`) | Settings › Request logs | 30 | Hourly purge of request logs and idle Playground chats |

## Request logs

Every `/v1` request is logged with its time, model, version, API key, status, latency, tokens in and out, finish
reason and response ID. These logs hold no content. Monitoring, the model pages, cost and the Requests tab are built
from them, so they cannot be turned off; **Log retention** deletes them.

The request's input (its last user message) and the model's answer are kept only for models whose
**Keep request inputs and answers** switch is on, on the model's Settings tab under Request content. It is off by
default.

- Builders change the switch. Each change is audited as `model.request_bodies` with the value before and after.
- Kept inputs and answers let apps send feedback with the response ID alone, feed distillation, and show on the
  Requests tab to Builders and Admins. They are stored in the database next to the request log and deleted with it.
  minibrain does not encrypt the database: see [What is encrypted](encryption.md#what-is-encrypted).
- **Request inputs and answers** is the value new models start with, and the setting for base models served directly
  through `/v1`.
- **Lock for every model** makes every model, existing and new, follow it: each model's switch shows the value and
  cannot be changed, and a Builder's change is refused (409). Setting `request_bodies` in `minibrain.yaml` or
  `MINIBRAIN_POLICY_REQUEST_BODIES` locks it for every model too, unless `request_bodies_locked: false` is set beside
  it.
- `POST /v1/feedback` without `input`, for a model that does not keep them, answers 422 and names the model's switch.
- Gateways, standalone ones included, pick up each model's value within a second of a change.
- Playground chats are deleted once idle for the log retention period, and are not saved at all while the lock holds
  inputs and answers off.

## API key expiry

**API key expiry** sets when new keys expire; existing keys keep their expiry. The gateway answers 401 for an
expired key, and 403 for a model the key does not cover. Making keys: [API overview](../api/overview.md).
