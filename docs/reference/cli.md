---
title: CLI
description: Every minibrain command and its coordinator options.
sidebar:
  order: 4
---

`minibrain` is the one command for every role and every admin task. `minibrain` on its own, `minibrain help` and
`minibrain --help` list every command with one line each, in the four groups this page follows: [Run](#run) (`serve`,
`coordinator`, `gateway`, `worker`), [Set up](#set-up) (`admin`, `config`, `extensions`, `keys`), [Automate](#automate)
(`run`, `mcp`, `openapi`) and [Operate](#operate) (`backup`, `restore`, `audit`). `minibrain <command> --help`, or `minibrain help <command>`, lists one command's options, the same as this
page, with examples for `admin`, `run`, `backup` and `restore`. On a terminal the list is bold and dim; piped, or with
`NO_COLOR` or `TERM=dumb`, it is plain text.

`serve`, `coordinator`, `gateway` and `worker` print one line to standard error when they start, with the version,
what runs where, and the home folder; the gateway and worker that `serve` starts print nothing of their own. A worker
then says where it connects and what it found
([Add machines](../install/machines.md#add-a-machine)):

```text
minibrain v0.1.2 · serve on http://127.0.0.1:8000 · home /data/minibrain
minibrain v0.1.2 · coordinator on http://127.0.0.1:8000 · home /data/minibrain
minibrain v0.1.2 · gateway on http://127.0.0.1:8100 · coordinator http://127.0.0.1:8000 · home /data/minibrain
minibrain v0.1.2 · worker · home /data/minibrain
Connecting to the coordinator at http://minibrain.internal:8000…
Joined pool gpu-a10 as host gpu-01
```

Other commands print no banner, so their output stays fit for scripts.

Commands that work on the install's data (`admin`, `config`, `keys` and `audit`) run on the coordinator's machine, with the coordinator's
`MINIBRAIN_HOME` and environment. In Docker, run them inside the coordinator's container:

```sh
docker exec minibrain minibrain admin setup-link
```

## Run

Start minibrain's processes: everything on one machine, or one role each.

### minibrain serve

```text
minibrain serve [--host HOST] [--port PORT] [--no-browser]
```

Runs everything on one machine: a small supervisor starts the coordinator (the UI, the API and the jobs that need no
GPU), the gateway and a worker for training, scoring and engines, side by side, and restarts any that stops. The
gateway listens on `--port` and is the one address: it answers `/v1` and passes everything else to the coordinator,
which listens on a free port on 127.0.0.1.

| Option | Default | Does |
|---|---|---|
| `--host` | `127.0.0.1` | The interface to listen on; `0.0.0.0` lets other machines reach the coordinator |
| `--port` | `8000` | The port to listen on |
| `--no-browser` | | Does not open the first admin's setup link in a browser |

### minibrain coordinator

```text
minibrain coordinator [--host HOST] [--port PORT]
```

Runs the coordinator alone, on a machine that needs no GPU: the UI, the API, and the jobs that need the internet or
your credentials (downloads, imports, SQL and calls to reference models). Workers on other machines run training,
scoring and the engines ([Add machines](../install/machines.md)), and gateways answer `/v1`. The Playground
reaches models, and undeploying or deleting a model drains its engines, through the gateway that
`MINIBRAIN_GATEWAY_URL` names, such as `http://gateway:8100`.

| Option | Default | Does |
|---|---|---|
| `--host` | `127.0.0.1` | The interface to listen on; `0.0.0.0` lets other machines reach the coordinator |
| `--port` | `8000` | The port to listen on |

### minibrain gateway

```text
minibrain gateway [--coordinator-url URL] [--host HOST] [--port PORT] [--zone ZONE]
```

A gateway that answers `/v1` from the last configuration it saved, so it keeps answering while the coordinator restarts.

| Option | Default | Does |
|---|---|---|
| `--coordinator-url` | `http://127.0.0.1:8000` | The coordinator's address |
| `--host` | `127.0.0.1` | The interface to listen on |
| `--port` | `8100` | The port to listen on |
| `--zone` | | The zone this gateway is in; it sends calls to engines in its own zone first ([Zones](../install/machines.md#zones)) |

On another machine, set `MINIBRAIN_GATEWAY_TOKEN` to the contents of `secrets/gateway_token` in the coordinator's `MINIBRAIN_HOME`.
Every coordinator on one database holds the same token.

### minibrain worker

```text
minibrain worker [--coordinator URL] [--pool POOL] [--advertise ADDRESS] [--engine-bind ADDRESS]
                 [--zone ZONE] [--engine-ports FIRST-LAST] [--engine ENGINE] [--no-serve] [--gpus N|device=IDS]
                 [--kinds KIND ...]
```

Runs a worker on another machine: it joins a pool, runs jobs and starts engines for the models deployed there.

| Option | Default | Does |
|---|---|---|
| `--coordinator`, `--api-url` | `http://127.0.0.1:8000` | The coordinator's address |
| `--pool` | | The pool to join; required with a join token. Without one, an admin approves the machine and may pick another pool |
| `--advertise` | The machine's name | The address gateways reach this machine's engines at |
| `--engine-bind` | The `--advertise` address | The interface engines listen on |
| `--zone` | | The zone this machine is in, such as `eu-west-1a`; a model's replicas spread across zones ([Zones](../install/machines.md#zones)) |
| `--engine-ports` | `8300-8399` | The ports engines listen on, one per engine; an engine waits, and says so, while every port is taken |
| `--engine` | `auto` | `auto`, `sglang`, `vllm`, `mlx`, `transformers` or `llamacpp` for every engine this worker starts ([Engines](how-serving-works.md#engines)) |
| `--no-serve` | | Runs jobs only; the coordinator never places an engine on this machine |
| `--gpus` | `1` | How many GPU jobs run at once, or `device=0,1` to use only those NVIDIA GPUs (as `CUDA_VISIBLE_DEVICES` does) |
| `--kinds` | `train eval judge export general` | The job kinds this worker claims; downloads, imports, SQL and reference calls always run on the coordinator |

`MINIBRAIN_JOIN_TOKEN` holds the pool's join token. It prints one line per step as it starts (connecting, the pool it
joined, its GPUs, its engines, ready) on stderr. Steps and messages: [Add machines](../install/machines.md#add-a-machine).

Each engine is a process the worker starts, one per model it serves. Engines reach the coordinator only through their
worker, over a Unix socket only that user can open, so the worker is the machine's one connection to the coordinator.
There is no command to run an engine by hand.

## Set up

Accounts, settings, data source extensions and encryption keys.

### minibrain admin

```text
minibrain admin create --email EMAIL [--name NAME] [--password-stdin]
minibrain admin reset-password --email EMAIL [--password-stdin]
minibrain admin setup-link [--url URL]
```

- `create` adds an admin account. It asks for the password twice, at least 12 characters; `--password-stdin` reads
  it from standard input instead.
- `reset-password` sets a new password for a local account, unlocks it and ends its sessions.
- `setup-link` prints a new one-time link that creates the first admin; earlier links stop working. `--url` sets the
  address people open minibrain at. It refuses once an admin exists, and on an install whose `minibrain.yaml` names
  its admins through single sign-on it prints how they get in instead ([First admin](../install/first-admin.md#use-single-sign-on-only)).

```sh
printf '%s\n' "$ADMIN_PASSWORD" | minibrain admin create --email admin@example.com --password-stdin
```

More: [First admin](../install/first-admin.md) and [Accounts and sign-in](../security/accounts.md).

### minibrain config

```text
minibrain config export [--output FILE]
```

Prints the install's current settings as `minibrain.yaml`, with every secret named but never included; `--output`
writes them to a file. Format: [Configuration](../install/configuration.md).

### minibrain extensions

```text
minibrain extensions [status]
minibrain extensions install [--from SOURCE] [NAME ...]
minibrain extensions download --to FOLDER [--platform PLATFORM] [--from SOURCE] [--version VERSION] [NAME ...]
```

DuckDB extensions read S3, databases, Iceberg and Delta Lake sources. The Docker image has them; native installs fetch
them with these commands.

- `status`, or no action, shows which are installed.
- `install` installs them from `--from` (a folder or mirror URL), else `MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY`, else
  extensions.duckdb.org.
- `download` saves them to a folder on a connected machine, for `--platform` such as `linux_amd64` (repeatable) and
  DuckDB `--version` such as `v2.0.0`.

More: [Air-gapped installs](../install/air-gapped.md).

### minibrain keys

```text
minibrain keys status [--json]
minibrain keys rotate [--retire-now]
minibrain keys encrypt-existing
```

- `status` shows the key provider, the key versions and how many files use each.
- `rotate` makes a new master key version and re-wraps every data key under it. Older local key versions stay
  readable until nothing uses them and the new key is an hour old; `--retire-now` drops them at once, for use only
  when no server is running.
- `encrypt-existing` encrypts files written before encryption at rest was on, in place.

More: [Encryption at rest](../security/encryption.md).

## Automate

Models as code, agents and the API schema, from any machine that reaches the coordinator.

### minibrain run

```text
minibrain run FILE [--url URL] [--breaking] [--timeout SECONDS] [--poll SECONDS]
```

Makes a model match its `model.yaml`, scores it, and trains a version when the baseline misses the file's target
([Config as code](../guides/config-as-code.md)). It reads an API key on All models whose MCP access is Builder from
`MINIBRAIN_API_KEY` and calls the coordinator at `--url`, else `MINIBRAIN_URL`, else `http://127.0.0.1:8000`, so it runs on any
machine that reaches the coordinator, such as a CI runner.

| Option | Default | Does |
|---|---|---|
| `--url` | `MINIBRAIN_URL` | The coordinator's address |
| `--breaking` | | Confirms an answer format that removes labels or fields a live model returns |
| `--timeout` | None | Stops waiting after this many seconds; the jobs keep running |
| `--poll` | `10` | Seconds between checks on the jobs |

It prints the run's trace ID first; the jobs it starts carry it ([Logs](../observability/logs.md#jobs)). Exit codes:
`0` the target is met (or the file sets none), `1` the target is missed, `2` the file or the coordinator refused it, `3` a job
failed or the timeout passed.

### minibrain mcp

```text
minibrain mcp [--url URL]
```

Serves the [MCP server](../api/mcp.md) over stdio, for agents such as Claude Desktop that start a command. It reads
an API key with MCP access from `MINIBRAIN_API_KEY` and calls the coordinator at `--url`, else `MINIBRAIN_URL`, else
`http://127.0.0.1:8000`. It needs no `MINIBRAIN_HOME` and runs on any machine that reaches the coordinator.

### minibrain openapi

```text
minibrain openapi [--output FILE]
```

Prints the OpenAPI schema of the coordinator's API, or writes it to `--output`.

## Operate

Back up, restore and check the audit log.

### minibrain backup

```text
minibrain backup [--output FILE] [--with-master-key] [--with-base-models]
```

Writes one archive with a consistent copy of the database (`pg_dump` with Postgres), the home folder's artifacts, the
local master key and token files the database does not hold yet, `minibrain.yaml` and a manifest with the
SHA-256 of every file. The coordinator can keep running. `--output` names the file (default `minibrain-backup-<time>.tar`, `-`
for standard output); the local master key stays out unless `--with-master-key`; `--with-base-models` also copies downloaded base
models, which are otherwise downloaded again after a restore. It prints the home folder it backs up, and in a
terminal a progress bar while it writes. It never migrates the database. Its last line says where the master key
is when it stays out, since a restore needs it. Store the archive as carefully as the master key. More:
[Where data lives](../install/data-folder.md#back-up).

### minibrain restore

```text
minibrain restore ARCHIVE [--force]
```

Checks the archive against its manifest and SHA-256 sums, refuses a schema newer than this release, unpacks it into a
staging folder and checks that the master key opens every stored secret, all before it writes anything, then moves it
into an empty home folder and database (`ARCHIVE` may be `-` for standard input), with a progress bar in a terminal.
A failed step removes the staging folder and names the step; nothing was changed, so the same command runs again
without `--force`. It then checks the audit chain, with exit code 1 when it is broken. `--force` restores over existing
data: the parts it replaces move to `<home>/.before-restore-<time>`, and with Postgres every table is dropped first.
More: [Where data lives](../install/data-folder.md#restore).

### minibrain audit

```text
minibrain audit verify [--file FILE] [--json]
```

Walks the audit log's hash chain and reports the first break, with exit code 1 on a break. `--file` checks a full JSONL
export instead of the database; `--json` prints the report as JSON. More: [Audit log](../security/audit.md).
