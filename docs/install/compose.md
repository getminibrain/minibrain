---
title: Docker Compose
description: Run minibrain on one NVIDIA host with Docker Compose, in one container or as coordinator, gateway and worker.
sidebar:
  order: 5
---

Two compose files run minibrain from the CUDA image on a Linux host with NVIDIA GPUs:

| File | Runs | Use it |
|---|---|---|
| [`compose.yaml`](../../compose.yaml) | One container with everything, as `minibrain serve` | To try minibrain on a GPU host, or for a small team |
| [`deploy/compose/compose.yaml`](../../deploy/compose/compose.yaml) | The coordinator, a gateway and a GPU worker in their own containers, Postgres optional | One host laid out as in [production](production.md): the gateway keeps answering while the coordinator restarts |

Needs: an NVIDIA driver that supports CUDA 13.2 and the NVIDIA Container Toolkit
([Docker](docker.md#run-on-nvidia-gpus)).

## One container

### Start it

In an empty folder:

```sh
curl -LsSfO https://raw.githubusercontent.com/getminibrain/minibrain/main/compose.yaml
docker compose up -d
docker compose logs minibrain | grep setup
```

Open the setup link from the log to create the admin account ([First admin](first-admin.md)). The UI is at
http://127.0.0.1:8000. Run commands in the container with `docker compose exec minibrain minibrain <command>`, such as
`admin setup-link` for a new link.

To create the admin from a password file instead of the setup link, add `MINIBRAIN_ADMIN_EMAIL` and
`MINIBRAIN_ADMIN_PASSWORD_FILE` to the service `minibrain`, or `coordinator` in the split layout:
[First admin](first-admin.md#create-the-admin-from-the-environment).

| The file sets | Value |
|---|---|
| Image | `ghcr.io/getminibrain/minibrain:cuda`, or `MINIBRAIN_IMAGE` |
| GPUs | Every NVIDIA GPU on the host |
| Port | `127.0.0.1:8000`, loopback only |
| Data | The `minibrain-data` volume at `/data` |
| Model weights | `./models`, or `MINIBRAIN_MODELS_DIR`, read-only at `/models` |
| Shared memory | 8 GB, for PyTorch data loading |
| Restart | `unless-stopped`, with 30 seconds to finish open requests on stop |

To use a model folder under `./models` as a base:
[Use model weights from a folder](docker.md#use-model-weights-from-a-folder).

### Set options in .env

Put overrides in `.env` next to `compose.yaml`:

```sh title=".env"
MINIBRAIN_IMAGE=ghcr.io/getminibrain/minibrain:0.2.0-cuda
MINIBRAIN_MODELS_DIR=/srv/models
MINIBRAIN_DATABASE_URL=postgresql+psycopg://minibrain:password@db.internal/minibrain
```

| Variable | Default | Does |
|---|---|---|
| `MINIBRAIN_IMAGE` | `ghcr.io/getminibrain/minibrain:cuda` | The image; a version tag pins a release |
| `MINIBRAIN_MODELS_DIR` | `./models` | The host folder mounted at `/models` |
| `MINIBRAIN_DATABASE_URL` | empty: SQLite on the volume | Metadata in Postgres |
| `MINIBRAIN_TRUSTED_PROXIES` | empty | The address your TLS proxy connects from, as the container sees it, such as the compose network's gateway `172.18.0.1` for a proxy on the host ([Client addresses behind a proxy](../operate/accounts.md#client-addresses-behind-a-proxy)) |
| `MINIBRAIN_OFFLINE`, `HF_HUB_OFFLINE` | `0` | `1` turns off outbound calls ([Air-gapped installs](air-gapped.md)) |

The file passes only these into the container. Add any other variable from [Configuration](configuration.md) under
`environment:` in `compose.yaml`.

### Build locally

From a checkout, `docker compose up -d --build` builds the image and tags it as `MINIBRAIN_IMAGE`: set
`MINIBRAIN_IMAGE=minibrain:cuda` to keep a local build apart from the release image. Build arguments:
[Docker](docker.md#build-your-own-image).

## Coordinator, gateway and worker

`deploy/compose/compose.yaml` runs the roles apart on one host, from the same image as the
[Kubernetes chart](kubernetes.md).

### Start the services

```sh
mkdir minibrain && cd minibrain
curl -LsSfO https://raw.githubusercontent.com/getminibrain/minibrain/main/deploy/compose/compose.yaml
curl -LsSf -o .env https://raw.githubusercontent.com/getminibrain/minibrain/main/deploy/compose/.env.example
sed -i "s/^MINIBRAIN_GATEWAY_TOKEN=.*/MINIBRAIN_GATEWAY_TOKEN=$(openssl rand -hex 32)/" .env
docker compose up -d
docker compose logs coordinator | grep setup
```

1. Open the setup link to create the admin account. The UI is at http://127.0.0.1:8000.
2. The worker asks to join the pool `gpu` and waits. Find its code with `docker compose logs worker | grep Code`.
3. Open **Infrastructure › Machines › Waiting for approval**. If the request from `gpu-01` shows the same code,
   click **Approve**, keep the pool `gpu` and click **Approve**.

`gpu-01` appears online in the pool `gpu`, and `docker compose ps` shows `coordinator` and `gateway` as healthy. Apps
call the gateway at `http://127.0.0.1:8100/v1` with an API key ([API overview](../api/overview.md)).

The approval is kept on the `worker-data` volume. A request nobody answers ends after an hour; the worker then stops,
restarts and asks again with a new code.

### What runs where

| Service | Runs | Listens on | Volume at `/data` |
|---|---|---|---|
| `coordinator` | `minibrain coordinator`: the UI, `/api`, and downloads, imports and SQL, which need no GPU | `127.0.0.1:8000` | `minibrain-data` |
| `gateway` | `minibrain gateway`: `/v1`, from the last configuration the coordinator sent | `127.0.0.1:8100` | `gateway-data` |
| `worker` | `minibrain worker`: training, scoring and export, and one engine per model deployed to its pool, on all the GPUs | Engine ports 8300 to 8399, on the compose network only | `worker-data` |
| `postgres` | Postgres 17, with the `postgres` profile only | The compose network | `postgres-data` |

- The coordinator runs no worker, so the `local` pool serves nothing: **Automatic** places models on `gpu`.
- The worker starts with `--advertise worker --engine-bind 0.0.0.0`: the gateway reaches its engines by service name.
- The gateway and the worker start once the coordinator is healthy, which needs its database. On stop, the coordinator
  and the gateway get 30 seconds, the worker 60 to stop its engines.

### What .env sets

| Variable | Default | Does |
|---|---|---|
| `MINIBRAIN_IMAGE` | The release in `.env.example` | The image of every service, such as `ghcr.io/getminibrain/minibrain:0.2.0-cuda` |
| `MINIBRAIN_GATEWAY_TOKEN` | none: required | The token the gateway presents to the coordinator, given to both |
| `MINIBRAIN_POOL` | `gpu` | The pool the worker joins |
| `MINIBRAIN_WORKER_NAME` | `gpu-01` | The worker's machine name. Keep it across restarts: an approval is bound to it |
| `MINIBRAIN_JOIN_TOKEN` | empty: wait for approval | The pool's join token |
| `MINIBRAIN_MODELS_DIR` | `./models` | The host folder mounted read-only at `/models` in the coordinator |
| `MINIBRAIN_METRICS_TOKEN` | empty: off | Turns on `/metrics` on the coordinator and the gateway; 16 characters or more ([Metrics](../operate/metrics.md)) |
| `MINIBRAIN_TRUSTED_PROXIES` | empty | On the coordinator, the address your TLS proxy connects from, as the container sees it ([Client addresses behind a proxy](../operate/accounts.md#client-addresses-behind-a-proxy)) |
| `MINIBRAIN_OFFLINE`, `HF_HUB_OFFLINE` | `0` | `1` turns off outbound calls on the coordinator and the worker ([Air-gapped installs](air-gapped.md)) |
| `COMPOSE_PROFILES` | empty | `postgres` starts Postgres as well |
| `POSTGRES_PASSWORD`, `MINIBRAIN_DATABASE_URL` | empty | Postgres's password and the coordinator's database ([Keep metadata in Postgres](#keep-metadata-in-postgres)) |

For any other setting, add it under the service's `environment:` in `compose.yaml`, or copy a `minibrain.yaml` into
the coordinator's volume (`docker compose cp minibrain.yaml coordinator:/data/`) and restart the coordinator
([Configuration](configuration.md)).

### Join with a token instead

1. In **Infrastructure › Machines**, click **Add machine**, pick or name the pool and click **Continue**.
2. Copy the `mbj_…` token from the command it shows into `MINIBRAIN_JOIN_TOKEN`, and the pool's name into
   `MINIBRAIN_POOL`.
3. Run `docker compose up -d worker`.

The dialog shows "gpu-01 joined pool gpu". Pools, tokens and approval: [Add machines](machines.md).

### Keep metadata in Postgres

Before the first start, set in `.env`, with a password from `openssl rand -hex 32`:

```sh title=".env"
COMPOSE_PROFILES=postgres
POSTGRES_PASSWORD=<password>
MINIBRAIN_DATABASE_URL=postgresql+psycopg://minibrain:${POSTGRES_PASSWORD}@postgres:5432/minibrain
```

The coordinator waits until Postgres answers, then creates its tables. For a database you already run, leave out
`COMPOSE_PROFILES` and `POSTGRES_PASSWORD` and point `MINIBRAIN_DATABASE_URL` at it. No command moves an existing
SQLite database to Postgres.

## Back up

`minibrain backup` writes one archive while the coordinator runs. With one container, then in the split layout on
SQLite:

```sh
docker compose exec -T minibrain minibrain backup --output - > minibrain-backup.tar
docker compose exec -T coordinator minibrain backup --output - > minibrain-backup.tar
```

The image has no PostgreSQL client tools. With the `postgres` profile, stop the coordinator, copy its volume and dump
Postgres instead:

```sh
docker compose stop coordinator
docker compose run --rm --no-deps --user 0 --entrypoint tar -v "$PWD":/backup coordinator \
  czf /backup/minibrain-data.tgz -C /data .
docker compose exec -T postgres pg_dump --username minibrain --format=custom minibrain > minibrain.dump
docker compose start coordinator
```

The gateway's and the worker's volumes hold copies they fetch again, and the worker's approval: without it, approve the
machine again. What a backup holds and how to restore it: [Backup and restore](backup.md).

## Upgrade

`docker compose exec minibrain minibrain upgrade --check` lists what is new. Back up first ([Upgrades](upgrades.md)).
With a release pinned in `.env`, set `MINIBRAIN_IMAGE` to the new tag, then:

```sh
docker compose pull && docker compose up -d
```

In the split layout every service runs the one image, so all three move to the new release together.
