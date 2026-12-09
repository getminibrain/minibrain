---
title: Production setup
description: Set up the coordinator, gateways, workers and engines on separate machines, with Postgres, an S3-compatible bucket, TLS and backups, then check the result.
sidebar:
  order: 14
---

In production, minibrain's roles run as separate services: the coordinator with Postgres and a bucket, gateways behind a load
balancer, and workers with their engines on GPU machines in pools.
[Architecture](../reference/architecture.md#distributed) draws this layout; this page is the order to set it up in.
Each step links to the page with the detail.

| Part | Runs | Listens on |
|---|---|---|
| The coordinator | `minibrain coordinator` | 8000, behind a TLS proxy |
| Gateways | `minibrain gateway` on one or more machines | 8100, behind a TLS load balancer |
| Workers | `minibrain worker` on each GPU machine | Nothing: they connect to the coordinator |
| Engines | Started by the workers, one per deployed model | 8300 to 8399, one each, for gateways only |
| Database | Your Postgres | 5432 |
| Files | Your S3-compatible bucket | 443 |

You start and supervise each process yourself, with systemd, containers or your own tooling. The
[Compose layout](compose.md#coordinator-gateway-and-worker) runs the coordinator, a gateway and a GPU worker on one host, and the
[Helm chart](kubernetes.md) runs them on Kubernetes, with the same tokens and addresses as below.

## Before you start

- **One release for every machine.** Pick a version and pin it everywhere. Each machine meets the
  [requirements](requirements.md).
- **Postgres.** A database and a user for minibrain, reachable from the coordinator only. The coordinator's availability depends on it.
- **A bucket.** S3-compatible storage (AWS S3, MinIO, Ceph), with an access key and secret for the coordinator, and versioning
  on so a restore can find objects deleted after a backup.
- **TLS.** Certificates and a reverse proxy or load balancer for the coordinator's address and for the gateways' address. The coordinator
  and gateways serve plain HTTP themselves. Engines on GPU machines serve TLS with certificates the coordinator issues, so they
  need none from you ([Engine TLS](../security/network.md#engine-tls)).
- **Network.** Workers and gateways reach the coordinator; the coordinator reaches the gateways, for the Playground and
  stopping models; gateways reach the engines on ports 8300 to 8399; workers and engines reach the bucket;
  nothing else reaches the GPU machines. Zones and ports: [Network and ports](../security/network.md#trust-zones).
- **Secrets.** A place for the admin password, the bucket's secret key and a copy of the master key: files such as
  Docker or Kubernetes secrets, never `minibrain.yaml` itself.

## Set it up

### 1. Start the coordinator on Postgres

Install the pinned release on the coordinator's machine with the `postgres` extra, or use the Docker image, which includes it.
Point it at the database and start it:

```sh
uv tool install --python 3.12 'minibrain[postgres]==<version>'
export MINIBRAIN_DATABASE_URL=postgresql+psycopg://minibrain:password@db.internal/minibrain
export MINIBRAIN_GATEWAY_URL=http://gateway-1.internal:8100
minibrain coordinator
```

- The coordinator creates and migrates its tables before it listens.
- `MINIBRAIN_GATEWAY_URL` names a gateway ([step 6](#6-start-the-gateways)), through which the Playground reaches
  models and an undeploy or delete drains the model's engines. Without it, those wait and say so.
- It listens on `127.0.0.1:8000`. Keep that when the TLS proxy runs on the same machine; otherwise add
  `--host 0.0.0.0` and let only the proxy and the other machines reach the port.
- In Docker, pass the variable with `-e` and pin the image tag ([Docker](docker.md#environment)). With Compose, it
  goes in `.env` ([Docker Compose](compose.md#set-options-in-env)).
- Settings that should be the same on every start go in `minibrain.yaml`, which locks them in the UI
  ([Configuration](configuration.md)).

### 2. Put TLS in front of the coordinator

Point the reverse proxy at port 8000 and give people, workers and gateways the `https://` address.

- Sign-in needs HTTPS anywhere but `localhost`.
- The channel between workers and the coordinator carries tokens, data, adapters and data keys.
- The coordinator sees the proxy's address as the client of every request, so the sign-in limit of 30 attempts in 5 minutes
  counts everyone together. `auth.proxy.addresses` makes the coordinator trust the proxy's `X-Forwarded-For`, and also its
  identity headers: read [Sign in through a reverse proxy](../security/accounts.md#sign-in-through-a-reverse-proxy)
  before you set it.

More: [TLS](../security/network.md#tls).

### 3. Create the first admin

Use one of the three ways on [First admin](first-admin.md):

- The setup link the coordinator prints on its first start. Print one with the address people use:
  `minibrain admin setup-link --url https://minibrain.example.com`.
- `MINIBRAIN_ADMIN_EMAIL` and `MINIBRAIN_ADMIN_PASSWORD_FILE`, read on the first start only: set them before
  step 1.
- Single sign-on with a group mapped to admin, set in `minibrain.yaml`.

Then add people and roles, or map groups from your identity provider:
[Accounts and sign-in](../security/accounts.md).

### 4. Keep artifacts in the bucket

Do this before you add the first base model: base models added afterwards keep their files in the bucket, and ones
already on the coordinator's disk stay there.

In the UI, open **Settings** › **Storage**. Under **Where artifacts live**, choose **S3-compatible bucket**, fill in
**Endpoint**, **Bucket**, **Access key** and **Secret key**, with **Prefix** and **Region** when your store uses them,
click **Test connection**, then **Save**. Or set it in `minibrain.yaml` before the coordinator starts, which locks it in the
UI:

```yaml title="minibrain.yaml"
storage:
  kind: s3
  endpoint: https://minio.internal:9000
  bucket: ml-artifacts
  prefix: minibrain
  access_key: AKIAEXAMPLE
  secret_file: /run/secrets/s3
```

GPU machines fetch base weights straight from the bucket, on short-lived links the coordinator signs, so they must reach the
bucket's endpoint. They never hold the bucket's keys. What goes where: [Where data lives](data-folder.md).

### 5. Decide where the master key lives

Encryption at rest is on by default. On its first start the coordinator makes a local key file, `keys/master.key` in its home
folder.

- Keep a copy of the key apart from the data: data whose key is lost cannot be read.
- Or keep the key in HashiCorp Vault, a PKCS#11 HSM or AWS KMS, under **Settings** › **Security** ›
  **Encryption at rest** ([Key providers](../security/key-providers.md)).
- minibrain does not encrypt the database, which holds the request inputs and answers kept for the models you
  choose: use storage encryption in Postgres ([What is encrypted](../security/encryption.md#what-is-encrypted)).

### 6. Start the gateways

On each gateway machine, install the same release and start a gateway with the coordinator's address and the gateway token.
The token is the contents of `secrets/gateway_token` in the home folder of any coordinator, which writes it there on start:

```sh
MINIBRAIN_GATEWAY_TOKEN=<token> minibrain gateway --coordinator-url https://minibrain.example.com --host 0.0.0.0
```

- Put a load balancer with TLS in front of the gateways' port 8100, with `/readyz` as its health check. Apps use its
  address followed by `/v1` as their base URL ([API overview](../api/overview.md#base-url)).
- A gateway keeps the last configuration it received on disk and answers from it while the coordinator restarts. It logs
  once why it cannot reach the coordinator, such as `connection refused` or `it answered 401 Unauthorized` (check the
  token), and once more when the coordinator is back.
- Gateways call engines on GPU machines over TLS and check each engine's certificate, issued by the coordinator's engine CA. The
  CA certificate and the revoked list come with the configuration, so a gateway needs nothing more. Keep gateways and
  GPU machines on one private network all the same ([Engine TLS](../security/network.md#engine-tls)).
- Each gateway answers up to 64 calls at once; `MINIBRAIN_GATEWAY_CONCURRENCY` changes that.
- A gateway has no database. It reads its logging and metrics settings from its own environment and `minibrain.yaml`,
  and takes the OpenTelemetry settings from the coordinator unless its own set them.
- In a region with several zones, start each gateway with `--zone`: it calls engines in its own zone first
  ([Zones](machines.md#zones)).

All options: [CLI](../reference/cli.md#minibrain-gateway). How requests flow:
[How serving works](../reference/how-serving-works.md).

### 7. Join the GPU machines to pools

Install the same release on each GPU machine, then, as an admin, open **Infrastructure** › **Machines**, click
**Add machine**, pick or name a pool and run the command it shows on the machine:

```sh
MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.example.com --pool gpu-a10
```

- Put machines that should be placed and priced alike in one pool, such as one per GPU type or rack.
- A pool can be used for any work, serving only or training only: the pool row's **…** menu › **Pool settings** ›
  **Used for** ([Pool use](../guides/deployments.md#pool-use)).
- `--advertise` sets the address gateways reach the machine's engines at, when its name does not resolve for them.
  Each engine's TLS certificate names that address. Engines listen on ports 8300 to 8399 (`--engine-ports`): open
  them to the gateways.
- `--zone` names the machine's availability zone, so a model's replicas spread across zones ([Zones](machines.md#zones)).
- Workers keep plain working copies of the models they run: put their home folder on an encrypted volume
  ([Workers, engines and gateways](../security/encryption.md#workers-engines-and-gateways)).
- `minibrain coordinator` runs no worker, so the `local` pool serves nothing: **Automatic** places models on your GPU
  pools, and the Deploy dialog says why `local` is not offered.

Joining by approval, join tokens and the Docker form: [Add machines](machines.md).

### 8. Set policies and monitoring

- Policies under **Settings** › **Security**: the Network policy, model sources, session lifetime, log retention and
  API key expiry ([Policies](../security/policies.md)).
- Audit events to your SIEM ([Audit log](../security/audit.md#send-events-to-a-siem)).
- Metrics, traces and JSON logs to your own tools, on the coordinator and on each gateway
  ([Metrics](../observability/metrics.md), [OpenTelemetry](../observability/opentelemetry.md),
  [Logs](../observability/logs.md)).
- Prometheus alert rules, each with a runbook: the coordinator or a gateway down, a live model without a replica, errors and
  latency, disks, offline machines, the job queue and the audit chain ([Alerts](../observability/alerts.md)).

### 9. Plan backups

Run `minibrain backup` on one coordinator on a schedule, for example from cron or a systemd timer, with the PostgreSQL client
tools installed. The coordinator keeps running and serving while it does:

```sh
minibrain backup --output /backups/minibrain-$(date +%F).tar
```

| What | Where it is kept |
|---|---|
| Postgres | In the archive, as a `pg_dump` snapshot |
| The coordinator's home folder | In the archive: what is not rebuilt on use, and `minibrain.yaml` |
| The master key | Apart from the data, or in Vault, an HSM or KMS. A backup leaves the local key file out unless `--with-master-key` |
| The bucket | In the bucket. Keep versioning on, so objects deleted after the backup can be found |

`minibrain restore` puts an archive back into an empty home folder and database, checks the audit chain and the master
key, and leaves an install every coordinator can start on. What the archive holds and how to restore it:
[Where data lives](data-folder.md#back-up).

## More than one coordinator

Several coordinators can share one Postgres database behind the coordinator's load balancer. One of them, the leader, runs the
background work, and the others stand by while they serve the UI and `/api`; if it stops, another takes over.

| Work | Runs on |
|---|---|
| Expiring job leases, teardowns of deleted and undeployed models | The leader |
| Catalogue sync, live scoring, notifications, usage statistics | The leader |
| Sealing and checking the audit chain, SIEM export, key rotation passes | The leader |
| The hourly purge: request logs, Playground chats, job logs, old audit events, machines gone for good | The leader |
| Rebuilding the gateway configuration | Every coordinator, for the gateways and workers that reach it |

- The leader holds a Postgres advisory lock on its own database session. If it stops, the session ends, Postgres
  releases the lock and the next coordinator to ask takes over; TCP keepalives bound how long a cut-off leader keeps it.
  The leader's work is safe to run twice, so a short overlap does no harm.
- One coordinator on SQLite has no standby.

- Give every coordinator the same `MINIBRAIN_DATABASE_URL` and the same `minibrain.yaml`, and keep artifacts in the bucket:
  a folder on one coordinator's disk is not on the others.
- Every coordinator needs the same master key: mount one key file and set `MINIBRAIN_MASTER_KEY_FILE`, or use Vault, an HSM
  or KMS ([Local key file](../security/key-providers.md#local-key-file)).
- The coordinators share their tokens through the database. The first coordinator to start makes the gateway and worker tokens and
  the engine token key, and keeps them in the database, encrypted under the master key; the others read the same
  ones, so a gateway or worker works with any coordinator. A bucket key saved in the UI is kept there too.
  `MINIBRAIN_GATEWAY_TOKEN` and `MINIBRAIN_WORKER_TOKEN` still take precedence on a coordinator that sets them. Tokens an
  install already had stay as they were: the first coordinator to start moves the ones in its `secrets/` folder, or the
  values of those variables, into the database.
- For an upgrade, stop every coordinator, then start one and wait until `/readyz` answers before you start the others
  ([Upgrades](upgrades.md#upgrade-the-coordinator)).

## Zones and regions

An install runs in one region: its coordinators share one Postgres primary, and every machine checks in with them.

- **Several zones in one region.** Spread each tier: coordinators in two zones on a multi-zone Postgres, gateways in
  every zone behind the region's load balancer, and GPU machines in more than one zone. Start workers and gateways
  with `--zone`, so a model's replicas land in different zones and gateways call engines in their own zone first
  ([Zones](machines.md#zones)). An S3 bucket already spans the region's zones.
- **Several regions.** Run one install per region, each with its own database and bucket, and route each user to the
  nearest with DNS. A GPU machine in another region could join, but every call to it would cross regions.

## Check the result

1. The coordinator answers: `curl -s https://minibrain.example.com/healthz` returns `{"status":"ok"}`, and `/readyz` returns
   `{"status":"ready"}` once the database answers.
2. Each gateway answers `/readyz` on its port 8100 once it holds a configuration.
3. **Infrastructure** › **Setup** reads **Distributed**, and its **The coordinator** card shows **Database** Postgres and
   **Files** S3 bucket. With several coordinators, **Background loops** reads "Runs here (leader)" on one and "Standby" on
   the others.
4. **Infrastructure** › **Machines** lists every GPU machine as online in its pool, with no **Version drift**
   ([Machine health](machine-health.md)).
5. **Home** › **Health** shows no problem.
6. **Settings** › **This install** shows the release under **Software** and the database and bucket under
   **Locations**; **Settings** › **Network** and **Settings** › **Observability** show what is turned on.
7. `minibrain keys status` on the coordinator shows the key provider and the key versions in use.
8. Deploy a model to a GPU pool, call it through the gateways' address with an API key, and find the call under
   **Monitoring** › **Requests** ([Your first model](../get-started/first-model.md)).
9. Restart the coordinator while calls run: the gateways keep answering.

Keeping it current: [Upgrades](upgrades.md). When something is wrong:
[Troubleshooting](../reference/troubleshooting.md).
