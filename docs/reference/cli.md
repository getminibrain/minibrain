---
title: CLI
description: Every minibrain command, where it runs, its options and defaults, what it prints and its exit codes.
sidebar:
  order: 6
---

`minibrain` is the one command: it starts every process and runs every administrative task. `minibrain` alone lists
every command in four groups, which this page follows. `minibrain <command> --help` lists one command's options, with
examples for `admin`, `run`, `backup`, `restore`, `upgrade` and `uninstall`. `minibrain --version` (or `-V`) prints one line,
`minibrain 0.2.1`, for scripts, and contacts nothing. Output is plain text when piped, or with `NO_COLOR` or
`TERM=dumb`.

## Common tasks

| To | Run |
|---|---|
| Start everything on one machine, at `http://127.0.0.1:8000` | [`minibrain serve`](#minibrain-serve) |
| Check whether a machine fits and how big a model it can serve | [`minibrain check`](#minibrain-check) |
| Add a GPU machine to a pool, with the join token from **Infrastructure › Machines › Add machine** in `MINIBRAIN_JOIN_TOKEN` | [`minibrain worker --pool gpu-a10 --coordinator URL`](#minibrain-worker) |
| Print a new setup link for the first admin, on the coordinator's machine | [`minibrain admin setup-link`](#minibrain-admin) |
| Back up to one archive while minibrain runs; `minibrain restore` puts it back | [`minibrain backup --output FILE`](#minibrain-backup) |
| See what is new in later releases, then install the latest | [`minibrain upgrade --check`](#minibrain-upgrade) |
| Score and train a model from CI, failing the build when it misses its target | [`minibrain run model.yaml`](#minibrain-run) |

## Commands by group

<div class="docs-cards not-content">
<div class="docs-card" data-icon="server"><strong>Run</strong><span><a href="#minibrain-serve"><code>serve</code></a> everything on one machine<br><a href="#minibrain-coordinator"><code>coordinator</code></a> alone, with no GPU<br><a href="#minibrain-gateway"><code>gateway</code></a> answers <code>/v1</code><br><a href="#minibrain-worker"><code>worker</code></a> joins a GPU machine to a pool</span></div>
<div class="docs-card" data-icon="clipboard-text"><strong>Set up</strong><span><a href="#minibrain-check"><code>check</code></a> whether this machine fits<br><a href="#minibrain-admin"><code>admin</code></a> accounts and the setup link<br><a href="#minibrain-config"><code>config</code></a> exports or checks the settings<br><a href="#minibrain-extensions"><code>extensions</code></a> for DuckDB sources<br><a href="#minibrain-keys"><code>keys</code></a> for encryption at rest</span></div>
<div class="docs-card" data-icon="terminal-2"><strong>Automate</strong><span><a href="#minibrain-run"><code>run</code></a> a model.yaml from CI<br><a href="#minibrain-mcp"><code>mcp</code></a> over stdio for agents<br><a href="#minibrain-openapi"><code>openapi</code></a> prints the API schema</span></div>
<div class="docs-card" data-icon="lifebuoy"><strong>Operate</strong><span><a href="#minibrain-backup"><code>backup</code></a> to one archive<br><a href="#minibrain-restore"><code>restore</code></a> into an empty install<br><a href="#minibrain-audit"><code>audit</code></a> checks the hash chain<br><a href="#minibrain-version"><code>version</code></a> installed, and whether a newer one is out<br><a href="#minibrain-upgrade"><code>upgrade</code></a> to a newer release<br><a href="#minibrain-uninstall"><code>uninstall</code></a> removes minibrain</span></div>
</div>

Each command below says what it does, where it runs, its synopsis, an example with what it prints, its options and
its exit codes. Every command also exits `2` when its options are wrong, and prints why. `admin`, `audit`, `config` and `keys` without an action list their actions and exit `0`.

`admin`, `config`, `keys`, `audit`, `backup` and `restore` work on the install's data: run them on the coordinator's
machine, with its `MINIBRAIN_HOME` and environment. In Docker, run them in its container:

```sh
docker exec minibrain minibrain admin setup-link
```

## Run

### minibrain serve

Runs everything on one machine: a small supervisor starts the coordinator, the gateway and a worker, and restarts any
that stops.

Runs on: the one machine of a single-machine install.

```text
minibrain serve [--host HOST] [--port PORT] [--no-browser]
```

The gateway listens on `--port` and is the one address: it answers `/v1` and passes the rest to the coordinator, which
listens on a free port on `127.0.0.1`. The first start prints the setup link of the first admin and opens it in a
browser on a desktop:

```sh
minibrain serve
```

```text
minibrain v0.2.1 · serve on http://127.0.0.1:8000 · home /home/me/.minibrain
minibrain sends anonymous usage counts once a day. Turn them off with MINIBRAIN_TELEMETRY=0, telemetry: false in minibrain.yaml or the switch under Settings, Observability.

------------------------------------------------------------------------------
  minibrain has no admin account yet. Create it with this one-time setup link:

    http://127.0.0.1:8000/setup#token=…
------------------------------------------------------------------------------

Thank you for using minibrain!
Ideas or problems: https://github.com/getminibrain/minibrain/discussions
```

The second line shows while usage statistics are on, the default
([Usage statistics](../operate/usage-statistics.md)). With `MINIBRAIN_OFFLINE=1` it says instead that nothing is sent
or downloaded.

| Option | Default | Does |
|---|---|---|
| `--host` | `127.0.0.1` | The interface to listen on; `0.0.0.0` lets other machines in |
| `--port` | `8000` | The port to listen on |
| `--no-browser` | off | Does not open the first admin's setup link in a browser |

| Exit code | Means |
|---|---|
| `0` | Stopped with Ctrl+C or `SIGTERM` |
| `1` | `minibrain.yaml` or the first admin's settings were refused; the message says why |

### minibrain coordinator

Runs the coordinator alone: the UI, `/api`, and the jobs that need the internet or your credentials (downloads,
imports, SQL, reference models).

Runs on: the coordinator's machine, which needs no GPU.

```text
minibrain coordinator [--host HOST] [--port PORT]
```

Workers on other machines run training, scoring and engines; gateways answer `/v1`. The Playground, and draining
engines when a model is undeployed, go through the gateway `MINIBRAIN_GATEWAY_URL` names, such as
`http://gateway:8100`.

```sh
minibrain coordinator --host 0.0.0.0
```

```text
minibrain v0.2.1 · coordinator on http://127.0.0.1:8000 · home /home/me/.minibrain
```

| Option | Default | Does |
|---|---|---|
| `--host` | `127.0.0.1` | The interface to listen on; `0.0.0.0` lets other machines in |
| `--port` | `8000` | The port to listen on |

| Exit code | Means |
|---|---|
| `0` | Stopped |
| `1` | `minibrain.yaml` or the first admin's settings were refused |
| `3` | The server did not start, such as when the port is taken |

### minibrain gateway

Answers `/v1` from the last configuration it saved, so it keeps answering while the coordinator restarts.

Runs on: a gateway machine, or any machine that reaches the coordinator and the GPU machines.

```text
minibrain gateway [--coordinator-url URL] [--host HOST] [--port PORT] [--zone ZONE]
```

On another machine, set `MINIBRAIN_GATEWAY_TOKEN` to the contents of `secrets/gateway_token` in the coordinator's
`MINIBRAIN_HOME`. Every coordinator on one database holds the same token.

```sh
MINIBRAIN_GATEWAY_TOKEN=… minibrain gateway --coordinator-url http://minibrain.internal:8000 --host 0.0.0.0
```

```text
minibrain v0.2.1 · gateway on http://127.0.0.1:8100 · coordinator http://minibrain.internal:8000 · home /home/me/.minibrain
```

It then prints one access log line per request.

| Option | Default | Does |
|---|---|---|
| `--coordinator-url` | `http://127.0.0.1:8000` | The coordinator's address |
| `--host` | `127.0.0.1` | The interface to listen on |
| `--port` | `8100` | The port to listen on |
| `--zone` | none | Its zone, such as `eu-west-1a`; it calls engines in its own zone first ([Zones](../install/machines.md#zones)) |

| Exit code | Means |
|---|---|
| `0` | Stopped |
| `3` | The server did not start, such as when the port is taken |

### minibrain worker

Joins a pool, runs jobs, and starts engines for the models deployed there.

Runs on: a GPU machine.

```text
minibrain worker [--coordinator URL] [--pool POOL] [--advertise ADDRESS] [--engine-bind ADDRESS] [--zone ZONE]
                 [--engine-ports FIRST-LAST] [--engine ENGINE] [--no-serve] [--gpus N|device=IDS] [--kinds KIND ...]
```

`MINIBRAIN_JOIN_TOKEN` holds the pool's join token; without it, an Admin approves the machine
([Add machines](../install/machines.md#add-a-machine)). The worker prints each step to standard error. From an Apple
silicon Mac:

```sh
MINIBRAIN_JOIN_TOKEN=mbj_… minibrain worker --coordinator https://minibrain.example.com --pool gpu-a10
```

```text
minibrain v0.2.1 · worker · home /home/me/.minibrain
Connecting to the coordinator at https://minibrain.example.com…
Joined pool gpu-a10 as host gpu-01
GPU: Apple GPU (arm64), 12 GB of unified memory
Engines: Transformers
Ready and waiting for jobs
```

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

Engines are processes the worker starts, one per model it serves, through `minibrain engine`. They reach the coordinator
only through the worker, over a Unix socket only its user can open. `minibrain engine` is not run by hand.

| Exit code | Means |
|---|---|
| `0` | Stopped |
| `1` | The coordinator refused the machine, `--pool local` was given, or `--gpus device=…` names GPUs it cannot find; the message says which ([Troubleshooting](../operate/troubleshooting.md#machines-and-gpus)) |

## Set up

### minibrain check

Tells you whether this machine fits, and how big a model it can serve.

Runs on: any machine, before or after you install. It needs no database, no running server and no home folder, and
creates none.

```text
minibrain check [--json]
```

```sh
minibrain check
```

```text
System    Darwin arm64, Python 3.12.12
Device    mps: Apple GPU (arm64)
          11.8 GB unified memory usable by the GPU
PyTorch   2.15.0 (MPS)
Disk      120.6 GB free at /Users/me/.minibrain
Access    Hugging Face answers
          PyPI answers
Serving   up to 1.7B on this machine (11.8 GB usable, 16-bit weights load in 32-bit here)
Training  see Discover for each model

Ready
```

| Line | Shows |
|---|---|
| System | Operating system, architecture and Python version (3.12 or 3.13) |
| Device | The accelerator minibrain would use (cuda, rocm, xpu, mps or cpu), each GPU's name and memory, unified memory on Apple silicon, or RAM, and on Linux any GPU PyTorch cannot use, marked `not used` |
| PyTorch | Its version and build: CUDA, ROCm, XPU, MPS or CPU |
| Disk | Free space where `MINIBRAIN_HOME` (or `~/.minibrain`) lives |
| Access | Whether Hugging Face and PyPI answer; `off (MINIBRAIN_OFFLINE=1)` when offline, with nothing contacted |
| Serving | The largest of 0.6B, 1.7B, 4B, 8B, 14B and 32B that fits one GPU, or unified memory or RAM |
| Training | Points to Discover, which shows what fits for each model |

Sixteen-bit weights count twice on the Apple GPU and on a CPU without bf16 support, which load them in 32-bit; a CPU
with bf16 (AVX512-BF16, AMX or Arm BF16) loads them in bf16 and says `16-bit weights load in bf16 here`. One NVIDIA
GPU counts 90% of its memory as usable. The last line is `Ready`, or `Blocked:` with the reasons. Under 20 GB free, or a service that
does not answer, is a warning. So is `auth.proxy` trusting an address on this machine while `server.hosts` is empty
([Names minibrain answers to](../operate/accounts.md#names-minibrain-answers-to)).

On Linux, a machine that runs on the CPU names each graphics chip it has instead of saying `No GPU found`, and why it
is not used:

```text
Device    cpu: CPU only, x86_64, 16 cores
          30.2 GB RAM
          AMD Phoenix1 (integrated), not used
Warning   AMD Phoenix1 is an integrated GPU: minibrain runs models on the CPU here
```

An NVIDIA, AMD or Intel graphics card PyTorch cannot use says what to install: the NVIDIA driver, ROCm, or the `xpu`
build ([Choose another build](../install/gpus.md#choose-another-build)), then run the installer again.

| Option | Default | Does |
|---|---|---|
| `--json` | off | Prints the same result as one JSON object, for scripts |

| Exit code | Means |
|---|---|
| `0` | `Ready`, warnings included |
| `1` | `Blocked:` an unsupported Python or system, or less than 5 GB free |

### minibrain admin

Creates an Admin account, resets a password, or prints a new setup link for the first admin.

Runs on: the coordinator's machine.

```text
minibrain admin create --email EMAIL [--name NAME] [--password-stdin]
minibrain admin reset-password --email EMAIL [--password-stdin]
minibrain admin setup-link [--url URL]
```

```sh
printf '%s\n' "$ADMIN_PASSWORD" | minibrain admin create --email admin@example.com --password-stdin
```

```text
Created the admin account admin@example.com. Sign in with it in the minibrain UI.
```

```sh
minibrain admin setup-link --url https://minibrain.example.com
```

```text

------------------------------------------------------------------------------
  minibrain has no admin account yet. Create it with this one-time setup link:

    https://minibrain.example.com/setup#token=…

  Earlier setup links no longer work.
------------------------------------------------------------------------------

```

| Action | Does |
|---|---|
| `create` | Adds an Admin account with a password, asked twice (at least 12 characters), or read once with `--password-stdin` |
| `reset-password` | Sets a new password for a local account, unlocks it and ends its sessions |
| `setup-link` | Prints a new one-time link that creates the first admin; earlier links stop working. Refused once an Admin exists; with single sign-on Admins named in `minibrain.yaml`, it says how they get in ([First admin](../install/first-admin.md#use-single-sign-on-only)) |

| Option | Default | Does |
|---|---|---|
| `--email` | none | The account's email; required by `create` and `reset-password` |
| `--name` | none | The account's display name, for `create` |
| `--password-stdin` | off | Reads the password from standard input, once, instead of asking twice |
| `--url` | `http://127.0.0.1:8000` | The address people open minibrain at, for `setup-link` |

`create` and `reset-password` write an audit event with `command line` as the actor
([Accounts and sign-in](../operate/accounts.md)).

| Exit code | Means |
|---|---|
| `0` | Done |
| `1` | Refused: a password under 12 characters or that does not match, no local account with that email, or an Admin already exists (`setup-link`) ([MB-INS-05](../operate/troubleshooting.md#mb-ins-05)) |

### minibrain config

Prints the effective settings as `minibrain.yaml`, every secret named but never included, or checks a
`minibrain.yaml` before you deploy it.

Runs on: the coordinator's machine for `export`; any machine with minibrain installed for `check`.

```text
minibrain config export [--output FILE]
minibrain config check [FILE]
```

```sh
minibrain config export
```

```text
# minibrain.yaml exported by minibrain config export. Every setting here is locked in the UI.
# Secrets are never written here; provide them on the server as noted below.
#   (none)
policy:
  network: offline
  allowed_hosts: []
  engine_tls: true
…
```

```sh
minibrain config check deploy/minibrain.yaml
```

```text
Warning   minibrain.yaml: unknown setting data.rows, ignored
deploy/minibrain.yaml is valid, with 1 warning
```

`check` reads the file the way the coordinator does when it starts: the YAML, every section and key, secrets written
in plain text, the values each setting accepts, and the environment variables and secret files the file names on this
machine. Without `FILE` it checks the file this install reads (`MINIBRAIN_CONFIG`, or `minibrain.yaml` in
`MINIBRAIN_HOME`). Unknown keys are warnings; anything that would stop the coordinator is an error. Format:
[Configuration](../install/configuration.md).

| Option | Default | Does |
|---|---|---|
| `--output` | standard output | `export` writes the file instead |
| `FILE` | the file this install reads | `check` checks this file instead |

| Exit code | Means |
|---|---|
| `0` | Exported, or the file is valid (warnings are printed) |
| `1` | The file has an error that would stop the coordinator, or `FILE` does not exist |

### minibrain extensions

Lists, installs or downloads the DuckDB extensions that read S3, databases, Iceberg and Delta Lake.

Runs on: the coordinator's machine, which runs SQL and imports. `download` runs on any machine with internet access.

```text
minibrain extensions [status]
minibrain extensions install [--from SOURCE] [NAME ...]
minibrain extensions download --to FOLDER [--platform PLATFORM] [--from SOURCE] [--version VERSION] [NAME ...]
```

The Docker image has them; native installs fetch them here ([Air-gapped installs](../install/air-gapped.md)).

```sh
minibrain extensions
```

```text
DuckDB v2.0.0 on osx_arm64, extensions in /home/me/.minibrain/duckdb/extensions
  httpfs             missing    S3 and Iceberg sources
  postgres_scanner   missing    PostgreSQL sources
  mysql_scanner      missing    MySQL sources
  iceberg            missing    Iceberg sources
  avro               missing    Iceberg sources
  delta              missing    Delta Lake sources
```

| Action | Does |
|---|---|
| `status`, or none | Shows which are installed |
| `install` | Installs them from `--from`, else `MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY`, else extensions.duckdb.org. A URL must pass the network policy |
| `download` | Saves them to `--to` for a machine without internet access |

| Option | Default | Does |
|---|---|---|
| `NAME ...` | All of them; `install --from` a folder takes the ones it holds | The extensions to install or download |
| `--from` | `install`: see above; `download`: `https://extensions.duckdb.org` | A folder or a mirror URL |
| `--to` | none | The folder `download` saves to; required |
| `--platform` | this machine's | The platform to download for, such as `linux_amd64`; repeats |
| `--version` | this DuckDB's | The DuckDB version to download for, such as `v2.0.0` |

| Exit code | Means |
|---|---|
| `0` | Done |
| `1` | The source has no extensions for this DuckDB and platform, the network policy refuses the URL, or DuckDB failed |

### minibrain keys

Checks and rotates the encryption keys, and encrypts files written before encryption at rest.

Runs on: the coordinator's machine.

```text
minibrain keys status [--json]
minibrain keys rotate [--retire-now]
minibrain keys encrypt-existing
```

```sh
minibrain keys status
```

```text
Provider: Local key file (/home/me/.minibrain/keys/master.key)
Current key: local:b27a190f04813f57
Files: 0 (0 under the current key, 0 under older keys, 0 not encrypted, 0 unreadable)
Secrets: 0 (0 under older keys)
  local:b27a190f04813f57  live, used by 0, made 2026-12-10T16:33:10.027860+00:00
```

| Action | Does |
|---|---|
| `status` | The key provider, key versions and how many files use each |
| `rotate` | Makes a new master key version and re-wraps every data key. Old local versions stay until unused and the new key is 1 hour old |
| `encrypt-existing` | Encrypts files written before encryption at rest, in place |

`rotate` and `encrypt-existing` stop with the reason while a pass started from **Settings › Encryption** is queued or
running, and while they run, Settings cannot start another.

| Option | Default | Does |
|---|---|---|
| `--json` | off | Prints the `status` report as JSON |
| `--retire-now` | off | Drops unused old local key versions at once; only when no server runs |

More: [Key providers](../operate/key-providers.md#rotate-check-and-encrypt-older-files).

| Exit code | Means |
|---|---|
| `0` | Every file and secret opens |
| `1` | A file or a secret cannot be read with any key version |

## Automate

These run on any machine that reaches the coordinator. They read an API key from `MINIBRAIN_API_KEY` and call the
coordinator at `--url`, else `MINIBRAIN_URL`, else `http://127.0.0.1:8000`. Neither needs `MINIBRAIN_HOME`.

### minibrain run

Makes a model match its `model.yaml`, scores it, and trains a version when the baseline misses the file's target.

Runs on: anywhere with an API key on **All models** with **Agents (MCP)** set to **Builder**
([Config as code](../install/config-as-code.md)).

```text
minibrain run FILE [--url URL] [--breaking] [--timeout SECONDS] [--poll SECONDS]
```

It prints the run's trace ID first; its jobs carry it ([Logs](../operate/logs.md#jobs)). A file whose target the
live version misses:

```sh
minibrain run models/demo-travel-intents/model.yaml
```

```text
demo-travel-intents: trace ad14b77d5f9598c0a9b496b64fe8aa79
demo-travel-intents: target: label_accuracy >= 0.95
demo-travel-intents: v1 misses the target: label_accuracy is 0.9018
```

| Option | Default | Does |
|---|---|---|
| `--url` | `MINIBRAIN_URL` | The coordinator's address |
| `--breaking` | off | Confirms an answer format that removes labels or fields a live model returns |
| `--timeout` | none | Stops waiting after this many seconds; the jobs keep running |
| `--poll` | `10` | Seconds between checks on the jobs |

| Exit code | Means |
|---|---|
| `0` | The target is met, or the file sets none |
| `1` | The target is missed |
| `2` | The file or the coordinator refused it, or `MINIBRAIN_API_KEY` is not set |
| `3` | A job failed, or the timeout passed |

### minibrain mcp

Serves the [MCP server](../api/mcp.md) over stdio, for agents that start a command.

Runs on: anywhere with an API key with MCP access, usually the agent's own machine.

```text
minibrain mcp [--url URL]
```

The agent starts it and speaks MCP on its standard input and output, so it prints nothing of its own
([Connect an agent](../api/mcp.md#connect-an-agent)). Without a key:

```sh
minibrain mcp
```

```text
Set MINIBRAIN_API_KEY to a minibrain API key with MCP access.
```

| Option | Default | Does |
|---|---|---|
| `--url` | `MINIBRAIN_URL` | The coordinator's address |

| Exit code | Means |
|---|---|
| `0` | The agent closed the connection |
| `2` | `MINIBRAIN_API_KEY` is not set |

### minibrain openapi

Prints the OpenAPI schema of `/api` and `/v1`, the one the UI's client is generated from
([Management API](../api/management.md#get-the-full-schema)).

Runs on: any machine where minibrain is installed. It needs no running server, but opens the database in
`MINIBRAIN_HOME`, and creates it when missing.

```text
minibrain openapi [--output FILE]
```

```sh
minibrain openapi --output openapi.json
```

```json
{
  "openapi": "3.1.0",
  "info": {
    "title": "minibrain",
    "version": "0.2.1"
  },
  "paths": {
    "/api/auth/session": {
```

| Option | Default | Does |
|---|---|---|
| `--output` | standard output | Writes the schema to this file instead |

| Exit code | Means |
|---|---|
| `0` | Printed |

## Operate

### minibrain backup

Writes one archive: a consistent copy of the database, the home folder's artifacts, `minibrain.yaml`, and a manifest
with every file's SHA-256.

Runs on: the coordinator's machine, which can keep running. The database is never migrated.

```text
minibrain backup [--output FILE] [--with-master-key] [--with-base-models]
```

The database copy is made with `pg_dump` on Postgres. The archive also holds local key and token files the database
does not hold. A name ending in `.gz` is compressed:

```sh
minibrain backup --output /backups/minibrain.tar.gz
```

```text
minibrain v0.2.1 · backup · home /home/me/.minibrain
Backed up minibrain 0.2.1 (schema 0073, SQLite): 1 file, 1.1 MB, to /backups/minibrain.tar.gz
The master key is not in the archive: it is /home/me/.minibrain/keys/master.key, and a restore needs it.
```

| Option | Default | Does |
|---|---|---|
| `--output` | `minibrain-backup-<time>.tar` | The file to write; `-` for standard output |
| `--with-master-key` | off | Puts the local master key in the archive. Without it, the last line says where the key is: a restore needs it |
| `--with-base-models` | off | Copies downloaded base models, which are otherwise downloaded again after a restore |

Store the archive as carefully as the master key. More: [Where data lives](../install/backup.md#back-up).

| Exit code | Means |
|---|---|
| `0` | Written |
| `1` | It failed; the message names the error |

### minibrain restore

Checks a backup and restores it into an empty home folder and database.

Runs on: the coordinator's machine with the coordinator stopped, or a new machine
([Restore](../install/backup.md#restore)).

```text
minibrain restore ARCHIVE [--force]
```

1. Checks the archive against its manifest and SHA-256 sums, and refuses a schema newer than this release.
2. Unpacks it into a staging folder and checks that the master key opens every stored secret.
3. Moves it into place, then checks the audit chain.

A failed step removes the staging folder and names the step; nothing changed, so the same command runs again. Put the
master key back first when the backup was made without it:

```sh
minibrain restore /backups/minibrain.tar.gz
```

```text
minibrain v0.2.1 · restore · home /home/me/.minibrain
Restored the backup of minibrain 0.2.1 from 2026-12-10T16:33:29+00:00 (schema 0073, SQLite): 1 file into /home/me/.minibrain
Audit chain verified: no sealed events. 3 newer events are not sealed yet.
Secrets: 3 stored, 3 open with the master key
Start the coordinator with minibrain serve; minibrain keys status checks every file.
```

| Option | Default | Does |
|---|---|---|
| `ARCHIVE` | none | The archive `minibrain backup` wrote; `-` for standard input |
| `--force` | off | Restores over existing data: replaced parts move to `<home>/.before-restore-<time>`, and with Postgres every table is dropped first |

More: [Where data lives](../install/backup.md#restore).

| Exit code | Means |
|---|---|
| `0` | Restored, and every check passed |
| `1` | A step failed and nothing changed, the install already holds data, the audit chain is broken, or a secret does not open |

### minibrain audit

Walks the audit chain and reports the first break.

Runs on: the coordinator's machine; with `--file`, any machine.

```text
minibrain audit verify [--file FILE] [--json]
```

```sh
minibrain audit verify
```

```text
Audit chain verified: no sealed events. 3 newer events are not sealed yet.
```

| Option | Default | Does |
|---|---|---|
| `--file` | the database | Checks a full JSONL export instead ([Check the chain](../operate/audit.md#check-the-chain)) |
| `--json` | off | Prints the report as JSON |

| Exit code | Means |
|---|---|
| `0` | The chain is whole |
| `1` | The chain breaks; the report names the first break |

### minibrain version

Prints the installed version, and a second line when a newer stable release is out.

Runs on: any machine where minibrain is installed.

```text
minibrain version
```

```text
minibrain 0.2.0
0.2.1 is out: run minibrain upgrade --check to see what's new
```

The second line comes from the same lookup as `minibrain upgrade`, which waits at most 2 seconds. It is left out when
this is the latest release, when `MINIBRAIN_OFFLINE=1`, and when the lookup fails. `minibrain --version` prints the
first line only and contacts nothing.

| Exit code | Means |
|---|---|
| `0` | Always |

### minibrain upgrade

Installs a newer release the way this one was installed, or lists what changed since this release.

Runs on: each machine, the coordinator's first ([Upgrades](../install/upgrades.md#upgrade-the-coordinator)).

```text
minibrain upgrade [--check] [--version VERSION] [--from FOLDER]
```

`--check` installs nothing. It lists each stable release newer than this one, newest first, with its date and
highlights from the changelog:

```sh
minibrain upgrade --check
```

```text
Installed: 0.2.0
Latest:    0.2.1

0.2.1 · 2026-12-16
  - Runs within the machine's memory: Engines and jobs count their memory
    before they start: on a machine with no GPU or on a Mac, a job that does
    not fit waits for room or is refused with what it needs, instead of being
    killed. CPUs with bf16 load models at half the memory, and `minibrain
    check` names a GPU it cannot use and says why.
  …

Release notes: https://github.com/getminibrain/minibrain/releases
Run minibrain upgrade to install 0.2.1.
```

On the latest release it prints one line, `minibrain 0.2.1 is the latest release.`

What `minibrain upgrade` does depends on how minibrain was installed:

| Installed with | Does |
|---|---|
| [The installer](../install/installer.md) or `uv tool` | Runs the `install.sh` of the latest release, or of the release `--version` names, which checks the wheel and reinstalls with the extras this install has; it never starts minibrain. The installer must match its line in that release's `SHA256SUMS`, and with [cosign](https://docs.sigstore.dev/cosign/system_config/installation/) installed `SHA256SUMS` must carry the release workflow's signature at the release's tag; otherwise nothing runs |
| Docker or Compose | Prints the `docker pull` and restart commands for the new tag, and runs nothing |
| pip or a virtual environment | Prints the `pip install` command, with the extras this install has |
| A checkout | Prints `git pull && uv sync` |

The latest release is the one the installer picks: the newest stable release on GitHub, or the one in
`MINIBRAIN_RELEASE_BASE`. Already on it, the command says so and does nothing. Across a minor version, such as 0.2 to
0.3, it reminds you to back up first. When it is done, restart `minibrain serve`, or its service, and the workers on
other machines.

With `MINIBRAIN_OFFLINE=1` it fetches nothing. Carry a folder of wheels across instead and give it with `--from`
([Upgrade](../install/air-gapped.md#upgrade)):

```sh
MINIBRAIN_OFFLINE=1 minibrain upgrade --from ./wheels
```

| Option | Default | Does |
|---|---|---|
| `--check` | off | Lists the newer releases and their highlights, and installs nothing |
| `--version` | the latest | The release to install, such as `0.2.1` |
| `--from` | none | A folder of wheels carried across: runs `uv tool install --offline --no-index --find-links FOLDER` with the extras this install has. The folder must hold a `minibrain-<version>-py3-none-any.whl` |

| Exit code | Means |
|---|---|
| `0` | Installed, already up to date, or the commands printed |
| `1` | The installer or uv failed and the old release stays, the release or wheel was not found, the installer did not match `SHA256SUMS` or its signature, or it is offline without `--from` |

### minibrain uninstall

Removes minibrain, and deletes its data folder only when you say so.

Runs on: the machine to remove it from, with minibrain stopped.

```text
minibrain uninstall [--delete-data | --keep-data]
```

On an installer or `uv tool` install it runs `uv tool uninstall minibrain`. It refuses while `minibrain serve`, a
worker or a gateway runs on the machine. Without an option it asks about the data folder, `MINIBRAIN_HOME` or
`~/.minibrain`, with its size; only a typed `yes` deletes it, and with no terminal to ask in it stays:

```sh
minibrain uninstall
```

```text
Delete the data folder /home/me/.minibrain (1.2 GB)? Type yes to delete, Enter to keep:
Removed minibrain.
The data folder stays: /home/me/.minibrain
uv itself and the PATH line in your shell's startup file stay; remove them by hand if nothing else uses them: https://docs.astral.sh/uv/getting-started/installation/#uninstallation
```

A Postgres database and a bucket stay either way. In Docker, with pip or from a checkout it prints the commands
instead and changes nothing: `docker rm -f minibrain`, with the data in the `minibrain-data` volume until
`docker volume rm minibrain-data`; `pip uninstall minibrain`; or delete the checkout.

| Option | Default | Does |
|---|---|---|
| `--delete-data` | off | Deletes the data folder without asking |
| `--keep-data` | off | Keeps the data folder without asking |

| Exit code | Means |
|---|---|
| `0` | Removed, or the commands printed |
| `1` | minibrain is running here, uv is missing, or `uv tool uninstall` failed; nothing was deleted |

## Environment variables

The variables the commands read themselves. Every other setting:
[Configuration](../install/configuration.md#environment-variables).

| Variable | Read by | Does |
|---|---|---|
| `MINIBRAIN_HOME` | Every command but `run` and `mcp` | The home folder, `~/.minibrain` by default. Set but empty, the command stops |
| `MINIBRAIN_DATABASE_URL` | Commands that open the database | Postgres instead of the SQLite file in the home folder |
| `MINIBRAIN_API_KEY` | `run`, `mcp` | The API key, sent as a bearer token |
| `MINIBRAIN_URL` | `run`, `mcp` | The coordinator's address when `--url` is not given; `http://127.0.0.1:8000` by default |
| `MINIBRAIN_JOIN_TOKEN` | `worker` | The pool's join token ([Join tokens](../install/machines.md#join-tokens)) |
| `MINIBRAIN_GATEWAY_TOKEN` | `gateway` | The token it presents to the coordinator; by default the file `secrets/gateway_token` in its home folder |
| `MINIBRAIN_GATEWAY_URL` | `coordinator` | A gateway's address, for the Playground and for draining engines |
| `MINIBRAIN_MASTER_KEY_FILE` | `keys`, `backup`, `restore` and the servers | The local master key, when it is not `keys/master.key` in the home folder |
| `MINIBRAIN_DUCKDB_EXTENSION_REPOSITORY` | `extensions install` | Where extensions come from when `--from` is not given |
| `MINIBRAIN_DUCKDB_EXTENSIONS` | `extensions` | The folder extensions go in, `duckdb/extensions` in the home folder by default |
| `MINIBRAIN_OFFLINE` | `check`, `version`, `upgrade` and the servers | `1` turns off every outbound call; `check` then skips its Access line and `upgrade` needs `--from` |
| `MINIBRAIN_RELEASE_BASE` | `upgrade` | A folder URL holding one release's files, such as a mirror, instead of GitHub Releases |
| `MINIBRAIN_TELEMETRY` | The servers | `0` turns off anonymous [usage statistics](../operate/usage-statistics.md) |
| `MINIBRAIN_UPGRADE_BACKUP` | Commands that open the database | `0` migrates a SQLite database without copying it first ([Upgrades](../install/upgrades.md#the-backup-before-migrating)) |
| `CUDA_VISIBLE_DEVICES` | `worker` | The NVIDIA GPUs it sees; use it or `--gpus device=…`, not both |
| `NO_COLOR`, `TERM=dumb` | Every command | Plain output, with no colour or progress line |
