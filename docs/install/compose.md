---
title: Docker Compose
description: Run minibrain on one NVIDIA host with Docker Compose, in one container or as the coordinator, a gateway and a GPU worker with Postgres optional.
sidebar:
  order: 5
---

Two compose files run minibrain on a Linux host with NVIDIA GPUs, from the CUDA image. Use them when you manage the
host with Docker Compose rather than `docker run` commands.

| File | Runs | Use it |
|---|---|---|
| [`compose.yaml`](../../compose.yaml) | One container that runs everything, as `minibrain serve` does | To try minibrain on a GPU host, or for a small team |
| [`deploy/compose/compose.yaml`](../../deploy/compose/compose.yaml) | The coordinator, a standalone gateway and a GPU worker in their own containers, with Postgres as an option | To run one GPU host the way [production](production.md) runs: the gateway keeps answering while the coordinator restarts or upgrades |

Both need what the CUDA image needs: an NVIDIA driver that supports CUDA 13.2 and the NVIDIA Container Toolkit
([Docker](docker.md#run-on-nvidia-gpus)).

## One container

### Start it

Download the file into an empty folder, then start it:

```sh
curl -LsSfO https://raw.githubusercontent.com/getminibrain/minibrain/main/compose.yaml
docker compose up -d
docker compose logs minibrain | grep setup
```

Open the setup link from the log to create the admin account ([First admin](first-admin.md)). The UI is at
http://127.0.0.1:8000.

### What the file sets

| Setting | Value |
|---|---|
| Image | `ghcr.io/getminibrain/minibrain:cuda`, or `MINIBRAIN_IMAGE` |
| GPUs | All NVIDIA GPUs reserved for the service |
| Port | `127.0.0.1:8000`, loopback only |
| Data | The `minibrain-data` volume at `/data` |
| Model weights | `./models`, or `MINIBRAIN_MODELS_DIR`, mounted read-only at `/models` |
| Shared memory | 8 GB, for PyTorch data loading |
| Restart | `unless-stopped`, with 30 seconds to finish open requests on stop |

### Set options in .env

Put overrides in a `.env` file next to `compose.yaml`:

```sh title=".env"
MINIBRAIN_IMAGE=ghcr.io/getminibrain/minibrain:0.1.2-cuda
MINIBRAIN_MODELS_DIR=/srv/models
MINIBRAIN_DATABASE_URL=postgresql+psycopg://minibrain:password@db.internal/minibrain
```

| Variable | For |
|---|---|
| `MINIBRAIN_IMAGE` | The image, such as `ghcr.io/getminibrain/minibrain:0.1.2-cuda` to pin a release |
| `MINIBRAIN_MODELS_DIR` | The host folder mounted at `/models` |
| `MINIBRAIN_DATABASE_URL` | Metadata in Postgres instead of SQLite on the volume |
| `MINIBRAIN_OFFLINE`, `HF_HUB_OFFLINE` | `1` for an air-gapped install; both default to `0`, so models download as usual ([Air-gapped installs](air-gapped.md)) |

The file passes only these variables into the container. For any other setting from
[Configuration](configuration.md), add it under `environment:` in `compose.yaml`.

### Run commands

```sh
docker compose exec minibrain minibrain admin setup-link
docker compose exec minibrain minibrain extensions
```

### Build locally

The file keeps a `build:` section for building from a checkout of the repository. `docker compose up -d --build`
builds the image and tags it as `MINIBRAIN_IMAGE`, so set `MINIBRAIN_IMAGE=minibrain:cuda` with it to keep a local
build apart from the release image. Build arguments: [Docker](docker.md#build-your-own-image).

## Coordinator, gateway and worker

`deploy/compose/compose.yaml` runs the roles apart on one host, with the same image and tag as the
[Kubernetes chart](kubernetes.md). This layout has not been run on an NVIDIA GPU yet.

### Start the services

Download the file and the example settings into an empty folder, give the gateway a token, then start it:

```sh
mkdir minibrain && cd minibrain
curl -LsSfO https://raw.githubusercontent.com/getminibrain/minibrain/main/deploy/compose/compose.yaml
curl -LsSf -o .env https://raw.githubusercontent.com/getminibrain/minibrain/main/deploy/compose/.env.example
sed -i "s/^MINIBRAIN_GATEWAY_TOKEN=.*/MINIBRAIN_GATEWAY_TOKEN=$(openssl rand -hex 32)/" .env
docker compose up -d
docker compose logs coordinator | grep setup
```

1. Open the setup link from the log to create the admin account ([First admin](first-admin.md)). The UI is at
   http://127.0.0.1:8000.
2. The worker asks to join the pool `gpu` and waits. Find its code with `docker compose logs worker | grep Code`.
3. Open **Infrastructure** › **Machines** › **Waiting for approval**. When the request from `gpu-01` shows the same
   code, click **Approve**, keep the pool `gpu` and click **Approve**.
4. `gpu-01` appears in the pool `gpu` with its GPUs. `docker compose ps` shows `coordinator` and `gateway` as healthy.

An approval is kept on the `worker-data` volume and reused on later starts. A request nobody answers ends after an
hour; the worker then stops, Compose starts it again and it asks again with a new code.

Apps call the gateway at `http://127.0.0.1:8100/v1` with an API key ([API overview](../api/overview.md)).

### What runs where

| Service | Runs | Listens on | Volume at `/data` |
|---|---|---|---|
| `coordinator` | `minibrain coordinator`: the UI, `/api`, and the jobs that need no GPU, such as downloads and imports; it reaches models through the gateway | `127.0.0.1:8000` | `minibrain-data` |
| `gateway` | `minibrain gateway`: `/v1`, from the last configuration the coordinator sent, kept on its volume | `127.0.0.1:8100` | `gateway-data` |
| `worker` | `minibrain worker`: training, scoring and export jobs, and one engine per model deployed to its pool, on all the host's GPUs | Nothing published: engines take ports 8300 to 8399 on the compose network | `worker-data` |
| `postgres` | Postgres 17, with the `postgres` profile only | The compose network | `postgres-data` |

- Only the worker gets the GPUs. The coordinator runs downloads, imports and SQL itself, which need none.
- The coordinator's own machine is the `local` pool, here without a GPU. Pick the `gpu` pool in the Deploy dialog and on the
  Train page: **Automatic** places a model that fits in the coordinator's memory on the coordinator's CPU.
- The worker starts with `--advertise worker --engine-bind 0.0.0.0`: the coordinator and the gateway reach its engines by the
  service name, and no engine port leaves the host.
- The worker's machine name is `MINIBRAIN_WORKER_NAME`. Keep it the same across restarts: an approval is bound to the
  pool and the machine name.
- `coordinator` is healthy once `/readyz` answers, which needs its database; the gateway once it holds a configuration. The
  gateway and the worker start when the coordinator is healthy. The worker serves no HTTP, so the image's health check is off
  for it.
- Restart is `unless-stopped`; the coordinator and the gateway get 30 seconds to finish open requests on stop, the worker 60 to
  stop its engines.

### What .env sets

| Variable | For |
|---|---|
| `MINIBRAIN_IMAGE` | The image of every service, pinned to a release: `ghcr.io/getminibrain/minibrain:0.1.2-cuda` |
| `MINIBRAIN_GATEWAY_TOKEN` | Required. The token the gateway presents to the coordinator, given to both. Make one with `openssl rand -hex 32` |
| `MINIBRAIN_POOL` | The pool the worker asks to join: `gpu` |
| `MINIBRAIN_WORKER_NAME` | The worker's machine name: `gpu-01` |
| `MINIBRAIN_JOIN_TOKEN` | The pool's join token. Empty, the worker waits for approval |
| `MINIBRAIN_MODELS_DIR` | The host folder mounted read-only at `/models` in the coordinator: `./models` |
| `MINIBRAIN_METRICS_TOKEN` | Turns on `/metrics` on the coordinator and the gateway; at least 16 characters ([Metrics](../observability/metrics.md)) |
| `MINIBRAIN_OFFLINE`, `HF_HUB_OFFLINE` | `1` for an air-gapped install, on the coordinator and the worker ([Air-gapped installs](air-gapped.md)) |
| `COMPOSE_PROFILES` | `postgres` starts Postgres as well |
| `POSTGRES_PASSWORD`, `MINIBRAIN_DATABASE_URL` | Postgres's password and the coordinator's database ([below](#keep-metadata-in-postgres)) |

For any other setting from [Configuration](configuration.md), add it under the service's `environment:` in
`compose.yaml`, or copy a `minibrain.yaml` into the coordinator's volume with `docker compose cp minibrain.yaml coordinator:/data/`
and restart the coordinator.

### Join with a token instead

To join without the approval step, give the worker its pool's join token:

1. In **Infrastructure** › **Machines**, click **Add machine**, pick or name the pool and click **Continue**.
2. Copy the `mbj_…` token from the command it shows into `MINIBRAIN_JOIN_TOKEN`, and the pool's name into
   `MINIBRAIN_POOL`.
3. `docker compose up -d worker`. The dialog shows "gpu-01 joined pool gpu".

Pools, tokens and approval: [Add machines](machines.md).

### Keep metadata in Postgres

Set these in `.env` before the first start, with a password from `openssl rand -hex 32`:

```sh title=".env"
COMPOSE_PROFILES=postgres
POSTGRES_PASSWORD=<password>
MINIBRAIN_DATABASE_URL=postgresql+psycopg://minibrain:${POSTGRES_PASSWORD}@postgres:5432/minibrain
```

The coordinator waits until Postgres answers, then creates its tables. minibrain has no command that moves an existing SQLite
database to Postgres. For a database you already run, leave out `COMPOSE_PROFILES` and `POSTGRES_PASSWORD` and point
`MINIBRAIN_DATABASE_URL` at it.

### Commands for this layout

```sh
docker compose exec coordinator minibrain admin setup-link
docker compose exec coordinator minibrain extensions
docker compose logs -f worker
docker compose ps
```

For TLS, put a reverse proxy on the host in front of ports 8000 and 8100, which listen on the loopback only
([TLS](../security/network.md#tls)).

## Use model weights from a folder

Put each model's folder under `./models` (or `MINIBRAIN_MODELS_DIR`). In **Add model**, open **Base**, choose
**Your imports** › **Server folder**, and give the path inside the container, such as `/models/Qwen3-0.6B`. Both
files mount the folder into the container that runs the coordinator.

## Create the admin from a secret

For a deploy without a terminal, create the admin from a password file instead of the setup link. Add this to
`compose.yaml`, with the password in `admin_password.txt` next to it, under the service `minibrain`, or `coordinator` in
the split layout:

```yaml
services:
  minibrain:
    environment:
      MINIBRAIN_ADMIN_EMAIL: admin@example.com
      MINIBRAIN_ADMIN_PASSWORD_FILE: /run/secrets/minibrain_admin_password
    secrets:
      - minibrain_admin_password

secrets:
  minibrain_admin_password:
    file: ./admin_password.txt
```

Both are read on the first start only ([First admin](first-admin.md#create-the-admin-from-the-environment)).

## Back up

`minibrain backup` writes one archive while the coordinator keeps running: the first line with one container, the second in the
split layout on SQLite. What it holds and how to restore it: [Where data lives](data-folder.md#back-up).

```sh
docker compose exec -T minibrain minibrain backup --output - > minibrain-backup.tar
docker compose exec -T the coordinator minibrain backup --output - > minibrain-backup.tar
```

The image has no PostgreSQL client tools, so with the Postgres profile stop the coordinator, copy its volume and dump Postgres
instead:

```sh
docker compose stop coordinator
docker compose run --rm --no-deps --user 0 --entrypoint tar -v "$PWD":/backup the coordinator \
  czf /backup/minibrain-data.tgz -C /data .
docker compose exec -T postgres pg_dump --username minibrain --format=custom minibrain > minibrain.dump
docker compose start coordinator
```

The gateway's and the worker's volumes hold copies they fetch again, and the worker's approval: without it, approve
the machine again.

## Upgrade

```sh
docker compose pull && docker compose up -d
```

With a release pinned in `.env`, set `MINIBRAIN_IMAGE` to the new tag first. Back up before you upgrade:
[Upgrades](upgrades.md). In the split layout every service runs that one image, so the coordinator, the gateway and the worker
move to the new release together.
