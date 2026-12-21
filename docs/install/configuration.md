---
title: Configuration
description: Provision an install from minibrain.yaml, and the environment variables minibrain reads.
sidebar:
  order: 8
---

Everything can be set in the UI. `minibrain.yaml` sets it from a file instead, so a new server starts with the same
policies, sign-in, storage and connections. Environment variables set the same keys and a few more, and win over the
file.

:::note[At a glance]
- `minibrain config export > minibrain.yaml` prints the install's current settings in this format.
- `minibrain config check minibrain.yaml` checks a file before you deploy it.
- What the file sets is locked in the UI. The file never holds a secret.
:::

## Where the file lives

| Install | File |
|---|---|
| Native | `~/.minibrain/minibrain.yaml`, in the home folder |
| Docker | `/data/minibrain.yaml` |
| Anywhere | The path in `MINIBRAIN_CONFIG` |

Without the file, everything is set in the UI. A model's own file, `model.yaml`, run with `minibrain run`, is a
different file: [Config as code](config-as-code.md).

## Example

```yaml title="minibrain.yaml"
policy:
  network: allowlist                  # open, allowlist or offline
  allowed_hosts: [hf-mirror.internal, minio.internal]
  model_sources: approved             # approved, any or imports
  log_retention_days: 30
  session_idle_minutes: 480
  install_name: Acme · production     # shown at sign-in
  encryption: vault                   # local, vault, hsm, kms or off
  vault_address: https://vault.internal:8200
  gpu_sharing: false

auth:
  default_role: none                  # role for people whose groups map to none
  admins: [ada@corp.example, grace]   # needs oidc or proxy below
  roles:                              # identity provider group: viewer, builder or admin
    minibrain-admins: admin
    ml-team: builder
  proxy:
    addresses: [10.0.0.10/32]         # identity headers count only from these
  oidc:
    issuer: https://keycloak.corp/realms/corp
    client_id: minibrain
    client_secret_file: /run/secrets/oidc
    trust_email: false                # true takes the email without email_verified, as Entra needs

server:
  trusted_proxies: [10.0.0.9/32]      # TLS proxies whose X-Forwarded-For and -Proto count; never identity headers
  hosts: [minibrain.example.com]      # the names minibrain answers to; any other gets 421

logging:
  format: json                        # text or json

metrics:
  addresses: [10.0.0.20/32]           # Prometheus scrapers
  token_file: /run/secrets/metrics

storage:                              # Settings › Storage
  kind: s3                            # local or s3
  endpoint: https://minio.internal:9000
  bucket: ml-artifacts
  prefix: minibrain
  region: ""
  access_key: AKIAEXAMPLE             # the key ID, not a secret
  secret_file: /run/secrets/s3        # or secret_env: NAME

data:                                 # Settings › Data
  row_limit: 200000
  keep_versions: 5
  checks_off: [personal_data]         # duplicates, conflicts, balance, leakage, length, personal_data, near_duplicates
  majority_share: 0.9
  min_label_rows: 10
  upload_gib: 10                      # the largest source upload, in GiB

compute:                              # Settings › Compute
  currency: EUR
  prices:                             # per GPU hour, by pool name
    local: 2.5
    a100: 3.2

catalogue:
  daily_sync: true                    # look for a newer model catalogue once a day

telemetry: false                      # turns off usage statistics and locks the switch

connections:                          # Settings › Connections
  - name: Exports bucket
    kind: s3
    endpoint: https://minio.internal:9000
    bucket: exports
    access_key: AKIAEXPORTS
    secret_env: EXPORTS_S3_SECRET
  - name: Warehouse
    kind: postgres                    # or mysql
    host: db.internal
    port: 5432
    database: analytics
    user: reader
    ssl_mode: verify-full
    secret_file: /run/secrets/warehouse
```

Every policy, its default and where the UI shows it: [Policies](../operate/policies.md). Sign-in sections:
[Accounts and sign-in](../operate/accounts.md).

## How the file applies

- minibrain reads the file when it starts. A bad value stops it with the key named, such as
  `data.row_limit: Input should be greater than or equal to 100`. An unknown section or key is logged as a warning and
  ignored.
- What the file sets is locked in the UI, marked **Set by config file**; leave a setting out to keep it editable.
- `auth.admins` names people who sign in with single sign-on or through the proxy: they are Admins whatever their
  groups. Without `auth.oidc` or `auth.proxy` it is logged as a warning and ignored.
- Connections from the file show **Set in minibrain.yaml** and cannot be edited or deleted in the UI. Each keeps its
  id while its name stays; renaming one makes a new one. One removed from the file stays while sources use it.
- Pools and machines are not in the file: machines join with `--pool` ([Add machines](machines.md)). Prices are set by
  pool name and apply once a machine joins.

:::caution
`storage:` is all or nothing: once it is in the file, the UI's storage settings no longer apply.
:::

## Keep secrets out of it

The file never holds a secret. Name where it is instead, with `secret_env` (an environment variable) or `secret_file`
(a file, such as a Docker or Kubernetes secret).

| A secret written as | Name it with | If the file holds the secret itself |
|---|---|---|
| `storage.secret`, `storage.password` and the like | `storage.secret_env` or `storage.secret_file` | The start stops with the reason |
| `auth.oidc.client_secret` | `auth.oidc.client_secret_file` or `MINIBRAIN_OIDC_CLIENT_SECRET` | The start stops |
| `metrics.token` | `metrics.token_file` or `MINIBRAIN_METRICS_TOKEN` | The start stops |
| Header values in `policy.otel_headers` | `{secret_env: NAME}`, `{secret_file: /path}` or `OTEL_EXPORTER_OTLP_HEADERS` | The start stops |
| A connection's `secret` or `password` | `secret_env` or `secret_file` | The connection is left out, with a warning |

## Export the current settings

```sh
minibrain config export > minibrain.yaml
```

It prints the install's settings in this format, with every secret named but never included, and a comment that lists
what to provide on the new server. Starting on the exported file gives the same settings, locked.

## Check a file before you deploy it

```sh
minibrain config check minibrain.yaml
```

It checks the file the way the coordinator does when it starts, so a mistake shows before the server refuses to
start: invalid YAML, a secret written in plain text, a value a setting does not accept, or a secret variable or file
missing on this machine. Unknown keys are warnings. It exits `1` on an error, so a CI step can run it
([minibrain config](../reference/cli.md#minibrain-config)).

## Environment variables

`MINIBRAIN_<SECTION>_<KEY>` sets a key of `storage`, `data`, `catalogue` or `compute.currency`, such as
`MINIBRAIN_DATA_ROW_LIMIT=500000` or `MINIBRAIN_STORAGE_BUCKET=ml-artifacts`. Policies take
`MINIBRAIN_POLICY_<NAME>`, such as `MINIBRAIN_POLICY_LOG_RETENTION_DAYS=30`. The UI marks these **Set by environment**.

| Variable | Does |
|---|---|
| `MINIBRAIN_HOME` | The home folder, `~/.minibrain` by default ([Where data lives](data-folder.md)). Set but empty, every command stops |
| `MINIBRAIN_CONFIG` | The path of `minibrain.yaml`, when it is not in the home folder |
| `MINIBRAIN_DATABASE_URL` | Metadata in Postgres, such as `postgresql+psycopg://user:password@host/db`; needs the `postgres` extra |
| `MINIBRAIN_STORAGE_S3_SECRET` | The artifact bucket's secret key, when `storage` names no other |
| `MINIBRAIN_HF_ENDPOINT` | An internal Hugging Face mirror; with the Allowlist network policy, allow its host |
| `MINIBRAIN_OUTBOUND_PROXY`, `MINIBRAIN_OUTBOUND_NO_PROXY` | The proxy that reference models, upstream routes and downloads go through, and the hosts reached directly ([Through a proxy](../operate/network.md#through-a-proxy)) |
| `MINIBRAIN_CATALOG_URL` | Where **Check for updates** and the daily check read the model catalogue; `https://getminibrain.com/catalog/v2.json` by default |
| `MINIBRAIN_MODELS_S3_URL`, `AWS_*` | Base model imports from an S3-compatible bucket ([Import a model](../build/models.md#import-a-model)) |
| `MINIBRAIN_TRAIN_DEVICE` | Forces `cuda`, `xpu`, `mps` or `cpu` for training ([GPUs](gpus.md)) |
| `MINIBRAIN_SGLANG_PYTHON`, `MINIBRAIN_VLLM_PYTHON` | The Python of a separate SGLang or vLLM environment ([GPUs](gpus.md#sglang-and-vllm)) |
| `MINIBRAIN_GATEWAY_CONCURRENCY` | The `/v1` calls each gateway answers at once, 64 by default; one more gets a 503 with `Retry-After` ([Errors](../api/overview.md#errors)). On the coordinator, it caps the calls gateways pass to it |
| `MINIBRAIN_GATEWAY_URL` | On a coordinator without its own gateway, a gateway's address, through which the Playground and stopping a model reach engines ([Production](production.md#1-start-the-coordinator-on-postgres)) |
| `MINIBRAIN_GATEWAY_TOKEN` | The token gateways present to the coordinator, the same on every coordinator and gateway ([Production](production.md#6-start-the-gateways)) |
| `MINIBRAIN_WORKER_TOKEN` | On a coordinator, the worker token, in place of the file in the home folder |
| `MINIBRAIN_JOIN_TOKEN` | On a worker, its pool's join token ([Join tokens](machines.md#join-tokens)) |
| `MINIBRAIN_ADMIN_EMAIL`, `MINIBRAIN_ADMIN_PASSWORD_FILE` | The first admin, created on the first start ([First admin](first-admin.md)) |
| `MINIBRAIN_OIDC_CLIENT_SECRET` | The single sign-on client secret ([Accounts and sign-in](../operate/accounts.md)) |
| `MINIBRAIN_TRUSTED_PROXIES` | The TLS proxies whose `X-Forwarded-For` and `X-Forwarded-Proto` count, comma-separated, in place of `server.trusted_proxies` ([Client addresses behind a proxy](../operate/accounts.md#client-addresses-behind-a-proxy)) |
| `MINIBRAIN_SERVER_HOSTS` | The host names minibrain answers to, comma-separated, in place of `server.hosts`; on the coordinator and every gateway ([Names minibrain answers to](../operate/accounts.md#names-minibrain-answers-to)) |
| `MINIBRAIN_LOG_FORMAT` | `json` for one JSON object per log line ([Logs](../operate/logs.md)) |
| `MINIBRAIN_METRICS_TOKEN`, `MINIBRAIN_METRICS_ADDRESSES` | Turn on `/metrics` for Prometheus ([Metrics](../operate/metrics.md)) |
| `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`, `OTEL_SERVICE_NAME` | Export to your OpenTelemetry collector ([OpenTelemetry](../operate/opentelemetry.md)) |
| `MINIBRAIN_UPGRADE_BACKUP` | `0` migrates a SQLite database without copying it first ([Upgrades](upgrades.md#the-backup-before-migrating)) |
| `MINIBRAIN_PII_MODEL` | The spaCy model that finds names and places: a downloaded one, such as `en_core_web_sm`, or a folder; `none` turns names off ([Personal data](../build/data.md#personal-data)) |
| `MINIBRAIN_OFFLINE`, `HF_HUB_OFFLINE`, `HF_DATASETS_OFFLINE` | `1` turns off every outbound call ([Air-gapped installs](air-gapped.md)) |
| `MINIBRAIN_TELEMETRY` | `0` turns off anonymous [usage statistics](../operate/usage-statistics.md) and locks the switch; `telemetry: false` in the file does the same |
| `MINIBRAIN_USAGE_URL` | Where usage statistics go, `https://getminibrain.com/usage` by default; for testing a receiver of your own |

Key providers have their own variables: [Key providers](../operate/key-providers.md).
