---
title: CLI
description: Every minibrain command, its options and defaults, and what it prints.
sidebar:
  order: 4
---

`minibrain` is the one command: it starts every process and runs every administrative task. `minibrain`,
`minibrain help` and `minibrain --help` list every command in four groups, which this page follows: [Run](#run),
[Set up](#set-up), [Automate](#automate) and [Operate](#operate). `minibrain <command> --help` or
`minibrain help <command>` lists one command's options, with examples for `admin`, `run`, `backup` and `restore`.
Output is plain text when piped, or with `NO_COLOR` or `TERM=dumb`.

| Group | Command | Does |
|---|---|---|
| Run | [`serve`](#minibrain-serve) | Run everything on one machine: coordinator, gateway and worker |
| | [`coordinator`](#minibrain-coordinator) | Run the coordinator alone, on a machine with no GPU |
| | [`gateway`](#minibrain-gateway) | Answer /v1 on its own, even while the coordinator restarts |
| | [`worker`](#minibrain-worker) | Join a pool from a GPU machine to run jobs and serve models |
| Set up | [`check`](#minibrain-check) | Check whether this machine fits and how big a model it can use |
| | [`admin`](#minibrain-admin) | Create an admin account, reset a password or print a setup link |
| | [`config`](#minibrain-config) | Print the effective settings as minibrain.yaml |
| | [`extensions`](#minibrain-extensions) | List, install or download DuckDB extensions for data sources |
| | [`keys`](#minibrain-keys) | Check and rotate encryption keys, encrypt older files |
| Automate | [`run`](#minibrain-run) | Match a model to its model.yaml, score it, train if needed |
| | [`mcp`](#minibrain-mcp) | Serve MCP over stdio to agents such as Claude and Cursor |
| | [`openapi`](#minibrain-openapi) | Print the OpenAPI schema of the coordinator's API |
| Operate | [`backup`](#minibrain-backup) | Write the database, data and settings to one archive |
| | [`restore`](#minibrain-restore) | Check a backup and restore it into an empty install |
| | [`audit`](#minibrain-audit) | Check the audit log's hash chain |

`serve`, `coordinator`, `gateway`, `worker`, `backup` and `restore` print one line to standard error when they start,
with the version, the role and the home folder. Other commands print no banner, so their output suits scripts.

```text
minibrain v0.1.2 · serve on http://127.0.0.1:8000 · home /data/minibrain
minibrain v0.1.2 · gateway on http://127.0.0.1:8100 · coordinator http://127.0.0.1:8000 · home /data/minibrain
minibrain v0.1.2 · worker · home /data/minibrain
Connecting to the coordinator at http://minibrain.internal:8000…
Joined pool gpu-a10 as host gpu-01
```

`admin`, `config`, `keys` and `audit` work on the install's data: run them on the coordinator's machine with its
`MINIBRAIN_HOME` and environment. In Docker, run them in its container:

```sh
docker exec minibrain minibrain admin setup-link
```

## Run

### minibrain serve

```text
minibrain serve [--host HOST] [--port PORT] [--no-browser]
```

Runs everything on one machine. A small supervisor starts the coordinator, the gateway and a worker side by side, and
restarts any that stops. The gateway listens on `--port` and is the one address: it answers `/v1` and passes the rest
to the coordinator, which listens on a free port on `127.0.0.1`.

| Option | Default | Does |
|---|---|---|
| `--host` | `127.0.0.1` | The interface to listen on; `0.0.0.0` lets other machines in |
| `--port` | `8000` | The port to listen on |
| `--no-browser` | off | Does not open the first admin's setup link in a browser |

### minibrain coordinator

```text
minibrain coordinator [--host HOST] [--port PORT]
```

Runs the coordinator alone, on a machine with no GPU needed: the UI, the API, and the jobs that need the internet or
your credentials (downloads, imports, SQL, reference models). Workers on other machines run training, scoring and
engines; gateways answer `/v1`. The Playground, and draining engines when a model is undeployed, go through the gateway
`MINIBRAIN_GATEWAY_URL` names, such as `http://gateway:8100`.

| Option | Default | Does |
|---|---|---|
| `--host` | `127.0.0.1` | The interface to listen on; `0.0.0.0` lets other machines in |
| `--port` | `8000` | The port to listen on |

### minibrain gateway

```text
minibrain gateway [--coordinator-url URL] [--host HOST] [--port PORT] [--zone ZONE]
```

Answers `/v1` from the last configuration it saved, so it keeps answering while the coordinator restarts.

| Option | Default | Does |
|---|---|---|
| `--coordinator-url` | `http://127.0.0.1:8000` | The coordinator's address |
| `--host` | `127.0.0.1` | The interface to listen on |
| `--port` | `8100` | The port to listen on |
| `--zone` | none | Its zone, such as `eu-west-1a`; it calls engines in its own zone first ([Zones](../install/machines.md#zones)) |

On another machine, set `MINIBRAIN_GATEWAY_TOKEN` to the contents of `secrets/gateway_token` in the coordinator's
`MINIBRAIN_HOME`. Every coordinator on one database holds the same token.

### minibrain worker

```text
minibrain worker [--coordinator URL] [--pool POOL] [--advertise ADDRESS] [--engine-bind ADDRESS] [--zone ZONE]
                 [--engine-ports FIRST-LAST] [--engine ENGINE] [--no-serve] [--gpus N|device=IDS] [--kinds KIND ...]
```

Joins a pool from another machine, runs jobs, and starts engines for the models deployed there.

| Option | Default | Does |
|---|---|---|
| `--coordinator`, `--api-url` | `http://127.0.0.1:8000` | The coordinator's address |
| `--pool` | none | The pool to join; required with `MINIBRAIN_JOIN_TOKEN`. Without a token an Admin approves the machine and may pick another pool |
| `--advertise` | The machine's name | The address gateways reach its engines at; the address that reaches the coordinator when the name resolves to loopback |
| `--engine-bind` | The `--advertise` address | The interface engines listen on |
| `--zone` | none | Its zone, such as `eu-west-1a`; replicas spread across zones ([Zones](../install/machines.md#zones)) |
| `--engine-ports` | `8300-8399` | Ports engines listen on, one per engine. An engine waits, and says so, while every port is taken |
| `--engine` | `auto` | `auto`, `sglang`, `vllm`, `mlx`, `transformers` or `llamacpp`, for every engine it starts ([Engines](how-serving-works.md#engines)) |
| `--no-serve` | off | Runs jobs only; no engine is placed on this machine |
| `--gpus` | `1` | GPU jobs at once, or `device=0,1` to use only those NVIDIA GPUs |
| `--kinds` | `train eval judge export general` | Job kinds it claims. Downloads, imports, SQL and reference calls run on the coordinator |

`MINIBRAIN_JOIN_TOKEN` holds the pool's join token. The worker prints each step to standard error: connecting, the pool
it joined, its GPUs, its engines, ready ([Add machines](../install/machines.md#add-a-machine)).

Engines are processes the worker starts, one per model it serves, through `minibrain engine`. They reach the coordinator
only through the worker, over a Unix socket only its user can open. `minibrain engine` is not run by hand.

## Set up

### minibrain check

```text
minibrain check [--json]
```

Tells you whether this machine fits, before or after you install, and how big a model it can use. It needs no database,
no running server and no home folder, and creates none. It prints:

| Line | Shows |
|---|---|
| System | Operating system, architecture and Python version (3.12 or 3.13) |
| Device | The accelerator minibrain would use (cuda, rocm, xpu, mps or cpu), each GPU's name and memory, unified memory on Apple silicon, or RAM |
| PyTorch | Its version and build: CUDA, ROCm, XPU, MPS or CPU |
| Disk | Free space where `MINIBRAIN_HOME` (or `~/.minibrain`) lives |
| Access | Whether Hugging Face and PyPI answer; `off (MINIBRAIN_OFFLINE=1)` when offline, with nothing contacted |
| Serving | The largest of 0.6B, 1.7B, 4B, 8B, 14B and 32B that fits one GPU, or unified memory or RAM |
| Training | Points to Discover, which shows what fits for each model |

Sixteen-bit weights count twice on the Apple GPU and the CPU, which load them in 32-bit, and one NVIDIA GPU counts 90%
of its memory as usable. The last line is `Ready`, or `Blocked:` with the reasons: an unsupported Python or system, or
less than 5 GB free. Under 20 GB free, or a service that does not answer, is a warning. Exits 1 only when something blocks. `--json` prints
the same result as one JSON object, for scripts.

### minibrain admin

```text
minibrain admin create --email EMAIL [--name NAME] [--password-stdin]
minibrain admin reset-password --email EMAIL [--password-stdin]
minibrain admin setup-link [--url URL]
```

| Action | Does |
|---|---|
| `create` | Adds an Admin account with a password, asked twice (at least 12 characters), or read once with `--password-stdin` |
| `reset-password` | Sets a new password for a local account, unlocks it and ends its sessions |
| `setup-link` | Prints a new one-time link that creates the first admin; earlier links stop working. `--url` sets the address people open minibrain at. Refused once an Admin exists; with single sign-on Admins named in `minibrain.yaml`, it says how they get in ([First admin](../install/first-admin.md#use-single-sign-on-only)) |

```sh
printf '%s\n' "$ADMIN_PASSWORD" | minibrain admin create --email admin@example.com --password-stdin
```

`create` and `reset-password` write an audit event with `command line` as the actor
([Accounts and sign-in](../operate/accounts.md)).

### minibrain config

```text
minibrain config export [--output FILE]
```

Prints the effective settings as `minibrain.yaml`, every secret named but never included. `--output` writes a file.
Format: [Configuration](../install/configuration.md).

### minibrain extensions

```text
minibrain extensions [status]
minibrain extensions install [--from SOURCE] [NAME ...]
minibrain extensions download --to FOLDER [--platform PLATFORM] [--from SOURCE] [--version VERSION] [NAME ...]
```

DuckDB extensions read S3, databases, Iceberg and Delta Lake. The Docker image has them; native installs fetch them
here ([Air-gapped installs](../install/air-gapped.md)).

| Action | Does |
|---|---|
| `status`, or none | Shows which are installed |
| `install` | Installs them from `--from` (a folder or mirror URL), else `MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY`, else extensions.duckdb.org. A URL must pass the network policy |
| `download` | Saves them to `--to` on a connected machine. `--platform`, such as `linux_amd64`, repeats; `--version` is the DuckDB version, such as `v2.0.0`; `--from` defaults to `https://extensions.duckdb.org` |

### minibrain keys

```text
minibrain keys status [--json]
minibrain keys rotate [--retire-now]
minibrain keys encrypt-existing
```

| Action | Does |
|---|---|
| `status` | The key provider, key versions and how many files use each. `--json` prints JSON |
| `rotate` | Makes a new master key version and re-wraps every data key. Old local versions stay until unused and the new key is 1 hour old; `--retire-now` drops them at once, only when no server runs |
| `encrypt-existing` | Encrypts files written before encryption at rest, in place |

More: [Key providers](../operate/key-providers.md#rotate-check-and-encrypt-older-files).

## Automate

These run on any machine that reaches the coordinator. They read an API key from `MINIBRAIN_API_KEY` and call the
coordinator at `--url`, else `MINIBRAIN_URL`, else `http://127.0.0.1:8000`.

### minibrain run

```text
minibrain run FILE [--url URL] [--breaking] [--timeout SECONDS] [--poll SECONDS]
```

Makes a model match its `model.yaml`, scores it, and trains a version when the baseline misses the file's target
([Config as code](../install/config-as-code.md)). The key covers all models with Builder MCP access.

| Option | Default | Does |
|---|---|---|
| `--url` | `MINIBRAIN_URL` | The coordinator's address |
| `--breaking` | off | Confirms an answer format that removes labels or fields a live model returns |
| `--timeout` | none | Stops waiting after this many seconds; the jobs keep running |
| `--poll` | `10` | Seconds between checks on the jobs |

It prints the run's trace ID first; its jobs carry it ([Logs](../operate/logs.md#jobs)).

| Exit code | Means |
|---|---|
| `0` | The target is met, or the file sets none |
| `1` | The target is missed |
| `2` | The file or the coordinator refused it, or `MINIBRAIN_API_KEY` is not set |
| `3` | A job failed, or the timeout passed |

### minibrain mcp

```text
minibrain mcp [--url URL]
```

Serves the [MCP server](../api/mcp.md) over stdio, for agents that start a command. The key needs MCP access. It
needs no `MINIBRAIN_HOME`. Exits 2 when `MINIBRAIN_API_KEY` is not set.

### minibrain openapi

```text
minibrain openapi [--output FILE]
```

Prints the OpenAPI schema of the coordinator's API, or writes it to `--output`. Needs no running server.

## Operate

### minibrain backup

```text
minibrain backup [--output FILE] [--with-master-key] [--with-base-models]
```

Writes one archive: a consistent copy of the database (`pg_dump` with Postgres), the home folder's artifacts, local key
and token files the database does not hold, `minibrain.yaml`, and a manifest with every file's SHA-256. The coordinator
can keep running, and the database is never migrated.

| Option | Default | Does |
|---|---|---|
| `--output` | `minibrain-backup-<time>.tar` | The file to write; `-` for standard output |
| `--with-master-key` | off | Puts the local master key in the archive. Without it, the last line says where the key is: a restore needs it |
| `--with-base-models` | off | Copies downloaded base models, which are otherwise downloaded again after a restore |

Store the archive as carefully as the master key. More: [Where data lives](../install/backup.md#back-up).

### minibrain restore

```text
minibrain restore ARCHIVE [--force]
```

Restores into an empty home folder and database. `ARCHIVE` may be `-` for standard input.

1. Checks the archive against its manifest and SHA-256 sums, and refuses a schema newer than this release.
2. Unpacks it into a staging folder and checks that the master key opens every stored secret.
3. Moves it into place, then checks the audit chain: exit code 1 when it is broken.

A failed step removes the staging folder and names the step; nothing changed, so the same command runs again.
`--force` restores over existing data: replaced parts move to `<home>/.before-restore-<time>`, and with Postgres every
table is dropped first. More: [Where data lives](../install/backup.md#restore).

### minibrain audit

```text
minibrain audit verify [--file FILE] [--json]
```

Walks the audit chain and reports the first break; exit code 1 on a break. `--file` checks a full JSONL export instead
of the database; `--json` prints the report as JSON ([Check the chain](../operate/audit.md#check-the-chain)).
