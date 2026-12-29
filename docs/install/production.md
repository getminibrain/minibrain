---
title: Deploy in production
description: Run the coordinator, gateways and GPU workers on separate machines with Postgres, a bucket, TLS and backups.
sidebar:
  order: 11
---

In production, minibrain's roles run as separate services: the coordinator on Postgres with a bucket, gateways behind
a load balancer, and workers with their engines on GPU machines in pools.

:::note[At a glance]
- Nine steps, then [Check the result](#check-the-result).
- First get what [Before you start](#before-you-start) lists.
- An install runs in one region. One coordinator on SQLite has no standby.
:::

<img class="dark:sl-hidden" src="../diagrams/distributed.svg" alt="Distributed: a load balancer, gateway machines, coordinator machines with Postgres and an S3 bucket, and GPU machines whose workers start engines and jobs">
<img class="light:sl-hidden" src="../diagrams/distributed-dark.svg" alt="Distributed: a load balancer, gateway machines, coordinator machines with Postgres and an S3 bucket, and GPU machines whose workers start engines and jobs">

What each part does and what happens when one fails: [Distributed](../reference/distributed.md).

| Part | Runs | Listens on |
|---|---|---|
| The coordinator | `minibrain coordinator` | 8000, behind a TLS proxy |
| Gateways | `minibrain gateway` | 8100, behind a TLS load balancer |
| Workers | `minibrain worker`, on each GPU machine | Nothing: they connect to the coordinator |
| Engines | Started by the workers, one per deployed model | 8300 to 8399, for gateways only |
| Database | Your Postgres | 5432 |
| Files | Your S3-compatible bucket | 443 |

You start and supervise each process with systemd, containers or your own tooling. The
[Compose layout](compose.md#coordinator-gateway-and-worker) runs the three roles on one host, and the
[Helm chart](kubernetes.md) on Kubernetes, with the tokens and addresses below.

## Before you start

- **One release everywhere.** Pick a version and pin it on every machine; each meets the
  [requirements](requirements.md).
- **Postgres.** A database and a user for minibrain, reachable from the coordinators only.
- **A bucket.** S3-compatible storage (AWS S3, MinIO, Ceph) with an access key for the coordinator, and versioning on.
- **TLS.** Certificates and a proxy or load balancer for the coordinator's address and the gateways' address. Engines
  get their certificates from the coordinator ([Engine TLS](../operate/network.md#engine-tls)).
- **Network.** Workers and gateways reach the coordinator, and the coordinator reaches the gateways. Gateways reach
  engines on ports 8300 to 8399. Workers and engines reach the bucket. Nothing else reaches the GPU machines
  ([Trust zones](../operate/network.md#trust-zones)).
- **Secrets.** Files, such as Docker or Kubernetes secrets, for the admin password, the bucket's secret key and a copy
  of the master key.

## Set it up

### 1. Start the coordinator on Postgres

```sh
uv tool install --python 3.12 'minibrain[postgres]==<version>'
export MINIBRAIN_DATABASE_URL=postgresql+psycopg://minibrain:password@db.internal/minibrain
export MINIBRAIN_GATEWAY_URL=http://gateway-1.internal:8100
minibrain coordinator
```

The coordinator creates and migrates its tables, then listens on `127.0.0.1:8000`.

- `MINIBRAIN_GATEWAY_URL` names a gateway ([step 6](#6-start-the-gateways)), through which the Playground reaches
  models and an undeploy stops their engines. Without it, those wait and say so.
- With the TLS proxy on another machine, add `--host 0.0.0.0` and let only the proxy and your machines reach the port.
- In Docker, pass the variables with `-e` and pin the image tag ([Docker](docker.md#environment)).
- Settings that must be the same on every start go in `minibrain.yaml` ([Configuration](configuration.md)).

### 2. Put TLS in front of the coordinator

Point the proxy at port 8000 and give people, workers and gateways the `https://` address
([TLS](../operate/network.md#tls)).

List the address the proxy connects from in `server.trusted_proxies`, or `MINIBRAIN_TRUSTED_PROXIES`. Otherwise the
coordinator sees the proxy as the client of every request: the sign-in limits count everyone together, and one
stranger's wrong passwords lock an account for everybody
([Client addresses behind a proxy](../operate/accounts.md#client-addresses-behind-a-proxy)). `auth.proxy.addresses` is
only for a proxy that signs people in
([Sign in through a reverse proxy](../operate/accounts.md#sign-in-through-a-reverse-proxy)).

List the names people, workers and apps use, such as `minibrain.example.com`, in `server.hosts` on every coordinator
and gateway: a request for any other name gets 421, so a web page cannot reach minibrain under a name of its own
([Names minibrain answers to](../operate/accounts.md#names-minibrain-answers-to)).

### 3. Create the first admin

Create it in one of three ways ([First admin](first-admin.md)):

- the setup link the coordinator prints, or a new one with the public address:
  `minibrain admin setup-link --url https://minibrain.example.com`;
- `MINIBRAIN_ADMIN_EMAIL` and `MINIBRAIN_ADMIN_PASSWORD_FILE`, set before step 1;
- single sign-on with a group mapped to the Admin role, in `minibrain.yaml`.

Then add people or map groups: [Accounts and sign-in](../operate/accounts.md).

### 4. Keep artifacts in the bucket

:::caution
Do this before you add the first base model. Base models added later keep their files in the bucket; those already
on the coordinator's disk stay there.
:::

<img class="docs-shot dark:sl-hidden" data-path="/settings/storage" src="../assets/screenshots/settings-storage-light.webp" alt="Where artifacts live, in Settings › Storage, with S3-compatible bucket chosen and marked: endpoint https://minio.internal:9000, bucket ml-artifacts, prefix, region and keys, above Test connection and Save">
<img class="docs-shot light:sl-hidden" data-path="/settings/storage" src="../assets/screenshots/settings-storage-dark.webp" alt="Where artifacts live, in Settings › Storage, with S3-compatible bucket chosen and marked: endpoint https://minio.internal:9000, bucket ml-artifacts, prefix, region and keys, above Test connection and Save">

1. Open **Settings › Storage**. Under **Where artifacts live**, choose **S3-compatible bucket**.
2. Fill in **Endpoint**, **Bucket**, **Access key** and **Secret key**, and **Prefix** and **Region** when your store
   uses them.
3. Click **Test connection**, then **Save**.

Or set it in `minibrain.yaml` before the coordinator starts, which locks it in the UI:

```yaml title="minibrain.yaml"
storage:
  kind: s3
  endpoint: https://minio.internal:9000
  bucket: ml-artifacts
  prefix: minibrain
  access_key: AKIAEXAMPLE
  secret_file: /run/secrets/s3
```

GPU machines fetch weights from the bucket on short-lived links the coordinator signs, so they reach its endpoint but
never hold its keys ([Where data lives](data-folder.md)).

### 5. Decide where the master key lives

Encryption at rest is on by default: on its first start the coordinator makes `keys/master.key` in its home folder.

:::caution
Keep a copy of the key apart from the data: data whose key is lost cannot be read.
:::

- Or keep it in HashiCorp Vault, a PKCS#11 HSM or AWS KMS, under **Settings › Encryption**
  ([Key providers](../operate/key-providers.md)).
- The database is not encrypted by minibrain: use Postgres's storage encryption
  ([What is encrypted](../operate/encryption.md#what-is-encrypted)).

### 6. Start the gateways

On each gateway machine, install the same release and start a gateway with the coordinator's address and the gateway
token, the contents of `secrets/gateway_token` in any coordinator's home folder:

```sh
MINIBRAIN_GATEWAY_TOKEN=<token> minibrain gateway --coordinator-url https://minibrain.example.com --host 0.0.0.0
```

- Put a TLS load balancer in front of port 8100, with `/readyz` as its health check. Apps use its address followed by
  `/v1` ([Base URL](../api/overview.md#base-url)).
- A gateway keeps its last configuration on disk and answers from it while the coordinator restarts, for at most the
  **Gateway without coordinator** policy (24 hours by default); then `/v1` and `/readyz` answer 503 until a
  coordinator answers again, and at once if a coordinator refuses its token. It logs once why
  it cannot reach the coordinator, such as `connection refused`, or `it answered 401 Unauthorized` for a wrong token.
- Gateways check each engine's certificate against the coordinator's engine CA, which comes with the configuration.
  Keep gateways and GPU machines on one private network all the same.
- Each gateway answers 64 calls at once; `MINIBRAIN_GATEWAY_CONCURRENCY` changes that.
- A gateway has no database: it reads logging and metrics settings from its own environment and `minibrain.yaml`.
- With several zones, start each gateway with `--zone` ([Zones](machines.md#zones)).

All options: [CLI](../reference/cli.md#minibrain-gateway).

### 7. Join the GPU machines to pools

Install the same release on each GPU machine. As an Admin, open **Infrastructure › Machines**, click **Add machine**,
pick or name a pool and run the command it shows:

```sh
MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.example.com --pool gpu-a10
```

- `--advertise` sets the address gateways reach the engines at, which each engine's certificate names. Open ports 8300
  to 8399 to the gateways.
- Workers keep plain working copies of the models they run: put their home folder on an encrypted volume
  ([Workers, engines and gateways](../operate/encryption.md#workers-engines-and-gateways)).
- `minibrain coordinator` runs no worker, so the `local` pool serves nothing: **Automatic** places models on your GPU
  pools. A pool can serve only or train only ([Pool use](../build/deployments.md#pool-use)).

Pools, approval and the Docker form: [Add machines](machines.md).

### 8. Set policies and monitoring

- Policies: the Network policy, model sources, sessions, log retention and API key expiry
  ([Policies](../operate/policies.md)).
- Audit events to your SIEM ([Send events to a SIEM](../operate/audit.md#send-events-to-a-siem)).
- Metrics, traces and JSON logs from the coordinator and each gateway ([Metrics](../operate/metrics.md),
  [OpenTelemetry](../operate/opentelemetry.md), [Logs](../operate/logs.md)).
- Prometheus alert rules, each with a runbook ([Alerts](../operate/alerts.md)).

### 9. Plan backups

Run `minibrain backup` on one coordinator on a schedule, with the PostgreSQL client tools installed. The coordinator
keeps serving while it runs:

```sh
minibrain backup --output /backups/minibrain-$(date +%F).tar
```

| What | Kept |
|---|---|
| Postgres | In the archive, as a `pg_dump` snapshot |
| The coordinator's home folder | In the archive: what is not rebuilt, and `minibrain.yaml` |
| The master key | Apart from the data, or in Vault, an HSM or KMS; not in the archive unless `--with-master-key` |
| The bucket | In the bucket, with versioning on |

What the archive holds and how to restore it: [Back up](backup.md#back-up).

## More than one coordinator

Several coordinators can share one Postgres database behind the coordinator's load balancer. All serve the UI and
`/api`. One, the leader, runs the background work; the others stand by and take over if it stops.

| Work | Runs on |
|---|---|
| Job lease expiry, teardowns of deleted and undeployed models | The leader |
| Catalogue sync, live scoring, notifications, usage statistics | The leader |
| Sealing the audit chain, SIEM export, key rotation passes | The leader |
| The hourly purge of request logs, chats, job logs, old audit events and departed machines | The leader |
| Building the gateway configuration | Every coordinator |
| Placing a model loaded for trying, kept in the database so every coordinator agrees | Every coordinator |
| Giving engines and jobs their GPUs, kept in the database and locked per machine so no GPU is given twice | Every coordinator |

- The leader holds a Postgres advisory lock on its session. If it stops, Postgres releases the lock and the next
  coordinator takes over; TCP keepalives bound how long a cut-off leader keeps it. Leader work is safe to run twice.
- Coordinators that start together take turns, under a second advisory lock, to migrate the database and prepare it
  (the master key record, built-in data, tokens), so starting every replica at once is safe.
- Give every coordinator the same `MINIBRAIN_DATABASE_URL` and `minibrain.yaml`, and keep artifacts in the bucket.
- Give every coordinator the same master key: mount one key file and set `MINIBRAIN_MASTER_KEY_FILE`, or use Vault, an
  HSM or KMS ([Local key file](../operate/key-providers.md#local-key-file)).
- The first coordinator to start keeps the gateway and worker tokens and the bucket key in the database, encrypted under
  the master key, and the others read them there. `MINIBRAIN_GATEWAY_TOKEN` and `MINIBRAIN_WORKER_TOKEN` still win on
  a coordinator that sets them.
- To upgrade, stop every coordinator, start one, and start the others once it answers `/readyz`
  ([Upgrades](upgrades.md#upgrade-the-coordinator)).

One coordinator on SQLite has no standby.

## Zones and regions

An install runs in one region: its coordinators share one Postgres primary, and every machine checks in with them.

- **Several zones.** Put coordinators in two zones on a multi-zone Postgres, gateways in every zone, and GPU machines in
  more than one. Start workers and gateways with `--zone` ([Zones](machines.md#zones)).
- **Several regions.** Run one install per region, each with its own database and bucket, and route users to the
  nearest with DNS.

## Check the result

1. `curl -s https://minibrain.example.com/healthz` returns `{"status":"ok"}`, and `/readyz` returns
   `{"status":"ready"}` once the database answers.
2. Each gateway answers `/readyz` on port 8100 once it holds a configuration.
3. **Infrastructure › Setup** reads **Distributed**; the coordinator card shows **Database** Postgres and **Files**
   S3 bucket. With several coordinators, **Background loops** reads "Runs here (leader)" on one and "Standby" on the
   others.
4. **Infrastructure › Machines** lists every GPU machine online in its pool, without **Version drift**.
5. **Home › Health** shows no problem.
6. `minibrain keys status` on the coordinator shows the key provider and the key versions in use.
7. Deploy a model to a GPU pool, call it through the gateways' address with an API key, and find the call under
   **Monitoring › Requests**.
8. Restart the coordinator while calls run: the gateways keep answering.

Keeping it current: [Upgrades](upgrades.md). When something is wrong:
[Troubleshooting](../operate/troubleshooting.md).
